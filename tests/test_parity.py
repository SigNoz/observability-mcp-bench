from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import JsonValue

from observability_mcp_bench.answer_keys import AnswerKeys, RunAnswerKeys, Runner
from observability_mcp_bench.contracts import AbsoluteWindow, Question
from observability_mcp_bench.parity import (
    DamagedMinute,
    ParityReport,
    Signal,
    check,
    exclude_damaged,
    periods,
    signals_read,
)
from observability_mcp_bench.vendors.signoz import PARITY

T0 = datetime(2026, 10, 31, 4, 0, tzinfo=UTC)
TRACES_AND_LOGS: frozenset[Signal] = frozenset({"spans", "logs"})


def at(minute: int) -> datetime:
    return T0 + timedelta(minutes=minute)


def store(tables: dict[str, dict[int, dict[str, int]]]) -> Runner:
    """A ClickHouse answering each per-minute count query from the table the query names."""

    def run(sql: str) -> list[dict[str, JsonValue]]:
        table = next(name for name in tables if name in sql)
        return [
            {"minute": int(at(minute).timestamp()), **counts}
            for minute, counts in tables[table].items()
        ]

    return run


def copy_of(minutes: int, metric: dict[int, dict[str, int]] | None = None) -> Runner:
    return store(
        {
            "otel.traces_dedup": {m: {"rows": 100} for m in range(minutes)},
            "otel.logs_dedup": {m: {"rows": 50} for m in range(minutes)},
            "otel.metrics_gauge_dedup": metric or {},
        }
    )


def found(report: ParityReport) -> set[tuple[int, str, str]]:
    return {
        (int((m.minute - T0) / timedelta(minutes=1)), m.signal, m.problem) for m in report.minutes
    }


def test_minutes_where_signoz_lost_or_repeated_data_are_damaged_and_joined_into_periods() -> None:
    spans: dict[int, dict[str, int]] = {m: {"rows": 100, "distinct_rows": 100} for m in range(30)}
    spans[1] = {"rows": 108, "distinct_rows": 100}  # a few retried spans: within tolerance
    spans[2] = {"rows": 300, "distinct_rows": 100}  # every span stored three times
    del spans[3], spans[25]  # lost
    spans[4] = {"rows": 99, "distinct_rows": 99}  # within tolerance
    logs = {m: {"rows": 50} for m in range(30)} | {2: {"rows": 80}}
    samples = {m: {"rows": 96, "distinct_rows": 96} for m in range(30)}
    samples[10] = {"rows": 128, "distinct_rows": 96}  # one scrape stored twice
    signoz = store({"signoz_index_v3": spans, "logs_v2": logs, "samples_v4": samples})
    copy = copy_of(30, {m: {"rows": 96} for m in range(30)})

    report = check(copy, signoz, "SigNoz", PARITY, at(0), at(30))

    assert found(report) == {
        (2, "spans", "duplicated"),
        (2, "logs", "extra"),
        (3, "spans", "missing"),
        (10, "metric", "duplicated"),
        (25, "spans", "missing"),
    }
    # Fewer than ten clean minutes join damage into one period.
    assert [(p.start, p.end) for p in report.periods] == [(at(2), at(11)), (at(25), at(26))]
    assert report.periods[1].reason == "2026-10-31 04:25–04:26 UTC: spans missing in 1 minute"


def test_a_gauge_the_copy_never_received_is_not_compared() -> None:
    signoz = store(
        {
            "signoz_index_v3": {0: {"rows": 100, "distinct_rows": 100}},
            "logs_v2": {0: {"rows": 50}},
            "samples_v4": {0: {"rows": 96, "distinct_rows": 96}},
        }
    )
    report = check(copy_of(1), signoz, "SigNoz", PARITY, at(0), at(1))
    assert report.minutes == [] and report.compared == {"spans": 1, "logs": 1, "metric": 0}


