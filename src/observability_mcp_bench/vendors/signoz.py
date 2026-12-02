"""SigNoz adapter: creates the benchmark's alert rules and deletes them at teardown, and counts
what SigNoz's ClickHouse stored, for parity with our copy."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..alerts import AlertRule, AlertRules, Evaluation, MetricRule
from ..parity import Queries, between

Request = Callable[[str, str, dict[str, Any] | None], dict[str, Any]]
PAGE = 100
# Tools a session doesn't get: every one the server doesn't mark read-only. Fourteen create,
# update, patch, delete or import alerts, dashboards, views and notification channels. The
# fifteenth, signoz_submit_feedback, sends a message to SigNoz's team. The server runs with the
# settings a user gets by default, so the tool is kept from sessions here rather than turned off
# at the server.
EXCLUDED_TOOLS = (
    "signoz_create_alert",
    "signoz_create_dashboard",
    "signoz_create_notification_channel",
    "signoz_create_view",
    "signoz_delete_alert",
    "signoz_delete_dashboard",
    "signoz_delete_notification_channel",
    "signoz_delete_view",
    "signoz_import_dashboard",
    "signoz_patch_dashboard",
    "signoz_update_alert",
    "signoz_update_dashboard",
    "signoz_update_notification_channel",
    "signoz_update_view",
    "signoz_submit_feedback",
)


def excluded_tools(tools: list[dict[str, Any]]) -> list[str]:
    """Of a `tools/list` result, the tools a session must not get: every tool not marked
    read-only, plus the read-only ones `EXCLUDED_TOOLS` names."""
    named = set(EXCLUDED_TOOLS)
    return sorted(
        tool["name"]
        for tool in tools
        if tool["name"] in named or not (tool.get("annotations") or {}).get("readOnlyHint")
    )


def rule_payload(rule: AlertRule | MetricRule, evaluation: Evaluation) -> dict[str, Any]:
    """A v2 threshold rule over traces or a metric that matches the neutral rule's measure and
    window."""
    threshold: dict[str, Any] = {
        "name": "warning",
        "op": "above",
        "target": rule.above,
    }
    aggregation: dict[str, Any]
    if isinstance(rule, MetricRule):
        signal, alert_type, unit = "metrics", "METRIC_BASED_ALERT", ""
        aggregation = {
            "metricName": rule.metric,
            "timeAggregation": "max",
            "spaceAggregation": "max",
        }
        where = " AND ".join(f"{key} = '{value}'" for key, value in rule.attributes.items())
        # One step over the threshold is the window's highest sample over it.
        threshold["matchType"] = "at_least_once"
    else:
        signal, alert_type = "traces", "TRACES_BASED_ALERT"
        scope = f"service.name = '{rule.service}' AND kind_string = 'Server'"
        if rule.measure == "error_count":
            aggregation, where, unit = {"expression": "count()"}, f"{scope} AND hasError = true", ""
            # Per-step counts summed over the window give the window's count.
            threshold["matchType"] = "in_total"
        else:
            aggregation, where, unit = {"expression": "p95(duration_nano)"}, scope, "ns"
            # Averaging per-step p95s approximates the window's p95.
            threshold.update(matchType="on_average", targetUnit="ms")
    query = {
        "type": "builder_query",
        "spec": {
            "name": "A",
            "signal": signal,
            "stepInterval": evaluation.every_seconds,
            "aggregations": [aggregation],
            "filter": {"expression": where},
        },
    }
    return {
        "alert": rule.name,
        "alertType": alert_type,
        "ruleType": "threshold_rule",
        "version": "v5",
        "schemaVersion": "v2alpha1",
        "condition": {
            "compositeQuery": {
                "queryType": "builder",
                "panelType": "graph",
                "unit": unit,
                "queries": [query],
            },
            "selectedQueryName": "A",
            "thresholds": {"kind": "basic", "spec": [threshold]},
        },
        "evaluation": {
            "kind": "rolling",
            "spec": {
                "evalWindow": f"{evaluation.window_seconds}s",
                "frequency": f"{evaluation.every_seconds}s",
            },
        },
        # Routing by org policy needs no channel per threshold; the benchmark's SigNoz has no
        # policies, so nothing is delivered.
        "notificationSettings": {"usePolicy": True},
        "labels": {"severity": "warning"},
        "annotations": {"summary": rule.name},
    }


_DURATION = re.compile(r"(\d+(?:\.\d+)?)(h|ms|m|s)")
_SECONDS = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
# The fields that hold a duration: the evaluation window and frequency rule_payload sends, and the
# duration defaults SigNoz adds (v0.151.0: newGroupEvalDelay; renotify.interval). Anywhere else a
# string is a string, even "0s".
DURATION_PATHS = frozenset(
    {
        "evaluation.spec.evalWindow",
        "evaluation.spec.frequency",
        "notificationSettings.newGroupEvalDelay",
        "notificationSettings.renotify.interval",
    }
)


def _normal(value: Any, path: str) -> Any:
    """One form for values SigNoz may return differently from how they were sent: a number as an
    int or a float (1000, 1000.0) and, at a duration's path, the duration in any Go form ("300s",
    "5m", "5m0s", "+5m"), as seconds."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str) and path in DURATION_PATHS:
        text = value.removeprefix("+")
        if text and _DURATION.sub("", text) == "":
            return sum(float(n) * _SECONDS[unit] for n, unit in _DURATION.findall(text))
    return value


