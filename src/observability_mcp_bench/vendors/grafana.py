"""Grafana OSS as a benchmark vendor: Grafana-managed alert rules for the benchmark's alert rules,
and the per-minute counts the parity check compares with our copy.

Each signal lives in its own backend, so parity reads three: spans through Tempo's TraceQL
metrics, logs through Loki's LogQL, and one gauge's samples through Mimir's Prometheus API. None
of them can count a retried item apart from a new one (Loki and Mimir drop exact repeats, Tempo
merges spans by ID when it compacts), so parity holds their rows to the copy's distinct items, as
it holds every vendor's logs."""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any

from pydantic import JsonValue

from ..alerts import AlertRule, AlertRules, Evaluation, MetricRule
from ..parity import Queries

GRAFANA_URL = "http://127.0.0.1:18080"
TEMPO_URL = "http://127.0.0.1:13200"
LOKI_URL = "http://127.0.0.1:13100"
MIMIR_URL = "http://127.0.0.1:19009/prometheus"
MCP_URL = "http://127.0.0.1:18000/mcp"
ADMIN = "admin"
# Mimir's name for parity.METRIC under its OTLP defaults: legacy name validation and no unit
# suffixes, so dots become underscores and no `_bytes` is added.
GAUGE = "container_memory_working_set"
# Tempo caps a TraceQL metrics query at 24 hours and 10,000 intervals, Loki and Mimir a query at
# 11,000 points per series; an hour at one point a minute stays far inside all three.
PARITY_CHUNK = timedelta(hours=1)

# Tempo's metrics-generator writes span metrics to the Mimir datasource.
DATASOURCE = "mimir"
# Agents read these through the MCP server, so none of them may name the benchmark.
FOLDER = "service-alerts"
FOLDER_TITLE = "Service alerts"
GROUP = "service-alerts"
CONTACT_POINT = "no-delivery"

Request = Callable[[str, str, Any], Any]
Get = Callable[[str, dict[str, str]], Any]
Runner = Callable[[str], list[dict[str, JsonValue]]]

_PROMETHEUS_NAME = re.compile(r"[A-Za-z_:][A-Za-z0-9_:.]*")


def valid_metric(name: str) -> str:
    if not _PROMETHEUS_NAME.fullmatch(name):
        raise ValueError(f"{name!r} is not a Prometheus metric name")
    return name


