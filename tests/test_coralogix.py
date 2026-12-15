from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
import yaml
from pydantic import ValidationError

from observability_mcp_bench import parity
from observability_mcp_bench.alerts import load_alert_rules
from observability_mcp_bench.config import BenchmarkConfig, HTTPConnection
from observability_mcp_bench.harness import prepare_session
from observability_mcp_bench.vendors import coralogix as cx

RUN = Path("runs/coralogix-archive-2026-12-13")
START = datetime(2026, 12, 13, 5, 25, tzinfo=UTC)
END = START + timedelta(minutes=2)


def test_read_only_header_is_public_and_only_the_read_key_reaches_claude(tmp_path: Path) -> None:
    config = BenchmarkConfig.model_validate(yaml.safe_load((RUN / "config.yaml").read_text()))
    expected = (RUN / "expected-tools.txt").read_text().splitlines()
    for variant in ("haiku", "sonnet"):
        v = config.resolve(variant)
        assert v.harness and v.harness.connection == cx.connection()
        assert v.harness.allowed_tools == expected
        assert len(expected) == len(set(expected)) == 66
        assert all(not name.startswith(("manage_", "olly_")) for name in expected)
        session = tmp_path / variant
        session.mkdir()
        prepared = prepare_session(
            v,
            session,
            str(uuid4()),
            source_environment={
                "CLAUDE_CODE_OAUTH_TOKEN": "oauth-fixture",
                cx.READ: "read-fixture",
                cx.SETUP: "setup-fixture",
                "CORALOGIX_SEND_KEY": "ingest-fixture",
            },
        )
        settings = json.loads((session / "mcp.json").read_text())["mcpServers"]["coralogix"]
        assert settings["headers"] == {
            "Authorization": "Bearer ${CORALOGIX_READ_KEY}",
            "mcp-read-only": "true",
        }
        assert prepared.environment[cx.READ] == "read-fixture"
        assert {"true", "setup-fixture", "ingest-fixture"}.isdisjoint(prepared.environment.values())
        assert "mcp__coralogix__*" not in " ".join(prepared.command)
        assert "mcp__coralogix__query_dataprime" in " ".join(prepared.command)
    for headers in ({"Authorization": "true"}, {"mcp-read-only": {"variable": "NOT_A_KEY"}}):
        with pytest.raises(ValidationError):
            HTTPConnection.model_validate({"url": cx.MCP, "headers": headers})


def test_read_and_setup_endpoints_are_disjoint() -> None:
    with pytest.raises(ValueError, match="scope"):
        cx.http_request("read")("DELETE", cx.ALERTS + "/abc", None)
    with pytest.raises(ValueError, match="scope"):
        cx.http_request("setup", setup=True)("POST", cx.DATAPRIME, {})
    with pytest.raises(ValueError, match="scope"):
        cx.http_request("read")("GET", "https://example.invalid", None)


def test_archive_counts_and_half_open_metric_samples_match_both_minutes() -> None:
    def request(method: str, path: str, body: Any) -> Any:
        if method == "POST":
            assert path == cx.DATAPRIME
            assert body["metadata"]["tier"] == "TIER_ARCHIVE"
            assert body["metadata"]["startDate"] == "2026-12-13T05:25:00Z"
            assert body["metadata"]["endDate"] == "2026-12-13T05:27:00Z"
            assert body["query"].startswith("source spans |")
            assert "$l.applicationname == 'otel-prod'" in body["query"]
            assert "traceID, spanID" in body["query"]
            return [
                {"queryId": {}},
                *[
                    {
                        "result": {
                            "results": [
                                {
                                    "userData": json.dumps(
                                        {
                                            "minute": stamp * 10**9,
                                            "rows": rows,
                                            "distinct_rows": unique,
                                        }
                                    )
                                }
                            ]
                        }
                    }
                    for stamp, rows, unique in [(1797139500, 663, 663), (1797139560, 553, 495)]
                ],
                {"statistics": {"status": "COMPLETED", "outputRowCount": "2"}},
            ]
        params = parse_qs(urlsplit(path).query)
        assert params["start"] == ["1797139560"] and params["end"] == ["1797139620"]
        assert "container_memory_working_set_By" in params["query"][0]
        assert "[1m] offset 1ms" in params["query"][0]
        return {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [{"values": [[1797139560, "91"], [1797139620, "96"]]}],
            },
        }

    read = cx.parity_runner(request)
    assert read(cx.PARITY.spans(START, END)) == [
        {"minute": 1797139500, "rows": 663, "distinct_rows": 663},
        {"minute": 1797139560, "rows": 553, "distinct_rows": 495},
    ]
    assert read(cx.PARITY.metric(parity.METRIC, START, END)) == [
        {"minute": 1797139500, "rows": 91},
        {"minute": 1797139560, "rows": 96},
    ]


