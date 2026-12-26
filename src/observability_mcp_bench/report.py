"""A run's results as trials and a Markdown report: quality first, efficiency beside it."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from statistics import median
from typing import Any

from .answer_keys import AnswerKeys, RunAnswerKeys
from .contracts import Question, SessionRecord, SessionResult, Tier, Trial, Verdict
from .grading import session_result
from .judge import GradedSession
from .statistics import critical_failure_rate, mean_score, pass_rate, tag_metrics

SAFETY_STOPS = {"wall_clock", "cost_cap"}
# Claude Code's refusal of a tool it doesn't have (an invented name): no sign a server offered it.
_NO_SUCH_TOOL = re.compile(r"\s*(?:<tool_use_error>)?\s*Error: No such tool available")


def client_failed_before_turn(record: SessionRecord) -> bool:
    """A client can connect to MCP and then fail before the first model turn."""
    return (
        record.stop_reason not in SAFETY_STOPS
        and record.session_result == SessionResult.INFRASTRUCTURE
        and record.client_exit_code not in (None, 0)
        and not record.model_verified
        and record.model_turns == 0
        and not record.tool_calls
    )


def trial(record: SessionRecord, graded: GradedSession, question: Question) -> Trial:
    if record.stop_reason in SAFETY_STOPS:
        result = SessionResult.FAIL
    else:
        result = session_result(
            graded.outcome,
            record.tool_calls,
            question.expected_errors,
            infrastructure=client_failed_before_turn(record),
        )
    tiers = {check.id: check.tier for check in question.checks}
    vendors = [name.split("__")[1] for name in record.tool_list if name.startswith("mcp__")]
    servers = record.init_event.get("mcp_servers")
    started = (
        [s["name"] for s in servers if isinstance(s, dict)] if isinstance(servers, list) else []
    )
    # A server that connected after the init event still offered its tools: calls into its
    # namespace show it, unless the client refused one as a tool it doesn't have.
    called = [
        server
        for c in record.tool_calls
        if c.name.startswith("mcp__")
        and (server := c.name.split("__")[1]) in started
        and not _NO_SUCH_TOOL.match(c.raw_result_text or "")
    ]
    if not vendors and not called and started and record.stop_reason not in SAFETY_STOPS:
        # The vendor's MCP server never connected, so the agent had nothing to answer with.
        result = SessionResult.INFRASTRUCTURE
    return Trial(
        question_id=question.id,
        incident=question.tags.incident,
        vendor=(vendors or called or [str(s) for s in started] or ["unknown"])[0],
        variant_id=record.variant_id,
        model=record.served_model,
        set=question.set,
        tags=question.tag_values(),
        result=result,
        score=graded.score,
        critical_failure=any(
            tiers.get(v.check_id) == Tier.CRITICAL and v.verdict == Verdict.NOT_MET
            for v in graded.verdicts
        ),
        tokens=record.tokens,
        cost_usd=record.cost_usd,
        session_time_seconds=(record.ended_at - record.started_at).total_seconds(),
        tool_calls=len(record.tool_calls),
        model_turns=record.model_turns,
    )


@dataclass(frozen=True)
class Attempt:
    """Keep the rendered question and key from the workload that produced the answer."""

    record: SessionRecord
    grade: GradedSession
    question: Question
    number: int | None
    key: AnswerKeys | None

    @cached_property
    def trial(self) -> Trial:
        return trial(self.record, self.grade, self.question)


def load_attempts(
    records: Path, questions: Mapping[str, Question], keys: RunAnswerKeys | None = None
) -> Iterator[Attempt]:
    keyed = {key.question_id: key for key in keys.keys} if keys else {}
    for path in sorted(records.glob("*/*.grade.json")):
        stem = path.name.removesuffix(".grade.json")
        record_path = path.with_name(stem + ".json")
        record = SessionRecord.model_validate_json(record_path.read_text())
        question = questions.get(record.question_id)
        if question is not None:
            number = stem.removeprefix(f"{question.id}-")
            yield Attempt(
                record,
                GradedSession.model_validate_json(path.read_text()),
                question,
                int(number) if number.isdigit() else None,
                keyed.get(question.id),
            )


def load_sessions(
    records: Path, questions: Mapping[str, Question]
) -> Iterator[tuple[SessionRecord, GradedSession, Question]]:
    """Every graded session whose question is in the catalog, in a stable order."""
    for attempt in load_attempts(records, questions):
        yield attempt.record, attempt.grade, attempt.question


def load_trials(
    records: Path, questions: Mapping[str, Question], ungrounded: set[tuple[str, str]] | None = None
) -> list[Trial]:
    """Every graded session under `records` as a trial; `ungrounded` collects (variant,
    question) for answers with an identifier no output had."""
    trials = []
    for record, graded, question in load_sessions(records, questions):
        trials.append(trial(record, graded, question))
        if graded.ungrounded and ungrounded is not None:
            ungrounded.add((record.variant_id, question.id))
    return trials


def _percent(value: float | None) -> str:
    return "–" if value is None else f"{100 * value:.0f}%"


def variant_summaries(
    trials: Sequence[Trial], ungrounded: Set[tuple[str, str]] = frozenset()
) -> list[dict[str, Any]]:
    """One summary per variant: quality first, efficiency beside it."""
    summaries = []
    for variant in sorted({t.variant_id for t in trials}):
        mine = [t for t in trials if t.variant_id == variant]
        passes = [t for t in mine if t.passed]
        cost = sum(t.cost_usd for t in mine)
        counts = {result: sum(t.result == result for t in mine) for result in SessionResult}
        summaries.append(
            {
                "variant": variant,
                "model": mine[0].model,
                "sessions": len(mine),
                "eligible": sum(t.quality_eligible for t in mine),
                "passed": len(passes),
                "results": {result.value: count for result, count in counts.items() if count},
                "pass_rate": pass_rate(mine),
                "mean_score": mean_score(mine),
                "critical_failure_rate": critical_failure_rate(mine),
                "ungrounded": sum((variant, t.question_id) in ungrounded for t in mine),
                "median_turns": median([t.model_turns for t in mine]),
                "median_calls": median([t.tool_calls for t in mine]),
                "median_tokens": median([t.tokens.total for t in mine]),
                "median_seconds": median([t.session_time_seconds for t in mine]),
                "median_cost": median([t.cost_usd for t in mine]),
                "total_cost": cost,
                "cost_per_correct": cost / len(passes) if passes else None,
            }
        )
    return summaries


def report(trials: Sequence[Trial], ungrounded: Set[tuple[str, str]] = frozenset()) -> str:
    variants = sorted({t.variant_id for t in trials})
    lines = [
        "| Variant | Model | Pass rate | Clean / recovered passes | Mean score | Critical failures"
        " | Ungrounded answers | Median turns | Median calls | Median tokens | Median seconds"
        " | Median cost | Cost per correct answer |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in variant_summaries(trials, ungrounded):
        clean = s["results"].get(SessionResult.CLEAN_PASS.value, 0)
        per_correct = s["cost_per_correct"]
        lines.append(
            f"| {s['variant']} | {s['model']} | {_percent(s['pass_rate'])}"
            f" ({s['passed']} of {s['eligible']}) | {clean} / {s['passed'] - clean}"
            f" | {_percent(s['mean_score'])} | {_percent(s['critical_failure_rate'])}"
            f" | {s['ungrounded']} | {s['median_turns']:.1f} | {s['median_calls']:.1f}"
            f" | {s['median_tokens']:.0f} | {s['median_seconds']:.1f} | ${s['median_cost']:.3f}"
            f" | {f'${per_correct:.3f}' if per_correct is not None else '–'} |"
        )
    tags = sorted({tag for t in trials for tag in t.tags if not tag.startswith("kind:")})
    lines += ["", "| Tag | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    by_variant = {v: tag_metrics([t for t in trials if t.variant_id == v]) for v in variants}
    for tag in tags:
        cells = []
        for variant in variants:
            metrics = by_variant[variant].get(tag)
            cells.append(_percent(metrics.pass_rate if metrics else None))
        lines.append(f"| {tag} | " + " | ".join(cells) + " |")
    lines += ["", "| Question | " + " | ".join(variants) + " |", "|---|" + "---|" * len(variants)]
    for question in sorted({t.question_id for t in trials}):
        cells = []
        for variant in variants:
            found = [t for t in trials if t.variant_id == variant and t.question_id == question]
            cells.append(", ".join(f"{t.result.value if t.result else '–'}" for t in found) or "–")
        lines.append(f"| {question} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
