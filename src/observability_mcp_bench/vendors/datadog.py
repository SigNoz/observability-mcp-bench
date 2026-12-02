"""Datadog as a benchmark vendor: its remote MCP server, monitors for the benchmark's alert rules,
the org settings a run needs, and the per-minute counts the parity check compares with our copy.

The collector sends OTLP to Datadog's intake (`https://otlp.<site>/v1/<signal>`). Sessions use the
MCP server at `https://mcp.<site>/v1/mcp` with an API key and an application key as headers.
Parity reads what agents can search: indexed spans and logs through the analytics aggregate
APIs, and the gauge's points through the metrics query API. Datadog's span queries place a span
at its end, so parity counts the copy's spans by end too (`parity.COPY_SPAN_ENDS`)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import JsonValue

from ..alerts import AlertRule, AlertRules, Evaluation, MetricRule
from ..config import EnvironmentHeader, HTTPConnection
from ..contracts import CallClassification
from ..harness.classification import CallEvidence, Classification
from ..parity import Queries

# Sites with an MCP server (the two US government sites have none).
SITES = (
    "datadoghq.com",
    "us3.datadoghq.com",
    "us5.datadoghq.com",
    "datadoghq.eu",
    "ap1.datadoghq.com",
    "ap2.datadoghq.com",
    "uk1.datadoghq.com",
)
# What a Datadog user investigating an incident in a Kubernetes service would turn on: the default
# `core` (logs, metrics, traces, monitors, events, hosts, dashboards, notebooks, skill guides and
# `execute_code`, which the server tells agents to prefer), `alerting` (monitor groups, downtimes,
# SLOs), `kubernetes` (cluster resources), `ddsql` (SQL over spans, logs and metrics),
# `error-tracking` and `documentation`. The Preview `apm` toolset lists no tools without a
# sign-up; the others cover products this workload doesn't feed (DBM, synthetics, security...).
TOOLSETS = ("core", "alerting", "kubernetes", "ddsql", "error-tracking", "documentation")
# Tools those toolsets list that sessions don't get: every one that writes (readOnlyHint false),
# feedback sent to Datadog, two that hand work to a Datadog model (the widget expert and the
# monitor-message generator, both only for building things), three internal tools titled
# "do-not-call", and `execute_code_write`, which creates, updates and deletes Datadog resources.
# They're omitted at the server and excluded in the run config.
EXCLUDED_TOOLS = (
    "_dd_gff",
    "_dd_guc",
    "_dd_wfd",
    "ask_widget_expert",
    "create_datadog_monitor",
    "create_datadog_notebook",
    "create_datadog_published_analysis",
    "ddsql_upsert_saved_query",
    "delete_datadog_notebook",
    "delete_datadog_published_analysis",
    "edit_datadog_notebook",
    "generate_monitor_message",
    "manage_datadog_error_tracking_issue_comments",
    "manage_datadog_error_tracking_issue_links",
    "recover_datadog_notebook",
    "submit_mcp_feedback",
    "update_datadog_error_tracking_issue",
    "update_datadog_monitor",
    "update_datadog_published_analysis",
    "upsert_datadog_dashboard",
    "execute_code_write",
)
# Toolsets that hand the question to Datadog's own models; never enable them for sessions.
MODEL_TOOLSETS = ("assistant", "investigator", "agent-builder")
# The run config's variables for the session's keys. The application key belongs to a service
# account with Datadog's Read Only role: `execute_code` calls Datadog's API with it, so excluding
# the writing tools alone wouldn't stop a write.
API_KEY_VARIABLE = "DATADOG_API_KEY"
SESSION_APP_KEY_VARIABLE = "DATADOG_MCP_APP_KEY"
# Span durations are nanoseconds.
NANOSECONDS_PER_MS = 1_000_000
RETENTION_FILTER = "Keep every span"

Request = Callable[[str, str, Any], Any]
Runner = Callable[[str], list[dict[str, JsonValue]]]


def valid_site(site: str) -> str:
    if site not in SITES:
        raise ValueError(f"{site!r} is not a Datadog site with an MCP server: {', '.join(SITES)}")
    return site


def api_base(site: str) -> str:
    return f"https://api.{site}"


def intake(site: str, signal: str) -> str:
    """The OTLP/HTTP intake for `traces`, `logs` or `metrics`."""
    return f"https://otlp.{site}/v1/{signal}"


def mcp_url(
    site: str, toolsets: tuple[str, ...] = TOOLSETS, omit: tuple[str, ...] = EXCLUDED_TOOLS
) -> str:
    """The MCP endpoint with its toolsets and the tools it should leave out of the list."""
    if set(toolsets) & set(MODEL_TOOLSETS):
        raise ValueError(f"toolsets {', '.join(MODEL_TOOLSETS)} hand questions to Datadog's models")
    query = {"toolsets": ",".join(toolsets)}
    if omit:
        query["omit_tools"] = ",".join(omit)
    return f"https://mcp.{valid_site(site)}/v1/mcp?{urllib.parse.urlencode(query, safe=',')}"


def connection(site: str) -> HTTPConnection:
    """The session's MCP server: both keys as headers, by variable name."""
    return HTTPConnection(
        url=mcp_url(site),
        headers={
            "DD_API_KEY": EnvironmentHeader(variable=API_KEY_VARIABLE),
            "DD_APPLICATION_KEY": EnvironmentHeader(variable=SESSION_APP_KEY_VARIABLE),
        },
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


RATE_LIMITED = "resource_exhausted"


def classify(evidence: CallEvidence, generic: Classification) -> Classification | None:
    """The classification hook for Datadog's tools. `execute_code` reports every Datadog API call
    its script made in `diagnostics.api_calls.failures`; one with code `resource_exhausted` hit
    Datadog's rate limit (HTTP 429). A 429 makes a call infrastructure, whether the script then
    failed or returned what its other calls found, so this does too. Only that structured field
    is read, never the result's text."""
    if generic.outcome == CallClassification.INFRASTRUCTURE:
        return None
    try:
        payload = json.loads(evidence.text)
    except (ValueError, TypeError):
        return None
    diagnostics = payload.get("diagnostics") if isinstance(payload, dict) else None
    api_calls = diagnostics.get("api_calls") if isinstance(diagnostics, dict) else None
    failures = api_calls.get("failures") if isinstance(api_calls, dict) else None
    if not isinstance(failures, list) or not any(
        isinstance(failure, dict) and failure.get("code") == RATE_LIMITED for failure in failures
    ):
        return None
    return Classification(
        CallClassification.INFRASTRUCTURE,
        "Datadog API rate limit (resource_exhausted)",
        discovery=generic.discovery,
        error_code=RATE_LIMITED,
        status_code=generic.status_code,
    )


# POSTs that only read or validate, so sending one again after a lost response is harmless. Any
# other POST creates something (a monitor, a retention filter), which Datadog may already have
# done when the response was lost, so it isn't sent again.
REPEATABLE_POSTS = frozenset(
    {
        "/api/v2/spans/analytics/aggregate",
        "/api/v2/logs/analytics/aggregate",
        "/api/v1/monitor/validate",
    }
)


def http_request(site: str, api_key: str, app_key: str) -> Request:
    """Calls to Datadog's API. Analytics queries can be slow and connections drop now and then,
    so a timeout or reset is retried twice, except for a POST that creates something, and a rate
    limit, which Datadog refused before acting, waits for its window."""
    base = api_base(site)

    def request(method: str, path: str, body: Any) -> Any:
        data = None if body is None else json.dumps(body).encode()
        headers = {
            "DD-API-KEY": api_key,
            "DD-APPLICATION-KEY": app_key,
            "Accept": "application/json",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        call = urllib.request.Request(base + path, data=data, method=method, headers=headers)
        for attempt in range(3):
            try:
                with urllib.request.urlopen(call, timeout=120) as response:
                    text = response.read().decode()
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")[:800]
                # Datadog says how many seconds remain in the rate-limit window.
                if exc.code == 429 and attempt < 2:
                    time.sleep(int(exc.headers.get("X-RateLimit-Reset") or 10) + 1)
                    continue
                raise RuntimeError(f"{method} {path} returned {exc.code}: {detail}") from None
            except (TimeoutError, ConnectionError, urllib.error.URLError):
                if attempt == 2 or (method == "POST" and path not in REPEATABLE_POSTS):
                    raise
                time.sleep(5 * (attempt + 1))
        return json.loads(text) if text else None

    return request


PER_MINUTE = {"aggregation": "count", "type": "timeseries", "interval": "1m"}


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _spans(start: datetime, end: datetime) -> str:
    return json.dumps(
        {
            "path": "/api/v2/spans/analytics/aggregate",
            "body": {
                "data": {
                    "type": "aggregate_request",
                    "attributes": {
                        "filter": {"from": str(_ms(start)), "to": str(_ms(end)), "query": "*"},
                        "compute": [PER_MINUTE],
                    },
                }
            },
        }
    )


def _logs(start: datetime, end: datetime) -> str:
    return json.dumps(
        {
            "path": "/api/v2/logs/analytics/aggregate",
            "body": {
                "filter": {
                    "from": str(_ms(start)),
                    "to": str(_ms(end)),
                    "query": "*",
                    "indexes": ["*"],
                },
                "compute": [PER_MINUTE],
            },
        }
    )


def _gauge_samples(name: str, start: datetime, end: datetime) -> str:
    # `rollup(count, 60)` counts each series' points per aligned minute; `sum` adds the series.
    query = f"sum:{name}{{*}}.rollup(count, 60)"
    params = urllib.parse.urlencode(
        {"from": int(start.timestamp()), "to": int(end.timestamp()) - 1, "query": query}
    )
    return json.dumps({"path": f"/api/v1/query?{params}"})


PARITY = Queries(spans=_spans, logs=_logs, metric=_gauge_samples)


def _minute(stamp: str | int | float) -> int:
    if isinstance(stamp, str):
        return int(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
    return int(stamp / 1000) if stamp > 1e11 else int(stamp)


def parity_runner(request: Request) -> Runner:
    """Runs the queries `PARITY` builds, each returning rows of `minute` (Unix seconds) and
    `rows`. Datadog doesn't expose a span's or log's identity to count distinct ones, so a
    retried item shows only as more rows than the copy."""

    def run(query: str) -> list[dict[str, JsonValue]]:
        spec = json.loads(query)
        points: list[tuple[str | int | float, float | None]]
        if "body" not in spec:  # metrics: {"series": [{"pointlist": [[ms, value], ...]}]}
            reply = request("GET", spec["path"], None)
            points = [
                (at, value)
                for series in reply.get("series") or []
                for at, value in series.get("pointlist") or []
            ]
        else:
            data = request("POST", spec["path"], spec["body"]).get("data")
            if isinstance(data, dict):  # logs: {"buckets": [{"computes": {"c0": [...]}}]}
                found = [p for b in data.get("buckets", []) for p in b["computes"].get("c0", [])]
            else:  # spans: [{"attributes": {"compute": {"c0": [...]}}}]
                found = [p for b in data or [] for p in b["attributes"]["compute"].get("c0", [])]
            points = [(point["time"], point["value"]) for point in found]
        counts: dict[int, int] = {}
        for at, value in points:
            if value is not None:
                counts[_minute(at)] = counts.get(_minute(at), 0) + round(float(value))
        return [{"minute": minute, "rows": n} for minute, n in sorted(counts.items()) if n]

    return run


def rule_query(rule: AlertRule | MetricRule, evaluation: Evaluation) -> str:
    """A trace analytics query over indexed spans, the same count or p95 the copy computes; for
    a metric rule, the highest value of its metric over the window."""
    window = f"{evaluation.window_seconds // 60}m"
    assert rule.above is not None
    if isinstance(rule, MetricRule):
        scope = ",".join(f"{key}:{value}" for key, value in rule.attributes.items())
        # No data reads as OK: a metric monitor keeps its last state when samples stop, and
        # `on_missing_data` is not offered for it, so missing points count as zero instead.
        series = f"default_zero(max:{rule.metric}{{{scope}}})"
        return f"max(last_{window}):{series} > {rule.above:g}"
    selector = f"service:{rule.service} @span.kind:{rule.span_kind}"
    if rule.measure == "error_count":
        return (
            f'trace-analytics("{selector} status:error").rollup("count")'
            f'.last("{window}") > {rule.above:g}'
        )
    threshold = round(rule.above * NANOSECONDS_PER_MS)
    return (
        f'trace-analytics("{selector}").rollup("pc95", "@duration").last("{window}") > {threshold}'
    )


def rule_threshold(rule: AlertRule | MetricRule) -> float:
    assert rule.above is not None
    return rule.above * NANOSECONDS_PER_MS if rule.measure == "p95_duration_ms" else rule.above


def rule_payload(rule: AlertRule | MetricRule, evaluation: Evaluation) -> dict[str, Any]:
    """A monitor for one benchmark rule. Its message mentions no one, so nothing is sent. Agents
    read monitors through the MCP server, so nothing in one may name the benchmark: the message
    is the rule's name and the only tags its service, or the attributes a metric rule selects.
    Teardown finds monitors by name."""
    if isinstance(rule, MetricRule):
        kind = "query alert"
        tags = [f"{key}:{value}" for key, value in rule.attributes.items()]
        # The query counts missing points as zero, the metric monitor's way to the same end.
        missing: dict[str, Any] = {}
    else:
        kind, tags = "trace-analytics alert", [f"service:{rule.service}"]
        # No data reads as OK: a window without matching spans resolves the monitor.
        missing = {"on_missing_data": "resolve"}
    return {
        "name": rule.name,
        "type": kind,
        "query": rule_query(rule, evaluation),
        "message": rule.name,
        "tags": tags,
        "priority": None,
        "options": {
            "thresholds": {"critical": rule_threshold(rule)},
            "notify_no_data": False,
            **missing,
            "include_tags": False,
            "notify_audit": False,
            "renotify_interval": 0,
        },
    }


class DatadogAlerts:
    def __init__(self, request: Request) -> None:
        self.request = request

    def existing(self) -> list[dict[str, Any]]:
        monitors: list[dict[str, Any]] = []
        page = 0
        while True:
            batch = self.request("GET", f"/api/v1/monitor?page={page}&page_size=1000", None)
            monitors += batch
            if len(batch) < 1000:
                return monitors
            page += 1

    def validate(self, rules: AlertRules) -> None:
        """Check every monitor with Datadog without creating it."""
        for rule in rules.rules:
            self.request("POST", "/api/v1/monitor/validate", rule_payload(rule, rules.evaluation))

    def create(self, rules: AlertRules) -> dict[str, str]:
        """Create every monitor; refuses when one of the same name exists. Returns monitor IDs."""
        names = {rule.name for rule in rules.rules}
        clash = sorted(names & {monitor.get("name") for monitor in self.existing()})
        if clash:
            raise RuntimeError(f"monitors already exist: {', '.join(clash)}; delete them first")
        self.validate(rules)
        created = {}
        for rule in rules.rules:
            reply = self.request("POST", "/api/v1/monitor", rule_payload(rule, rules.evaluation))
            created[rule.id] = str(reply["id"])
        return created

    def delete(self, rules: AlertRules) -> list[str]:
        """Delete every monitor named like one of ours and confirm none is left."""
        names = {rule.name for rule in rules.rules}
        ours = [monitor for monitor in self.existing() if monitor.get("name") in names]
        for monitor in ours:
            self.request("DELETE", f"/api/v1/monitor/{monitor['id']}", None)
        left = sorted(m["name"] for m in self.existing() if m.get("name") in names)
        if left:
            raise RuntimeError(f"monitors still present after delete: {', '.join(left)}")
        return sorted(str(monitor["id"]) for monitor in ours)


def _keeps_every_span(entry: dict[str, Any]) -> bool:
    attributes = entry["attributes"]
    return (
        bool(attributes.get("enabled"))
        and (attributes.get("filter") or {}).get("query", "").strip() in ("", "*")
        and float(attributes.get("rate", 0)) >= 1
    )


def keep_every_span(request: Request) -> str:
    """Add a retention filter indexing 100% of spans, whole traces, unless one exists; returns
    its ID. Datadog accepts it only once the org has received spans."""
    filters = request("GET", "/api/v2/apm/config/retention-filters", None)["data"]
    found = next((f for f in filters if _keeps_every_span(f)), None)
    if found is not None:
        return str(found["id"])
    body = {
        "data": {
            "type": "apm_retention_filter",
            "attributes": {
                "name": RETENTION_FILTER,
                "filter": {"query": "*"},
                "rate": 1.0,
                "trace_rate": 1.0,
                "enabled": True,
                "filter_type": "spans-sampling-processor",
            },
        }
    }
    return str(request("POST", "/api/v2/apm/config/retention-filters", body)["data"]["id"])


def readiness(request: Request, rules: AlertRules, min_log_days: int = 7) -> list[str]:
    """What keeps the org from holding a scored run, empty when nothing does: every span kept
    searchable, every log indexed without exclusions or a daily quota, and the run's monitors.
    Parity excludes a question whose window lacks data, so any of these would cost questions."""
    problems = []
    filters = request("GET", "/api/v2/apm/config/retention-filters", None)["data"]
    if not any(_keeps_every_span(f) for f in filters):
        problems.append(
            "no enabled span retention filter keeps 100% of `*`; only retained spans are "
            "searchable after 15 minutes"
        )
    indexes = request("GET", "/api/v1/logs/config/indexes", None)["indexes"]
    catch_all = [i for i in indexes if i.get("filter", {}).get("query", "").strip() in ("", "*")]
    if not catch_all:
        problems.append("no log index takes every log (an empty or `*` filter)")
    for index in catch_all:
        excluding = [e["name"] for e in index.get("exclusion_filters", []) if e.get("is_enabled")]
        if excluding:
            problems.append(f"log index {index['name']} excludes logs: {', '.join(excluding)}")
        if index.get("daily_limit"):
            problems.append(
                f"log index {index['name']} has a daily quota of {index['daily_limit']}"
            )
        if index.get("num_retention_days", 0) < min_log_days:
            problems.append(
                f"log index {index['name']} keeps logs {index.get('num_retention_days')} days, "
                f"under {min_log_days}"
            )
    names = {m.get("name") for m in DatadogAlerts(request).existing()}
    missing = sorted(rule.name for rule in rules.rules if rule.name not in names)
    if missing:
        problems.append(f"monitors not created: {', '.join(missing)}")
    return problems