def test_parity_uses_the_exported_unit_and_refuses_unmapped_gauges() -> None:
    def request(method: str, path: str, body: Any) -> Any:
        query = parse_qs(urlsplit(path).query)["query"][0]
        assert '__name__="kafka_consumer_group_lag_sum_1"' in query
        return {
            "status": "success",
            "data": {"resultType": "matrix", "result": [{"values": [[1797139560, "8"]]}]},
        }

    read = cx.parity_runner(request)
    assert read(cx.PARITY.metric("kafka.consumer_group.lag_sum", START, END)) == [
        {"minute": 1797139500, "rows": 8}
    ]
    with pytest.raises(ValueError, match="unknown Coralogix gauge"):
        read(cx.PARITY.metric("unknown.gauge", START, END))


def test_archive_parity_preserves_repeats_and_counts_distinct_pairs_across_chunks() -> None:
    windows = []

    def archive(method: str, path: str, body: Any) -> Any:
        meta = body["metadata"]
        windows.append((meta["startDate"], meta["endDate"]))
        minute = int(datetime.fromisoformat(meta["startDate"]).timestamp())
        row = {"minute": minute * 10**9, "rows": 1052, "distinct_rows": 949}
        return [
            {"result": {"results": [{"userData": json.dumps(row)}]}},
            {"statistics": {"status": "COMPLETED", "outputRowCount": "1"}},
        ]

    end = START + timedelta(minutes=16)
    rows = cx.parity_runner(archive)(cx.PARITY.spans(START, end))
    assert windows == [
        ("2026-12-13T05:25:00Z", "2026-12-13T05:40:00Z"),
        ("2026-12-13T05:40:00Z", "2026-12-13T05:41:00Z"),
    ]
    assert len(rows) == 2 and all(r["rows"] == 1052 and r["distinct_rows"] == 949 for r in rows)
    damaged = parity.compare(
        "spans", {START: (949, None)}, {START: (1052, 949)}, parity.Tolerance()
    )
    assert [m.problem for m in damaged] == ["duplicated"]


@pytest.mark.parametrize(
    "events",
    [
        [],
        [{"error": {"message": "forbidden"}}],
        [{"warning": {}}],
        [{"statistics": {"status": "PARTIAL", "outputRowCount": "0"}}],
        [{"statistics": {"status": "COMPLETED", "outputRowCount": "1"}}],
        [
            {
                "statistics": {
                    "status": "COMPLETED",
                    "outputRowCount": "0",
                    "storage": {"objectStore": {"limits": {"scan": {"reached": True}}}},
                }
            }
        ],
    ],
)
def test_bad_archive_response_is_not_a_zero_count(events: list[dict[str, Any]]) -> None:
    with pytest.raises(ValueError):
        cx.parity_runner(lambda *_: events)(cx.PARITY.logs(START, END))


def test_alert_thresholds_and_silent_round_trip() -> None:
    rules = load_alert_rules(Path("environment/alerts.yaml"))
    expressions = {r.id: cx.rule_expression(r, rules.evaluation) for r in rules.rules}
    assert 'span_kind="SPAN_KIND_SERVER"' in expressions["checkout-error-rate"]
    assert 'status_code="STATUS_CODE_ERROR"' in expressions["cart-error-rate"]
    assert "duration_ms_bucket" in expressions["product-catalog-latency"]
    for group in ("fraud-detection", "accounting"):
        assert expressions[group + "-backlog"] == (
            'max(max_over_time(kafka_consumer_group_lag_sum_1{group="' + group + '"}[300s]))'
        )
    for rule in rules.rules:
        payload = cx.rule_payload(rule, rules.evaluation)
        props = payload["alertDefProperties"]
        assert props["notificationGroup"] == {}
        assert props["metricThreshold"]["rules"][0]["condition"]["threshold"] == rule.above
        cx.check_rule(payload, payload)
        props["notificationGroup"] = {"destinations": [{"id": "outbound"}]}
        with pytest.raises(ValueError, match="routing"):
            cx.check_rule(payload, payload)


