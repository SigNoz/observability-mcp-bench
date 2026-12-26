"""A run's graded sessions as one self-contained HTML page, after Netlify's AXIS report: a
summary per variant, pass rates by tag, and every session with its checks, tool-call timeline
and answer. A review view shows one question at a time with its rubric and answer key, and takes
the reviewer's notes (`review.py` saves them). The data is embedded as JSON, so the page works
opened from disk."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

from .answer_keys import AnswerKeys, RunAnswerKeys
from .contracts import CallClassification, Question, RenderedQuestion, SessionRecord, Trial
from .judge import GradedSession
from .report import Attempt, client_failed_before_turn, load_attempts, variant_summaries
from .statistics import tag_metrics
from .vendors import MISSING_SIGNALS
from .vendors.cx_cli import TOOL as CX_LAUNCHER

TEMPLATE = Path(__file__).with_name("report.html")
FAILED_CALLS = {CallClassification.REJECTED, CallClassification.SERVER_ERROR}
# The copy's tables for each signal, and the signals' names in a sentence.
SIGNAL_TABLES = {"spans": "otel.traces", "logs": "otel.logs", "metric": "otel.metrics_"}
SIGNAL_NAMES = {"spans": "spans", "logs": "logs", "metric": "metrics"}


def not_applicable(question: Question, vendors: set[str]) -> str | None:
    """Why `question` doesn't apply to one of `vendors`: its reference queries read a signal that
    vendor doesn't store. None when every vendor stores what it reads."""
    reads = {
        signal
        for signal, table in SIGNAL_TABLES.items()
        if any(table in query.sql for query in question.reference_queries)
    }
    for vendor in sorted(vendors):
        missing = reads & MISSING_SIGNALS.get(vendor, frozenset())
        if missing:
            names = " or ".join(SIGNAL_NAMES[signal] for signal in sorted(missing))
            extent = "only" if reads <= missing else "partly"
            return (
                f"{vendor.capitalize()} stores no {names}, and this question's facts are {extent}"
                f" in {names}; scored as asked."
            )
    return None


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n… {len(text) - limit:,} more characters"


def _calls(record: SessionRecord, max_output_chars: int) -> list[dict[str, Any]]:
    calls = []
    for call in record.tool_calls:
        start = duration = None
        if call.started_at and call.ended_at:
            start = (call.started_at - record.started_at).total_seconds()
            duration = (call.ended_at - call.started_at).total_seconds()
        failed = call.is_error or call.protocol_error or call.classification in FAILED_CALLS
        calls.append(
            {
                "name": call.name,
                "mcp": call.name.startswith("mcp__") and call.name != CX_LAUNCHER,
                "cli": call.name == CX_LAUNCHER,
                "classification": call.classification.value,
                "failed": failed,
                "start": start,
                "duration": duration,
                "bytes": call.result_size_bytes,
                "arguments": _cut(json.dumps(call.arguments, ensure_ascii=False, indent=1), 2000),
                "result": _cut(call.raw_result_text or "", max_output_chars),
            }
        )
    return calls


def _rubric(
    question: Question, key: AnswerKeys | None, rendered: RenderedQuestion
) -> dict[str, Any]:
    """The checks as this run rendered them, and what keyed them: each reference query as it ran
    and the row it returned."""
    templates = {c.id: c.text for c in question.checks}
    results = {p.path_id: p for p in key.paths} if key else {}
    return {
        "keyed": key is not None,
        "checks": [
            {
                "id": c.id,
                "tier": c.tier.value,
                "decider": c.decider,
                "category": c.category,
                "missing_verdict": c.missing_verdict.value,
                "numeric": c.numeric,
                "evidence_based": c.evidence_based,
                "text": c.text,
                "template": templates.get(c.id) if templates.get(c.id) != c.text else None,
            }
            for c in (key.checks if key else question.checks)
        ],
        "forbidden": [{"id": c.id, "text": c.text} for c in question.forbidden_claims],
        "numeric": [n.model_dump(mode="json") for n in key.numeric] if key else [],
        "paths": [
            {
                "id": query.id,
                "sql": rendered.reference_queries.get(query.id, query.sql),
                "rows": results[query.id].rows if query.id in results else None,
                "row": results[query.id].row if query.id in results else None,
                "facts": {name: spec.computation for name, spec in query.facts.items()},
                "answer_keys": {
                    check: spec.computation for check, spec in query.answer_keys.items()
                },
            }
            for query in question.reference_queries
        ],
    }


def _session(
    record: SessionRecord,
    run_pass: int | None,
    graded: GradedSession,
    graded_trial: Trial,
    checks: Mapping[str, Any],
    claims: Mapping[str, str],
    max_output_chars: int,
    max_answer_chars: int,
    details: bool,
) -> dict[str, Any]:
    summary = {
        "id": record.id,
        "pass": run_pass,
        "variant": record.variant_id,
        "model": "Client error before first turn"
        if client_failed_before_turn(record)
        else record.served_model,
        "result": graded_trial.result.value if graded_trial.result else None,
        "score": graded.score,
        "critical_failure": graded_trial.critical_failure,
        "stop": record.stop_reason,
        "turns": record.model_turns,
        "tokens": record.tokens.total,
        "seconds": graded_trial.session_time_seconds,
        "cost": record.cost_usd,
        "call_count": len(record.tool_calls),
    }
    if not details:
        return summary
    return {
        **summary,
        "question": record.rendered_question.text,
        "checks": [
            {
                "id": v.check_id,
                "tier": checks[v.check_id].tier.value if v.check_id in checks else None,
                "text": checks[v.check_id].text if v.check_id in checks else "",
                "verdict": v.verdict.value,
                "reason": v.reason,
                "quote": v.quote,
                "value": v.extracted_value,
            }
            for v in graded.verdicts
        ],
        "forbidden": [
            {"id": f.claim_id, "claim": claims.get(f.claim_id, f.claim_id), "quote": f.quote}
            for f in graded.forbidden
        ],
        "backstop": graded.backstop.model_dump() if graded.backstop.core_question_wrong else None,
        "veto": graded.veto.model_dump() if graded.veto else None,
        "ungrounded": graded.ungrounded,
        "unverified": graded.unverified_quotes,
        "answer": _cut(record.final_answer, max_answer_chars),
        "calls": _calls(record, max_output_chars),
    }


