#!/usr/bin/env python3
"""Exercise the local profile's real OTLP -> exporter -> SQL contract. Stdlib only."""
import copy
import json
import re
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMPOSE = ["docker", "compose", "-f", str(ROOT / "compose.yaml")]


def sql(query):
    result = subprocess.run(
        COMPOSE + ["exec", "-T", "clickhouse", "clickhouse-client", "--query", query],
        check=True, capture_output=True, text=True,
    )
    return result.stdout.strip()


def post(signal, payload):
    request = urllib.request.Request(
        f"http://127.0.0.1:14318/v1/{signal}",
        data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        body = json.load(response)
        if body.get("partialSuccess"):
            raise AssertionError(body)


def attrs(**values):
    return [{"key": key, "value": {"stringValue": value}} for key, value in values.items()]


def wait_for(check, description):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.5)
    raise AssertionError(description)


def main():
    # Use a fresh disposable profile; do not mix smoke records with benchmark data.
    if sql("SELECT count() FROM otel.otel_traces") != "0":
        raise RuntimeError("Smoke check needs a fresh, empty local profile")
    timestamp = time.time_ns() // 1_000_000_000 * 1_000_000_000 + 100
    resource = {"attributes": attrs(**{
        "service.name": "checkout", "feature_flag.key": "internal",
        "demo.synthetic_request": "true", "user_agent.synthetic.type": "test",
        "harness.case": "private", "deployment.environment.name": "demo",
    })}
    scope = {"name": "smoke", "attributes": attrs(**{"feature_flag.scope": "internal"})}
    span = {
        "traceId": "a" * 32, "spanId": "b" * 16, "name": "checkout", "kind": 2,
        "startTimeUnixNano": str(timestamp), "endTimeUnixNano": str(timestamp + 1000),
        "attributes": attrs(**{"feature_flag.variant": "on", "feature_flag_variant": "on", "demo.feature_flag.cache": "true", "demo.synthetic_request": "true", "http.request.method": "GET"}),
        "events": [
            {"timeUnixNano": str(timestamp), "name": "feature_flag.evaluation"},
            {"timeUnixNano": str(timestamp), "name": "feature_flag"},
            {"timeUnixNano": str(timestamp), "name": "exception", "attributes": attrs(**{"feature_flag.event": "internal", "exception.message": "timeout"})},
        ],
    }
    # A client asking flagd for a flag over HTTP names the flag in its URL; cleanup drops the span.
    ofrep = {"traceId": "a" * 32, "spanId": "c" * 16, "parentSpanId": "b" * 16, "name": "POST", "kind": 3,
             "startTimeUnixNano": str(timestamp), "endTimeUnixNano": str(timestamp + 500),
             "attributes": attrs(**{"http.url": "http://flagd:8016/ofrep/v1/evaluate/flags/internal"})}
    traces = {"resourceSpans": [{"resource": resource, "scopeSpans": [{"scope": scope, "spans": [span, ofrep]}]}]}
    log = {"timeUnixNano": str(timestamp), "severityNumber": 9, "severityText": "INFO",
           "body": {"stringValue": "checkout completed"},
           "attributes": attrs(**{"feature_flag.log": "internal", "feature_flag_provider_name": "flagd", "user_agent.synthetic.type": "test", "first": "one", "second": "two"})}
    # Shipping logs each flag evaluation with underscore keys; cleanup drops the whole record.
    evaluation = {"timeUnixNano": str(timestamp), "severityNumber": 9, "severityText": "INFO",
                  "body": {"stringValue": "shipping.feature_flag.evaluated"},
                  "attributes": attrs(**{"feature_flag_key": "internal", "feature_flag_variant": "off"})}
    logs = {"resourceLogs": [{"resource": resource, "scopeLogs": [{"scope": scope, "logRecords": [log, evaluation]}]}]}
    points = [{"startTimeUnixNano": str(timestamp - 1), "timeUnixNano": str(timestamp + n),
               "attributes": attrs(**{"route": "/checkout", "feature_flag.point": "internal"})} for n in [0, 500]]
    metrics = []
    types = {
        "gauge": {"asDouble": 2.0}, "sum": {"asDouble": 3.0},
        "histogram": {"count": "2", "sum": 3.0, "bucketCounts": ["1", "1"], "explicitBounds": [1.5]},
        "exponentialHistogram": {"count": "2", "sum": 3.0, "scale": 0, "zeroCount": "0", "positive": {"offset": 0, "bucketCounts": ["2"]}},
        "summary": {"count": "2", "sum": 3.0, "quantileValues": [{"quantile": 0.5, "value": 1.5}]},
    }
    for kind, values in types.items():
        data = {"dataPoints": [dict(copy.deepcopy(point), **values) for point in points]}
        if kind in ["sum", "histogram", "exponentialHistogram"]:
            data["aggregationTemporality"] = 2
        if kind == "sum":
            data["isMonotonic"] = True
        metrics.append({"name": "smoke." + kind, kind: data})
    metric_data = {"resourceMetrics": [{"resource": resource, "scopeMetrics": [{"scope": scope, "metrics": metrics}]}]}
    for signal, payload in [("traces", traces), ("logs", logs), ("metrics", metric_data)]:
        post(signal, payload)
        reordered = copy.deepcopy(payload)
        resource_key = {"traces": "resourceSpans", "logs": "resourceLogs", "metrics": "resourceMetrics"}[signal]
        reordered[resource_key][0]["resource"]["attributes"].reverse()
        if signal == "logs":
            reordered[resource_key][0]["scopeLogs"][0]["logRecords"][0]["attributes"].reverse()
        post(signal, reordered)
        flagd = copy.deepcopy(payload)
        flagd[resource_key][0]["resource"] = {"attributes": attrs(**{"service.name": "flagd"})}
        post(signal, flagd)
        # Pod-log/cluster telemetry can identify flagd without service.name.
        flagd_pod = copy.deepcopy(payload)
        flagd_pod[resource_key][0]["resource"] = {"attributes": attrs(**{"k8s.pod.name": "flagd-123", "k8s.container.name": "init-config"})}
        post(signal, flagd_pod)
        if signal == "metrics":
            flagd_points = copy.deepcopy(payload)
            for metric in flagd_points[resource_key][0]["scopeMetrics"][0]["metrics"]:
                data = next(value for key, value in metric.items() if key != "name")
                for point in data["dataPoints"]:
                    point["attributes"].extend(attrs(**{"k8s.container.name": "flagd"}))
            post(signal, flagd_points)
    wait_for(lambda: sql("SELECT count() FROM otel.otel_metrics_summary") == "4", "export queue did not drain")
    for raw, view, expected in [("otel_traces", "traces_dedup", 1), ("otel_logs", "logs_dedup", 1)] + [
        ("otel_metrics_" + kind, "metrics_" + kind + "_dedup", 2)
        for kind in ["gauge", "sum", "histogram", "exp_histogram", "summary"]
    ]:
        actual = int(sql(f"SELECT count() FROM otel.{view}"))
        receipts = int(sql(f"SELECT count() FROM otel.{raw}"))
        assert (receipts, actual) == (expected * 2, expected), (raw, receipts, actual)
        print(f"{raw}: {receipts} receipts -> {actual} distinct records")
    assert sql("SELECT arrayStringConcat(`Events.Name`, ',') FROM otel.traces_dedup") == "exception"
    for table in ["otel_traces", "otel_logs", "otel_metrics_gauge"]:
        assert sql(f"SELECT countIf(ResourceAttributes['deployment.environment.name'] != 'production' OR ResourceAttributes['deployment.environment'] != 'production') FROM otel.{table}") == "0"
    assert sql("SELECT uniqExact(TimeUnix) FROM otel.metrics_gauge_dedup") == "2", "nanosecond timestamps lost"
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=ROOT) as directory:
        dest = Path(directory) / "archive.jsonl"
        wait_for(lambda: subprocess.run(COMPOSE + ["cp", "collector:/archive/telemetry.jsonl", str(dest)], capture_output=True).returncode == 0 and dest.stat().st_size > 0, "archive not flushed")
        data = [json.loads(line) for line in dest.read_text().splitlines()]
        assert {key for batch in data for key in batch} == {"resourceSpans", "resourceLogs", "resourceMetrics"}
        def scan(value):
            if isinstance(value, dict):
                key = value.get("key", "")
                assert not re.search(r"(^|[.])feature_flag[._]", key) and not key.startswith(("benchmark.", "harness.")), value
                assert key not in ["demo.synthetic_request", "user_agent.synthetic.type"], value
                assert value.get("name") not in ["feature_flag.evaluation", "feature_flag"], value
                if key == "service.name":
                    assert value["value"].get("stringValue") != "flagd"
                for child in value.values():
                    scan(child)
            elif isinstance(value, list):
                for child in value:
                    scan(child)
        scan(data)
    with urllib.request.urlopen("http://127.0.0.1:18888/metrics", timeout=5) as response:
        telemetry = response.read().decode()
    for line in telemetry.splitlines():
        if line.startswith("otelcol_") and any(word in line for word in ["receiver_refused", "exporter_enqueue_failed", "exporter_send_failed"]):
            value = float(line.split()[-1])
            assert value == 0, line
    print("PASS: event/attribute cleanup, flagd removal, normalization, nanosecond metric keys, archive, zero loss counters")


if __name__ == "__main__":
    main()