def _empty(value: Any, path: str) -> bool:
    """An empty default: None, false, 0, "" or (at a duration's path) a zero duration, an empty
    list, or an object whose every leaf is one. A recovery target is empty only as null: 0 is a
    threshold of its own."""
    if path.endswith(".recoveryTarget"):
        return value is None
    if isinstance(value, dict):
        return all(_empty(v, f"{path}.{k}") for k, v in value.items())
    if isinstance(value, list):
        return not value
    if isinstance(value, str):
        return value == "" or (path in DURATION_PATHS and _normal(value, path) == 0.0)
    return value is None or value is False or (isinstance(value, int | float) and value == 0)


def readback_differences(sent: Any, got: Any, path: str = "") -> list[str]:
    """How a rule SigNoz returns differs from the payload it was sent, at each path of that
    payload: every value sent must come back equal (in `_normal` form), every list as long, and a
    key SigNoz adds inside what was sent must hold only an empty default (v0.151.0 adds
    `reduceTo: ""`, `channels: null`, `newGroupEvalDelay: "0s"` and the like). Keys beside the
    payload's at the top (id, state, createdAt, webUrl) are the rule's own and aren't compared.
    Empty when the rule came back as sent."""
    if isinstance(sent, dict):
        if not isinstance(got, dict):
            return [f"{path or '.'}: expected an object, got {json.dumps(got)[:200]}"]
        found = []
        for key, value in sent.items():
            here = f"{path}.{key}" if path else key
            if key not in got:
                if not _empty(value, here):
                    found.append(f"{here}: missing (sent {json.dumps(value)[:200]})")
                continue
            found += readback_differences(value, got[key], here)
        if path:
            found += [
                f"{path}.{key}: added {json.dumps(value)[:200]}"
                for key, value in got.items()
                if key not in sent and not _empty(value, f"{path}.{key}")
            ]
        return found
    if isinstance(sent, list):
        if not isinstance(got, list) or len(got) != len(sent):
            return [f"{path}: expected {len(sent)} items, got {json.dumps(got)[:200]}"]
        return [
            d
            for i, (a, b) in enumerate(zip(sent, got, strict=True))
            for d in readback_differences(a, b, f"{path}[{i}]")
        ]
    if _normal(sent, path) != _normal(got, path):
        return [f"{path}: sent {json.dumps(sent)}, got {json.dumps(got)}"]
    return []


class NotFound(RuntimeError):
    """SigNoz has no such route: an older release. Some answer a route they lack, such as
    /api/v3/rules, with the web app (200, HTML) instead of a 404."""


