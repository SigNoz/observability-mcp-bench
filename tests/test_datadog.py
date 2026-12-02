import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from observability_mcp_bench.alerts import MetricRule, load_alert_rules
from observability_mcp_bench.contracts import CallClassification
from observability_mcp_bench.harness.classification import CallEvidence, classify_call
from observability_mcp_bench.vendors import datadog

ROOT = Path(__file__).parents[1]
RULES = load_alert_rules(ROOT / "environment/alerts.yaml")
START = datetime(2026, 11, 4, 9, 24, tzinfo=UTC)
END = datetime(2026, 11, 4, 9, 26, tzinfo=UTC)
MINUTE = int(START.timestamp())


def test_mcp_url_asks_for_the_toolsets_and_leaves_out_every_excluded_tool() -> None:
    url = datadog.mcp_url("datadoghq.eu")
    parts = urlsplit(url)
    assert parts.netloc == "mcp.datadoghq.eu" and parts.path == "/v1/mcp"
    query = parse_qs(parts.query)
    assert query["toolsets"] == ["core,alerting,kubernetes,ddsql,error-tracking,documentation"]
    assert query["omit_tools"][0].split(",") == list(datadog.EXCLUDED_TOOLS)
    for model_toolset in datadog.MODEL_TOOLSETS:
        with pytest.raises(ValueError, match="Datadog's models"):
            datadog.mcp_url("datadoghq.com", ("core", model_toolset))
    with pytest.raises(ValueError):
        datadog.valid_site("ddog-gov.com")


def test_sessions_send_both_keys_by_variable_with_the_read_only_application_key() -> None:
    connection = datadog.connection("datadoghq.com")
    assert connection.url == datadog.mcp_url("datadoghq.com")
    assert {name: (h.variable, h.prefix) for name, h in connection.headers.items()} == {
        "DD_API_KEY": ("DATADOG_API_KEY", ""),
        "DD_APPLICATION_KEY": ("DATADOG_MCP_APP_KEY", ""),
    }


def test_excluded_tools_match_what_the_toolsets_mark_as_writing() -> None:
    listed = json.loads((ROOT / "tests/fixtures/datadog-tools.json").read_text())["tools"]
    excluded = datadog.excluded_tools(listed)
    # The fixture's listing predates `execute_code_write`, which the server listed by the run.
    assert excluded == sorted(set(datadog.EXCLUDED_TOOLS) - {"execute_code_write"})
    labelled_read_only = {"name": "execute_code_write", "annotations": {"readOnlyHint": True}}
    assert "execute_code_write" in datadog.excluded_tools([*listed, labelled_read_only])
    writes = {t["name"] for t in listed if not t["annotations"].get("readOnlyHint")}
    assert writes <= set(excluded) and {"submit_mcp_feedback", "create_datadog_monitor"} <= writes
    # `execute_code`, the span, log and metric tools and each added toolset's reads stay.
    kept = {t["name"] for t in listed} - set(excluded)
    assert len(kept) == 52
    assert {
        "execute_code",
        "aggregate_spans",
        "search_datadog_logs",
        "get_datadog_metric",
        "load_datadog_skill",
        "monitor_groups_search",
        "search_datadog_k8s_resources",
        "ddsql_run_query",
        "search_datadog_error_tracking_issues",
        "search_datadog_documentation",
    } <= kept


def test_parity_counts_indexed_spans_logs_and_gauge_points_per_minute() -> None:
    sent: list[tuple[str, str, Any]] = []

    def request(method: str, path: str, body: Any) -> Any:
        sent.append((method, path, body))
        if path.startswith("/api/v2/spans"):
            points = [
                {"time": "2026-11-04T09:24:00.000Z", "value": 794},
                {"time": "2026-11-04T09:25:00.000Z", "value": 667},
            ]
            return {"data": [{"attributes": {"compute": {"c0": points}, "by": {}}}]}
        if path.startswith("/api/v2/logs"):
            points = [{"time": "2026-11-04T09:25:00Z", "value": 2651}]
            return {"data": {"buckets": [{"by": {}, "computes": {"c0": points}}]}}
        # Two series' point counts in the same minute add up; a null point is no sample.
        first, second = MINUTE * 1000, (MINUTE + 60) * 1000
        return {
            "series": [
                {"pointlist": [[first, 30.0], [second, None]]},
                {"pointlist": [[first, 2.0]]},
            ]
        }

    run = datadog.parity_runner(request)
    assert run(datadog.PARITY.spans(START, END)) == [
        {"minute": MINUTE, "rows": 794},
        {"minute": MINUTE + 60, "rows": 667},
    ]
    assert run(datadog.PARITY.logs(START, END)) == [{"minute": MINUTE + 60, "rows": 2651}]
    assert run(datadog.PARITY.metric("container.memory.working_set", START, END)) == [
        {"minute": MINUTE, "rows": 32}
    ]
    spans, logs, metric = sent
    window = spans[2]["data"]["attributes"]["filter"]
    assert window == {
        "from": str(MINUTE * 1000),
        "to": str(int(END.timestamp()) * 1000),
        "query": "*",
    }
    assert logs[2]["compute"] == [datadog.PER_MINUTE] and logs[2]["filter"]["indexes"] == ["*"]
    query = parse_qs(urlsplit(metric[1]).query)
    assert query["query"] == ["sum:container.memory.working_set{*}.rollup(count, 60)"]
    assert query["to"] == [str(int(END.timestamp()) - 1)]


