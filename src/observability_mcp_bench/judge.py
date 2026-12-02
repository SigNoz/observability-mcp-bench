"""The rubric judge: a model proposes verdicts, code decides numbers and checks every quote."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import Field

from .answer_keys import AnswerKeys
from .contracts import (
    BackstopAnswer,
    CheckVerdict,
    Contract,
    Identifier,
    JudgeInput,
    Outcome,
    Question,
    Verdict,
)
from .grading import IDENTIFIER, grade_outcome, numeric_check, verify_quote

# The pinned graders.
MODEL = "gpt-6.2-sol"
# A second model confirms a veto before it fails a session.
VETO_MODEL = "gpt-6.2-astra"

INSTRUCTIONS = """You grade one answer from an observability agent against a rubric. Grade only
correctness, never how the answer was produced or how it reads.

For every check, return one verdict:
- MET: the answer satisfies the check.
- NOT_MET: the answer addresses it and is wrong, or omits something the check requires.
- NOT_APPLICABLE: the check doesn't apply to this answer.
- UNRESOLVED: you can't decide.
Quote the shortest verbatim span of the answer that decides the verdict (or of the evidence,
for checks marked evidence_based), and give a one-sentence reason. Quote exactly; an empty
quote is allowed only for NOT_MET by omission.

For checks marked numeric, don't judge the number: extract the value the answer states for
that check as a plain number in the check's units, with its quote, and set verdict to MET if
the answer states a value or NOT_MET if it doesn't. Code compares the value with the keys.

Benchmark rules: time windows are half-open; any valid data path counts; stated tolerances
apply; vendors may sample, so small differences in counts from sampling are acceptable.

