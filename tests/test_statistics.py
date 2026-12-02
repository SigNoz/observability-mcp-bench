import pytest

from observability_mcp_bench.contracts import QuestionSet, SessionResult, TokenUsage, Trial
from observability_mcp_bench.statistics import (
    aggregate_pass_k,
    compare_efficiency,
    critical_failure_rate,
    incident_bootstrap,
    mean_score,
    paired_incident_bootstrap,
    pass_at_k,
    pass_power_k,
    pass_rate,
    reliability_by_vendor,
)


def trial(
    question: str,
    result: SessionResult | None,
    *,
    vendor: str = "signoz",
    incident: str = "incident-a",
    score: float | None = 1,
    cost: float = 0,
    tokens: int = 0,
    seconds: float = 0,
    calls: int = 0,
    turns: int = 0,
    critical_failure: bool = False,
    applicable: bool = True,
    question_set: QuestionSet = QuestionSet.PUBLIC,
) -> Trial:
    return Trial(
        question_id=question,
        incident=incident,
        vendor=vendor,
        variant_id=vendor,
        model="haiku",
        set=question_set,
        tags={"capability:lookup"},
        result=result,
        score=score,
        cost_usd=cost,
        tokens=TokenUsage(input=tokens),
        session_time_seconds=seconds,
        tool_calls=calls,
        model_turns=turns,
        critical_failure=critical_failure,
        applicable=applicable,
    )


def test_quality_metrics_average_questions_and_exclude_infrastructure_but_not_unresolved() -> None:
    trials = [
        trial("a", SessionResult.CLEAN_PASS, score=1),
        trial("a", SessionResult.FAIL, score=0.5, critical_failure=True),
        trial("b", SessionResult.UNRESOLVED, score=0),
        trial("b", SessionResult.INFRASTRUCTURE, score=1),
        trial("c", None),
    ]
    assert pass_rate(trials) == 0.25
    assert mean_score(trials) == 0.375
    assert critical_failure_rate(trials) == 0.25
    assert reliability_by_vendor(trials) == {"signoz": 0.6}
    assert pass_rate([]) is None
    assert mean_score([trial("a", SessionResult.UNRESOLVED, score=None)]) is None


def test_all_question_pass_rate_counts_unsupported_questions_as_failed() -> None:
    trials = [trial("a", SessionResult.CLEAN_PASS), trial("b", None, applicable=False)]
    assert pass_rate(trials) == 1
    assert pass_rate(trials, include_not_applicable=True) == 0.5
    assert reliability_by_vendor(trials) == {"signoz": 1}


def test_pass_at_k_and_pass_power_k_use_combinations_then_average_questions() -> None:
    assert pass_at_k(5, 2, 2) == 0.7
    assert pass_power_k(5, 2, 2) == 0.1
    assert pass_at_k(3, 0, 3) == 0
    assert pass_power_k(3, 3, 3) == 1
    trials = (
        [trial("a", SessionResult.CLEAN_PASS)] * 2
        + [trial("a", SessionResult.FAIL)]
        + [trial("b", SessionResult.CLEAN_PASS)] * 3
    )
    assert aggregate_pass_k(trials, 2) == 1
    assert aggregate_pass_k(trials, 2, all_must_pass=True) == pytest.approx(2 / 3)


@pytest.mark.parametrize("n,c,k", [(3, 4, 1), (3, 1, 4), (3, 1, 0), (0, 0, 1), (3, -1, 1)])
def test_invalid_k_or_success_counts_are_not_silently_clamped(n: int, c: int, k: int) -> None:
    with pytest.raises(ValueError):
        pass_at_k(n, c, k)
    with pytest.raises(ValueError):
        pass_power_k(n, c, k)


def test_vendor_reliability_uses_scheduled_sessions_and_counts_quality_failures_as_reliable() -> (
    None
):
    trials = [
        trial("a", SessionResult.CLEAN_PASS),
        trial("a", SessionResult.INFRASTRUCTURE),
        trial("a", SessionResult.FAIL, vendor="other"),
        trial("a", None, vendor="other"),
        trial("b", SessionResult.UNRESOLVED, vendor="other"),
    ]
    assert reliability_by_vendor(trials) == {"signoz": 0.5, "other": pytest.approx(2 / 3)}
    with pytest.raises(ValueError, match="one vendor"):
        pass_rate(trials)


def test_seeded_bootstrap_resamples_incidents_with_question_and_vendor_pairing() -> None:
    left = [
        trial("a", SessionResult.CLEAN_PASS),
        trial("b", SessionResult.CLEAN_PASS),
        trial("c", SessionResult.FAIL, incident="incident-b"),
    ]
    right = [
        trial("a", SessionResult.FAIL, vendor="other"),
        trial("b", SessionResult.FAIL, vendor="other"),
        trial("c", SessionResult.CLEAN_PASS, incident="incident-b", vendor="other"),
    ]
    result = paired_incident_bootstrap(left, right, seed=42, resamples=100)
    assert result.estimate == pytest.approx(1 / 3)
    assert result.lower == -1
    assert result.upper == 1
    assert result.incidents == 2
    assert result.questions == 3
    assert result == paired_incident_bootstrap(left, right, seed=42, resamples=100)