def http_get(url: str, params: dict[str, str]) -> Any:
    """A read from Tempo, Loki or Mimir, which take no credentials on this machine."""
    call = urllib.request.Request(
        f"{url}?{urllib.parse.urlencode(params)}", headers={"Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(call, timeout=120) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:800]
        raise RuntimeError(f"GET {url} returned {exc.code}: {detail}") from None


# Every backend is asked for one point at each minute boundary from `start` to `end`; a point
# stamped T counts the minute T - 60s, which the copy buckets as [T - 60s, T):
# - Mimir's range selector covers (t - 1m, t] in milliseconds; `offset 1ms` makes that
#   [T - 60s, T) for millisecond samples, and the point keeps its stamp T.
# - Tempo's frontend rounds the range out to whole steps, and its buckets are right-closed: the
#   point at T counts spans that started in (T - 60s, T]. Blocks store start times rounded up to
#   the minute for this, so the grid can't be shifted.
# - Loki's frontend also rounds metric ranges to whole steps, and a range covers (t - 1m, t] in
#   nanoseconds. An `offset 1ns` would make that [T - 60s, T), but Loki then stamps the point
#   T - 1ms, off the step grid, and returns nothing.
# So Tempo and Loki count an item stamped on a minute's first nanosecond in the minute before:
# 2 of a million spans and 1 of 2.5 million logs in our copy.
def _bounds(start: datetime, end: datetime) -> dict[str, str]:
    return {"start": str(int(start.timestamp())), "end": str(int(end.timestamp())), "step": "60"}


def _spans(start: datetime, end: datetime) -> str:
    return json.dumps({"traceql": "{ } | count_over_time()", **_bounds(start, end)})


def _logs(start: datetime, end: datetime) -> str:
    query = 'sum(count_over_time({service_name=~".+"}[1m]))'
    return json.dumps({"logql": query, **_bounds(start, end)})


def queries(gauge: str = GAUGE) -> Queries:
    """The parity queries, with `gauge` as Mimir's name for the compared gauge: Mimir renames
    OTLP metrics, so it is set here rather than derived from the copy's name."""
    valid_metric(gauge)

    def samples(_copy_name: str, start: datetime, end: datetime) -> str:
        query = f'sum(count_over_time({{__name__="{gauge}"}}[1m] offset 1ms))'
        return json.dumps({"promql": query, **_bounds(start, end)})

    return Queries(spans=_spans, logs=_logs, metric=samples)


PARITY = queries()


def _minute(stamp_ms: int) -> int:
    """The Unix minute that closes at a point's stamp."""
    return -(-stamp_ms // 60_000) * 60 - 60


def _per_minute(points: Iterable[tuple[int, float]]) -> list[dict[str, JsonValue]]:
    rows: dict[int, int] = {}
    for stamp_ms, value in points:
        minute = _minute(stamp_ms)
        rows[minute] = rows.get(minute, 0) + round(value)
    return [{"minute": m, "rows": n} for m, n in sorted(rows.items()) if n]


def _matrix(reply: Any) -> list[tuple[int, float]]:
    """The points of a Prometheus-style matrix, as Loki and Mimir return it."""
    return [
        (round(float(at) * 1000), float(value))
        for series in reply["data"]["result"]
        for at, value in series["values"]
    ]


def parity_runner(
    get: Get = http_get, tempo: str = TEMPO_URL, loki: str = LOKI_URL, mimir: str = MIMIR_URL
) -> Runner:
    """Runs the queries `queries()` builds against Tempo, Loki or Mimir, each returning rows of
    `minute` (Unix seconds) and `rows`."""

    def run(query: str) -> list[dict[str, JsonValue]]:
        spec = json.loads(query)
        bounds = {key: spec[key] for key in ("start", "end", "step")}
        if "traceql" in spec:
            reply = get(f"{tempo}/api/metrics/query_range", {"q": spec["traceql"], **bounds})
            # A partial result would read as missing spans.
            if reply.get("status") == "PARTIAL":
                raise RuntimeError(f"Tempo returned a partial result: {reply.get('message', '')}")
            # Protobuf JSON leaves out zero values and writes int64 as strings.
            points = [
                (int(sample["timestampMs"]), float(sample.get("value", 0)))
                for series in reply.get("series", [])
                for sample in series.get("samples", [])
            ]
        elif "logql" in spec:
            reply = get(f"{loki}/loki/api/v1/query_range", {"query": spec["logql"], **bounds})
            points = _matrix(reply)
        else:
            reply = get(f"{mimir}/api/v1/query_range", {"query": spec["promql"], **bounds})
            points = _matrix(reply)
        return _per_minute(points)

    return run


def http_request(base: str, user: str, password: str) -> Request:
    """Calls to Grafana's HTTP API with basic auth."""
    credentials = base64.b64encode(f"{user}:{password}".encode()).decode()

    def request(method: str, path: str, body: Any) -> Any:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Basic {credentials}", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        call = urllib.request.Request(base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(call, timeout=60) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:800]
            raise RuntimeError(f"{method} {path} returned {exc.code}: {detail}") from None
        return json.loads(text) if text else None

    return request


def rule_expression(rule: AlertRule | MetricRule, evaluation: Evaluation) -> str:
    """PromQL over Tempo's span metrics, or over the rule's own metric: the rule's measure over
    its window, in milliseconds for a latency."""
    window = f"{evaluation.window_seconds}s"
    if isinstance(rule, MetricRule):
        # Mimir holds OTLP names and attribute keys with their dots as underscores.
        labels = ", ".join(
            f'{key.replace(".", "_")}="{value}"' for key, value in rule.attributes.items()
        )
        return f"max(max_over_time({rule.metric.replace('.', '_')}{{{labels}}}[{window}]))"
    selector = f'service="{rule.service}", span_kind="SPAN_KIND_{rule.span_kind.upper()}"'
    if rule.measure == "error_count":
        calls = f'traces_spanmetrics_calls_total{{{selector}, status_code="STATUS_CODE_ERROR"}}'
        return f"sum(increase({calls}[{window}]))"
    buckets = f"traces_spanmetrics_latency_bucket{{{selector}}}"
    return f"histogram_quantile(0.95, sum by (le) (rate({buckets}[{window}]))) * 1000"


def rule_payload(rule: AlertRule | MetricRule, evaluation: Evaluation) -> dict[str, Any]:
    """A Grafana-managed rule for one benchmark rule: an instant query, its last value, and the
    threshold, sent only to a contact point that can't deliver."""

    def expression(ref: str, model: dict[str, Any]) -> dict[str, Any]:
        return {
            "refId": ref,
            "relativeTimeRange": {"from": 0, "to": 0},
            "datasourceUid": "__expr__",
            "model": {"refId": ref, **model},
        }

    query = {
        "refId": "A",
        "relativeTimeRange": {"from": evaluation.window_seconds, "to": 0},
        "datasourceUid": DATASOURCE,
        "model": {
            "refId": "A",
            "expr": rule_expression(rule, evaluation),
            "instant": True,
            "range": False,
        },
    }
    return {
        "uid": rule.id,
        "folderUID": FOLDER,
        "ruleGroup": GROUP,
        "title": rule.name,
        "condition": "C",
        "data": [
            query,
            # A p95 over a window without requests is NaN; counting it as 0 keeps the rule
            # normal, as the rules' no-data setting asks.
            expression(
                "B",
                {
                    "type": "reduce",
                    "expression": "A",
                    "reducer": "last",
                    "settings": {"mode": "replaceNN", "replaceWithValue": 0},
                },
            ),
            expression(
                "C",
                {
                    "type": "threshold",
                    "expression": "B",
                    "conditions": [{"evaluator": {"type": "gt", "params": [rule.above]}}],
                },
            ),
        ],
        "noDataState": "OK",
        "execErrState": "Error",
        "for": "0s",
        "annotations": {"summary": rule.name},
        "isPaused": False,
        "notification_settings": {"receiver": CONTACT_POINT},
    }


class GrafanaAlerts:
    """The rules as one group in their own folder, evaluated every `every_seconds`, through
    Grafana's provisioning API."""

    def __init__(self, request: Request) -> None:
        self.request = request

    def existing(self) -> list[dict[str, Any]]:
        return list(self.request("GET", "/api/v1/provisioning/alert-rules", None) or [])

    def _contact_points(self) -> list[dict[str, Any]]:
        found = self.request(
            "GET", f"/api/v1/provisioning/contact-points?name={CONTACT_POINT}", None
        )
        return [point for point in found or [] if point.get("name") == CONTACT_POINT]

    def create(self, rules: AlertRules) -> dict[str, str]:
        """Create every rule; refuses when one of the same name exists. Returns rule UIDs."""
        names = {rule.name for rule in rules.rules}
        found = self.existing()
        clash = sorted(names & {rule.get("title") for rule in found})
        if clash:
            raise RuntimeError(f"rules already exist: {', '.join(clash)}; delete them first")
        # Writing the group replaces it whole, so it must not hold anyone else's rule.
        held = sorted(
            str(rule.get("title"))
            for rule in found
            if rule.get("folderUID") == FOLDER and rule.get("ruleGroup") == GROUP
        )
        if held:
            raise RuntimeError(f"rule group {GROUP} already holds {', '.join(held)}")
        folders = self.request("GET", "/api/folders", None) or []
        if not any(folder.get("uid") == FOLDER for folder in folders):
            self.request("POST", "/api/folders", {"uid": FOLDER, "title": FOLDER_TITLE})
        if not self._contact_points():
            # Rules route straight to this contact point, past the notification policies; nothing
            # listens on port 9 inside Grafana's container, so a firing rule sends nothing.
            self.request(
                "POST",
                "/api/v1/provisioning/contact-points",
                {
                    "name": CONTACT_POINT,
                    "type": "webhook",
                    "settings": {"url": f"http://127.0.0.1:9/{CONTACT_POINT}"},
                    "disableResolveMessage": True,
                },
            )
        group = {
            "title": GROUP,
            "folderUid": FOLDER,
            "interval": rules.evaluation.every_seconds,
            "rules": [rule_payload(rule, rules.evaluation) for rule in rules.rules],
        }
        self.request("PUT", f"/api/v1/provisioning/folder/{FOLDER}/rule-groups/{GROUP}", group)
        uids = {rule.get("title"): str(rule.get("uid")) for rule in self.existing()}
        missing = sorted(names - set(uids))
        if missing:
            raise RuntimeError(f"rules missing after create: {', '.join(missing)}")
        return {rule.id: uids[rule.name] for rule in rules.rules}

    def delete(self, rules: AlertRules) -> list[str]:
        """Delete every rule named like one of ours, then the contact point, and confirm no rule
        is left."""
        names = {rule.name for rule in rules.rules}
        ours = [rule for rule in self.existing() if rule.get("title") in names]
        for rule in ours:
            uid = urllib.parse.quote(str(rule["uid"]))
            self.request("DELETE", f"/api/v1/provisioning/alert-rules/{uid}", None)
        left = sorted(rule["title"] for rule in self.existing() if rule.get("title") in names)
        if left:
            raise RuntimeError(f"rules still present after delete: {', '.join(left)}")
        for point in self._contact_points():
            uid = urllib.parse.quote(str(point["uid"]))
            self.request("DELETE", f"/api/v1/provisioning/contact-points/{uid}", None)
        return sorted(str(rule["uid"]) for rule in ours)