def http_request(url: str, api_key: str) -> Request:
    def request(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        data = json.dumps(body).encode() if body is not None else None
        headers = {"SIGNOZ-API-KEY": api_key, "Content-Type": "application/json"}
        call = urllib.request.Request(url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(call, timeout=30) as response:
                text = response.read()
                if response.headers.get_content_type() == "text/html":
                    raise NotFound(f"{method} {path} returned SigNoz's web app")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:1000]
            error = NotFound if exc.code == 404 else RuntimeError
            raise error(f"{method} {path} returned {exc.code}: {detail}") from None
        result: dict[str, Any] = json.loads(text) if text else {}
        return result

    return request


# Releases that keep rules at /api/v1/rules (v0.117.0) take a threshold's compare operation and
# match type as these codes, and refuse the names later releases take.
CODES = {
    "op": {"above": "1", "below": "2", "equal": "3", "not_equal": "4"},
    "matchType": {"at_least_once": "1", "all_the_times": "2", "on_average": "3", "in_total": "4"},
}


def coded(payload: dict[str, Any]) -> dict[str, Any]:
    """The payload with each threshold's compare operation and match type as codes."""
    payload = json.loads(json.dumps(payload))
    for threshold in payload["condition"]["thresholds"]["spec"]:
        for key, codes in CODES.items():
            threshold[key] = codes[threshold[key]]
    return payload


class SigNozAlerts:
    def __init__(self, request: Request) -> None:
        self.request = request
        self._route: str | None = None

    def listing(self) -> tuple[str, list[dict[str, Any]]]:
        """Where this release keeps rules one by one, and every rule, from the first listing that
        answers: the paged /api/v3/rules (v0.151.0) or every rule at /api/v2/rules (releases
        before the paged list), both keeping rules at /api/v2/rules; else every rule at
        /api/v1/rules under a `rules` key (v0.117.0, which answers the other two with its web
        app), keeping them there."""
        rules: list[dict[str, Any]] = []
        while True:
            try:
                page = self.request("GET", f"/api/v3/rules?limit={PAGE}&offset={len(rules)}", None)
            except NotFound:
                if rules:
                    raise
                break
            batch = page["data"]["rules"] or []
            rules += batch
            if not batch or len(rules) >= page["data"]["total"]:
                return "/api/v2/rules", rules
        try:
            listed: list[dict[str, Any]] = self.request("GET", "/api/v2/rules", None)["data"]
            return "/api/v2/rules", listed or []
        except NotFound:
            data = self.request("GET", "/api/v1/rules", None)["data"]
            old: list[dict[str, Any]] = (
                data.get("rules") if isinstance(data, dict) else data
            ) or []
            return "/api/v1/rules", old

    def route(self) -> str:
        """Where this release keeps rules one by one, as the listing that answers says."""
        if self._route is None:
            self._route = self.listing()[0]
        return self._route

    def payload(self, rule: AlertRule | MetricRule, evaluation: Evaluation) -> dict[str, Any]:
        """The payload this release is sent for a rule: rule_payload, coded on /api/v1/rules."""
        payload = rule_payload(rule, evaluation)
        return coded(payload) if self.route() == "/api/v1/rules" else payload

    def get(self, rule_id: str) -> dict[str, Any]:
        """One rule as SigNoz returns it."""
        rule: dict[str, Any] = (
            self.request("GET", f"{self.route()}/{rule_id}", None).get("data") or {}
        )
        return rule

    def existing(self) -> list[dict[str, Any]]:
        self._route, rules = self.listing()
        return rules

    def create(self, rules: AlertRules) -> dict[str, str]:
        """Create every rule; refuses when one of the same name exists. Returns SigNoz IDs."""
        names = {rule.name for rule in rules.rules}
        clash = sorted(names & {existing["alert"] for existing in self.existing()})
        if clash:
            raise RuntimeError(f"rules already exist: {', '.join(clash)}; delete them first")
        created = {}
        for rule in rules.rules:
            response = self.request("POST", self.route(), self.payload(rule, rules.evaluation))
            created[rule.id] = str(response["data"]["id"])
        return created

    def delete(self, rules: AlertRules) -> list[str]:
        """Delete every rule named like one of ours and confirm none is left."""
        names = {rule.name for rule in rules.rules}
        ours = [rule for rule in self.existing() if rule["alert"] in names]
        for rule in ours:
            self.request("DELETE", f"{self.route()}/{rule['id']}", None)
        left = sorted(rule["alert"] for rule in self.existing() if rule["alert"] in names)
        if left:
            raise RuntimeError(f"rules still present after delete: {', '.join(left)}")
        return sorted(str(rule["id"]) for rule in ours)


def _nanos(moment: datetime) -> int:
    return int(moment.timestamp()) * 10**9


# SigNoz's ingester gives a retried log a new ID, so only spans and samples can be told apart.
PARITY = Queries(
    spans=lambda start, end: (
        "SELECT toUnixTimestamp(toStartOfMinute(timestamp)) AS minute, count() AS rows, "
        "uniqExact(trace_id, span_id) AS distinct_rows "
        "FROM signoz_traces.distributed_signoz_index_v3 "
        f"WHERE {between('timestamp', start, end)} GROUP BY minute"
    ),
    logs=lambda start, end: (
        "SELECT toUnixTimestamp(toStartOfMinute(fromUnixTimestamp64Nano(timestamp))) AS minute, "
        "count() AS rows FROM signoz_logs.distributed_logs_v2 "
        f"WHERE timestamp >= {_nanos(start)} AND timestamp < {_nanos(end)} GROUP BY minute"
    ),
    metric=lambda name, start, end: (
        "SELECT toUnixTimestamp(toStartOfMinute(toDateTime(intDiv(unix_milli, 1000)))) AS minute, "
        "count() AS rows, uniqExact(fingerprint, unix_milli) AS distinct_rows "
        "FROM signoz_metrics.distributed_samples_v4 "
        f"WHERE metric_name = '{name}' AND unix_milli >= {int(start.timestamp()) * 1000} "
        f"AND unix_milli < {int(end.timestamp()) * 1000} GROUP BY minute"
    ),
)
