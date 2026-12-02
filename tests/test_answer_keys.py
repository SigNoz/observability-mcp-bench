from typing import Any

import pytest
from pydantic import ValidationError

from observability_mcp_bench.answer_keys import (
    Unanswerable,
    VendorRequired,
    build_answer_keys,
    judge_input,
)
from observability_mcp_bench.contracts import Question, RenderedQuestion
from observability_mcp_bench.grading import numeric_check


def question(**changes: Any) -> Question:
    path = {
        "answer_keys": {
            "cost": {
                "column": "cost",
                "computation": "Shipping cost.",
                "tolerance": {"absolute": 0.01},
            }
        },
        "facts": {"tracking": {"column": "tracking", "computation": "Tracking ID."}},
    }
    raw: dict[str, Any] = {
        "id": "order-lookup",
        "text": "What did order {order} cost to ship?",
        "windows": {},
        "values": {"order": "S1.order.order_id"},
        "reference_queries": [
            {"id": "span", "sql": "span", **path},
            {"id": "log", "sql": "log", **path},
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
        **changes,
    }
    return Question.model_validate(raw)


RENDERED = RenderedQuestion(
    question_id="order-lookup",
    text="What did order o-1 cost to ship?",
    windows={},
    reference_queries={"span": "span", "log": "log"},
)


Rows = dict[str, list[dict[str, Any]]]


def test_each_path_keys_numbers_and_fills_its_facts_into_the_checks() -> None:
    rows: Rows = {
        "span": [{"cost": 23.85, "tracking": "t-1"}],
        "log": [{"cost": "23.85", "tracking": "t-1"}],
    }
    keys = build_answer_keys(question(), RENDERED, rows.__getitem__)
    assert [(key.path_id, key.value) for key in keys.numeric] == [("span", 23.85), ("log", 23.85)]
    assert keys.checks[1].text == "Gives the tracking ID t-1."
    assert numeric_check(23.849, "cost", keys.numeric)
    graded = judge_input(question(), RENDERED, keys, "It cost 23.85 EUR, tracking t-1.")
    assert graded.checks == keys.checks and graded.numeric_answer_keys == keys.numeric


def test_a_list_of_values_keys_each_near_tied_answer() -> None:
    rows: Rows = {
        "span": [{"cost": [17.9, 12.2], "tracking": "t-1"}],
        "log": [{"cost": 17.9, "tracking": "t-1"}],
    }
    keys = build_answer_keys(question(), RENDERED, rows.__getitem__)
    assert [key.value for key in keys.numeric] == [17.9, 12.2, 17.9]
    assert numeric_check(12.2, "cost", keys.numeric) and not numeric_check(
        15.0, "cost", keys.numeric
    )


def test_a_path_limited_to_some_vendors_keys_only_their_runs() -> None:
    limited = question(
        reference_queries=[
            {**question().reference_queries[0].model_dump(), "id": "span"},
            {**question().reference_queries[1].model_dump(), "id": "log", "vendors": ["grafana"]},
        ]
    )
    rows: Rows = {"span": [{"cost": 1, "tracking": "t-1"}], "log": [{"cost": 2, "tracking": "t-1"}]}
    ran: list[str] = []

    def run(sql: str) -> list[dict[str, Any]]:
        ran.append(sql)
        return rows[sql]

    keys = build_answer_keys(limited, RENDERED, run, vendor="Grafana")
    assert [key.value for key in keys.numeric] == [1, 2]
    ran.clear()
    keys = build_answer_keys(limited, RENDERED, run, vendor="signoz")
    # Another vendor's run neither keys the path nor runs its query.
    assert [key.value for key in keys.numeric] == [1] and ran == ["span"]
    with pytest.raises(VendorRequired, match="only for grafana"):
        build_answer_keys(limited, RENDERED, run)
    # A misspelled vendor is refused rather than read as another vendor's run.
    with pytest.raises(VendorRequired, match="isn't a vendor"):
        build_answer_keys(limited, RENDERED, run, vendor="graffana")
    # The YAML names vendors as runs do; another spelling is refused when the question loads.
    with pytest.raises(ValidationError):
        question(reference_queries=[{"id": "span", "sql": "span", "vendors": ["Grafana"]}])


def test_paths_that_disagree_each_stay_a_valid_answer() -> None:
    rows: Rows = {"span": [{"cost": 1, "tracking": "t-1"}], "log": [{"cost": 1, "tracking": "t-2"}]}
    keys = build_answer_keys(question(), RENDERED, rows.__getitem__)
    assert keys.checks[1].text == (
        "Gives the tracking ID t-1."
        " Equally valid from another data path: Gives the tracking ID t-2."
    )


@pytest.mark.parametrize(
    "span_rows,reason",
    [
        ([], "returned no rows"),
        ([{"cost": None, "tracking": "t"}], "not a number"),
        ([{"cost": "nan", "tracking": "t"}], "not a finite number"),
        ([{"cost": 1, "tracking": None}], "is null"),
        ([{"cost": 1, "tracking": "t"}] * 2, "keyed paths return one"),
        ([{"cost": [], "tracking": "t"}], "empty list"),
        ([{"cost": [1, None], "tracking": "t"}], "not a number"),
    ],
)
def test_a_run_without_the_evidence_leaves_the_question_unkeyed(
    span_rows: list[dict[str, Any]], reason: str
) -> None:
    rows: Rows = {"span": span_rows, "log": [{"cost": 1, "tracking": "t"}]}
    with pytest.raises(Unanswerable, match=reason):
        build_answer_keys(question(), RENDERED, rows.__getitem__)


def test_evidence_only_paths_need_rows_but_key_nothing() -> None:
    evidence = question(
        reference_queries=[{"id": "span", "sql": "span"}],
        checks=[
            {
                "id": "cause",
                "tier": "critical",
                "decider": "judge",
                "category": "reasoning",
                "missing_verdict": "NOT_MET",
                "text": "Names the cause.",
            }
        ],
    )
    rendered = RENDERED.model_copy(update={"reference_queries": {"span": "span"}})
    found: Rows = {"span": [{"service": "a"}, {"service": "b"}]}
    keys = build_answer_keys(evidence, rendered, found.__getitem__)
    assert keys.numeric == [] and keys.paths[0].rows == 2 and keys.checks == evidence.checks
    with pytest.raises(Unanswerable, match="no rows"):
        build_answer_keys(evidence, rendered, {"span": []}.__getitem__)
