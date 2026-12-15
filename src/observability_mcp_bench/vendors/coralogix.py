"""Read Coralogix logs and spans from the default regional DataPrime archive sources."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import JsonValue

from ..alerts import AlertRule, AlertRules, Evaluation, MetricRule
from ..answer_keys import Runner
from ..config import EnvironmentHeader, HTTPConnection
from ..contracts import CallClassification
from ..harness.classification import CallEvidence, Classification, classify_call
from ..parity import METRIC, Queries
from ..questions import format_utc
from . import cx_cli

REGIONS = ("ap1", "ap2", "ap3", "eu1", "eu2", "us1", "us2", "us3")


def api_origin(region: str) -> str:
    if region not in REGIONS:
        raise ValueError("unsupported Coralogix region")
    return f"https://api.{region}.coralogix.com"


def mcp_url(region: str) -> str:
    return api_origin(region) + "/mgmt/api/v1/mcp"


MCP = mcp_url("eu2")
READ = "CORALOGIX_READ_KEY"
SETUP = "CORALOGIX_SETUP_KEY"
DATAPRIME = "/api/v1/dataprime/query"
METRICS = "/metrics/api/v1"
ALERTS = "/mgmt/openapi/5/alerts/alerts/v3"
EVENTS = "/mgmt/openapi/5/alerts/events/v3"
ROUTERS = "/mgmt/openapi/5/notifications/notification-center/v1/routers"
Request = Callable[[str, str, Any], Any]


def classify(evidence: CallEvidence, generic: Classification) -> Classification | None:
    """Use native CLI status or the hosted v2 envelope, never retrieved row text."""
    if evidence.name == cx_cli.TOOL:
        return cx_cli.classify(evidence, generic)
    if generic.outcome != CallClassification.ACCEPTED_WITH_DATA:
        return None
    tool = evidence.name.removeprefix("mcp__coralogix__")
    if tool == evidence.name or tool not in {
        "query_dataprime",
        "query_service_catalog",
        "query_promql_instant",
        "query_promql_range",
    }:
        return None
    try:
        outer = json.loads(evidence.text)
        if not isinstance(outer, dict) or set(outer) != {"result"}:
            return None
        raw = outer["result"]
        if not isinstance(raw, str):
            return None
        if tool.startswith("query_promql_"):
            empty = (
                re.fullmatch(r"Result Type: (?:vector|matrix)\s+Number of results: 0\s*", raw)
                is not None
            )
        else:
            data = json.loads(raw)
            key = "records" if tool == "query_dataprime" else "rows"
            if isinstance(data, dict) and data.get("error"):
                # Keep only the error envelope. A row can itself mention a timeout or 429.
                error = {k: data[k] for k in ("error", "code", "status", "statusCode") if k in data}
                return classify_call(replace(evidence, text=json.dumps(error), is_error=True))
            empty = data == [] or (
                isinstance(data, dict)
                and data.get(key) == []
                and not data.get("dataprime_warnings")
            )
    except ValueError:
        return None
    if not empty:
        return None
    return Classification(
        CallClassification.ACCEPTED_EMPTY, "Coralogix returned an empty result set"
    )


def connection(region: str = "eu2") -> HTTPConnection:
    return HTTPConnection(
        url=mcp_url(region),
        headers={
            "Authorization": EnvironmentHeader(variable=READ, prefix="Bearer "),
        },
        public_headers={"mcp-read-only": "true"},
    )


def http_request(key: str, *, setup: bool = False, region: str = "eu2") -> Request:
    """Pin the origin and keep each credential confined to its API and methods."""
    if not key.strip():
        raise ValueError("empty Coralogix key")
    origin = api_origin(region)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def request(method: str, path: str, body: Any = None) -> Any:
        if setup:
            allowed = (
                (method == "GET" and path == ROUTERS)
                or (path == ALERTS and method in ("POST", "GET"))
                or (
                    method in ("GET", "DELETE")
                    and bool(re.fullmatch(ALERTS + r"/[a-fA-F0-9-]+", path))
                )
            )
        else:
            allowed = (method == "POST" and path == DATAPRIME) or (
                method == "GET"
                and path.partition("?")[0]
                in (
                    METRICS + "/query",
                    METRICS + "/query_range",
                    METRICS + "/label/__name__/values",
                    ALERTS,
                    EVENTS,
                )
            )
        if not allowed:
            raise ValueError("request outside Coralogix key scope")
        call = urllib.request.Request(
            origin + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
                "User-Agent": "observability-mcp-bench/1.0",
            },
        )
        try:
            with opener.open(call, timeout=90) as response:
                raw = response.read().decode()
        except urllib.error.HTTPError as exc:
            raise RuntimeError(
                f"Coralogix {method} {path.partition('?')[0]} HTTP {exc.code}"
            ) from None
        if path == DATAPRIME:
            return [json.loads(line) for line in raw.splitlines() if line.strip()]
        return json.loads(raw) if raw.strip() else {}

    return request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def archive_rows(
    request: Request, query: str, start: datetime, end: datetime, *, frequent: bool = False
) -> list[dict[str, Any]]:
    """Decode every NDJSON batch and require a complete terminal status. A failed
    or partial scan must never be treated as zero rows. Frequent is diagnostic only."""
    body = {
        "query": query,
        "metadata": {
            "tier": "TIER_FREQUENT_SEARCH" if frequent else "TIER_ARCHIVE",
            "syntax": "QUERY_SYNTAX_DATAPRIME",
            "startDate": format_utc(start),
            "endDate": format_utc(end),
            "limit": 2000,
        },
    }
    events = request("POST", DATAPRIME, body)
    rows: list[dict[str, Any]] = []
    for event in events:
        if "result" in event:
            rows.extend(json.loads(row["userData"]) for row in event["result"]["results"])
        elif "queryId" not in event and "statistics" not in event:
            raise ValueError(f"unexpected DataPrime event: {list(event)}")
    stats = events[-1].get("statistics", {}) if events else {}
    for store in stats.get("storage", {}).values():
        if any(limit.get("reached") for limit in store.get("limits", {}).values()):
            raise ValueError("DataPrime scan hit a limit")
    if stats.get("status") != "COMPLETED" or int(stats.get("outputRowCount", -1)) != len(rows):
        raise ValueError("incomplete DataPrime result")
    return rows


def metrics(request: Request, path: str, **params: str | int) -> Any:
    reply = request("GET", f"{METRICS}/{path}?{urllib.parse.urlencode(params)}", None)
    if reply.get("status") != "success" or reply.get("warnings"):
        raise ValueError("incomplete Coralogix metric result")
    return reply["data"]


def alert_events(request: Request, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """Read the events API even on teams without the alerts.history system dataset."""
    events: list[dict[str, Any]] = []
    seen: set[str] = set()
    params = {
        "pagination.page_size": "50",
        "filter.timestamp.from": format_utc(start),
        "filter.timestamp.to": format_utc(end),
    }
    while True:
        result = request("GET", EVENTS + "?" + urllib.parse.urlencode(params), None)
        batch = result["events"]
        events.extend(batch)
        pagination = result.get("pagination", {})
        # The events endpoint reports totalSize for this page, including a short
        # final page. The same incident key recurs on successive evaluations.
        if int(pagination.get("totalSize", len(batch))) != len(batch):
            raise ValueError("incomplete alert event list")
        token = pagination.get("nextPageToken")
        if not token:
            return events
        if not batch or token in seen:
            raise ValueError("incomplete alert event list")
        seen.add(token)
        params["pagination.page_token"] = token


def source(signal: str) -> str:
    # The team's own cx-metrics/violations logs have no counterpart in the demo.
    # These are diagnostic queries. Evaluated agents receive the native server unchanged.
    if signal not in ("spans", "logs"):
        raise ValueError("expected logs or spans")
    return f"source {signal} | filter $l.applicationname == 'otel-prod'"


def _spec(signal: str, start: datetime, end: datetime) -> str:
    return json.dumps([signal, int(start.timestamp()), int(end.timestamp())])


PARITY = Queries(
    spans=lambda start, end: _spec("spans", start, end),
    logs=lambda start, end: _spec("logs", start, end),
    metric=_spec,
)


# Coralogix adds the OTLP unit to gauge names. A guessed name yields a valid empty
# matrix, which would count every populated minute in the reference copy as damaged.
GAUGES = {
    METRIC: "container_memory_working_set_By",
    "container.cpu.usage": "container_cpu_usage__cpu_",
    "k8s.container.cpu_limit": "k8s_container_cpu_limit__cpu_",
    "k8s.container.restarts": "k8s_container_restarts__restart_",
    "kafka.consumer_group.lag_sum": "kafka_consumer_group_lag_sum_1",
}


def parity_runner(request: Request) -> Runner:
    def run(spec: str) -> list[dict[str, JsonValue]]:
        signal, first, last = json.loads(spec)
        counts: dict[int, dict[str, JsonValue]] = {}

        def add(minute: int, value: Any) -> None:
            rows = float(value)
            if (
                minute in counts
                or minute % 60
                or not first <= minute < last
                or not rows.is_integer()
                or rows < 0
            ):
                raise ValueError("invalid or repeated Coralogix minute")
            counts[minute] = {"minute": minute, "rows": int(rows)}

        if signal in ("spans", "logs"):
            query = f"{source(signal)} | groupby roundTime($m.timestamp, 1m) as minute"
            if signal == "spans":
                # Count exact trace/span pairs, keeping repeats visible to the shared
                # parity check. Bound the size of the intermediate grouping.
                query += (
                    ", traceID, spanID agg count() as copies"
                    " | groupby minute agg sum(copies) as rows, count() as distinct_rows"
                )
            else:
                query += " agg count() as rows"
            seconds = 900 if signal == "spans" else 3600
            for start in range(first, last, seconds):
                stop = min(start + seconds, last)
                for row in archive_rows(
                    request,
                    query,
                    datetime.fromtimestamp(start, UTC),
                    datetime.fromtimestamp(stop, UTC),
                ):
                    # DataPrime serializes a timestamp as Unix nanoseconds.
                    stamp, nanos = divmod(int(row["minute"]), 1_000_000_000)
                    if nanos or not start <= stamp < stop:
                        raise ValueError("invalid Coralogix timestamp")
                    add(stamp, row["rows"])
                    if signal == "spans":
                        distinct = float(row["distinct_rows"])
                        if not distinct.is_integer() or not 0 < distinct <= float(row["rows"]):
                            raise ValueError("invalid Coralogix distinct span count")
                        counts[stamp]["distinct_rows"] = int(distinct)
        else:
            # Prometheus ranges exclude their left endpoint and include the right.
            # Shift back one millisecond for the copy's half-open minute buckets.
            if signal not in GAUGES:
                raise ValueError(f"unknown Coralogix gauge/unit mapping for {signal}")
            gauge = GAUGES[signal]
            data = metrics(
                request,
                "query_range",
                query=f'sum(count_over_time({{__name__="{gauge}"}}[1m] offset 1ms))',
                start=first + 60,
                end=last,
                step=60,
            )
            if data["resultType"] != "matrix" or len(data["result"]) > 1:
                raise ValueError("expected one aggregate metric series")
            for series in data["result"]:
                for stamp, value in series["values"]:
                    add(int(stamp) - 60, value)
        return list(counts.values())

    return run


def rule_expression(rule: AlertRule | MetricRule, evaluation: Evaluation) -> str:
    """Apply the full five-minute window once, in the expression."""
    window = f"{evaluation.window_seconds}s"
    if isinstance(rule, MetricRule):
        if rule.metric != "kafka.consumer_group.lag_sum" or set(rule.attributes) != {"group"}:
            raise ValueError("unknown OTLP metric/unit mapping")
        group = json.dumps(rule.attributes["group"])
        return f"max(max_over_time({GAUGES[rule.metric]}{{group={group}}}[{window}]))"
    labels = f'service_name={json.dumps(rule.service)},span_kind="SPAN_KIND_SERVER"'
    if rule.measure == "error_count":
        failed = f'calls_total{{{labels},status_code="STATUS_CODE_ERROR"}}'
        return f"sum(increase({failed}[{window}]))"
    buckets = f"duration_ms_bucket{{{labels}}}"
    return f"histogram_quantile(0.95, sum by (le) (rate({buckets}[{window}])))"


def rule_payload(rule: AlertRule | MetricRule, evaluation: Evaluation) -> dict[str, Any]:
    if evaluation.every_seconds != 60 or rule.above is None:
        raise ValueError("set a threshold and a one-minute evaluation interval")
    priority = "ALERT_DEF_PRIORITY_P3"
    more_than = "METRIC_THRESHOLD_CONDITION_TYPE_MORE_THAN_OR_UNSPECIFIED"
    minute = "METRIC_TIME_WINDOW_VALUE_MINUTES_1_OR_UNSPECIFIED"
    return {
        "alertDefProperties": {
            "name": rule.name,
            "enabled": True,
            "priority": priority,
            "type": "ALERT_DEF_TYPE_METRIC_THRESHOLD",
            "incidentsSettings": {"notifyOn": "NOTIFY_ON_TRIGGERED_AND_RESOLVED", "minutes": 1},
            "notificationGroup": {},
            "metricThreshold": {
                "metricFilter": {"promql": rule_expression(rule, evaluation)},
                "missingValues": {"replaceWithZero": True},
                "rules": [
                    {
                        "condition": {
                            "conditionType": more_than,
                            "forOverPct": 0,
                            "ofTheLast": {"metricTimeWindowSpecificValue": minute},
                            "threshold": rule.above,
                        },
                        "override": {"priority": priority},
                    }
                ],
            },
        }
    }


def check_rule(actual: dict[str, Any], expected: dict[str, Any]) -> None:
    """Refuse disabled, routed or silently changed rules after the API round trip."""
    props = actual["alertDefProperties"]
    want = expected["alertDefProperties"]
    for key in ("name", "enabled", "type"):
        if props.get(key) != want[key]:
            raise ValueError(f"Coralogix changed {key}")
    # The service infers "le" from the inner histogram aggregation. The outer
    # histogram_quantile consumes that label and returns a single ungrouped series.
    histogram = want["metricThreshold"]["metricFilter"]["promql"].startswith("histogram_quantile(")
    if (
        props.get("phantomMode")
        or props.get("notificationGroupExcess")
        or any(props.get("notificationGroup", {}).values())
        or props.get("activeOn")
        or (props.get("groupByKeys") and not (histogram and props["groupByKeys"] == ["le"]))
    ):
        raise ValueError("unexpected routing, grouping or activation settings")
    metric = props["metricThreshold"]
    target = want["metricThreshold"]
    if (
        metric["metricFilter"]["promql"] != target["metricFilter"]["promql"]
        or metric["missingValues"].get("replaceWithZero") is not True
        or metric.get("undetectedValuesManagement", {}).get("triggerUndetectedValues")
        or len(metric["rules"]) != 1
    ):
        raise ValueError("unexpected Coralogix threshold rule")
    condition = metric["rules"][0]["condition"]
    wanted = target["rules"][0]["condition"]
    # Protobuf JSON may omit the default enum and zero values.
    if (
        condition["threshold"] != wanted["threshold"]
        or condition.get("conditionType", wanted["conditionType"]) != wanted["conditionType"]
        or int(condition.get("forOverPct", 0)) != 0
        or condition["ofTheLast"] not in ({}, wanted["ofTheLast"])
    ):
        raise ValueError("unexpected Coralogix condition")


class CoralogixAlerts:
    """Journal each returned ID before checking it. Never adopt an existing definition."""

    def __init__(self, request: Request, journal: Path):
        self.request = request
        self.journal = journal

    def silent(self) -> None:
        if self.request("GET", ROUTERS, None)["routers"] != []:
            raise ValueError("notification routers must be empty")

    def definitions(self) -> dict[str, dict[str, Any]]:
        result = self.request("GET", ALERTS, None)
        definitions = {item["id"]: item for item in result["alertDefs"]}
        if len(definitions) != int(result["pagination"]["totalSize"]):
            raise ValueError("incomplete alert list")
        return definitions

    def create(self, rules: AlertRules, *, resume: bool = False) -> dict[str, str]:
        self.silent()
        payloads = {r.id: rule_payload(r, rules.evaluation) for r in rules.rules}
        created: dict[str, str] = {}
        existing = self.definitions()
        if resume:
            for line in self.journal.read_text().splitlines():
                entry = json.loads(line)
                uid = str(UUID(entry["id"]))
                check_rule(existing[uid], payloads[entry["rule"]])
                created[entry["rule"]] = uid
        if set(existing) != set(created.values()):
            raise ValueError("trial contains alerts outside the ownership journal")
        with self.journal.open("a" if resume else "x") as log:
            for rule_id, payload in payloads.items():
                if rule_id in created:
                    continue
                response = self.request("POST", ALERTS, payload)["alertDef"]
                uid = str(UUID(response["id"]))
                log.write(json.dumps({"rule": rule_id, "id": uid}) + "\n")
                log.flush()
                created[rule_id] = uid
                check_rule(self.request("GET", f"{ALERTS}/{uid}", None)["alertDef"], payload)
        self.silent()
        if set(created.values()) != set(self.definitions()) or len(set(created.values())) != len(
            rules.rules
        ):
            raise ValueError("created definitions do not match")
        return created

    def delete(self, rules: AlertRules) -> list[str]:
        entries = [json.loads(line) for line in self.journal.read_text().splitlines()]
        names = {r.id: r.name for r in rules.rules}
        existing = self.definitions()
        removed = []
        for entry in entries:
            uid = str(UUID(entry["id"]))
            if uid not in existing:
                continue
            if names[entry["rule"]] != existing[uid]["alertDefProperties"]["name"]:
                raise ValueError("ownership mismatch")
            self.request("DELETE", f"{ALERTS}/{uid}", None)
            removed.append(uid)
        if set(removed) & set(self.definitions()):
            raise ValueError("Coralogix did not remove all created rules")
        return removed
