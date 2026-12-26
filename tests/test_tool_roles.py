from datetime import UTC, datetime

from pydantic import JsonValue

from observability_mcp_bench.contracts import CallClassification, ToolCall
from observability_mcp_bench.tool_roles import first_query, role


def call(
    name: str,
    classification: CallClassification = CallClassification.ACCEPTED_WITH_DATA,
    arguments: dict[str, JsonValue] | None = None,
) -> ToolCall:
    at = datetime(2026, 11, 10, tzinfo=UTC)
    return ToolCall(
        name=name,
        arguments=arguments or {},
        raw_result="",
        result_size_bytes=0,
        classification=classification,
        started_at=at,
        ended_at=at,
    )


def test_roles_are_named_per_tool_and_unlisted_or_free_text_tools_are_unknown() -> None:
    assert role(call("ToolSearch")) == role(call("Read")) == "setup"
    assert role(call("mcp__signoz__signoz_get_field_keys")) == "setup"
    assert role(call("mcp__datadog__load_datadog_skill")) == "setup"
    assert role(call("mcp__signoz__signoz_aggregate_traces")) == "query"
    # The service map answers from spans, as the top operations do.
    assert role(call("mcp__signoz__signoz_get_service_map")) == "query"
    assert role(call("mcp__dash0__sql")) == "query"
    # Dash0's profile tools: which profiles exist is setup, their data a query.
    assert role(call("mcp__dash0__getProfileTypeCatalog")) == "setup"
    assert role(call("mcp__dash0__getProfileFlamegraph")) == "query"
    # ClickStack 2.46.0 renamed its trace breakdown and added a table lookup.
    for name in ("operations", "ops"):
        assert role(call(f"mcp__clickstack__clickstack_trace_top_time_consuming_{name}")) == "query"
    assert role(call("mcp__clickstack__clickstack_describe_table")) == "setup"
    # A script or an arbitrary API path can do anything; its intent isn't read from the text.
    assert role(call("mcp__datadog__execute_code")) == "unknown"
    assert role(call("mcp__grafana__grafana_api_request")) == "unknown"
    assert role(call("mcp__probe__large_result")) == "unknown"
    # Sentry's wrapper names the tool it runs in a structured argument.
    sentry = "mcp__sentry__execute_sentry_tool"
    assert role(call(sentry, arguments={"name": "find_projects"})) == "setup"
    assert role(call(sentry, arguments={"name": "get_span_details"})) == "query"
    assert role(call(sentry, arguments={})) == "unknown"
    # Its server 0.50.0 lists every tool by name, with a search tool per dataset.
    assert role(call("mcp__sentry__search_traces")) == "query"
    assert role(call("mcp__sentry__find_dropped_events")) == "query"
    assert role(call("mcp__sentry__find_teams")) == "setup"


def test_the_first_query_comes_after_setup_and_discovery() -> None:
    rejected = call("mcp__signoz__signoz_search_logs", CallClassification.REJECTED)
    calls = [
        call("ToolSearch"),
        call("mcp__signoz__signoz_get_field_keys", CallClassification.REJECTED),
        rejected,
        call("mcp__signoz__signoz_search_logs"),
    ]
    assert first_query(calls) is rejected
    assert first_query([call("ToolSearch"), call("mcp__datadog__execute_code"), rejected]) == (
        "unknown"
    )
    assert first_query([call("ToolSearch"), call("mcp__datadog__list_datadog_skills")]) is None


def test_entity_schema_is_discovery_and_rejected_rum_searches_are_queries() -> None:
    schema = call("mcp__datadog__get_datadog_entity_schema")
    spans = call("mcp__datadog__aggregate_spans")
    rum = call("mcp__datadog__search_datadog_rum_events", CallClassification.REJECTED)
    assert first_query([schema, spans]) is spans
    assert first_query([schema, rum, spans]) is rum
    assert role(call("mcp__datadog__get_datadog_error_tracking_analytics")) == "query"
    assert role(call("mcp__grafana__diff_tempo_traces")) == "query"


def test_coralogix_v2_discovery_and_mixed_operations() -> None:
    prefix = "mcp__coralogix__"
    assert role(call(prefix + "search_relevant_metrics")) == "setup"
    assert role(call(prefix + "read_alerts")) == "setup"
    assert role(call(prefix + "query_dataprime")) == "query"
    assert role(call(prefix + "query_promql_range")) == "query"
    assert role(call(prefix + "describe_infrastructure")) == "setup"
    assert role(call(prefix + "list_infrastructure_resources")) == "query"
    name = prefix + "query_service_catalog"
    assert role(call(name, arguments={"request": {"action": "list_entities"}})) == "setup"
    assert role(call(name, arguments={"request": {"action": "get_entities_data"}})) == "query"
    assert role(call(name, arguments={"request": {"action": "new"}})) == "unknown"
    obj = prefix + "get_alerts_object"
    assert role(call(obj, arguments={"object_type_hint": "alert_definition_by_id"})) == "setup"
    assert role(call(obj, arguments={"object_type_hint": "alert_event"})) == "query"
    assert role(call(obj)) == "unknown"
