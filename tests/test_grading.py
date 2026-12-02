from datetime import UTC, datetime

import pytest

from observability_mcp_bench.contracts import (
    CallClassification,
    CheckVerdict,
    ExpectedError,
    NumericAnswerKey,
    Outcome,
    RubricCheck,
    SessionResult,
    Tier,
    Tolerance,
    ToolCall,
    Verdict,
)
from observability_mcp_bench.grading import (
    answer_identifiers,
    first_unexpected_failure,
    grade_outcome,
    missing_grounding,
    numeric_check,
    retrieval_check,
    session_result,
    tool_list_hash,
    verify_quote,
    verify_served_model,
)


def check(check_id: str, tier: Tier) -> RubricCheck:
    return RubricCheck(
        id=check_id,
        tier=tier,
        decider="judge",
        category="reasoning",
        missing_verdict=Verdict.NOT_MET,
        text="The stated fact is correct.",
    )


def verdict(check_id: str, value: Verdict) -> CheckVerdict:
    return CheckVerdict(check_id=check_id, verdict=value, quote="fact", reason="reason")


@pytest.mark.parametrize(
    "critical,majors,veto,expected",
    [
        (Verdict.MET, [Verdict.MET, Verdict.MET], False, Outcome.PASS),
        (Verdict.NOT_MET, [Verdict.MET, Verdict.MET], False, Outcome.FAIL),
        (Verdict.UNRESOLVED, [Verdict.MET, Verdict.MET], False, Outcome.UNRESOLVED),
        (Verdict.MET, [Verdict.NOT_MET, Verdict.MET], False, Outcome.PASS),
        (Verdict.MET, [Verdict.NOT_MET, Verdict.NOT_MET], False, Outcome.FAIL),
        (Verdict.UNRESOLVED, [Verdict.NOT_MET, Verdict.NOT_MET], False, Outcome.FAIL),
        (Verdict.MET, [Verdict.MET, Verdict.MET], True, Outcome.FAIL),
        (Verdict.NOT_APPLICABLE, [Verdict.UNRESOLVED, Verdict.MET], False, Outcome.PASS),
    ],
)
def test_outcome_uses_critical_major_and_confirmed_veto_rules(
    critical: Verdict, majors: list[Verdict], veto: bool, expected: Outcome
) -> None:
    grade = grade_outcome(
        [check("core", Tier.CRITICAL), check("a", Tier.MAJOR), check("b", Tier.MAJOR)],
        [verdict("core", critical), verdict("a", majors[0]), verdict("b", majors[1])],
        confirmed_veto=veto,
    )
    assert grade.outcome == expected
    assert grade.critical_failure == (critical == Verdict.NOT_MET)


def test_score_preserves_partial_credit_on_fail_and_excludes_undecided_checks() -> None:
    grade = grade_outcome(
        [
            check("core", Tier.CRITICAL),
            check("a", Tier.MAJOR),
            check("b", Tier.MINOR),
            check("c", Tier.MAJOR),
            check("d", Tier.MINOR),
        ],
        [
            verdict("core", Verdict.NOT_MET),
            verdict("a", Verdict.MET),
            verdict("b", Verdict.MET),
            verdict("c", Verdict.NOT_APPLICABLE),
            verdict("d", Verdict.UNRESOLVED),
        ],
    )
    assert grade.outcome == Outcome.FAIL
    assert grade.score == 0.5  # (2 + 1) / (3 + 2 + 1)
    undecided = grade_outcome([check("core", Tier.CRITICAL)], [verdict("core", Verdict.UNRESOLVED)])
    assert undecided.score is None


def test_missing_or_duplicate_verdicts_cannot_silently_grade_a_session() -> None:
    checks = [check("core", Tier.CRITICAL)]
    with pytest.raises(ValueError, match="exactly one"):
        grade_outcome(checks, [])
    with pytest.raises(ValueError, match="exactly one"):
        grade_outcome(checks, [verdict("core", Verdict.MET)] * 2)


def test_safety_stop_fails_without_erasing_partial_score() -> None:
    grade = grade_outcome(
        [check("core", Tier.CRITICAL)], [verdict("core", Verdict.MET)], safety_stop=True
    )
    assert grade.outcome == Outcome.FAIL
    assert grade.score == 1


def tool_call(classification: CallClassification, *, discovery: bool = False) -> ToolCall:
    return ToolCall(
        name="query",
        arguments={},
        raw_result="unknown field: x",
        result_size_bytes=16,
        classification=classification,
        started_at=datetime(2026, 10, 27, tzinfo=UTC),
        ended_at=datetime(2026, 10, 27, tzinfo=UTC),
        discovery=discovery,
        error_code="INVALID_FIELD",
    )


