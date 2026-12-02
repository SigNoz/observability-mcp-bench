"""ClickStack OSS (HyperDX v2) as a benchmark vendor: its MCP server, alerts for the benchmark's
alert rules, and the per-minute counts the parity check compares with our copy.

ClickStack stores telemetry in its own ClickHouse with the OpenTelemetry exporter's schema
(`default.otel_traces`, `otel_logs`, `otel_metrics_*`), so parity reads it as it reads the copy,
without dedup views: distinct counts expose anything stored twice."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from ..alerts import AlertRule, AlertRules, MetricRule
from ..parity import Queries, between

# The API's own endpoint. 2.46.0's app proxy at 18080/api/mcp answers every second request
# with an empty 400.
MCP_URL = "http://127.0.0.1:18001/mcp"
API_URL = "http://127.0.0.1:18001"
CLICKHOUSE_COMMAND = "docker exec -i bench-copy-clickstack-1 clickhouse-client"
# Tools that create, change or delete sources, dashboards, saved searches, alerts or webhooks
# (each declares readOnlyHint false); sessions get only the read tools.
WRITE_TOOLS = (
    "clickstack_save_source",
    "clickstack_delete_source",
    "clickstack_save_webhook",
    "clickstack_delete_webhook",
    "clickstack_save_alert",
    "clickstack_save_dashboard",
    "clickstack_patch_dashboard",
    "clickstack_delete_dashboard",
    "clickstack_save_saved_search",
)
# Agents list webhooks (`clickstack_get_webhook`) and read alert errors that quote the webhook's
# name, so neither its name nor its URL may name the benchmark.
WEBHOOK = "no-delivery"

Request = Callable[[str, str, Any], Any]


def http_request(base: str, key: str) -> Request:
    """Calls to ClickStack's external API (`/api/v2`) with a personal API access key."""

    def request(method: str, path: str, body: Any) -> Any:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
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


PARITY = Queries(
    spans=lambda start, end: (
        "SELECT toUnixTimestamp(toStartOfMinute(Timestamp)) AS minute, count() AS rows, "
        "uniqExact(TraceId, SpanId) AS distinct_rows FROM default.otel_traces "
        f"WHERE {between('Timestamp', start, end)} GROUP BY minute"
    ),
    logs=lambda start, end: (
        "SELECT toUnixTimestamp(toStartOfMinute(Timestamp)) AS minute, count() AS rows "
        f"FROM default.otel_logs WHERE {between('Timestamp', start, end)} GROUP BY minute"
    ),
    metric=lambda name, start, end: (
        "SELECT toUnixTimestamp(toStartOfMinute(TimeUnix)) AS minute, count() AS rows, "
        "uniqExact(ResourceAttributes, Attributes, TimeUnix) AS distinct_rows "
        f"FROM default.otel_metrics_gauge WHERE MetricName = '{name}' AND "
        f"{between('TimeUnix', start, end)} GROUP BY minute"
    ),
)


def rule_payload(
    rule: AlertRule | MetricRule, window_minutes: int, source: str, webhook: str
) -> dict[str, Any]:
    """An inline alert over `source`: the trace source for a span rule, the metric source for a
    metric rule. ClickStack evaluates fixed windows of `interval`, not a window sliding every
    minute; there is no notification beyond a webhook that can't deliver."""
    select: dict[str, Any]
    if isinstance(rule, MetricRule):
        select = {
            "aggFn": "max",
            "metricType": "gauge",
            "metricName": rule.metric,
            "valueExpression": "Value",
            "where": " AND ".join(
                f"Attributes['{key}'] = '{value}'" for key, value in rule.attributes.items()
            ),
            "whereLanguage": "sql",
        }
    else:
        where = f"ServiceName = '{rule.service}' AND SpanKind = '{rule.span_kind.capitalize()}'"
        if rule.measure == "error_count":
            select = {
                "aggFn": "count",
                "where": f"{where} AND StatusCode = 'Error'",
                "whereLanguage": "sql",
            }
        else:
            # In milliseconds, so the threshold reads as the rule's.
            select = {
                "aggFn": "quantile",
                "level": 0.95,
                "valueExpression": "Duration / 1e6",
                "where": where,
                "whereLanguage": "sql",
            }
    return {
        "source": "inline",
        "name": rule.name,
        "displayName": rule.name,
        "chartConfig": {"displayType": "line", "sourceId": source, "select": [select]},
        "threshold": rule.above,
        "thresholdType": "above",
        "interval": f"{window_minutes}m",
        "channels": [{"type": "webhook", "webhookId": webhook}],
    }


class ClickStackAlerts:
    def __init__(self, request: Request) -> None:
        self.request = request

    def existing(self) -> list[dict[str, Any]]:
        return list(self.request("GET", "/api/v2/alerts?limit=1000", None)["data"])

    def _webhook(self) -> str:
        for hook in self.request("GET", "/api/v2/webhooks", None)["data"]:
            if hook.get("name") == WEBHOOK:
                return str(hook["id"])
        # Only localhost is allowed (WEBHOOK_HOSTNAME_ALLOWLIST), and nothing listens on port 9.
        created = self.request(
            "POST",
            "/api/v2/webhooks",
            {"name": WEBHOOK, "service": "generic", "url": f"http://localhost:9/{WEBHOOK}"},
        )
        return str(created["data"]["id"])

    def create(self, rules: AlertRules) -> dict[str, str]:
        """Create every rule; refuses when one of the same name exists. Returns alert IDs."""
        names = {rule.name for rule in rules.rules}
        clash = sorted(names & {alert.get("name") for alert in self.existing()})
        if clash:
            raise RuntimeError(f"rules already exist: {', '.join(clash)}; delete them first")
        sources = self.request("GET", "/api/v2/sources", None)["data"]
        by_kind = {str(s.get("kind")): str(s["id"]) for s in sources}
        webhook = self._webhook()
        window = rules.evaluation.window_seconds // 60
        created = {}
        for rule in rules.rules:
            source = by_kind["metric" if isinstance(rule, MetricRule) else "trace"]
            reply = self.request(
                "POST", "/api/v2/alerts", rule_payload(rule, window, source, webhook)
            )
            created[rule.id] = str(reply["data"]["id"])
        return created

    def delete(self, rules: AlertRules) -> list[str]:
        """Delete every alert named like one of ours, then the webhook, and confirm none is left."""
        names = {rule.name for rule in rules.rules}
        ours = [alert for alert in self.existing() if alert.get("name") in names]
        for alert in ours:
            self.request("DELETE", f"/api/v2/alerts/{alert['id']}", None)
        left = sorted(alert["name"] for alert in self.existing() if alert.get("name") in names)
        if left:
            raise RuntimeError(f"rules still present after delete: {', '.join(left)}")
        for hook in self.request("GET", "/api/v2/webhooks", None)["data"]:
            if hook.get("name") == WEBHOOK:
                self.request("DELETE", f"/api/v2/webhooks/{hook['id']}", None)
        return sorted(str(alert["id"]) for alert in ours)
