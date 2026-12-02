import json
import re
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import JsonValue

from observability_mcp_bench.alerts import load_alert_rules
from observability_mcp_bench.answer_keys import Runner
from observability_mcp_bench.parity import check
from observability_mcp_bench.vendors import grafana

RULES = load_alert_rules(Path(__file__).parents[1] / "environment/alerts.yaml")
T0 = datetime(2026, 11, 4, 9, 0, tzinfo=UTC)


def minute(n: int) -> int:
    return int((T0 + timedelta(minutes=n)).timestamp())


def copy_of(spans: dict[int, int], logs: dict[int, int], samples: dict[int, int]) -> Runner:
    tables = {"traces_dedup": spans, "logs_dedup": logs, "metrics_gauge_dedup": samples}

    def run(sql: str) -> list[dict[str, JsonValue]]:
        counts = next(counts for table, counts in tables.items() if table in sql)
        return [{"minute": minute(m), "rows": n} for m, n in counts.items()]

    return run


class Backends:
    """Tempo, Loki and Mimir answering a range query with one point per step from `start` to
    `end`, each stamped at the end of the minute it counts, as all three stamp them."""

    def __init__(
        self, spans: dict[int, int], logs: dict[int, int], samples: dict[int, int]
    ) -> None:
        self.signals = {"metrics": spans, "loki": logs, "prometheus": samples}
        self.sent: dict[str, dict[str, str]] = {}

    def __call__(self, url: str, params: dict[str, str]) -> Any:
        backend = next(name for name in self.signals if f"/{name}/" in url)
        self.sent[backend] = params
        step = int(params["step"])
        stamps = range(int(params["start"]), int(params["end"]) + step, step)
        closing = {
            stamp: self.signals[backend].get(round((stamp - 60 - minute(0)) / 60), 0)
            for stamp in stamps
        }
        if backend == "metrics":
            # Protobuf JSON: int64 as strings, zero values left out.
            samples = [{"timestampMs": str(t * 1000), "value": n} for t, n in closing.items() if n]
            return {"series": [{"labels": [], "samples": samples}]}
        values = [[t, str(n)] for t, n in closing.items() if n]
        return {
            "status": "success",
            "data": {"resultType": "matrix", "result": [{"values": values}]},
        }


def test_parity_counts_each_backends_points_in_the_minute_they_close() -> None:
    spans = {0: 1200, 1: 1180, 2: 1310}
    logs = {0: 400, 1: 420, 2: 390}
    samples = {0: 96, 1: 97, 2: 96}
    copy = copy_of(spans, logs, samples)
    # The minute before the range is in each backend's first point; it must not be compared.
    backends = Backends(
        {-1: 9999, 0: 1200, 1: 1250, 2: 1310},  # spans 6% over the copy in minute 1: within bounds
        {-1: 9999, 0: 400, 1: 420, 2: 450},  # logs 15% over in minute 2: retried or extra
        {-1: 9999, **samples},
    )

    report = check(
        copy,
        grafana.parity_runner(backends),
        "Grafana",
        grafana.PARITY,
        T0,
        T0 + timedelta(minutes=3),
        chunk=grafana.PARITY_CHUNK,
    )

    assert report.compared == {"spans": 3, "logs": 3, "metric": 3}
    assert [(m.minute, m.signal, m.problem, m.vendor_distinct) for m in report.minutes] == [
        (T0 + timedelta(minutes=2), "logs", "extra", None)
    ]
    # Points at each minute boundary. Mimir's windows are shifted 1 ms to make them the copy's
    # [minute, minute + 60s); Loki returns nothing for a point an offset moves off the grid.
    for backend in ("metrics", "loki", "prometheus"):
        sent = backends.sent[backend]
        assert (sent["start"], sent["end"], sent["step"]) == (
            str(minute(0)),
            str(minute(3)),
            "60",
        )
    assert backends.sent["metrics"]["q"] == "{ } | count_over_time()"
    assert "offset" not in backends.sent["loki"]["query"]
    assert (
        '{__name__="container_memory_working_set"}[1m] offset 1ms'
        in (backends.sent["prometheus"]["query"])
    )


