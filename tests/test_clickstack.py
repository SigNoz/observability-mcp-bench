import json
import re
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench.alerts import load_alert_rules
from observability_mcp_bench.vendors import clickstack

RULES = load_alert_rules(Path(__file__).parents[1] / "environment/alerts.yaml")


def fake_api(existing: list[dict[str, Any]]) -> tuple[list[tuple[str, str, Any]], Any]:
    calls: list[tuple[str, str, Any]] = []

    def request(method: str, path: str, body: Any) -> Any:
        calls.append((method, path, body))
        if path.startswith("/api/v2/alerts?"):
            return {"data": existing}
        if path == "/api/v2/sources":
            kinds = {"logs-1": "log", "traces-1": "trace", "metrics-1": "metric"}
            return {"data": [{"id": id, "kind": kind} for id, kind in kinds.items()]}
        if path == "/api/v2/webhooks":
            return {"data": [] if method == "GET" else {"id": "hook-1"}}
        return {"data": {"id": f"alert-{len(calls)}"}}

    return calls, request


def test_alerts_count_server_spans_over_the_rules_window_with_a_webhook_that_cannot_deliver() -> (
    None
):
    calls, request = fake_api([])
    created = clickstack.ClickStackAlerts(request).create(RULES)
    assert set(created) == {rule.id for rule in RULES.rules}
    hook = next(body for method, path, body in calls if method == "POST" and "webhooks" in path)
    assert hook["url"].startswith("http://localhost:")
    alerts = {body["name"]: body for method, path, body in calls if path == "/api/v2/alerts"}
    errors, latency = alerts["Checkout error rate high"], alerts["Product catalog latency high"]
    assert errors["interval"] == "5m" and errors["threshold"] == 2
    assert errors["chartConfig"]["sourceId"] == "traces-1"
    where = errors["chartConfig"]["select"][0]["where"]
    assert "ServiceName = 'checkout' AND SpanKind = 'Server' AND StatusCode = 'Error'" == where
    # The p95 is in milliseconds, so the threshold reads as the rule's 1000 ms.
    assert latency["chartConfig"]["select"][0]["valueExpression"] == "Duration / 1e6"
    assert latency["threshold"] == 1000
    # A metric rule reads the metric source: the group's highest lag in the window.
    backlog = alerts["Fraud detection backlog high"]
    assert backlog["chartConfig"]["sourceId"] == "metrics-1" and backlog["threshold"] == 1000
    assert backlog["chartConfig"]["select"] == [
        {
            "aggFn": "max",
            "metricType": "gauge",
            "metricName": "kafka.consumer_group.lag_sum",
            "valueExpression": "Value",
            "where": "Attributes['group'] = 'fraud-detection'",
            "whereLanguage": "sql",
        }
    ]
    assert all(
        a["channels"] == [{"type": "webhook", "webhookId": "hook-1"}] for a in alerts.values()
    )


def test_alerts_refuse_rules_that_already_exist() -> None:
    calls, request = fake_api([{"id": "a", "name": "Cart error rate high"}])
    with pytest.raises(RuntimeError, match="Cart error rate high"):
        clickstack.ClickStackAlerts(request).create(RULES)
    assert not [c for c in calls if c[0] == "POST"]


def test_nothing_agents_read_in_the_alerts_or_webhook_names_the_benchmark() -> None:
    # Agents list webhooks and read alert errors that quote the webhook's name.
    calls, request = fake_api([])
    clickstack.ClickStackAlerts(request).create(RULES)
    written = [body for method, _, body in calls if method == "POST"]
    assert written
    for body in written:
        assert not re.search(r"\bomb\b|bench|harness", json.dumps(body), re.IGNORECASE), body
