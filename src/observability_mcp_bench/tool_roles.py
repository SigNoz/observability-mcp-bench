"""What each MCP tool call does, for the comparison's first-query metric. Roles are named per tool,
never inferred from a call's text, so the classification can be audited.

- Discovery and setup: what exists or how to ask, not telemetry. Skills, docs, SDK and tool
  search; field keys and values, attribute and label names and values; catalogs of metric names
  and their metadata; sources, datasets and data sources; dashboards; alert-rule, monitor, SLO and
  check definitions; the caller's identity.
- Query: fetches telemetry or aggregates computed from it: searches, aggregations, SQL, PromQL
  and TraceQL, traces and records by ID, service health with request, error and latency figures,
  Kubernetes resource state, events, change stories, alert state and history.
- Unknown: a generic wrapper whose target is free text (Datadog's `execute_code` runs a script,
  Grafana's `grafana_api_request` calls any API path), and any tool not listed here.

Client tools (anything not named `mcp__<server>__<tool>`, such as ToolSearch or Read) are setup.
Sentry's `execute_sentry_tool` (its server up to 0.42.0; later versions list every tool by name)
names the tool it runs in its `name` argument, which decides."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from .contracts import ToolCall

Role = Literal["setup", "query", "unknown"]

DISCOVERY = frozenset(
    {
        # SigNoz
        "signoz_get_field_keys",
        "signoz_get_field_values",
        "signoz_list_metrics",
        "signoz_list_dashboards",
        "signoz_list_alert_rules",
        "signoz_get_alert",
        "signoz_get_org_overview",
        "signoz_search_docs",
        # Datadog
        "list_datadog_skills",
        "load_datadog_skill",
        "search_datadog_sdk",
        "search_datadog_documentation",
        "search_datadog_metrics",
        "get_datadog_metric_context",
        "get_datadog_entity_schema",
        "search_datadog_entities",
        "search_datadog_services",
        "search_datadog_monitors",
        "search_datadog_slos",
        "ddsql_schema_search_tables",
        # Dash0
        "listDatasets",
        "getMetricCatalog",
        "getMetricDetails",
        "getMetricQuery",
        "getAttributeKeys",
        "getAttributeValues",
        "listSlos",
        "getSyntheticChecks",
        "searchKnowledgeBase",
        "getSyntheticCheck",
        "getSlo",
        "listDashboards",
        "listWebsites",
        "generateDash0Url",
        "getProfileTypeCatalog",
        "getProfileAttributeKeys",
        "getProfileAttributeValues",
        "getProfileDebuginfoStatus",
        # ClickStack
        "clickstack_list_sources",
        "clickstack_describe_source",
        "clickstack_describe_table",
        "clickstack_list_metrics",
        "clickstack_describe_metric",
        "clickstack_search_dashboards",
        # Grafana
        "list_datasources",
        "list_prometheus_metric_names",
        "list_prometheus_metric_metadata",
        "list_prometheus_label_names",
        "list_prometheus_label_values",
        "list_loki_label_names",
        "list_loki_label_values",
        "list_tempo_attribute_names",
        "list_tempo_attribute_values",
        "alerting_rules_read",
        "alerting_silences_read",
        "search_dashboards",
        "list_dashboard_versions",
        "get_annotation_tags",
        "search_docs",
        "user_info",
        # Sentry, directly or through execute_sentry_tool
        "search_sentry_tools",
        "find_organizations",
        "find_projects",
        "find_alert_rules",
        "find_metric_monitors",
        "get_alert_rule",
        "get_metric_monitor_details",
        "find_dashboards",
        "whoami",
        # Sentry, added by its server 0.50.0
        "find_teams",
        "get_dashboard_details",
        "find_monitors",
        "find_uptime_monitors",
        "get_alert_options",
        "get_doc",
        "get_sentry_mcp_info",
    }
)

QUERIES = frozenset(
    {
        # SigNoz
        "signoz_search_logs",
        "signoz_search_traces",
        "signoz_aggregate_logs",
        "signoz_aggregate_traces",
        "signoz_query_metrics",
        "signoz_execute_builder_query",
        "signoz_get_trace_details",
        "signoz_list_services",
        "signoz_get_service_top_operations",
        "signoz_get_service_map",
        "signoz_list_alerts",
        "signoz_get_alert_history",
        # Datadog
        "search_datadog_logs",
        "analyze_datadog_logs",
        "search_datadog_spans",
        "aggregate_spans",
        "get_datadog_trace",
        "get_datadog_metric",
        "search_datadog_events",
        "aggregate_events",
        "get_change_stories",
        "get_watchdog_story",
        "search_datadog_incidents",
        "search_datadog_rum_events",
        "search_datadog_error_tracking_issues",
        "get_datadog_error_tracking_analytics",
        "monitor_groups_search",
        "search_datadog_k8s_resources",
        "describe_datadog_k8s_resource",
        "analyse_datadog_k8s_rollout",
        "ddsql_run_query",
        # Dash0
        "sql",
        "promql",
        "getSpans",
        "getLogRecords",
        "getTraceDetails",
        "getFullSpanEvent",
        "getFullLogRecord",
        "getServiceCatalog",
        "getServiceDetails",
        "getK8sPods",
        "getFailedChecks",
        "getFailedCheckDetails",
        "getLogCorrelations",
        "getSpanCorrelations",
        "getWebEvents",
        "getProfileFlamegraph",
        "getProfileSandwich",
        "getProfileSourceReport",
        "getProfileTable",
        # ClickStack
        "clickstack_search",
        "clickstack_table",
        "clickstack_timeseries",
        "clickstack_sql",
        "clickstack_service_health",
        "clickstack_trace_waterfall",
        # ClickStack 2.46.0 names this tool by the shorter form.
        "clickstack_trace_top_time_consuming_operations",
        "clickstack_trace_top_time_consuming_ops",
        "clickstack_event_patterns",
        "clickstack_emerging_signals",
        "clickstack_event_deltas",
        "clickstack_get_alert",
        # Grafana
        "query_loki_logs",
        "query_loki_stats",
        "query_loki_patterns",
        "query_prometheus",
        "search_tempo_traces",
        "query_tempo_metrics",
        "get_tempo_trace",
        "diff_tempo_traces",
        "get_annotations",
        # Sentry, directly or through execute_sentry_tool
        "search_events",
        "search_issues",
        "search_issue_events",
        "get_sentry_resource",
        "get_trace_details",
        "get_span_details",
        "get_issue_activity",
        "get_issue_breadcrumbs",
        "find_releases",
        # Sentry, added by its server 0.50.0: `search_events` became one search tool per dataset
        "search_errors",
        "search_logs",
        "search_traces",
        "search_metrics",
        "search_profiles",
        "search_replays",
        "get_issue_details",
        "get_event_stacktrace",
        "get_event_attachment",
        "get_issue_user_reports",
        "get_issue_tag_values",
        "find_related_issues",
        "find_dropped_events",
        "get_release_details",
        "get_replay_details",
        "get_profile",
        "get_profile_details",
        # A cron or uptime monitor's check-ins and results over a window: its history, where
        # get_metric_monitor_details gives a monitor's definition.
        "get_monitor_details",
        "get_uptime_monitor_details",
        "get_snapshot",
        "get_snapshot_image",
        "get_latest_base_snapshot",
        "search_agent_conversations",
        "get_agent_conversation_details",
    }
)


CORALOGIX_SETUP = frozenset(
    {
        "ai_center_get_model_pricing",
        "ai_center_list_applications",
        "ai_center_list_evaluations",
        "describe_dataprime_construct",
        "describe_infrastructure",
        "fetch_doc",
        "get_data_usage_capabilities",
        "get_dataset_field_values",
        "get_datetime",
        "get_metric_label_values",
        "get_metric_labels",
        "get_system_dataset_info",
        "get_view",
        "get_view_folder",
        "list_dashboard_folders",
        "list_dataprime_commands",
        "list_dataprime_constructs",
        "list_datasets",
        "list_view_folders",
        "list_views",
        "read_alerts",
        "read_alerts_scheduler",
        "read_custom_roles",
        "read_dashboards",
        "read_data_enrichments",
        "read_events2metrics",
        "read_fleet_configuration_groups",
        "read_fleet_configuration_overlays",
        "read_global_routers",
        "read_integrations",
        "read_parsing_rules",
        "read_presets",
        "read_product_analytics_settings",
        "read_quota_allocation_rule_set",
        "read_recording_rules_groups_set",
        "read_rum_sdk_docs",
        "read_saved_funnels",
        "read_saved_heatmaps",
        "read_saved_pathways",
        "read_slo_v2s",
        "read_tco_log_policies",
        "read_tco_rum_policies",
        "read_tco_trace_policies",
        "search_alert_definitions",
        "search_dashboard",
        "search_docs",
        "search_for_fields",
        "search_labels",
        "search_queries",
        "search_relevant_metrics",
        "show_dataprime_command_details",
    }
)

CORALOGIX_QUERIES = frozenset(
    {
        "get_ai_center_insights",
        "get_case_events",
        "get_infrastructure_resource_details",
        "get_service_map_relations_graph",
        "list_infrastructure_resources",
        "query_data_usage",
        "query_dataprime",
        "query_promql_instant",
        "query_promql_range",
        "query_slos",
        "read_cases",
    }
)


def _coralogix_role(tool: str, call: ToolCall) -> Role:
    if tool in CORALOGIX_SETUP:
        return "setup"
    if tool in CORALOGIX_QUERIES:
        return "query"
    # Several v2 tools combine discovery and data retrieval. Only named actions
    # decide the role, never query text or an ID's appearance.
    if tool == "get_alerts_object":
        hint = call.arguments.get("object_type_hint")
        if hint in ("alert_definition_by_id", "alert_definition_by_version_id"):
            return "setup"
        return "query" if hint in ("alert_event", "case") else "unknown"
    action = call.arguments.get("action")
    if tool == "query_service_catalog":
        request = call.arguments.get("request")
        action = request.get("action") if isinstance(request, dict) else None
        if action in ("list_entity_types", "get_entity_type_schema", "list_entities"):
            return "setup"
        if action in (
            "get_entities_data",
            "get_insights",
            "get_entity_insights",
            "get_insight_drilldown",
        ):
            return "query"
    if tool == "query_profiling":
        if action in ("service_metadata", "filters"):
            return "setup"
        if action in ("metrics", "flame_graph", "list_services"):
            return "query"
    if tool == "query_product_analytics":
        if action in (
            "get_settings",
            "list_filter_values",
            "list_funnels",
            "get_funnel",
            "list_pathways",
            "get_pathway",
            "list_heatmaps",
            "get_heatmap",
        ):
            return "setup"
        if action in (
            "list_applications",
            "list_rum_views",
            "list_actions",
            "funnel_conversion",
            "funnel_matching_users",
            "pathway_paths",
            "heatmap_clicks",
            "heatmap_scroll_map",
        ):
            return "query"
    return "unknown"


def role(call: ToolCall) -> Role:
    if not call.name.startswith("mcp__"):
        return "setup"
    tool = call.name.split("__")[-1]
    if call.name.startswith("mcp__coralogix__"):
        return _coralogix_role(tool, call)
    if tool == "execute_sentry_tool":
        inner = call.arguments.get("name")
        tool = inner if isinstance(inner, str) else ""
    if tool in DISCOVERY:
        return "setup"
    return "query" if tool in QUERIES else "unknown"


def first_query(calls: Sequence[ToolCall]) -> ToolCall | Literal["unknown"] | None:
    """The session's first telemetry query: the first call that isn't setup, or "unknown" when
    that call's role can't be told, or None when the session made no such call."""
    for call in calls:
        found = role(call)
        if found == "query":
            return call
        if found == "unknown":
            return "unknown"
    return None