def test_parity_reads_the_gauge_by_the_name_mimir_gives_it() -> None:
    backends = Backends({}, {}, {0: 96})
    run = grafana.parity_runner(backends)
    queries = grafana.queries("container_memory_working_set_bytes")

    rows = run(queries.metric("container.memory.working_set", T0, T0 + timedelta(minutes=1)))

    assert rows == [{"minute": minute(0), "rows": 96}]
    assert '{__name__="container_memory_working_set_bytes"}' in backends.sent["prometheus"]["query"]
    with pytest.raises(ValueError, match="not a Prometheus metric name"):
        grafana.queries('x"} or vector(1) #')


def test_parity_refuses_a_partial_tempo_result() -> None:
    def tempo(url: str, params: dict[str, str]) -> Any:
        return {"series": [], "status": "PARTIAL", "message": "response exceeds max series"}

    run = grafana.parity_runner(tempo)
    with pytest.raises(RuntimeError, match="partial result: response exceeds max series"):
        run(grafana.PARITY.spans(T0, T0 + timedelta(minutes=1)))


def test_rules_read_tempo_span_metrics_against_the_benchmark_thresholds() -> None:
    payloads = {rule.id: grafana.rule_payload(rule, RULES.evaluation) for rule in RULES.rules}
    errors, latency = payloads["checkout-error-rate"], payloads["product-catalog-latency"]

    def query(payload: dict[str, Any]) -> str:
        return str(payload["data"][0]["model"]["expr"])

    def threshold(payload: dict[str, Any]) -> Any:
        return payload["data"][2]["model"]["conditions"][0]["evaluator"]

    assert query(errors) == (
        'sum(increase(traces_spanmetrics_calls_total{service="checkout", '
        'span_kind="SPAN_KIND_SERVER", status_code="STATUS_CODE_ERROR"}[300s]))'
    )
    assert threshold(errors) == {"type": "gt", "params": [2]}
    assert query(latency) == (
        "histogram_quantile(0.95, sum by (le) (rate(traces_spanmetrics_latency_bucket"
        '{service="product-catalog", span_kind="SPAN_KIND_SERVER"}[300s]))) * 1000'
    )
    assert threshold(latency) == {"type": "gt", "params": [1000]}
    # A metric rule reads its own gauge in Mimir, under its Prometheus name.
    backlog = payloads["fraud-detection-backlog"]
    assert query(backlog) == (
        'max(max_over_time(kafka_consumer_group_lag_sum{group="fraud-detection"}[300s]))'
    )
    assert threshold(backlog) == {"type": "gt", "params": [1000]}
    assert 'group="accounting"' in query(payloads["accounting-backlog"])
    for payload in payloads.values():
        source, reduce, _ = payload["data"]
        assert source["datasourceUid"] == "mimir" and source["model"]["instant"] is True
        # No requests in the window gives a NaN p95; it counts as 0, not as firing.
        assert reduce["model"]["settings"] == {"mode": "replaceNN", "replaceWithValue": 0}
        assert payload["condition"] == "C" and payload["noDataState"] == "OK"
        assert payload["for"] == "0s"
        assert payload["notification_settings"] == {"receiver": grafana.CONTACT_POINT}
    assert json.dumps(payloads)  # the API takes them as JSON


class FakeGrafana:
    """Grafana's folder and alerting provisioning endpoints, over in-memory state."""

    def __init__(
        self,
        rules: list[dict[str, Any]] | None = None,
        folders: list[dict[str, Any]] | None = None,
        keeps_rules: bool = False,
    ) -> None:
        self.rules = list(rules or [])
        self.folders = list(folders or [])
        self.points: list[dict[str, Any]] = []
        self.keeps_rules = keeps_rules
        self.calls: list[tuple[str, str, Any]] = []

    def __call__(self, method: str, path: str, body: Any) -> Any:
        self.calls.append((method, path, body))
        route, _, query = path.partition("?")
        if route == "/api/v1/provisioning/alert-rules" and method == "GET":
            return [dict(rule) for rule in self.rules]
        if route == "/api/folders":
            if method == "POST":
                self.folders.append(body)
            return list(self.folders)
        if route == "/api/v1/provisioning/contact-points":
            if method == "POST":
                self.points.append({**body, "uid": f"cp-{len(self.points)}"})
                return self.points[-1]
            names = urllib.parse.parse_qs(query).get("name")
            return [p for p in self.points if names is None or p["name"] in names]
        group = re.fullmatch(r"/api/v1/provisioning/folder/([^/]+)/rule-groups/([^/]+)", route)
        if group and method == "PUT":
            folder, title = group.groups()
            assert any(f["uid"] == folder for f in self.folders), "the folder must exist"
            kept = [r for r in self.rules if (r["folderUID"], r["ruleGroup"]) != (folder, title)]
            added = [{**r, "folderUID": folder, "ruleGroup": title} for r in body["rules"]]
            self.rules = kept + added
            return body
        if method == "DELETE" and route.startswith("/api/v1/provisioning/alert-rules/"):
            if not self.keeps_rules:
                self.rules = [r for r in self.rules if r["uid"] != route.rsplit("/", 1)[1]]
            return None
        if method == "DELETE" and route.startswith("/api/v1/provisioning/contact-points/"):
            self.points = [p for p in self.points if p["uid"] != route.rsplit("/", 1)[1]]
            return None
        raise AssertionError(f"unexpected {method} {path}")


