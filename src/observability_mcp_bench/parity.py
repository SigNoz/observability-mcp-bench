"""Parity between a vendor's stored telemetry and our copy, minute by minute. Answer keys come from
the copy, so where the vendor lost or duplicated data its answers can't be held to them: a question
whose window touches a damaged minute is excluded from the run's keys."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from .answer_keys import RunAnswerKeys, Runner
from .contracts import AbsoluteWindow, Contract, Question, UTCDateTime

Signal = Literal["spans", "logs", "metric"]
Problem = Literal["missing", "duplicated", "extra"]
MINUTE = timedelta(minutes=1)
# A gauge the cluster collector reports every scrape; both stores keep one row per sample.
METRIC = "container.memory.working_set"
_METRIC_NAME = re.compile(r"[A-Za-z0-9_.]+")


@dataclass(frozen=True)
class Queries:
    """SQL for one store's per-minute counts over `[start, end)`: Unix-second `minute` buckets with
    `rows`, plus `distinct_rows` where the store can tell a retried item from a new one."""

    spans: Callable[[datetime, datetime], str]
    logs: Callable[[datetime, datetime], str]
    metric: Callable[[str, datetime, datetime], str]


def between(column: str, start: datetime, end: datetime) -> str:
    """`column` within `[start, end)`, for a DateTime or DateTime64 column."""

    def at(moment: datetime) -> str:
        return f"toDateTime64('{moment:%Y-%m-%d %H:%M:%S}', 9, 'UTC')"

    return f"{column} >= {at(start)} AND {column} < {at(end)}"


def _copy_counts(table: str, column: str, where: str = "") -> Callable[[datetime, datetime], str]:
    def sql(start: datetime, end: datetime) -> str:
        return (
            f"SELECT toUnixTimestamp(toStartOfMinute({column})) AS minute, count() AS rows "
            f"FROM {table} WHERE {where}{between(column, start, end)} GROUP BY minute"
        )

    return sql


def _copy_span_ends(start: datetime, end: datetime) -> str:
    """Spans counted in the minute they end. A span that lasts at most an hour is read through the
    view's start-time key, so the window still reaches the table."""
    ended = "Timestamp + toIntervalNanosecond(Duration)"
    return (
        f"SELECT toUnixTimestamp(toStartOfMinute({ended})) AS minute, count() AS rows "
        f"FROM otel.traces_dedup WHERE {between('Timestamp', start - timedelta(hours=1), end)} "
        f"AND {between(ended, start, end)} GROUP BY minute"
    )


# The copy's dedup views already count each span, log and sample once.
COPY = Queries(
    spans=_copy_counts("otel.traces_dedup", "Timestamp"),
    logs=_copy_counts("otel.logs_dedup", "Timestamp"),
    metric=lambda name, start, end: _copy_counts(
        "otel.metrics_gauge_dedup", "TimeUnix", f"MetricName = '{name}' AND "
    )(start, end),
)
# For a vendor that places each span at its end, as Datadog's span queries do: a span that crosses
# a minute boundary would otherwise count in one minute here and the next one there.
COPY_SPAN_ENDS = Queries(spans=_copy_span_ends, logs=COPY.logs, metric=COPY.metric)


class Tolerance(Contract):
    # A minute is damaged when the vendor holds this share fewer distinct items than the copy...
    missing: float = 0.02
    # ...or stores this share of its rows more than once. Where the store can't tell a retried
    # item from a new one (logs, and every signal in Grafana), it bounds its rows above the copy's.
    duplicated: float = 0.10


class DamagedMinute(Contract):
    minute: UTCDateTime
    signal: Signal
    problem: Problem
    copy_rows: int
    vendor_rows: int
    vendor_distinct: int | None


class DamagedPeriod(Contract):
    start: UTCDateTime
    end: UTCDateTime
    reason: str


class ParityReport(Contract):
    vendor: str
    start: UTCDateTime
    end: UTCDateTime
    # Minutes with data in either store, per signal; 0 for a signal that wasn't compared.
    compared: dict[Signal, int]
    minutes: list[DamagedMinute]
    periods: list[DamagedPeriod]

    def damage(
        self, windows: Iterable[AbsoluteWindow], signals: Collection[Signal]
    ) -> DamagedPeriod | None:
        """The period holding the first minute damaged in one of `signals` that any of
        `windows` overlaps."""
        spans = list(windows)
        for item in self.minutes:
            if item.signal in signals and any(
                w.start < item.minute + MINUTE and item.minute < w.end for w in spans
            ):
                return next(p for p in self.periods if p.start <= item.minute < p.end)
        return None


def signals_read(question: Question) -> frozenset[Signal]:
    """The signals whose damage voids a question's keys. Spans and logs feed nearly every
    investigation, and the alert rules read spans, so they count for every question; the one
    compared gauge stands in for metrics, so it counts where the reference queries read them."""
    reads_metrics = any("otel.metrics_" in query.sql for query in question.reference_queries)
    return frozenset({"spans", "logs", "metric"} if reads_metrics else {"spans", "logs"})