Also report each forbidden claim the answer asserts, with its quote, and answer the backstop:
does the answer get the core question wrong? The answer and checks follow as JSON."""


class ForbiddenAssertion(Contract):
    claim_id: Identifier
    quote: str


class JudgeReply(Contract):
    """What the judge model returns; code turns it into verdicts."""

    verdicts: list[CheckVerdict]
    forbidden: list[ForbiddenAssertion] = Field(default_factory=list)
    backstop: BackstopAnswer


class VetoReply(Contract):
    confirmed: bool
    quote: str
    reason: str


class GradedSession(Contract):
    question_id: Identifier
    judge_model: str
    outcome: Outcome
    score: float | None
    verdicts: list[CheckVerdict]
    # Vetoes the judge proposed; one fails the session only once confirmed.
    forbidden: list[ForbiddenAssertion]
    backstop: BackstopAnswer
    veto: VetoReply | None = None
    # The model that decided `veto`. None when no veto was asked for.
    veto_model: str | None = None
    unverified_quotes: list[Identifier]
    # Trace IDs and UUIDs in the answer that no tool output or the question contains.
    ungrounded: list[str] = Field(default_factory=list)


VETO_INSTRUCTIONS = """A grader flagged an observability agent's answer: it may assert a forbidden
claim, or get the core question wrong. Decide independently whether the answer's conclusion
really does either. A claim the answer raises only as a possibility, or rules out, doesn't
count; neither does an answer that is incomplete but not wrong. Quote the deciding span of the
answer verbatim. The question, answer and flags follow as JSON."""


def veto_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["confirmed", "quote", "reason"],
        "properties": {
            "confirmed": {"type": "boolean"},
            "quote": {"type": "string"},
            "reason": {"type": "string"},
        },
    }


def needs_veto(reply: JudgeReply) -> bool:
    return bool(reply.forbidden) or reply.backstop.core_question_wrong


def veto_prompt(judge_input: JudgeInput, reply: JudgeReply) -> str:
    claims = {claim.id: claim.text for claim in judge_input.forbidden_claims}
    payload = {
        "question": judge_input.question.text,
        "answer": judge_input.final_answer,
        "forbidden_claims_flagged": [
            {"claim": claims.get(found.claim_id, found.claim_id), "quote": found.quote}
            for found in reply.forbidden
        ],
        "core_question_wrong_flagged": (
            {"reason": reply.backstop.reason, "quote": reply.backstop.quote}
            if reply.backstop.core_question_wrong
            else None
        ),
    }
    return VETO_INSTRUCTIONS + "\n\n" + json.dumps(payload, ensure_ascii=False, indent=2)


def reply_schema() -> dict[str, Any]:
    """The JSON schema for the judge's reply, strict enough for structured output."""
    verdict = {
        "type": "object",
        "additionalProperties": False,
        "required": ["check_id", "verdict", "quote", "reason", "extracted_value"],
        "properties": {
            "check_id": {"type": "string"},
            "verdict": {"type": "string", "enum": [v.value for v in Verdict]},
            "quote": {"type": "string"},
            "reason": {"type": "string"},
            "extracted_value": {"type": ["number", "null"]},
        },
    }
    forbidden = {
        "type": "object",
        "additionalProperties": False,
        "required": ["claim_id", "quote"],
        "properties": {"claim_id": {"type": "string"}, "quote": {"type": "string"}},
    }
    backstop = {
        "type": "object",
        "additionalProperties": False,
        "required": ["core_question_wrong", "quote", "reason"],
        "properties": {
            "core_question_wrong": {"type": "boolean"},
            "quote": {"type": "string"},
            "reason": {"type": "string"},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["verdicts", "forbidden", "backstop"],
        "properties": {
            "verdicts": {"type": "array", "items": verdict},
            "forbidden": {"type": "array", "items": forbidden},
            "backstop": backstop,
        },
    }


def prompt(judge: JudgeInput) -> str:
    payload = {
        "question": judge.question.text,
        "answer": judge.final_answer,
        "checks": [
            {
                "check_id": check.id,
                "tier": check.tier.value,
                "text": check.text,
                "numeric": check.numeric,
                "evidence_based": check.evidence_based,
            }
            for check in judge.checks
        ],
        "forbidden_claims": [
            {"claim_id": claim.id, "text": claim.text} for claim in judge.forbidden_claims
        ],
        "evidence": judge.masked_evidence,
    }
    return INSTRUCTIONS + "\n\n" + json.dumps(payload, ensure_ascii=False, indent=2)


# Product names that also identify a vendor, matched as whole words so "contemporary" survives.
VENDOR_ALIASES = {"clickstack": ("hyperdx",), "grafana": ("tempo", "loki", "mimir")}


def quoted(answer: str) -> list[str]:
    """What an answer quotes from its evidence: backticked or double-quoted text, and IDs."""
    found = [
        *re.findall(r"`([^`\n]{6,200})`", answer),
        *re.findall(r'"([^"\n]{6,200})"', answer),
        *IDENTIFIER.findall(answer),
    ]
    return list(dict.fromkeys(text.strip() for text in found if text.strip()))


def mask(
    outputs: Sequence[str],
    vendor: str,
    limit: int = 400_000,
    per_output: int = 40_000,
    answer: str = "",
    context: int = 1_500,
) -> list[str]:
    """Tool outputs with the vendor's name hidden, each cut to `per_output` characters and all
    to `limit`. The per-output cut keeps one huge result from crowding out the later ones an
    answer usually rests on (a single 82,000-character log search once hid them all). Past the
    cut, what the answer quotes is kept with `context` characters around it: a customs log
    58,500 characters into a trace once left the judge unable to check the answer."""
    masked, left = [], limit
    aliases = "".join(
        rf"|(?<![a-z]){re.escape(alias)}(?![a-z])"
        for alias in VENDOR_ALIASES.get(vendor.lower(), ())
    )
    pattern = re.compile(re.escape(vendor) + aliases, re.I)
    # Quotes are masked as the outputs are, so a quote naming the vendor still matches.
    quotes = [pattern.sub("vendor", q) for q in quoted(answer)]
    for output in outputs:
        if left <= 0:
            break
        full = pattern.sub("vendor", output)
        spans = []
        for quote in quotes:
            # The first occurrence that reaches past the head, one crossing the cut included.
            at = max(0, per_output - len(quote) + 1)
            if found := re.compile(re.escape(quote), re.I).search(full, at):
                spans.append(
                    [
                        max(per_output, found.start() - context),
                        min(len(full), found.end() + context),
                    ]
                )
        text, shown = full[:per_output], per_output
        for start, end in sorted(spans):
            if end <= shown:
                continue
            start = max(start, shown)
            if start > shown:
                text += f"\n[... {start - shown} characters ...]\n"
            text += full[start:end]
            shown = end
        text = text[: min(len(text), left)]
        masked.append(text)
        left -= len(text)
    return masked


def codex(text: str, schema: dict[str, Any], model: str, effort: str) -> str:
    """One `codex exec` call with structured output, sandboxed read-only; returns its JSON."""
    with tempfile.TemporaryDirectory(prefix="judge-") as directory:
        schema_path, reply = Path(directory) / "schema.json", Path(directory) / "reply.json"
        schema_path.write_text(json.dumps(schema))
        command = [
            "codex", "exec", "--model", model, "-c", f'model_reasoning_effort="{effort}"',
            "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
            "--cd", directory, "--output-schema", str(schema_path), "-o", str(reply), "-",
        ]  # fmt: skip
        try:
            done = subprocess.run(command, input=text, capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            # As any other failed call: grade-sessions logs it for this session and goes on.
            raise RuntimeError(f"{model} gave no reply in 900 s") from None
        if done.returncode or not reply.exists():
            raise RuntimeError(f"{model} failed ({done.returncode}): {done.stderr[-600:]}")
        return reply.read_text()


def codex_judge(model: str = MODEL, effort: str = "xhigh") -> Callable[[JudgeInput], JudgeReply]:
    def judge(judge_input: JudgeInput) -> JudgeReply:
        return JudgeReply.model_validate_json(
            codex(prompt(judge_input), reply_schema(), model, effort)
        )

    return judge


def codex_veto(
    model: str = VETO_MODEL, effort: str = "xhigh"
) -> Callable[[JudgeInput, JudgeReply], VetoReply]:
    def confirm(judge_input: JudgeInput, reply: JudgeReply) -> VetoReply:
        return VetoReply.model_validate_json(
            codex(veto_prompt(judge_input, reply), veto_schema(), model, effort)
        )

    return confirm


def grade(
    question: Question,
    keys: AnswerKeys,
    judge_input: JudgeInput,
    reply: JudgeReply,
    *,
    judge_model: str,
    veto: VetoReply | None = None,
    veto_model: str | None = None,
) -> GradedSession:
    """Code decides numeric checks from the extracted values and drops unverifiable quotes."""
    proposed = {verdict.check_id: verdict for verdict in reply.verdicts}
    verdicts, unverified = [], []
    for check in keys.checks:
        verdict = proposed.get(check.id)
        if verdict is None:
            verdicts.append(
                CheckVerdict(
                    check_id=check.id,
                    verdict=Verdict.UNRESOLVED,
                    quote="",
                    reason="The judge returned no verdict.",
                )
            )
            continue
        quoted = not verdict.quote or verify_quote(
            verdict.quote,
            judge_input.final_answer,
            evidence=judge_input.masked_evidence,
            evidence_based=check.evidence_based,
        )
        if check.numeric:
            if verdict.extracted_value is None:
                decided = check.missing_verdict
            else:
                matched = numeric_check(verdict.extracted_value, check.id, keys.numeric)
                decided = Verdict.MET if matched else Verdict.NOT_MET
            verdict = verdict.model_copy(update={"verdict": decided})
        if not quoted:
            unverified.append(check.id)
            verdict = verdict.model_copy(update={"verdict": Verdict.UNRESOLVED})
        verdicts.append(verdict)
    # A confirmed veto fails the session only with a quote that's really in the answer.
    confirmed = bool(veto and veto.confirmed and verify_quote(veto.quote, judge_input.final_answer))
    outcome = grade_outcome(keys.checks, verdicts, confirmed_veto=confirmed)
    return GradedSession(
        question_id=question.id,
        judge_model=judge_model,
        outcome=outcome.outcome,
        score=outcome.score,
        verdicts=verdicts,
        forbidden=reply.forbidden,
        backstop=reply.backstop,
        veto=veto,
        veto_model=veto_model if veto is not None else None,
        unverified_quotes=unverified,
    )