def test_quality_error_bars_keep_incidents_together_and_weight_questions_not_attempts() -> None:
    trials = (
        [trial("a", SessionResult.CLEAN_PASS, score=1)] * 20
        + [trial("b", SessionResult.FAIL, score=0.6)]
        + [trial("c", SessionResult.FAIL, incident="incident-b", score=0.4)]
        + [trial("infra", SessionResult.INFRASTRUCTURE, incident="excluded")]
        + [trial("unsupported", None, incident="excluded", applicable=False)]
    )
    passed = incident_bootstrap(trials, seed=42, resamples=200)
    score = incident_bootstrap(trials, seed=42, resamples=200, metric="score")
    assert passed and score
    assert passed.estimate == pass_rate(trials) == pytest.approx(1 / 3)
    # The two questions in incident-a travel together: their mean cannot exceed 0.5.
    assert passed.lower == 0 and passed.upper == 0.5
    assert passed.questions == 3 and passed.incidents == 2
    assert score.estimate == mean_score(trials) == pytest.approx(2 / 3)
    assert score.lower == 0.4 and score.upper == 0.8
    assert passed == incident_bootstrap(list(reversed(trials)), seed=42, resamples=200)


def test_quality_intervals_leave_insufficient_incident_coverage_unknown() -> None:
    one = [trial("a", SessionResult.CLEAN_PASS)] * 20
    assert incident_bootstrap([], seed=0) is None
    assert incident_bootstrap(one, seed=0) is None
    trials = [*one, trial("b", SessionResult.FAIL, incident="incident-b", score=None)]
    assert incident_bootstrap(trials, seed=0) is not None
    assert incident_bootstrap(trials, seed=0, metric="score") is None
    with pytest.raises(ValueError, match="exactly one incident"):
        incident_bootstrap([*one, trial("a", SessionResult.FAIL, incident="different")], seed=0)
    with pytest.raises(ValueError, match="positive resamples"):
        incident_bootstrap(trials, seed=0, resamples=0)
    with pytest.raises(ValueError, match="one vendor"):
        incident_bootstrap([*one, trial("b", SessionResult.FAIL, vendor="other")], seed=0)


def test_single_incident_cannot_gain_fake_precision_from_many_sessions() -> None:
    left = [trial("a", SessionResult.CLEAN_PASS)] * 20 + [trial("a", SessionResult.FAIL)] * 20
    right = [trial("a", SessionResult.FAIL, vendor="other")] * 40
    result = paired_incident_bootstrap(left, right, seed=7, resamples=100)
    assert result.estimate == result.lower == result.upper == 0.5


def test_bootstrap_rejects_unpaired_questions_or_inconsistent_incidents() -> None:
    left = [trial("a", SessionResult.CLEAN_PASS)]
    with pytest.raises(ValueError, match="same nonempty"):
        paired_incident_bootstrap(left, [trial("b", SessionResult.FAIL, vendor="other")], seed=0)
    with pytest.raises(ValueError, match="shared incident"):
        paired_incident_bootstrap(
            left, [trial("a", SessionResult.FAIL, vendor="other", incident="different")], seed=0
        )


def test_efficiency_uses_shared_successes_and_cost_per_correct_includes_failed_spend() -> None:
    left = [
        trial("shared", SessionResult.CLEAN_PASS, cost=2, tokens=100, seconds=20, calls=2),
        trial("shared", SessionResult.FAIL, cost=3, tokens=300),
        trial("only-left", SessionResult.CLEAN_PASS, cost=1, tokens=50),
    ]
    right = [
        trial(
            "shared",
            SessionResult.RECOVERED_PASS,
            vendor="other",
            cost=4,
            tokens=200,
            seconds=40,
            calls=4,
            turns=3,
        ),
        trial("only-left", SessionResult.FAIL, vendor="other", cost=6, tokens=600),
    ]
    efficiency = compare_efficiency(left, right)
    assert efficiency.shared_correct_questions == ["shared"]
    assert efficiency.left.tokens_per_correct_session == 100
    assert efficiency.right.tokens_per_correct_session == 200
    assert efficiency.left.seconds_per_correct_session == 20
    assert efficiency.right.calls_per_correct_session == 4
    assert efficiency.right.turns_per_correct_session == 3
    assert efficiency.left.all_session_tokens == 450
    assert efficiency.left.cost_per_correct_answer == 3
    assert efficiency.right.cost_per_correct_answer == 10
    empty = compare_efficiency(
        [trial("a", SessionResult.FAIL)], [trial("a", SessionResult.FAIL, vendor="other")]
    )
    assert empty.left.tokens_per_correct_session is None
    assert empty.left.cost_per_correct_answer is None