@pytest.mark.parametrize(
    "classification,expected",
    [
        (CallClassification.REJECTED, SessionResult.RECOVERED_PASS),
        (CallClassification.SERVER_ERROR, SessionResult.RECOVERED_PASS),
        (CallClassification.ACCEPTED_EMPTY, SessionResult.CLEAN_PASS),
        (CallClassification.ACCEPTED_WITH_DATA, SessionResult.CLEAN_PASS),
        (CallClassification.PROTECTIVE_REJECTION, SessionResult.CLEAN_PASS),
        (CallClassification.INFRASTRUCTURE, SessionResult.INFRASTRUCTURE),
    ],
)
def test_session_result_separates_friction_from_empty_protective_and_infrastructure_calls(
    classification: CallClassification, expected: SessionResult
) -> None:
    assert session_result(Outcome.PASS, [tool_call(classification)]) == expected


def test_expected_errors_require_matching_selectors_and_do_not_count_as_friction() -> None:
    call = tool_call(CallClassification.REJECTED, discovery=True)
    expected = ExpectedError(
        tool_name="query",
        classification=CallClassification.REJECTED,
        code="INVALID_FIELD",
        message_pattern="unknown field",
    )
    assert session_result(Outcome.PASS, [call], [expected]) == SessionResult.CLEAN_PASS
    expected.code = "OTHER_ERROR"
    assert session_result(Outcome.PASS, [call], [expected]) == SessionResult.RECOVERED_PASS
    assert session_result(Outcome.FAIL, [call]) == SessionResult.FAIL
    assert session_result(Outcome.UNRESOLVED, []) == SessionResult.UNRESOLVED
    assert session_result(Outcome.FAIL, [], infrastructure=True) == SessionResult.INFRASTRUCTURE


def test_the_first_unexpected_failure_skips_expected_errors_and_other_outcomes() -> None:
    allowed = tool_call(CallClassification.REJECTED)
    calls = [
        tool_call(CallClassification.ACCEPTED_WITH_DATA),
        tool_call(CallClassification.PROTECTIVE_REJECTION),
        allowed,
        tool_call(CallClassification.SERVER_ERROR),
    ]
    expected = ExpectedError(
        tool_name="query", classification=CallClassification.REJECTED, code="INVALID_FIELD"
    )
    assert first_unexpected_failure(calls) == 2
    assert first_unexpected_failure(calls, [expected]) == 3
    assert first_unexpected_failure(calls[:3], [expected]) is None


def test_quotes_are_verbatim_after_whitespace_normalization_and_evidence_is_opt_in() -> None:
    assert verify_quote("checkout\n was slow", "The checkout   was slow at noon.")
    assert not verify_quote("checkout is slow", "checkout was slow")
    assert not verify_quote("payment failed", "checkout was slow", evidence=["payment failed"])
    assert verify_quote(
        "payment failed", "checkout was slow", evidence=["payment failed"], evidence_based=True
    )
    assert not verify_quote("  ", "anything")
    assert not verify_quote(
        "payment failed", "", evidence=["payment", "failed"], evidence_based=True
    )


def test_a_quote_verifies_through_two_copying_slips_and_no_other_change() -> None:
    answer = "**What changed:** The cart service was rolled from `3.1.0` to `3.1.1` at 22:17Z."
    # The judge lowered the capital that follows the answer's bold label (SigNoz, 2026-11-23).
    assert verify_quote("the cart service was rolled from `3.1.0` to `3.1.1`", answer)
    assert verify_quote("the fix held.", "Rolled back. The fix held.")
    # Case anywhere else is part of what was said: an identifier, or a word inside a sentence.
    assert not verify_quote("the Cart service was rolled", answer)
    assert not verify_quote("order t-1 failed", "The order T-1 failed.")
    assert not verify_quote("t-1 failed", "The order T-1 failed.")
    assert not verify_quote("t-1 failed", "**Order:** T-1 failed.")
    assert not verify_quote("t-1 failed", "The order **ID** T-1 failed.")
    assert not verify_quote("the fix held", "It was **not** The fix held.")
    # A name opening the quote keeps its case too.
    assert not verify_quote("checkout", "**service.name:** Checkout")
    assert not verify_quote("checkout failed twice", "**Service:** Checkout failed twice.")
    # So does a query named A, which an article would otherwise match.
    assert not verify_quote("a returned no data", "**Query comparison:** A returned no data")
    # The tool result is JSON text, so its quotation marks are escaped; the judge wrote the mark
    # (ClickStack, 2026-11-22).
    result = '{"pattern":"declined the authorization (code 05)\\" (19, 01:21-01:31 UTC)"}'
    assert verify_quote(
        'declined the authorization (code 05)" (19, 01:21-01:31 UTC)',
        "no such text in the answer",
        evidence=[result],
        evidence_based=True,
    )
    # Only the evidence is read that way: an escaped mark the answer doesn't have isn't its text.
    assert not verify_quote('filter on \\"debug\\"', 'filter on "debug"')
    # A quote that is there as written is found as written, escapes and all.
    assert verify_quote("C:\\\\", "", evidence=['{"path":"C:\\\\"}'], evidence_based=True)
    # A quote that says something else is still not in its source: one digit of a timestamp.
    assert not verify_quote(
        '{"timestamp":1795321360000,"value":1}',
        "",
        evidence=['{"timestamp":1795341360000,"value":1}'],
        evidence_based=True,
    )