def writes(api: FakeGrafana) -> list[tuple[str, str, Any]]:
    return [call for call in api.calls if call[0] != "GET"]


def test_create_writes_one_group_evaluated_every_minute_that_sends_nothing() -> None:
    api = FakeGrafana(
        rules=[{"uid": "x", "title": "Disk full", "folderUID": "ops", "ruleGroup": "g"}]
    )

    created = grafana.GrafanaAlerts(api).create(RULES)

    assert created == {rule.id: rule.id for rule in RULES.rules}
    assert [f["uid"] for f in api.folders] == [grafana.FOLDER]
    (point,) = api.points
    assert point["name"] == grafana.CONTACT_POINT
    assert point["settings"]["url"].startswith("http://127.0.0.1:9/")
    (put,) = [body for method, _, body in api.calls if method == "PUT"]
    assert put["interval"] == 60
    ours = [r for r in api.rules if r["ruleGroup"] == grafana.GROUP]
    assert sorted(r["title"] for r in ours) == sorted(rule.name for rule in RULES.rules)
    assert all(r["notification_settings"]["receiver"] == point["name"] for r in ours)
    # An existing folder and contact point are reused.
    again = FakeGrafana(folders=list(api.folders))
    again.points = list(api.points)
    grafana.GrafanaAlerts(again).create(RULES)
    assert [path for _, path, _ in writes(again)] == [
        f"/api/v1/provisioning/folder/{grafana.FOLDER}/rule-groups/{grafana.GROUP}"
    ]


def test_create_refuses_rules_that_already_exist() -> None:
    api = FakeGrafana(
        rules=[{"uid": "a", "title": "Cart error rate high", "folderUID": "f", "ruleGroup": "g"}]
    )
    with pytest.raises(RuntimeError, match="Cart error rate high"):
        grafana.GrafanaAlerts(api).create(RULES)
    assert not writes(api)


def test_create_refuses_to_replace_a_group_holding_other_rules() -> None:
    other = {
        "uid": "b",
        "title": "Disk full",
        "folderUID": grafana.FOLDER,
        "ruleGroup": grafana.GROUP,
    }
    api = FakeGrafana(rules=[other])
    with pytest.raises(RuntimeError, match="already holds Disk full"):
        grafana.GrafanaAlerts(api).create(RULES)
    assert not writes(api)


def test_delete_removes_our_rules_and_contact_point_and_leaves_others() -> None:
    api = FakeGrafana(
        rules=[{"uid": "x", "title": "Disk full", "folderUID": "ops", "ruleGroup": "g"}]
    )
    alerts = grafana.GrafanaAlerts(api)
    alerts.create(RULES)

    deleted = alerts.delete(RULES)

    assert deleted == sorted(rule.id for rule in RULES.rules)
    assert [r["title"] for r in api.rules] == ["Disk full"]
    assert api.points == []


def test_delete_fails_when_a_rule_is_still_there() -> None:
    api = FakeGrafana(keeps_rules=True)
    alerts = grafana.GrafanaAlerts(api)
    alerts.create(RULES)
    with pytest.raises(RuntimeError, match="still present after delete"):
        alerts.delete(RULES)
    # The contact point stays while a rule may still route to it.
    assert len(api.points) == 1