def report_data(
    records: Path,
    questions: Mapping[str, Question],
    keys: RunAnswerKeys | None = None,
    *,
    max_output_chars: int = 4000,
    max_answer_chars: int = 20000,
    details: bool = True,
) -> dict[str, Any]:
    """Everything the page shows, from run-questions' layout and grade-sessions' grades;
    `keys` adds the checks as this run rendered them and the questions it couldn't key. Questions
    the keys exclude are shown, marked not scored, and left out of every rate; questions reading a
    signal the vendor doesn't store are marked not applicable but scored. Without `details`,
    sessions carry only their results, for a page small enough to embed."""
    return from_attempts(
        load_attempts(records, questions, keys),
        keys.excluded if keys else {},
        max_output_chars=max_output_chars,
        max_answer_chars=max_answer_chars,
        details=details,
    )


def from_attempts(
    attempts: Iterable[Attempt],
    excluded: Mapping[str, str],
    *,
    max_output_chars: int = 4000,
    max_answer_chars: int = 20000,
    details: bool = True,
) -> dict[str, Any]:
    """Build details from the same attempts used in the comparison."""
    trials, flagged = [], set()
    sessions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    run_ids, vendors = set(), set()
    asked: dict[str, Question] = {}
    contexts: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for attempt in attempts:
        record, graded, question = attempt.record, attempt.grade, attempt.question
        graded_trial = attempt.trial
        asked[question.id] = question
        key = attempt.key
        if record.variant_id not in contexts[question.id]:
            rendered = record.rendered_question
            contexts[question.id][record.variant_id] = {
                "asked": rendered.text,
                "asked_at": rendered.asked_at.isoformat() if rendered.asked_at else None,
                "rubric": _rubric(question, key, rendered) if details else None,
            }
        run_ids.add(record.run_id)
        vendors.add(graded_trial.vendor)
        if question.id not in excluded:
            trials.append(graded_trial)
            if graded.ungrounded:
                flagged.add((record.variant_id, question.id))
        checks = {c.id: c for c in (key.checks if key else question.checks)}
        claims = {c.id: c.text for c in question.forbidden_claims}
        sessions[question.id].append(
            _session(
                record,
                attempt.number,
                *(graded, graded_trial, checks, claims),
                *(max_output_chars, max_answer_chars, details),
            )
        )

    def context(question_id: str) -> dict[str, Any]:
        by_model = contexts[question_id]
        first = next(iter(by_model.values()))
        if all(value == first for value in by_model.values()):
            return first
        # Live prompts and SQL keys can differ by model after an infrastructure rerun.
        return {**first, "by_model": by_model}

    variants = sorted({t.variant_id for t in trials})
    by_variant = {v: tag_metrics([t for t in trials if t.variant_id == v]) for v in variants}
    tags = sorted({tag for t in trials for tag in t.tags if not tag.startswith("kind:")})
    return {
        "run": {
            "ids": sorted(run_ids),
            "vendors": sorted(vendors),
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "questions": len({t.question_id for t in trials}),
        },
        "variants": variant_summaries(trials, flagged),
        "tags": [
            {
                "tag": tag,
                "questions": len({t.question_id for t in trials if tag in t.tags}),
                "pass_rate": {
                    v: by_variant[v][tag].pass_rate for v in variants if tag in by_variant[v]
                },
            }
            for tag in tags
        ],
        "questions": [
            {
                "id": question_id,
                "incident": asked[question_id].tags.incident,
                "text": asked[question_id].text,
                **context(question_id),
                "tags": sorted(
                    tag
                    for tag in asked[question_id].tag_values()
                    if not tag.startswith(("incident:", "kind:", "set:"))
                ),
                "scored": question_id not in excluded,
                "excluded": excluded.get(question_id),
                "not_applicable": not_applicable(asked[question_id], vendors),
                "sessions": sorted(
                    sessions[question_id], key=lambda s: (s["variant"], s["pass"] or 0)
                ),
            }
            for question_id in sorted(sessions)
        ],
        "excluded": sorted(excluded.items()),
        "not_applicable": sorted(
            (question_id, reason)
            for question_id in sessions
            if (reason := not_applicable(asked[question_id], vendors))
        ),
    }


DEFAULT_TITLE = "O11y MCP Bench report"


def render(data: Mapping[str, Any], *, embedded: bool = False, title: str | None = None) -> str:
    """The page. `embedded` drops its own page background and colors for a host's theme; `title`
    names the page in place of the default."""
    # With every "<" escaped, no answer or tool output can end the <script> element holding it.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    page = TEMPLATE.read_text()
    if title:
        page = page.replace(f"<title>{DEFAULT_TITLE}</title>", f"<title>{escape(title)}</title>", 1)
    return page.replace("__THEME__", "embedded" if embedded else "standalone").replace(
        "__BENCH_DATA__", payload
    )