def test_numeric_check_accepts_any_valid_path_and_uses_each_paths_tolerance() -> None:
    keys = [
        NumericAnswerKey(
            path_id="spans", check_id="p95", value=100, tolerance=Tolerance(absolute=1)
        ),
        NumericAnswerKey(
            path_id="histogram", check_id="p95", value=120, tolerance=Tolerance(relative=0.1)
        ),
        NumericAnswerKey(
            path_id="spans", check_id="p99", value=500, tolerance=Tolerance(absolute=0)
        ),
    ]
    assert numeric_check(132, "p95", keys)
    assert numeric_check(99, "p95", keys)
    assert not numeric_check(133, "p95", keys)
    assert not numeric_check(500, "p95", keys)
    with pytest.raises(ValueError, match="no numeric answer keys"):
        numeric_check(1, "missing", keys)


def test_zero_and_negative_reference_values_use_absolute_relative_limits() -> None:
    keys = [
        NumericAnswerKey(path_id="a", check_id="count", value=0, tolerance=Tolerance(relative=0.1)),
        NumericAnswerKey(
            path_id="b",
            check_id="delta",
            value=-10,
            tolerance=Tolerance(absolute=0.2, relative=0.1),
        ),
    ]
    assert numeric_check(0, "count", keys)
    assert not numeric_check(0.01, "count", keys)
    assert numeric_check(-9, "delta", keys)
    with pytest.raises(ValueError, match="finite"):
        numeric_check(float("nan"), "count", keys)


def test_decimal_tolerance_boundary_does_not_fail_from_binary_rounding() -> None:
    keys = [
        NumericAnswerKey(
            path_id="spans", check_id="rate", value=0.3, tolerance=Tolerance(absolute=0.1)
        )
    ]
    assert numeric_check(0.4, "rate", keys)
    assert not numeric_check(0.400001, "rate", keys)
    keys[0].tolerance = Tolerance(absolute=0)
    assert not numeric_check(0.30000000000000004, "rate", keys)


def test_grounding_reports_identifiers_absent_from_all_outputs() -> None:
    assert missing_grounding(
        ["checkout", "abc123", '"connection reset"', "payment"],
        ["service=checkout trace=abc123", 'error="connection reset"'],
    ) == ["payment"]
    assert missing_grounding(["check out"], ["check", "out"]) == ["check out"]


def test_retrieval_accepts_the_value_or_all_components_without_number_substring_matches() -> None:
    assert retrieval_check(42, ['{"count": 42.0}'])
    assert not retrieval_check(42, ['{"count": 142}'])
    assert retrieval_check(0.25, ["errors=10", "total=40"], components=[10, 40])
    assert not retrieval_check(0.25, ["errors=10"], components=[10, 40])
    assert not retrieval_check(0.25, [], components=[])
    assert retrieval_check("checkout", ["service=checkout"])
    assert retrieval_check(1000, ["value=1e3"])


def test_tool_snapshot_hash_is_stable_for_mapping_order_but_detects_tool_changes() -> None:
    assert tool_list_hash({"name": "query", "description": "a"}) == tool_list_hash(
        {"description": "a", "name": "query"}
    )
    assert tool_list_hash({"name": "query"}) != tool_list_hash({"name": "lookup"})


def test_served_model_mismatch_rejects_the_record() -> None:
    verify_served_model("haiku", "haiku")
    with pytest.raises(ValueError, match="pinned model"):
        verify_served_model("haiku", "sonnet")


def test_identifiers_an_answer_invents_are_ungrounded() -> None:
    answer = (
        "Trace 4BF92F3577B34DA6A3CE929D0E0E4736 failed; order"
        " 335037b3-d411-11f1-98e2-ba361d9059db never existed."
    )
    found = answer_identifiers(answer)
    assert found == ["4bf92f3577b34da6a3ce929d0e0e4736", "335037b3-d411-11f1-98e2-ba361d9059db"]
    outputs = ['{"traceId": "4bf92f3577b34da6a3ce929d0e0e4736"}']
    assert missing_grounding(found, outputs) == ["335037b3-d411-11f1-98e2-ba361d9059db"]