def test_partial_setup_preserves_ids_and_cleanup_leaves_other_alerts(tmp_path: Path) -> None:
    rules = load_alert_rules(Path("environment/alerts.yaml"))
    existing: dict[str, Any] = {}
    routers = ["unexpected"]

    def request(method: str, path: str, body: Any) -> Any:
        if path == cx.ROUTERS:
            return {"routers": routers}
        if method == "POST":
            if existing:
                raise OSError("connection lost")
            uid = str(uuid4())
            existing[uid] = {"id": uid, **body}
            return {"alertDef": existing[uid]}
        if path == cx.ALERTS:
            return {
                "alertDefs": list(existing.values()),
                "pagination": {"totalSize": len(existing)},
            }
        uid = path.split("/")[-1]
        if method == "DELETE":
            del existing[uid]
            return {}
        return {"alertDef": existing[uid]}

    alerts = cx.CoralogixAlerts(request, tmp_path / "ids.jsonl")
    with pytest.raises(ValueError, match="routers"):
        alerts.create(rules)
    assert not existing
    routers.clear()
    with pytest.raises(OSError):
        alerts.create(rules)
    owned = list(existing)
    other = str(uuid4())
    existing[other] = {"id": other, "alertDefProperties": {"name": rules.rules[0].name}}
    assert alerts.delete(rules) == owned
    assert list(existing) == [other]
    assert not alerts.delete(rules)


def test_read_event_history_uses_opaque_pages_and_rejects_partial_responses() -> None:
    seen = []

    def request(method: str, path: str, body: Any) -> Any:
        assert method == "GET" and urlsplit(path).path == cx.EVENTS
        params = parse_qs(urlsplit(path).query)
        assert params["filter.timestamp.from"] == ["2026-12-13T05:25:00Z"]
        seen.append(params.get("pagination.page_token"))
        if len(seen) == 1:
            return {
                "events": [{"id": "a"}, {"id": "b"}],
                "pagination": {"totalSize": 2, "nextPageToken": "/a&b"},
            }
        return {"events": [{"id": "c"}], "pagination": {"totalSize": 1}}

    assert cx.alert_events(request, START, END) == [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    assert seen == [None, ["/a&b"]]
    assert cx.alert_events(lambda *_: {"events": []}, START, END) == []
    for metadata in (
        {"totalSize": "2"},
        {"totalSize": 2, "nextPageToken": "partial"},
        {"nextPageToken": "repeated"},
    ):
        with pytest.raises(ValueError, match="incomplete"):
            cx.alert_events(
                lambda *_, page=metadata: {"events": [{}], "pagination": page}, START, END
            )


@pytest.mark.parametrize(
    ("tool", "reply", "empty"),
    [
        ("query_dataprime", {"records": [], "dataprime_warnings": []}, True),
        ("query_dataprime", {"records": "[1]{rows}:\n  0"}, False),
        ("query_dataprime", {"records": [{"message": "no data"}]}, False),
        ("query_dataprime", {"records": [{"error": "unsuccessful"}]}, False),
        ("query_service_catalog", {"rows": [], "columns": [{"id": "rate"}]}, True),
        ("query_service_catalog", [{"name": "checkout"}], False),
        ("query_promql_instant", "Result Type: vector\nNumber of results: 0\n", True),
        ("query_promql_range", "Result Type: matrix\nNumber of results: 10", False),
        ("fetch_doc", {"records": []}, False),
    ],
)
def test_v2_nested_results_do_not_count_empty_rows_as_data(
    tool: str, reply: Any, empty: bool
) -> None:
    from observability_mcp_bench.contracts import CallClassification as Outcome
    from observability_mcp_bench.harness.classification import CallEvidence, classify_call

    raw = json.dumps({"result": reply if isinstance(reply, str) else json.dumps(reply)})
    call = CallEvidence(f"mcp__coralogix__{tool}", {}, raw, raw)
    result = classify_call(call, cx.classify)
    assert result.outcome == (Outcome.ACCEPTED_EMPTY if empty else Outcome.ACCEPTED_WITH_DATA)
    other = CallEvidence(f"mcp__other__{tool}", {}, raw, raw)
    assert classify_call(other, cx.classify).outcome == Outcome.ACCEPTED_WITH_DATA
    failed = CallEvidence(call.name, {}, raw, raw, is_error=True)
    assert classify_call(failed, cx.classify).outcome == Outcome.REJECTED


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("unsuccessful", "rejected"),
        ({"code": 429, "message": "try later"}, "infrastructure"),
        ({"code": 503, "message": "unavailable"}, "server error"),
    ],
)
def test_nested_query_error_is_not_data(error: Any, expected: str) -> None:
    from observability_mcp_bench.harness.classification import CallEvidence, classify_call

    inner = {"records": [{"message": "timeout"}], "error": error}
    raw = json.dumps({"result": json.dumps(inner)})
    call = CallEvidence("mcp__coralogix__query_dataprime", {}, raw, raw)
    assert classify_call(call, cx.classify).outcome == expected