def keys(*ids: str) -> RunAnswerKeys:
    return RunAnswerKeys(
        keys=[AnswerKeys(question_id=i, paths=[], numeric=[], checks=[]) for i in ids],
        excluded={"unkeyed": "unkeyed/path returned no rows"},
    )


def window(start: int, end: int) -> list[AbsoluteWindow]:
    return [AbsoluteWindow(start=at(start), end=at(end))]


def test_questions_whose_windows_touch_a_damaged_minute_in_a_signal_they_read_are_excluded() -> (
    None
):
    minutes = [
        DamagedMinute(
            minute=at(3),
            signal="spans",
            problem="missing",
            copy_rows=100,
            vendor_rows=0,
            vendor_distinct=0,
        ),
        DamagedMinute(
            minute=at(30),
            signal="metric",
            problem="duplicated",
            copy_rows=96,
            vendor_rows=128,
            vendor_distinct=96,
        ),
    ]
    report = ParityReport(
        vendor="SigNoz",
        start=at(0),
        end=at(60),
        compared={"spans": 60, "logs": 60, "metric": 60},
        minutes=minutes,
        periods=periods(minutes, timedelta(minutes=10)),
    )
    windows: dict[str, Any] = {
        "touches": window(0, 4),
        "starts-after": window(4, 10),  # windows are half-open, as minutes are
        "reads-metrics": window(29, 31),
        "reads-traces": window(29, 31),
    }
    signals = {question: TRACES_AND_LOGS for question in windows} | {
        "reads-metrics": frozenset({"spans", "logs", "metric"})
    }

    scored = exclude_damaged(keys(*windows), windows, signals, report)

    assert [key.question_id for key in scored.keys] == ["starts-after", "reads-traces"]
    assert scored.excluded == {
        "unkeyed": "unkeyed/path returned no rows",
        "touches": "SigNoz's data differs from our copy in its window "
        "(2026-10-31 04:03–04:04 UTC: spans missing in 1 minute)",
        "reads-metrics": "SigNoz's data differs from our copy in its window "
        "(2026-10-31 04:30–04:31 UTC: metric samples duplicated in 1 minute)",
    }


def test_the_compared_gauge_counts_only_for_questions_whose_queries_read_metrics(
    question: Question,
) -> None:
    assert signals_read(question) == TRACES_AND_LOGS
    path = question.reference_queries[0]
    reads = question.model_copy(
        update={
            "reference_queries": [
                path.model_copy(update={"sql": "SELECT max(Value) FROM otel.metrics_gauge_dedup"})
            ]
        }
    )
    assert signals_read(reads) == {"spans", "logs", "metric"}


def test_a_vendor_placing_spans_at_their_end_is_compared_with_the_copy_counted_by_end() -> None:
    # Five spans start in minute 1 and end in minute 2; the vendor counts them in minute 2.
    def copy(sql: str) -> list[dict[str, JsonValue]]:
        if "otel.traces_dedup" not in sql:
            return []
        by_end = "toIntervalNanosecond(Duration)" in sql
        counts = {0: 100, 1: 95, 2: 105} if by_end else {0: 100, 1: 100, 2: 100}
        return [{"minute": int(at(m).timestamp()), "rows": n} for m, n in counts.items()]

    def vendor(query: str) -> list[dict[str, JsonValue]]:
        if "spans" not in query:
            return []
        counts = {0: 100, 1: 95, 2: 105}
        return [{"minute": int(at(m).timestamp()), "rows": n} for m, n in counts.items()]

    from observability_mcp_bench.parity import COPY_SPAN_ENDS
    from observability_mcp_bench.vendors import datadog

    by_start = check(copy, vendor, "Datadog", datadog.PARITY, at(0), at(3), metric=None)
    assert found(by_start) == {(1, "spans", "missing")}
    by_end = check(
        copy,
        vendor,
        "Datadog",
        datadog.PARITY,
        at(0),
        at(3),
        metric=None,
        copy_queries=COPY_SPAN_ENDS,
    )
    assert by_end.minutes == []
