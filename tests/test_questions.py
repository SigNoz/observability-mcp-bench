from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from observability_mcp_bench.config import BenchmarkConfig
from observability_mcp_bench.contracts import OffsetWindow, Question, Tolerance
from observability_mcp_bench.questions import lint_question, load_question, render_question


def test_named_variants_merge_client_and_settings_but_replace_lists() -> None:
    config = BenchmarkConfig.model_validate(
        {
            "base": {
                "vendor": "signoz",
                "server": {"kind": "git", "ref": "baseline"},
                "client": {"binary_path": "/opt/claude", "version": "2.1.307", "flags": ["--bare"]},
                "model": "haiku",
                "effort": "high",
                "enabled_toolsets": ["logs", "metrics"],
                "extra_settings": {"tool_search": True, "timeout": 60},
            },
            "variants": {
                "baseline": {},
                "candidate": {
                    "server": {"kind": "url", "url": "https://mcp.example.test"},
                    "client": {"flags": []},
                    "enabled_toolsets": ["logs"],
                    "extra_settings": {"tool_search": False},
                },
            },
        }
    )
    candidate = config.resolve("candidate")
    assert candidate.id == "candidate"
    assert candidate.client.version == "2.1.307"
    assert candidate.client.flags == []
    assert candidate.enabled_toolsets == ["logs"]
    assert candidate.server.kind == "url"
    assert candidate.extra_settings == {"tool_search": False, "timeout": 60}
    assert config.resolve("baseline").enabled_toolsets == ["logs", "metrics"]
    config.variants["candidate"].client = None
    with pytest.raises(ValidationError):
        config.resolve("candidate")


def test_client_requires_a_pinned_absolute_binary_and_version() -> None:
    raw = yaml.safe_load((Path(__file__).parents[1] / "examples/config.yaml").read_text())
    raw["base"]["client"]["binary_path"] = "claude"
    with pytest.raises(ValidationError, match="absolute"):
        BenchmarkConfig.model_validate(raw)


@pytest.mark.parametrize(
    "text",
    [
        "Calls tool signoz_query_traces.",
        "The answer uses tool output.",
        "Invoke the MCP tool to find the result.",
        "The agent should query using the trace tool.",
    ],
)
def test_linter_rejects_rubrics_that_grade_tool_method(question: Question, text: str) -> None:
    question.checks[0].text = text
    assert any("method" in error for error in lint_question(question))


def test_linter_accepts_correctness_backed_by_evidence(question: Question) -> None:
    question.checks[0].text = "The root cause is checkout, backed by retrieved data."
    assert lint_question(question) == []


@pytest.mark.parametrize(
    "change,expected",
    [
        ("no-critical", "critical"),
        ("duplicate-check", "unique"),
        ("missing-key", "answer keys"),
        ("unknown-window", "unknown window"),
        ("duplicate-path", "data path IDs"),
    ],
)
def test_question_lint_reports_unsafe_rubrics(
    question: Question, change: str, expected: str
) -> None:
    if change == "no-critical":
        raw = question.model_dump()
        raw["checks"][0]["tier"] = "major"
        question = Question.model_validate(raw)
    elif change == "duplicate-check":
        question.checks.append(question.checks[0])
    elif change == "missing-key":
        question.reference_queries[0].answer_keys.clear()
    elif change == "unknown-window":
        question.text = "During {missing.start}?"
    else:
        question.reference_queries.append(question.reference_queries[0])
    assert any(expected in error for error in lint_question(question))


@pytest.mark.parametrize("start,end", [(0, 0), (10, 0), (True, 10), (0.5, 10), (0, float("inf"))])
def test_offsets_reject_empty_reversed_or_noninteger_windows(start: object, end: object) -> None:
    with pytest.raises(ValidationError):
        OffsetWindow.model_validate(
            {"anchor": "fault", "start_offset_seconds": start, "end_offset_seconds": end}
        )


@pytest.mark.parametrize(
    "raw", [{}, {"absolute": -1}, {"relative": float("nan")}, {"absolute": float("inf")}]
)
def test_tolerances_require_finite_nonnegative_limits(raw: dict[str, float]) -> None:
    with pytest.raises(ValidationError):
        Tolerance.model_validate(raw)