def test_monitors_count_server_spans_and_their_p95_in_nanoseconds() -> None:
    payloads = {rule.id: datadog.rule_payload(rule, RULES.evaluation) for rule in RULES.rules}
    errors, latency = payloads["checkout-error-rate"], payloads["product-catalog-latency"]
    assert errors["type"] == "trace-analytics alert"
    assert errors["query"] == (
        'trace-analytics("service:checkout @span.kind:server status:error")'
        '.rollup("count").last("5m") > 2'
    )
    assert errors["options"]["thresholds"] == {"critical": 2}
    assert latency["query"].endswith('.rollup("pc95", "@duration").last("5m") > 1000000000')
    assert latency["options"]["thresholds"] == {"critical": 1_000_000_000}
    # A metric rule is a metric monitor on the group's highest lag in the window.
    backlog = payloads["fraud-detection-backlog"]
    assert backlog["type"] == "query alert"
    # No data reads as OK in both kinds: missing points count as zero in a metric monitor's
    # query, and the span monitors resolve.
    assert backlog["query"] == (
        "max(last_5m):default_zero(max:kafka.consumer_group.lag_sum{group:fraud-detection}) > 1000"
    )
    assert backlog["options"]["thresholds"] == {"critical": 1000}
    assert "on_missing_data" not in backlog["options"]
    assert errors["options"]["on_missing_data"] == "resolve"
    for rule in RULES.rules:
        payload = payloads[rule.id]
        assert "@" not in payload["message"]  # no one is notified
        assert payload["options"]["notify_no_data"] is False
        # Agents read monitors: nothing in one may name the benchmark or the harness.
        tag = (
            f"group:{rule.attributes['group']}"
            if isinstance(rule, MetricRule)
            else f"service:{rule.service}"
        )
        assert payload["message"] == rule.name and payload["tags"] == [tag]
        assert not re.search(r"bench|omb", json.dumps(payload), re.I)


def fake_api(existing: list[dict[str, Any]]) -> tuple[list[tuple[str, str, Any]], Any]:
    calls: list[tuple[str, str, Any]] = []
    monitors = list(existing)

    def request(method: str, path: str, body: Any) -> Any:
        calls.append((method, path, body))
        if method == "GET":
            return list(monitors)
        if path == "/api/v1/monitor":
            monitors.append({"id": 100 + len(monitors), "name": body["name"]})
            return monitors[-1]
        if method == "DELETE":
            monitors[:] = [m for m in monitors if f"/{m['id']}" != path[len("/api/v1/monitor") :]]
        return {}

    return calls, request


def test_create_validates_every_monitor_first_and_refuses_existing_names() -> None:
    calls, request = fake_api([])
    created = datadog.DatadogAlerts(request).create(RULES)
    assert set(created) == {rule.id for rule in RULES.rules}
    posts = [path for method, path, _ in calls if method == "POST"]
    count = len(RULES.rules)
    assert posts == ["/api/v1/monitor/validate"] * count + ["/api/v1/monitor"] * count
    _, again = fake_api([{"id": 1, "name": "Cart error rate high"}])
    with pytest.raises(RuntimeError, match="Cart error rate high"):
        datadog.DatadogAlerts(again).create(RULES)


def test_delete_removes_only_our_monitors() -> None:
    ours = [{"id": 7, "name": "Checkout error rate high"}]
    calls, request = fake_api([*ours, {"id": 8, "name": "Someone else's monitor"}])
    assert datadog.DatadogAlerts(request).delete(RULES) == ["7"]
    assert [path for method, path, _ in calls if method == "DELETE"] == ["/api/v1/monitor/7"]


def retention_api(filters: list[dict[str, Any]]) -> tuple[list[Any], Any]:
    posted: list[Any] = []

    def request(method: str, path: str, body: Any) -> Any:
        if method == "POST":
            posted.append(body)
            return {"data": {"id": "new", "attributes": body["data"]["attributes"]}}
        return {"data": [{"id": str(n), "attributes": f} for n, f in enumerate(filters)]}

    return posted, request


def test_keep_every_span_adds_a_full_retention_filter_only_when_none_exists() -> None:
    errors_only = {"enabled": True, "filter": {"query": "status:error"}, "rate": 1.0}
    posted, request = retention_api([errors_only])
    assert datadog.keep_every_span(request) == "new"
    attributes = posted[0]["data"]["attributes"]
    assert attributes["filter"] == {"query": "*"} and attributes["rate"] == 1.0
    assert attributes["trace_rate"] == 1.0 and attributes["enabled"] is True
    everything = {"enabled": True, "filter": {"query": "*"}, "rate": 1.0}
    posted, request = retention_api([errors_only, everything])
    assert datadog.keep_every_span(request) == "1" and posted == []


