import subprocess
from typing import Any

import pytest

from observability_mcp_bench import judge
from observability_mcp_bench.answer_keys import build_answer_keys, judge_input
from observability_mcp_bench.contracts import Outcome, Question, RenderedQuestion
from observability_mcp_bench.judge import (
    ForbiddenAssertion,
    JudgeReply,
    VetoReply,
    grade,
    mask,
    needs_veto,
    prompt,
    reply_schema,
    veto_prompt,
)

QUESTION = Question.model_validate(
    {
        "id": "order-lookup",
        "text": "What did order o-1 cost to ship?",
        "windows": {},
        "reference_queries": [
            {
                "id": "span",
                "sql": "span",
                "answer_keys": {
                    "cost": {
                        "column": "cost",
                        "computation": "Cost.",
                        "tolerance": {"absolute": 0.01},
                    }
                },
                "facts": {"tracking": {"column": "tracking", "computation": "Tracking ID."}},
            }
        ],
        "checks": [
            {
                "id": "cost",
                "tier": "critical",
                "decider": "code",
                "category": "reasoning",
                "missing_verdict": "NOT_MET",
                "text": "The cost matches a key.",
                "numeric": True,
            },
            {
                "id": "tracking",
                "tier": "critical",
                "decider": "judge",
                "category": "reasoning",
                "missing_verdict": "NOT_MET",
                "text": "Gives the tracking ID {tracking}.",
            },
        ],
        "tags": {
            "signal": ["traces"],
            "task_type": "lookup",
            "difficulty": "easy",
            "capability": ["lookup"],
            "incident": "S1",
        },
        "set": "public",
    }
)
RENDERED = RenderedQuestion(
    question_id="order-lookup", text=QUESTION.text, windows={}, reference_queries={"span": "span"}
)
KEYS = build_answer_keys(QUESTION, RENDERED, lambda sql: [{"cost": 23.85, "tracking": "t-1"}])
ANSWER = "Shipping cost 23.85 EUR; tracking ID t-1."


def reply(cost: float | None, tracking_quote: str, tracking: str = "MET") -> JudgeReply:
    verdicts: list[dict[str, Any]] = [
        {
            "check_id": "cost",
            "verdict": "MET",
            "quote": "23.85 EUR",
            "reason": "Stated.",
            "extracted_value": cost,
        },
        {"check_id": "tracking", "verdict": tracking, "quote": tracking_quote, "reason": "Given."},
    ]
    return JudgeReply.model_validate(
        {
            "verdicts": verdicts,
            "forbidden": [],
            "backstop": {"core_question_wrong": False, "quote": "", "reason": "Right."},
        }
    )


def test_code_decides_numbers_from_the_extracted_value() -> None:
    judged = judge_input(QUESTION, RENDERED, KEYS, ANSWER)
    assert '"Gives the tracking ID t-1."' in prompt(judged)
    passed = grade(QUESTION, KEYS, judged, reply(23.85, "tracking ID t-1"), judge_model="m")
    assert passed.outcome == Outcome.PASS and passed.score == 1
    # The judge said MET, but the stated value is outside the key's tolerance.
    wrong = grade(QUESTION, KEYS, judged, reply(23.5, "tracking ID t-1"), judge_model="m")
    assert wrong.outcome == Outcome.FAIL
    assert [v.verdict for v in wrong.verdicts] == ["NOT_MET", "MET"]


def test_a_quote_not_in_the_answer_leaves_the_check_unresolved() -> None:
    judged = judge_input(QUESTION, RENDERED, KEYS, ANSWER)
    graded = grade(QUESTION, KEYS, judged, reply(23.85, "tracking ID t-9"), judge_model="m")
    assert graded.outcome == Outcome.UNRESOLVED and graded.unverified_quotes == ["tracking"]


def test_evidence_hides_the_vendor_and_the_reply_schema_is_closed() -> None:
    assert mask(["SigNoz said: signoz_search_logs ok", "x" * 50], "signoz", limit=40) == [
        "vendor said: vendor_search_logs ok",
        "xxxxxx",
    ]
    # A vendor's product names hide too, as whole words only.
    assert mask(["Tempo and Loki via Grafana; tempo_spans; a contemporary log"], "grafana") == [
        "vendor and vendor via vendor; vendor_spans; a contemporary log"
    ]
    # Past the cut, what the answer quotes still reaches the judge, with context around it.
    long = "a" * 60 + "Held for customs pre-clearance." + "b" * 60
    kept = mask(
        [long], "signoz", per_output=20, answer='Shipping logged "Held for customs".', context=5
    )
    assert kept == ["a" * 20 + "\n[... 35 characters ...]\naaaaaHeld for customs pre-"]
    # A quote crossing the cut continues the head; one naming the vendor matches it masked.
    crossing = "x" * 15 + "customs hold" + "y" * 30
    assert mask([crossing], "signoz", per_output=20, answer="`customs hold`", context=5) == [
        "x" * 15 + "customs holdyyyyy"
    ]
    named = "a" * 30 + "SigNoz returned failure 42"
    assert mask(
        [named], "signoz", per_output=20, answer='"SigNoz returned failure 42"', context=5
    ) == ["a" * 20 + "\n[... 5 characters ...]\naaaaavendor returned failure 42"]
    # One huge output is cut to its share, so the outputs after it still reach the judge.
    assert mask(["y" * 100, "customs log"], "signoz", limit=50, per_output=20) == [
        "y" * 20,
        "customs log",
    ]
    assert reply_schema()["additionalProperties"] is False


def test_only_a_confirmed_veto_with_a_real_quote_fails_a_passing_answer() -> None:
    judged = judge_input(QUESTION, RENDERED, KEYS, ANSWER)
    flagged = reply(23.85, "tracking ID t-1").model_copy(
        update={"forbidden": [ForbiddenAssertion(claim_id="wrong", quote="23.85 EUR")]}
    )
    assert needs_veto(flagged) and "23.85 EUR" in veto_prompt(judged, flagged)

    def graded(confirmed: bool, quote: str) -> Outcome:
        veto = VetoReply(confirmed=confirmed, quote=quote, reason="Checked.")
        return grade(QUESTION, KEYS, judged, flagged, judge_model="m", veto=veto).outcome

    assert graded(True, "23.85 EUR") == Outcome.FAIL
    assert graded(False, "23.85 EUR") == Outcome.PASS
    assert graded(True, "nothing like this") == Outcome.PASS


def test_a_grade_names_the_model_that_decided_its_veto_and_none_without_one() -> None:
    judged = judge_input(QUESTION, RENDERED, KEYS, ANSWER)
    plain = reply(23.85, "tracking ID t-1")
    veto = VetoReply(confirmed=False, quote="23.85 EUR", reason="Checked.")
    decided = grade(QUESTION, KEYS, judged, plain, judge_model="m", veto=veto, veto_model="v")
    assert decided.veto_model == "v"
    # No veto was asked for, so no model decided one.
    assert grade(QUESTION, KEYS, judged, plain, judge_model="m", veto_model="v").veto_model is None


def test_a_judge_that_hangs_fails_like_any_other_call(monkeypatch: pytest.MonkeyPatch) -> None:
    # grade-sessions logs a RuntimeError for one session and goes on; a timeout escaping as itself
    # would end the grading of every session after it.
    def hang(command: list[str], **kwargs: Any) -> None:
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(RuntimeError, match="no reply"):
        judge.codex("prompt", {}, "some-model", "xhigh")
