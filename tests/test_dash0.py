import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench.alerts import load_alert_rules
from observability_mcp_bench.vendors import dash0

ROOT = Path(__file__).parents[1]
TABLE = """# Query Results (2 rows)

| minute | rows | distinct_rows |
| :- | :- | :- |
| 2026-11-03 04:54 | 1243 | 1240 |
| 2026-11-03 04:55 | 1180 | 1180 |

**Warnings:**
- No limit configured for query, forcing limit of 1000
"""


def test_parity_reads_d0ql_minutes_and_promql_gauge_samples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict[str, Any]] = []

    def mcp_call(url: str, token: str, tool: str, arguments: dict[str, Any]) -> str:
        sent.append(arguments)
        return TABLE

    monkeypatch.setattr(dash0, "_mcp_call", mcp_call)
    minute = datetime(2026, 11, 3, 4, 54, tzinfo=UTC).timestamp()
    matrix = {
        "data": {
            "result": [{"values": [[minute + 59.999, "30"]]}, {"values": [[minute + 59.999, "2"]]}]
        }
    }
    monkeypatch.setattr(dash0, "http_request", lambda base, token, dataset: lambda *a: matrix)
    run = dash0.parity_runner("eu-west-1", "token", "demo-dataset")
    start, end = datetime(2026, 11, 3, 4, 54, tzinfo=UTC), datetime(2026, 11, 3, 4, 56, tzinfo=UTC)
    rows = run(dash0.PARITY.spans(start, end))
    assert [(r["minute"], r["rows"], r["distinct_rows"]) for r in rows] == [
        (int(minute), "1243", "1240"),
        (int(minute) + 60, "1180", "1180"),
    ]
    # D0QL allows neither toStartOfMinute nor parseDateTime64BestEffort.
    assert "toStartOf" not in sent[0]["query"] and "'2026-11-03 04:54:00'" in sent[0]["query"]
    assert sent[0]["dataset"] == "demo-dataset"
    # A sample counts in the minute that ends just after the point.
    gauge = run(dash0.PARITY.metric("container.memory.working_set", start, end))
    assert gauge == [{"minute": int(minute), "rows": 32}]


def test_check_rules_count_dash0_server_spans_against_the_benchmark_thresholds() -> None:
    rules = load_alert_rules(ROOT / "environment/alerts.yaml")
    payloads = {rule.id: dash0.rule_payload(rule, rules.evaluation) for rule in rules.rules}
    errors, latency = payloads["checkout-error-rate"], payloads["product-catalog-latency"]
    assert errors["name"] == "Checkout error rate high" and errors["thresholds"] == {"failed": 2}
    assert 'service_name="checkout", otel_span_kind="SERVER"' in errors["expression"]
    assert 'otel_span_status_code="ERROR"}[300s]' in errors["expression"]
    assert (
        "dash0.spans.duration" in latency["expression"] and latency["thresholds"]["failed"] == 1000
    )
    # A metric rule reads its own gauge: the group's highest lag in the window.
    backlog = payloads["fraud-detection-backlog"]
    assert backlog["expression"] == (
        'max(max_over_time({otel_metric_name="kafka.consumer_group.lag_sum", '
        'group="fraud-detection"}[300s])) > $__threshold'
    )
    assert backlog["thresholds"] == {"failed": 1000}
    assert 'group="accounting"' in payloads["accounting-backlog"]["expression"]
    assert all(p["interval"] == "60s" and p["for"] == "0s" for p in payloads.values())
    assert json.dumps(payloads)  # the API takes them as JSON