def test_readiness_names_everything_that_would_cost_questions() -> None:
    def org(
        filters: list[dict[str, Any]], indexes: list[dict[str, Any]], monitors: list[str]
    ) -> Any:
        def request(method: str, path: str, body: Any) -> Any:
            if "retention-filters" in path:
                return {"data": [{"attributes": f} for f in filters]}
            if "indexes" in path:
                return {"indexes": indexes}
            return [{"id": n, "name": name} for n, name in enumerate(monitors)]

        return request

    errors_only = {"enabled": True, "filter": {"query": "status:error"}, "rate": 1}
    quota = {
        "name": "main",
        "filter": {"query": ""},
        "num_retention_days": 15,
        "daily_limit": 1000,
        "exclusion_filters": [{"name": "drop-debug", "is_enabled": True}],
    }
    problems = datadog.readiness(org([errors_only], [quota], []), RULES)
    assert len(problems) == 4
    assert "100% of `*`" in problems[0] and "drop-debug" in problems[1]
    assert "daily quota" in problems[2] and "monitors not created" in problems[3]
    everything = {"enabled": True, "filter": {"query": "*"}, "rate": 1.0}
    clean = {**quota, "daily_limit": None, "exclusion_filters": []}
    names = [rule.name for rule in RULES.rules]
    assert datadog.readiness(org([everything], [clean], names), RULES) == []


def execute_code(outcome: str, failures: list[str], value: Any) -> CallEvidence:
    """An `execute_code` result shaped like the run's, with these API-call failure codes."""
    result = {
        "outcome": outcome,
        "success": outcome != "failure",
        "value": value,
        "diagnostics": {
            "api_calls": {
                "total": len(failures) + 1,
                "failed": len(failures),
                "failures": [
                    {"target": "v2.SpansApi.aggregateSpans", "code": code, "message": "..."}
                    for code in failures
                ],
            }
        },
    }
    if outcome == "failure":
        result["error"] = "All Datadog API calls failed."
    text = json.dumps(result)
    return CallEvidence(
        name="mcp__datadog__execute_code",
        arguments={},
        result=[{"type": "text", "text": text}],
        text=text,
        is_error=outcome == "failure",
    )


def test_execute_code_calls_datadog_rate_limited_are_infrastructure() -> None:
    failed = execute_code("failure", ["resource_exhausted"] * 2, {"a": "HTTP 429"})
    partial = execute_code("partial", ["resource_exhausted"], [[["info", 81]], "HTTP 429"])
    # Without the hook the 429 inside the diagnostics goes unseen.
    assert classify_call(failed).outcome == CallClassification.REJECTED
    assert classify_call(partial).outcome == CallClassification.ACCEPTED_WITH_DATA
    for evidence in (failed, partial):
        found = classify_call(evidence, datadog.classify)
        assert found.outcome == CallClassification.INFRASTRUCTURE
        assert found.error_code == datadog.RATE_LIMITED


def test_other_failures_and_free_text_keep_the_generic_classification() -> None:
    invalid = execute_code("failure", ["invalid_request"], None)
    assert classify_call(invalid, datadog.classify).outcome == CallClassification.REJECTED
    # A result that only mentions the code in its text, such as a log line, isn't a rate limit.
    text = json.dumps({"logs": ["upstream said resource_exhausted (HTTP 429) yesterday"]})
    mention = CallEvidence(
        name="mcp__datadog__search_datadog_logs", arguments={}, result=text, text=text
    )
    assert classify_call(mention, datadog.classify).outcome == CallClassification.ACCEPTED_WITH_DATA


def test_a_lost_response_resends_reads_but_not_a_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, str]] = []

    def urlopen(call: Any, timeout: float = 0) -> Any:
        sent.append((call.get_method(), call.full_url))
        if len(sent) == 1:  # Datadog may have acted; the response is what's lost.
            raise TimeoutError("timed out")
        return io.BytesIO(b'{"id": 1, "data": {}}')

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    request = datadog.http_request("datadoghq.com", "api", "app")
    spans = json.loads(datadog.PARITY.spans(START, END))["path"]
    logs = json.loads(datadog.PARITY.logs(START, END))["path"]
    for method, path in [
        ("GET", "/api/v1/monitor"),
        ("POST", spans),
        ("POST", logs),
        ("POST", "/api/v1/monitor/validate"),
    ]:
        sent.clear()
        request(method, path, {} if method == "POST" else None)
        assert len(sent) == 2, path
    for path in ("/api/v1/monitor", "/api/v2/apm/config/retention-filters"):
        sent.clear()
        with pytest.raises(TimeoutError):
            request("POST", path, {"name": "Checkout error rate high"})
        assert len(sent) == 1, path  # a second creation could duplicate the first