def _floor(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(second=0, microsecond=0)


def _counts(
    run: Runner, sql: Callable[[datetime, datetime], str], start: datetime, end: datetime
) -> dict[datetime, tuple[int, int | None]]:
    counts: dict[datetime, tuple[int, int | None]] = {}
    for row in run(sql(start, end)):
        minute = datetime.fromtimestamp(int(row["minute"]), UTC)  # type: ignore[arg-type]
        if start <= minute < end:
            distinct = row.get("distinct_rows")
            counts[minute] = (int(row["rows"]), None if distinct is None else int(distinct))  # type: ignore[arg-type]
    return counts


def compare(
    signal: Signal,
    copy: Mapping[datetime, tuple[int, int | None]],
    vendor: Mapping[datetime, tuple[int, int | None]],
    tolerance: Tolerance,
) -> list[DamagedMinute]:
    """Minutes where the vendor's counts for one signal drift from the copy's."""
    damaged = []
    for minute in sorted(set(copy) | set(vendor)):
        expected = copy.get(minute, (0, None))[0]
        rows, distinct = vendor.get(minute, (0, None if signal == "logs" else 0))
        held = rows if distinct is None else distinct
        above = tolerance.duplicated if distinct is None else tolerance.missing
        problems: list[Problem] = []
        if held < expected * (1 - tolerance.missing):
            problems.append("missing")
        elif held > expected * (1 + above):
            problems.append("extra")
        if distinct is not None and rows > distinct * (1 + tolerance.duplicated):
            problems.append("duplicated")
        damaged += [
            DamagedMinute(
                minute=minute,
                signal=signal,
                problem=problem,
                copy_rows=expected,
                vendor_rows=rows,
                vendor_distinct=distinct,
            )
            for problem in problems
        ]
    return damaged


def _describe(minutes: Iterable[DamagedMinute]) -> str:
    counted = Counter((item.signal, item.problem) for item in minutes)
    names = {"spans": "spans", "logs": "logs", "metric": "metric samples"}
    return "; ".join(
        f"{names[signal]} {problem} in {n} minute{'s' if n > 1 else ''}"
        for (signal, problem), n in sorted(counted.items())
    )


def periods(minutes: Iterable[DamagedMinute], merge_gap: timedelta) -> list[DamagedPeriod]:
    """Damaged minutes joined into periods wherever fewer than `merge_gap` clean minutes part
    them."""
    groups: list[list[DamagedMinute]] = []
    for item in sorted(minutes, key=lambda m: m.minute):
        if groups and item.minute - (groups[-1][-1].minute + MINUTE) < merge_gap:
            groups[-1].append(item)
        else:
            groups.append([item])
    found = []
    for group in groups:
        start, end = group[0].minute, max(m.minute for m in group) + MINUTE
        last = f"{end:%H:%M}" if start.date() == end.date() else f"{end:%Y-%m-%d %H:%M}"
        reason = f"{start:%Y-%m-%d %H:%M}–{last} UTC: {_describe(group)}"
        found.append(DamagedPeriod(start=start, end=end, reason=reason))
    return found


def check(
    copy: Runner,
    vendor: Runner,
    vendor_name: str,
    vendor_queries: Queries,
    start: datetime,
    end: datetime,
    *,
    metric: str | None = METRIC,
    tolerance: Tolerance | None = None,
    merge_gap: timedelta = timedelta(minutes=10),
    chunk: timedelta = timedelta(hours=1),
    copy_queries: Queries = COPY,
) -> ParityReport:
    """Compare the two stores over `[start, end)`, widened to whole minutes, one chunk at a time
    so the copy's dedup views stay within its memory."""
    if metric is not None and not _METRIC_NAME.fullmatch(metric):
        raise ValueError(f"{metric!r} is not a metric name")
    tolerance = tolerance or Tolerance()
    first, last = _floor(start), _floor(end) + (MINUTE if _floor(end) != end else timedelta())
    sources: dict[Signal, tuple[Callable[..., str], Callable[..., str]]] = {
        "spans": (copy_queries.spans, vendor_queries.spans),
        "logs": (copy_queries.logs, vendor_queries.logs),
    }
    if metric:
        name = metric
        sources["metric"] = (
            lambda s, e: copy_queries.metric(name, s, e),
            lambda s, e: vendor_queries.metric(name, s, e),
        )
    damaged: list[DamagedMinute] = []
    compared: dict[Signal, int] = {"spans": 0, "logs": 0, "metric": 0}
    for signal, (copy_sql, vendor_sql) in sources.items():
        ours: dict[datetime, tuple[int, int | None]] = {}
        theirs: dict[datetime, tuple[int, int | None]] = {}
        at = first
        while at < last:
            stop = min(at + chunk, last)
            ours |= _counts(copy, copy_sql, at, stop)
            theirs |= _counts(vendor, vendor_sql, at, stop)
            at = stop
        # A gauge the copy never received can't be compared; its absence isn't damage.
        if signal == "metric" and not ours:
            continue
        compared[signal] = len(set(ours) | set(theirs))
        damaged += compare(signal, ours, theirs, tolerance)
    damaged.sort(key=lambda m: (m.minute, m.signal, m.problem))
    return ParityReport(
        vendor=vendor_name,
        start=first,
        end=last,
        compared=compared,
        minutes=damaged,
        periods=periods(damaged, merge_gap),
    )


def exclude_damaged(
    keys: RunAnswerKeys,
    windows: Mapping[str, Iterable[AbsoluteWindow]],
    signals: Mapping[str, Collection[Signal]],
    report: ParityReport,
) -> RunAnswerKeys:
    """The keys without questions whose windows touch a minute damaged in a signal they read;
    each joins `excluded` with the damaged period as its reason, so reports list it as not
    scored."""
    kept, excluded = [], dict(keys.excluded)
    for key in keys.keys:
        period = report.damage(windows[key.question_id], signals[key.question_id])
        if period is None:
            kept.append(key)
        else:
            excluded[key.question_id] = (
                f"{report.vendor}'s data differs from our copy in its window ({period.reason})"
            )
    return RunAnswerKeys(keys=kept, excluded=excluded)