def test_rendering_resolves_fault_offsets_to_the_second_in_question_and_sql(
    question: Question,
) -> None:
    question.windows["fault"].start_offset_seconds = -60
    rendered = render_question(
        question,
        {
            "checkout-fault.start": datetime(
                2026, 10, 27, 12, 0, 0, 734512, tzinfo=timezone(timedelta(hours=5, minutes=30))
            )
        },
    )
    # A person names times to the second, so the anchor's fraction of a second is dropped.
    assert rendered.text == (
        "What was checkout's p95 latency during [2026-10-27T06:29:00Z, 2026-10-27T06:40:00Z)?"
    )
    assert "Timestamp >= '2026-10-27T06:29:00Z'" in rendered.reference_queries["raw-spans"]
    assert "Timestamp < '2026-10-27T06:40:00Z'" in rendered.reference_queries["raw-spans"]


def test_rendering_rejects_missing_or_naive_schedule_anchors(question: Question) -> None:
    with pytest.raises(ValueError, match="anchor"):
        render_question(question, {})
    with pytest.raises(ValueError, match="UTC offset"):
        render_question(question, {"checkout-fault.start": datetime(2026, 10, 27)})


def test_yaml_loader_rejects_duplicate_keys_and_invalid_rubrics(tmp_path: Path) -> None:
    path = tmp_path / "question.yaml"
    path.write_text("id: first\nid: second\n")
    with pytest.raises(ValueError, match="duplicate YAML key"):
        load_question(path)
    source = (Path(__file__).parents[1] / "examples/question.yaml").read_text()
    path.write_text(source.replace("tier: critical", "tier: minor"))
    with pytest.raises(ValueError, match="critical"):
        load_question(path)


def test_malformed_yaml_is_reported_as_a_question_validation_error(tmp_path: Path) -> None:
    path = tmp_path / "question.yaml"
    path.write_text("text: [unfinished\n")
    with pytest.raises(ValueError, match="invalid question YAML"):
        load_question(path)


def test_windows_can_end_at_another_anchor_and_text_names_scripted_values(
    question: Question,
) -> None:
    raw = question.model_dump(mode="json")
    raw["windows"]["fault"] = {
        "anchor": "checkout-fault.start",
        "start_offset_seconds": 0,
        "end_anchor": "checkout-fault.end",
        "end_offset_seconds": 0,
    }
    raw["values"] = {"user": "S1.expired-1.user_id"}
    raw["text"] = "Why did {user}'s checkout fail during {fault}?"
    scripted = Question.model_validate(raw)
    start = datetime(2026, 10, 27, 9, tzinfo=UTC)
    schedule = {"checkout-fault.start": start, "checkout-fault.end": start + timedelta(hours=1)}
    rendered = render_question(scripted, schedule, {"S1.expired-1.user_id": "u-42"})
    assert rendered.text == (
        "Why did u-42's checkout fail during [2026-10-27T09:00:00Z, 2026-10-27T10:00:00Z)?"
    )
    with pytest.raises(ValueError, match="missing scripted-traffic value"):
        render_question(scripted, schedule, {})
    with pytest.raises(ValueError, match="start must precede end"):
        collapsed = {**schedule, "checkout-fault.end": start}
        render_question(scripted, collapsed, {"S1.expired-1.user_id": "u"})


def test_checks_may_name_only_facts_every_data_path_computes(question: Question) -> None:
    raw = question.model_dump(mode="json")
    raw["checks"].append(
        {
            "id": "product",
            "tier": "major",
            "decider": "judge",
            "category": "reasoning",
            "missing_verdict": "NOT_MET",
            "text": "Names {product_id} as the failing product.",
        }
    )
    assert lint_question(Question.model_validate(raw)) == [
        "check product: facts not on every path: ['product_id']"
    ]
    raw["reference_queries"][0]["facts"] = {
        "product_id": {"column": "product", "computation": "The failing product's ID."}
    }
    assert lint_question(Question.model_validate(raw)) == []


def test_a_live_question_counts_back_from_when_it_is_asked(question: Question) -> None:
    raw = question.model_dump(mode="json")
    raw["ask"] = {"anchor": "checkout-fault.start", "offset_seconds": 300}
    assert any("relative" in error for error in lint_question(Question.model_validate(raw)))
    raw["text"] = "We released checkout about 5 minutes ago. Is it healthy?"
    asked_early = Question.model_validate(raw)
    assert lint_question(asked_early) == []
    start = {"checkout-fault.start": datetime(2026, 10, 27, 9, tzinfo=UTC)}
    # Its key can't use data from after the moment it's asked.
    with pytest.raises(ValueError, match="after the question is asked: fault"):
        render_question(asked_early, start)
    raw["ask"]["offset_seconds"] = 600
    rendered = render_question(Question.model_validate(raw), start)
    assert rendered.asked_at == datetime(2026, 10, 27, 9, 10, tzinfo=UTC)
