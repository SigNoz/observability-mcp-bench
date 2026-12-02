from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from observability_mcp_bench.contracts import (
    BackstopAnswer,
    CheckVerdict,
    JudgeInput,
    JudgeOutput,
    Outcome,
    Question,
    SessionRecord,
    SessionResult,
    TokenUsage,
    Verdict,
)
from observability_mcp_bench.grading import tool_list_hash
from observability_mcp_bench.questions import render_question


def test_session_serialization_retains_auditable_answer_windows_usage_and_grade(
    question: Question,
) -> None:
    rendered = render_question(
        question, {"checkout-fault.start": datetime(2026, 10, 27, tzinfo=UTC)}
    )
    record = SessionRecord(
        id="trial-1",
        run_id="run-1",
        question_id=question.id,
        variant_id="baseline",
        rendered_question=rendered,
        served_model="haiku",
        client_version="2.1.307",
        tool_list_hash=tool_list_hash([{"name": "query"}]),
        tool_calls=[],
        final_answer="checkout p95 was 100 ms",
        tokens=TokenUsage(input=100, output=20, cache_read=30, cache_write=10),
        cost_usd=0.02,
        model_time_seconds=2,
        tool_time_seconds=1,
        started_at=datetime(2026, 10, 27, tzinfo=UTC),
        ended_at=datetime(2026, 10, 27, 0, 1, tzinfo=UTC),
        stop_reason="completed",
        outcome=Outcome.PASS,
        score=1,
        session_result=SessionResult.CLEAN_PASS,
        verdicts=[
            CheckVerdict(
                check_id="latency",
                verdict=Verdict.MET,
                quote="100 ms",
                reason="matches the key",
                extracted_value=100,
            )
        ],
    )
    restored = SessionRecord.model_validate_json(record.model_dump_json())
    assert restored.rendered_question.windows["fault"].end.hour == 0
    assert restored.rendered_question.windows["fault"].end.minute == 10
    assert restored.tokens.total == 160
    assert restored.verdicts[0].extracted_value == 100
    record.outcome = Outcome.FAIL
    with pytest.raises(ValidationError, match="conflicts"):
        SessionRecord.model_validate(record.model_dump())


def test_judge_interface_separates_masked_evidence_numeric_extraction_and_unconfirmed_backstop(
    question: Question,
) -> None:
    rendered = render_question(
        question, {"checkout-fault.start": datetime(2026, 10, 27, tzinfo=UTC)}
    )
    judge_input = JudgeInput(question=rendered, final_answer="100 ms", checks=question.checks)
    assert judge_input.masked_evidence == []
    output = JudgeOutput(
        served_model="gpt-6.2-sol",
        verdicts=[
            CheckVerdict(
                check_id="latency",
                verdict=Verdict.MET,
                quote="100 ms",
                reason="extracted",
                extracted_value=100,
            )
        ],
        backstop=BackstopAnswer(core_question_wrong=False, quote="100 ms", reason="correct core"),
    )
    assert JudgeOutput.model_validate_json(output.model_dump_json()).verdicts[0].quote == "100 ms"