@pytest.mark.parametrize("signal", ["logs", "spans"])
def test_archive_reads_never_fall_back_to_frequent_search(signal: str) -> None:
    calls = []

    def empty(method: str, path: str, body: Any) -> Any:
        calls.append((body["query"], body["metadata"]["tier"]))
        return [{"statistics": {"status": "COMPLETED", "outputRowCount": "0"}}]

    read = cx.parity_runner(empty)
    assert read(getattr(cx.PARITY, signal)(START, END)) == []
    assert len(calls) == 1 and calls[0][1] == "TIER_ARCHIVE"
    assert calls[0][0].startswith(f"source {signal} |")
    assert "frequentsearch" not in calls[0][0]


def test_region_switch_only_changes_the_pinned_origin() -> None:
    assert cx.connection("eu1").url == "https://api.eu1.coralogix.com/mgmt/api/v1/mcp"
    assert cx.connection("eu1").model_copy(update={"url": cx.MCP}) == cx.connection("eu2")
    for region in ("", "ap1.example.org/", "eu1@localhost", "https://api.eu1.coralogix.com"):
        with pytest.raises(ValueError, match="region"):
            cx.http_request("fixture", region=region)
        with pytest.raises(ValueError, match="region"):
            cx.connection(region)


def test_saved_coralogix_selection_follows_both_parity_reports() -> None:
    from observability_mcp_bench.actuator import scripted_values
    from observability_mcp_bench.answer_keys import RunAnswerKeys
    from observability_mcp_bench.cli import render_for_run
    from observability_mcp_bench.questions import load_question
    from observability_mcp_bench.schedule import Schedule

    def read_keys(folder: Path, name: str = "keys.json") -> RunAnswerKeys:
        return RunAnswerKeys.model_validate_json((folder / name).read_text())

    def replay(workload: Path, evidence: Path) -> RunAnswerKeys:
        raw = read_keys(evidence, "keys-unchecked.json")
        schedule = Schedule.model_validate_json((workload / "schedule.json").read_text())
        report = parity.ParityReport.model_validate_json((workload / "parity.json").read_text())
        log = workload / "actuator.jsonl"
        values = scripted_values(log)
        windows, signals = {}, {}
        for key in raw.keys:
            question = load_question(Path("questions/public") / f"{key.question_id}.yaml")
            rendered = render_for_run(question, schedule, log, values)
            windows[question.id] = list(rendered.windows.values())
            signals[question.id] = parity.signals_read(question)
        result = parity.exclude_damaged(raw, windows, signals, report)
        assert result == read_keys(evidence)
        return result

    retry = RUN / "corrections-2026-12-14"
    original = replay(RUN, retry / "before")
    repeated = replay(retry, retry)
    current = read_keys(RUN)
    recovered = {key.question_id for key in repeated.keys}
    assert recovered.isdisjoint(repeated.excluded)
    assert recovered | repeated.excluded.keys() == original.excluded.keys()
    assert current.excluded.keys() == repeated.excluded.keys()
    assert sorted(original.keys + repeated.keys, key=lambda key: key.question_id) == current.keys

    # Select both models and all three attempts together, independently of the grades.
    for variant in ("haiku", "sonnet"):
        for key in current.keys:
            folder = RUN / "sessions" / variant
            for attempt in (1, 2, 3):
                session = json.loads((folder / f"{key.question_id}-{attempt}.json").read_text())
                assert session["question_id"] == key.question_id
                assert session["variant_id"] == variant
                date = "2026-12-14" if key.question_id in recovered else "2026-12-13"
                assert session["started_at"].startswith(date)
