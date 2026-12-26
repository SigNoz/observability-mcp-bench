import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from observability_mcp_bench import cli, comparison, html_report
from observability_mcp_bench.answer_keys import AnswerKeys, PathResult, RunAnswerKeys
from observability_mcp_bench.contracts import (
    BackstopAnswer,
    CallClassification,
    CheckVerdict,
    Outcome,
    Question,
    SessionRecord,
    SessionResult,
    Verdict,
)
from observability_mcp_bench.judge import GradedSession
from observability_mcp_bench.questions import load_question
from observability_mcp_bench.report import Attempt, report, trial
from observability_mcp_bench.vendors import cx_cli

ROOT = Path(__file__).parents[1]
RECORD = SessionRecord.model_validate(
    json.loads((ROOT / "tests/fixtures/harness/live-client-check.json").read_text())["record"]
)
QUESTION = load_question(ROOT / "examples/question.yaml")
GRADED = GradedSession(
    question_id=QUESTION.id,
    judge_model="judge",
    outcome=Outcome.PASS,
    score=1.0,
    verdicts=[CheckVerdict(check_id="latency", verdict=Verdict.MET, quote="", reason="Right.")],
    forbidden=[],
    backstop=BackstopAnswer(core_question_wrong=False, quote="", reason="Right."),
    unverified_quotes=[],
)


def test_a_graded_pass_is_a_passing_trial_unless_a_safety_stop_ended_it() -> None:
    passed = trial(RECORD, GRADED, QUESTION)
    assert passed.passed and passed.vendor == "probe" and "incident:checkout-fault" in passed.tags
    stopped = trial(RECORD.model_copy(update={"stop_reason": "cost_cap"}), GRADED, QUESTION)
    assert stopped.result == SessionResult.FAIL
    assert "| 100% (1 of 1) |" in report([passed])
    assert "| 0% (0 of 1) |" in report([stopped])


def test_the_html_report_embeds_each_session_and_no_answer_can_end_its_script(
    tmp_path: Path,
) -> None:
    hostile = RECORD.model_copy(
        update={"final_answer": "<!-- <script> </script><script>alert(1)</script>"}
    )
    folder = tmp_path / RECORD.variant_id
    folder.mkdir()
    (folder / "q-1.json").write_text(hostile.model_dump_json())
    (folder / "q-1.grade.json").write_text(GRADED.model_dump_json())
    data = html_report.report_data(tmp_path, {RECORD.question_id: QUESTION})
    session = data["questions"][0]["sessions"][0]
    result = trial(RECORD, GRADED, QUESTION).result
    assert data["variants"][0]["passed"] == 1 and result and session["result"] == result.value
    assert session["checks"][0]["tier"] and len(session["calls"]) == len(RECORD.tool_calls)
    page = html_report.render(data)
    opening = '<script id="bench-data" type="application/json">'
    payload = page.split(opening)[1].split("</script>")[0]
    assert "<" not in payload
    assert json.loads(payload)["questions"][0]["sessions"][0]["answer"] == hostile.final_answer


def test_a_report_named_with_title_carries_it_and_one_without_keeps_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    records = tmp_path / "sessions"
    (records / RECORD.variant_id).mkdir(parents=True)
    (records / RECORD.variant_id / "q-1.json").write_text(RECORD.model_dump_json())
    (records / RECORD.variant_id / "q-1.grade.json").write_text(GRADED.model_dump_json())
    base = ["bench", "report", str(ROOT / "examples/question.yaml"), "--records", str(records)]
    title = ["--title", "SigNoz v0.151.0 with MCP <v1>"]
    monkeypatch.setattr(sys, "argv", [*base, *title])
    cli.main()
    assert capsys.readouterr().out.startswith("# SigNoz v0.151.0 with MCP <v1>\n\n| Variant |")
    monkeypatch.setattr(sys, "argv", base)
    cli.main()
    assert capsys.readouterr().out.startswith("| Variant |")
    for name, extra in (("named.html", title), ("plain.html", [])):
        monkeypatch.setattr(sys, "argv", [*base, "--html", str(tmp_path / name), *extra])
        cli.main()
    assert (
        "<title>SigNoz v0.151.0 with MCP &lt;v1&gt;</title>"
        in (tmp_path / "named.html").read_text()
    )
    assert f"<title>{html_report.DEFAULT_TITLE}</title>" in (tmp_path / "plain.html").read_text()
    note = "Trial data in Frequent Search only. Default sources returned zero rows."
    monkeypatch.setattr(sys, "argv", [*base, "--configuration-note", note])
    cli.main()
    assert f"> **Configuration.** {note}\n\n| Variant |" in capsys.readouterr().out
    path = tmp_path / "trial.html"
    monkeypatch.setattr(sys, "argv", [*base, "--configuration-note", note, "--html", str(path)])
    cli.main()
    assert f'"configuration_note": "{note}"' in path.read_text()
    assert '"configuration_note":' not in (tmp_path / "plain.html").read_text()


def test_the_html_report_shows_unscored_questions_and_the_rubric_as_the_run_keyed_it(
    tmp_path: Path,
) -> None:
    folder = tmp_path / RECORD.variant_id
    folder.mkdir()
    for question_id in ("keyed", "unscored"):
        record = RECORD.model_copy(
            update={
                "question_id": question_id,
                "rendered_question": RECORD.rendered_question.model_copy(
                    update={"question_id": question_id}
                ),
            }
        )
        (folder / f"{question_id}-2.json").write_text(record.model_dump_json())
        (folder / f"{question_id}-2.grade.json").write_text(GRADED.model_dump_json())
    keyed = AnswerKeys(
        question_id="keyed",
        paths=[PathResult(path_id="raw-spans", rows=1, row={"p95_ms": 12})],
        numeric=[],
        checks=[QUESTION.checks[0].model_copy(update={"text": "The p95 is about 12 ms."})],
    )
    keys = RunAnswerKeys(keys=[keyed], excluded={"unscored": "SigNoz's data differs"})
    catalog = {q: QUESTION.model_copy(update={"id": q}) for q in ("keyed", "unscored")}
    data = html_report.report_data(tmp_path, catalog, keys)
    assert data["run"]["questions"] == 1 and data["variants"][0]["sessions"] == 1
    shown = {q["id"]: q for q in data["questions"]}
    assert not shown["unscored"]["scored"]
    assert shown["unscored"]["excluded"] == "SigNoz's data differs"
    rubric = shown["keyed"]["rubric"]
    assert rubric["checks"][0]["text"] == "The p95 is about 12 ms."
    assert rubric["checks"][0]["template"] == QUESTION.checks[0].text
    assert rubric["paths"][0]["row"] == {"p95_ms": 12}
    session = shown["keyed"]["sessions"][0]
    assert session["id"] == RECORD.id and session["pass"] == 2


def test_a_session_whose_mcp_server_never_connected_is_infrastructure_not_a_failure() -> None:
    # Claude Code started the server, but it stayed pending: the agent had no vendor tools.
    stranded = RECORD.model_copy(
        update={
            "tool_list": ["Read", "ToolSearch"],
            "init_event": {"mcp_servers": [{"name": "probe", "status": "pending"}]},
            "tool_calls": [c for c in RECORD.tool_calls if not c.name.startswith("mcp__")],
        }
    )
    failed = GRADED.model_copy(update={"outcome": Outcome.FAIL, "score": 0.0})
    result = trial(stranded, failed, QUESTION)
    assert result.result == SessionResult.INFRASTRUCTURE and result.vendor == "probe"
    assert not result.passed


def test_a_connected_client_refusal_is_infrastructure_without_an_answer() -> None:
    refused = RECORD.model_copy(
        update={
            "init_event": {"mcp_servers": [{"name": "probe", "status": "connected"}]},
            "session_result": SessionResult.INFRASTRUCTURE,
            "model_verified": False,
            "model_turns": 0,
            "tool_calls": [],
            "client_exit_code": 1,
            "final_answer": "Subscription limit reached.",
        }
    )
    failed = GRADED.model_copy(update={"outcome": Outcome.FAIL, "score": 0.0})
    result = trial(refused, failed, QUESTION)
    assert result.vendor == "probe" and result.result == SessionResult.INFRASTRUCTURE
    assert not result.quality_eligible
    data = html_report.from_attempts([Attempt(refused, failed, QUESTION, 1, None)], {})
    session = data["questions"][0]["sessions"][0]
    assert session["model"] == "Client error before first turn"
    assert session["answer"] == refused.final_answer
    for stop in ("wall_clock", "cost_cap"):
        stopped = refused.model_copy(update={"stop_reason": stop})
        assert trial(stopped, failed, QUESTION).result == SessionResult.FAIL

    # A prior flag alone must not override work reclassified from saved evidence.
    for update in (
        {"session_result": None},
        {"client_exit_code": None},
        {"client_exit_code": 0},
        {"model_verified": True},
        {"model_turns": 1},
        {"tool_calls": RECORD.tool_calls},
    ):
        attempt = refused.model_copy(update=update)
        assert trial(attempt, failed, QUESTION).result == SessionResult.FAIL


def test_refused_or_foreign_calls_dont_show_a_server_connected() -> None:
    # Pending at init with no vendor tool listed: a call the client refused as an unknown tool, or
    # a call in another server's namespace, is no evidence that the started server connected.
    vendor_call = next(c for c in RECORD.tool_calls if c.name.startswith("mcp__probe__"))
    refused = vendor_call.model_copy(
        update={
            "raw_result_text": "<tool_use_error>Error: No such tool available: "
            "mcp__probe__invented</tool_use_error>",
            "is_error": True,
        }
    )
    foreign = vendor_call.model_copy(update={"name": "mcp__other__large_result"})
    others = [c for c in RECORD.tool_calls if not c.name.startswith("mcp__")]
    failed = GRADED.model_copy(update={"outcome": Outcome.FAIL, "score": 0.0})
    for call in (refused, foreign):
        stranded = RECORD.model_copy(
            update={
                "tool_list": ["Read", "ToolSearch"],
                "init_event": {"mcp_servers": [{"name": "probe", "status": "pending"}]},
                "tool_calls": [call, *others],
            }
        )
        result = trial(stranded, failed, QUESTION)
        assert result.result == SessionResult.INFRASTRUCTURE and result.vendor == "probe"


def test_a_server_that_connected_after_init_and_was_used_counts_as_connected() -> None:
    # Pending at init, so no vendor tool in the init list, but its tools arrived later and the
    # agent called them (Sentry's hosted server, 2026-11-25): graded like any other session.
    late = RECORD.model_copy(
        update={
            "tool_list": ["Read", "ToolSearch"],
            "init_event": {"mcp_servers": [{"name": "probe", "status": "pending"}]},
        }
    )
    assert any(c.name.startswith("mcp__probe__") for c in late.tool_calls)
    result = trial(late, GRADED, QUESTION)
    assert result.result != SessionResult.INFRASTRUCTURE and result.vendor == "probe"
    assert result.passed


def test_questions_reading_a_signal_the_vendor_lacks_are_marked_but_still_scored() -> None:
    def reading(*tables: str) -> Question:
        base = QUESTION.reference_queries[0]
        queries = [base.model_copy(update={"sql": f"SELECT count() FROM {t}"}) for t in tables]
        return QUESTION.model_copy(update={"reference_queries": queries})

    only = html_report.not_applicable(reading("otel.metrics_gauge_dedup"), {"sentry"})
    partly = html_report.not_applicable(
        reading("otel.logs_dedup", "otel.metrics_gauge_dedup"), {"sentry"}
    )
    assert only and "no metrics" in only and "only in metrics" in only and "scored" in only
    assert partly and "partly in metrics" in partly
    assert html_report.not_applicable(reading("otel.traces_dedup"), {"sentry"}) is None
    assert html_report.not_applicable(reading("otel.metrics_gauge_dedup"), {"signoz"}) is None


@pytest.fixture
def comparison_files(tmp_path: Path) -> tuple[Path, Path]:
    questions = tmp_path / "questions"
    questions.mkdir()
    catalog = [
        QUESTION.model_copy(update={"id": name})
        for name in ["first", "second", "excluded", "infrastructure", "metrics", "metrics-too"]
    ]
    for i in [-2, -1]:
        catalog[i] = catalog[i].model_copy(
            update={
                "reference_queries": [
                    QUESTION.reference_queries[0].model_copy(
                        update={"sql": "SELECT count() FROM otel.metrics_gauge_dedup"}
                    )
                ]
            }
        )
    for question in catalog:
        (questions / f"{question.id}.yaml").write_text(
            yaml.safe_dump(question.model_dump(mode="json"))
        )
    records = tmp_path / "run/sessions" / RECORD.variant_id
    records.mkdir(parents=True)
    for name in [
        "first-1",
        "first-2",
        "second-1",
        "excluded-1",
        "infrastructure-1",
        "metrics-1",
        "metrics-too-1",
    ]:
        question_id = name.rsplit("-", 1)[0]
        updates = {
            "question_id": question_id,
            "rendered_question": RECORD.rendered_question.model_copy(
                update={"question_id": question_id}
            ),
        }
        if question_id == "infrastructure":
            updates.update(
                {
                    "tool_list": ["Read"],
                    "init_event": {"mcp_servers": [{"name": "probe", "status": "pending"}]},
                    # Never connected: the agent called none of the server's tools either (the
                    # one vendor call becomes a client tool, keeping the fixture's ten calls).
                    "tool_calls": [
                        c.model_copy(update={"name": "Read"}) if c.name.startswith("mcp__") else c
                        for c in RECORD.tool_calls
                    ],
                }
            )
        if question_id in {"first", "excluded"}:
            # `first` (scored) turns its seventh call, a protectively rejected `Read`, into a call
            # to the vendor's tool; `excluded` (not scored) turns its fourth, a rejected `Read`.
            position = 6 if question_id == "first" else 3
            updates["tool_calls"] = [
                c.model_copy(update={"name": "mcp__probe__query"}) if i == position else c
                for i, c in enumerate(RECORD.tool_calls)
            ]
        record = RECORD.model_copy(update=updates)
        grade = GRADED.model_copy(update={"question_id": question_id})
        if question_id == "second":
            grade = grade.model_copy(update={"outcome": Outcome.FAIL, "score": 0.0})
        (records / f"{name}.json").write_text(record.model_dump_json())
        (records / f"{name}.grade.json").write_text(grade.model_dump_json())
    keys = RunAnswerKeys(
        keys=[AnswerKeys(question_id=q.id, checks=q.checks, numeric=[], paths=[]) for q in catalog],
        excluded={"excluded": "vendor data differs"},
    )
    (tmp_path / "keys.json").write_text(keys.model_dump_json())
    config = tmp_path / "comparison.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "questions": "questions",
                "grading": {"primary": {"model": "judge", "effort": "xhigh"}},
                "datasets": [
                    {
                        "id": "probe",
                        "name": "Probe </script>",
                        "comparison_note": "Limited coverage </script>",
                        "records": "run/sessions",
                        "keys": "keys.json",
                        "exclude_metrics": True,
                    }
                ],
            }
        )
    )
    return config, tmp_path / "comparison.html"


def test_cli_comparison_retains_missing_and_late_launchers(
    comparison_files: tuple[Path, Path],
) -> None:
    config, output = comparison_files
    settings = yaml.safe_load(config.read_text())
    dataset = settings["datasets"][0]
    dataset["interface"] = "cli"
    config.write_text(yaml.safe_dump(settings))
    launcher = "mcp__coralogix__cx"
    records = config.parent / dataset["records"]
    for path in records.glob("*/*-?.json"):
        record = SessionRecord.model_validate_json(path.read_text())
        record.tool_list = ["Read"]
        record.init_event = {"mcp_servers": [{"name": "coralogix", "status": "pending"}]}
        record.command_line = ["--allowedTools", launcher]
        if record.question_id != "infrastructure":
            # A late launcher is identifiable from calls even without saved arguments.
            record.command_line = []
            for call in record.tool_calls:
                if call.name.startswith("mcp__"):
                    call.name = launcher
        assert cli.question_vendor(records, record) == "coralogix"
        path.write_text(record.model_dump_json())
    page = comparison.render_report(config, output)
    payload = page.split('<script id="comparison-data" type="application/json">')[1]
    data = json.loads(payload.split("</script>")[0])
    row = data["rows"][0]
    assert row["graded"] == 7 and row["eligible"] == 3 and row["call_error_rate"] is None
    trials = data["interactive"]["datasets"][0]["variants"][RECORD.variant_id]
    assert next(t for t in trials if t[0] == "infrastructure")[2] == 4


def test_call_error_rate_counts_calls_to_the_vendors_tools_only() -> None:
    accepted, rejected = CallClassification.ACCEPTED_WITH_DATA, CallClassification.REJECTED

    def session(*calls: tuple[str, CallClassification]) -> SessionRecord:
        template = RECORD.tool_calls[0]
        return RECORD.model_copy(
            update={
                "tool_calls": [
                    template.model_copy(update={"name": name, "classification": classification})
                    for name, classification in calls
                ]
            }
        )

    launcher = session(("mcp__coralogix__cx", rejected), ("mcp__coralogix__cx", accepted))
    launcher.tool_list = ["Read", "mcp__coralogix__cx"]
    assert comparison.call_counts(launcher) == (0, 0, 0)
    assert comparison.call_error_rate([launcher]) is None
    assert comparison.first_query_code(launcher) is None
    # A failed client `Read` beside a clean call to the vendor's tool: the server made no error.
    clean = session(("Read", rejected), ("mcp__probe__query", accepted))
    assert comparison.call_counts(clean) == (0, 0, 1)
    assert comparison.call_error_rate([clean]) == 0.0
    # A failed vendor call among many tool searches is one of the vendor's two calls.
    searching = session(
        *[("ToolSearch", accepted)] * 20,
        ("mcp__probe__query", CallClassification.SERVER_ERROR),
        ("mcp__probe__query", accepted),
    )
    assert comparison.call_counts(searching) == (1, 0, 2)
    assert comparison.call_error_rate([searching]) == pytest.approx(1 / 2)
    # A made-up `mcp__` name the client refused and a protective rejection are failed vendor calls;
    # an infrastructure-classified one counts in neither part. Pooled: 3 failed over 1 + 2 + 3.
    refused = session(
        ("mcp__probe__made_up", rejected),
        ("mcp__probe__query", CallClassification.PROTECTIVE_REJECTION),
        ("mcp__probe__query", CallClassification.INFRASTRUCTURE),
        ("mcp__probe__query", CallClassification.ACCEPTED_EMPTY),
    )
    assert comparison.call_counts(refused) == (2, 1, 4)
    assert comparison.call_error_rate([clean, searching, refused]) == pytest.approx(3 / 6)
    # Without a call to the vendor's tools the rate is unknown, not zero.
    assert comparison.call_error_rate([session(("Read", rejected))]) is None


def test_comparison_updates_from_current_grades_and_preserves_population_rules(
    comparison_files: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config, output = comparison_files
    args = ["bench", "comparison", "--config", str(config), "--output", str(output)]
    monkeypatch.setattr(sys, "argv", args)
    cli.main()

    def data() -> dict[str, Any]:
        payload = output.read_text().split('<script id="comparison-data" type="application/json">')[
            1
        ]
        result = json.loads(payload.split("</script>")[0])
        assert isinstance(result, dict)
        return result

    row = data()["rows"][0]
    assert row["graded"] == 7 and row["eligible"] == 3 and row["questions"] == 2
    assert row["passed"] == 2 and row["pass_rate"] == row["mean_score"] == 0.5
    assert "Probe &lt;/script&gt;" in output.read_text()
    interactive = data()["interactive"]
    dataset = interactive["datasets"][0]
    assert dataset["comparison_note"] == "Limited coverage </script>"
    assert dataset["html"] == "run/report.html" and dataset["markdown"] == "run/report.md"
    assert 'href="run/report.html"' in output.read_text()
    assert 'href="run/report.md"' in output.read_text()
    trials = dataset["variants"][RECORD.variant_id]
    assert len(trials) == row["graded"]
    assert {t[0] for t in trials if t[1] and t[2] != 4} == {"first", "second"}
    assert next(t for t in trials if t[0] == "infrastructure")[2] == 4
    # Every attempt counts toward the correct-answer rate: the infrastructure question is a zero
    # there, beside two passes of `first` and a failure of `second`.
    assert row["correct_rate"] == pytest.approx(1 / 3) and row["attempted_questions"] == 3
    assert len(interactive["trial_columns"]) == len(trials[0]) == 15
    failed, infrastructure, vendor = (
        interactive["trial_columns"].index(c)
        for c in ("failed_calls", "infrastructure_calls", "vendor_calls")
    )
    # Each fixture session has one accepted call to the vendor's tool (renamed to a `Read` in the
    # never-connected session) beside client calls, five of them failed `Read`s, which count in
    # neither part. `first` adds a protectively rejected vendor call and the unscored `excluded`
    # a rejected one.
    assert {(t[0], t[failed], t[infrastructure], t[vendor]) for t in trials} == {
        ("first", 1, 0, 2),
        ("second", 0, 0, 1),
        ("excluded", 1, 0, 2),
        ("infrastructure", 0, 0, 0),
        ("metrics", 0, 0, 1),
        ("metrics-too", 0, 0, 1),
    }
    # Scored sessions with a result: two `first`, one `second` and the infrastructure session.
    assert row["call_error_rate"] == pytest.approx(2 / 5)
    # The page recomputes a selection's rate from these columns; over every call instead of the
    # vendor's it would be 2 / 40.
    scored = [t for t in trials if t[1]]
    assert sum(t[failed] for t in scored) / (
        sum(t[vendor] for t in scored) - sum(t[infrastructure] for t in scored)
    ) == pytest.approx(row["call_error_rate"])
    calls = interactive["trial_columns"].index("calls")
    assert sum(t[failed] for t in scored) / sum(t[calls] for t in scored) == pytest.approx(2 / 40)
    assert interactive["reference"] is None and interactive["datasets"][0]["differences"] == {}
    first_query, after = (
        interactive["trial_columns"].index(c)
        for c in ("first_query", "calls_after_unexpected_failure")
    )
    # The fixture's first non-setup call is an unlisted probe tool, and its fifth call is a
    # rejected Read followed by six more calls.
    unknown = interactive["first_query"].index("unknown")
    assert {(t[first_query], t[after]) for t in trials if t[0] == "first"} == {(unknown, 6)}
    assert all(not t[1] for t in trials if t[0] in {"metrics", "metrics-too", "excluded"})
    assert [t[3] for t in trials if t[0] == "first"] == [1.0, 1.0]
    grade_path = config.parent / "run/sessions" / RECORD.variant_id / "first-1.grade.json"
    grade_path.write_text(
        GRADED.model_copy(
            update={
                "question_id": "first",
                "outcome": Outcome.FAIL,
                "score": 0.0,
            }
        ).model_dump_json()
    )
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    monkeypatch.setattr(sys, "argv", args)
    cli.main()
    assert data()["rows"][0]["passed"] == 1
    assert data()["rows"][0]["pass_rate"] == data()["rows"][0]["mean_score"] == 0.25
    current_trials = data()["interactive"]["datasets"][0]["variants"][RECORD.variant_id]
    assert [t[3] for t in current_trials if t[0] == "first"] == [0.0, 1.0]
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    cli.main()


def test_comparison_holds_each_runs_difference_from_every_other_run(
    comparison_files: tuple[Path, Path],
) -> None:
    config, output = comparison_files
    other = config.parent / "other/sessions"
    shutil.copytree(config.parent / "run/sessions", other)
    passed = GRADED.model_copy(update={"question_id": "second"})
    (other / RECORD.variant_id / "second-1.grade.json").write_text(passed.model_dump_json())
    settings = yaml.safe_load(config.read_text())
    settings["datasets"].append(
        {**settings["datasets"][0], "id": "other", "name": "Other", "records": "other/sessions"}
    )
    settings["reference"] = "probe"
    config.write_text(yaml.safe_dump(settings))
    page = comparison.render_report(config, output)
    payload = page.split('<script id="comparison-data" type="application/json">')[1]
    interactive = json.loads(payload.split("</script>")[0])["interactive"]
    differences = {d["id"]: d["differences"] for d in interactive["datasets"]}
    # Other passes `second`, which probe fails; a single incident leaves no spread. Either can
    # be the reference, so each holds the difference from the other, and the page opens on the
    # configured one.
    shared = {"questions": 2, "incidents": 1}
    ahead = {"estimate": 0.5, "lower": 0.5, "upper": 0.5, **shared}
    behind = {"estimate": -0.5, "lower": -0.5, "upper": -0.5, **shared}
    assert differences["other"] == {"probe": {RECORD.variant_id: ahead}}
    assert differences["probe"] == {"other": {RECORD.variant_id: behind}}
    assert interactive["reference"] == "probe"
    assert '<select id="reference">' in page and "__REFERENCE__" not in page
    settings["reference"] = "missing"
    config.write_text(yaml.safe_dump(settings))
    with pytest.raises(ValueError, match="reference 'missing' is not a configured dataset"):
        comparison.render_report(config, output)


def test_comparison_refuses_to_hide_a_session_without_a_grade(
    comparison_files: tuple[Path, Path],
) -> None:
    config, output = comparison_files
    (config.parent / "run/sessions" / RECORD.variant_id / "first-1.grade.json").unlink()
    with pytest.raises(ValueError, match="every saved session needs exactly one current grade"):
        comparison.render_report(config, output)


def test_comparison_shows_each_dataset_the_graders_that_graded_it(
    comparison_files: tuple[Path, Path],
) -> None:
    config, output = comparison_files
    settings = yaml.safe_load(config.read_text())
    # The pins have moved on, and this dataset's saved grades were made by the old judge.
    settings["grading"] = {"primary": {"model": "newer-judge", "effort": "xhigh"}}
    config.write_text(yaml.safe_dump(settings))
    with pytest.raises(ValueError, match="probe: grades name the primary grader judge"):
        comparison.render_report(config, output)
    settings["datasets"][0]["grading"] = {"primary": {"model": "judge", "effort": "xhigh"}}
    config.write_text(yaml.safe_dump(settings))
    page = comparison.render_report(config, output)
    assert "primary: judge at xhigh" in page and "newer-judge" not in page
    # A second dataset on the new pins: the page says which graders graded which.
    copy = config.parent / "newer/sessions"
    shutil.copytree(config.parent / "run/sessions", copy)
    for grade in copy.glob("*/*.grade.json"):
        saved = json.loads(grade.read_text())
        grade.write_text(json.dumps({**saved, "judge_model": "newer-judge"}))
    settings["datasets"].append(
        {"id": "newer", "name": "Newer", "records": "newer/sessions", "keys": "keys.json"}
    )
    config.write_text(yaml.safe_dump(settings))
    page = comparison.render_report(config, output)
    assert "primary: judge at xhigh" in page and "Newer: primary: newer-judge at xhigh" in page


def test_comparison_quality_intervals_follow_shared_questions_and_model_coverage(
    comparison_files: tuple[Path, Path],
) -> None:
    config, output = comparison_files
    # Native probe has a passing incident and a failing incident; other only attempted the first.
    question_path = config.parent / "questions/second.yaml"
    question = yaml.safe_load(question_path.read_text())
    question["tags"]["incident"] = "second-incident"
    question_path.write_text(yaml.safe_dump(question))
    other = config.parent / "other/sessions"
    shutil.copytree(config.parent / "run/sessions", other)
    for suffix in (".json", ".grade.json"):
        (other / RECORD.variant_id / f"second-1{suffix}").unlink()
    # A model present in only one run must use that run's questions in shared mode.
    solo = config.parent / "run/sessions/solo"
    solo.mkdir()
    for name in ("first-1", "second-1"):
        source = config.parent / "run/sessions" / RECORD.variant_id / f"{name}.json"
        record = SessionRecord.model_validate_json(source.read_text())
        (solo / source.name).write_text(
            record.model_copy(
                update={"variant_id": "solo", "served_model": "solo"}
            ).model_dump_json()
        )
        shutil.copyfile(source.with_suffix(".grade.json"), solo / f"{name}.grade.json")
    settings = yaml.safe_load(config.read_text())
    settings["datasets"].append(
        {**settings["datasets"][0], "id": "other", "name": "Other", "records": "other/sessions"}
    )
    config.write_text(yaml.safe_dump(settings))
    page = comparison.render_report(config, output)
    payload = page.split('<script id="comparison-data" type="application/json">')[1]
    data = json.loads(payload.split("</script>")[0])
    probe, other_data = data["interactive"]["datasets"]
    native = probe["intervals"]["native"][RECORD.variant_id]
    for field in ("pass_rate", "mean_score"):
        assert native[field] == {
            "estimate": 0.5,
            "lower": 0.0,
            "upper": 1.0,
            "questions": 2,
            "incidents": 2,
        }
        assert other_data["intervals"]["native"][RECORD.variant_id][field] is None
        for view in ("vendors", "all"):
            assert probe["intervals"]["shared"][view][RECORD.variant_id][field] is None
            assert probe["intervals"]["shared"][view]["solo"][field] == native[field]
    assert data["rows"][0]["intervals"] == native
    assert "95% interval [0.00%, 100.00%] · 2 groups" in page
    assert "95% interval unavailable: fewer than 2 groups" in page


def test_comparison_stays_current_across_separate_processes(
    comparison_files: tuple[Path, Path],
) -> None:
    config, output = comparison_files
    command = [
        sys.executable,
        "-c",
        "from observability_mcp_bench.cli import main\nmain()",
        "comparison",
        "--config",
        str(config),
        "--output",
        str(output),
    ]
    subprocess.run(
        command, env={**os.environ, "PYTHONHASHSEED": "1"}, check=True, capture_output=True
    )
    assert output.is_file()
    for seed in ["2", "3"]:
        subprocess.run(
            [*command, "--check"],
            env={**os.environ, "PYTHONHASHSEED": seed},
            check=True,
            capture_output=True,
        )


def test_cli_is_available_for_paired_analysis_without_changing_vendor_population() -> None:
    original = comparison.Dataset(
        id="hosted", name="Vendor", family="Vendor", records=Path("a"), keys=Path("b")
    )
    local = original.model_copy(update={"id": "local", "interface": "cli"})
    views = {
        view["id"]: view["datasets"] for view in comparison.comparison_views([original, local])
    }
    assert views["vendors"] == ["hosted"]
    assert views["family:Vendor"] == views["all"] == ["hosted", "local"]

    coverage = {"hosted": {"haiku", "sonnet"}, "local": {"opus"}}
    separate = comparison.comparison_views([original, local], coverage)
    assert [view["id"] for view in separate] == ["vendors", "all"]
    coverage["hosted"].add("opus")
    together = comparison.comparison_views([original, local], coverage)
    assert [view["id"] for view in together] == ["vendors", "family:Vendor", "all"]


def batch(source: str, variant: str, outages: int = 0) -> list[Attempt]:
    key = AnswerKeys(question_id=QUESTION.id, checks=QUESTION.checks, numeric=[], paths=[])
    key.checks = [key.checks[0].model_copy(update={"text": source})]
    result = []
    for number in range(1, 4):
        record = RECORD.model_copy(deep=True)
        record.id = f"{source}-{variant}-{number}"
        record.variant_id = variant
        record.question_id = QUESTION.id
        record.rendered_question = record.rendered_question.model_copy(
            update={"text": f"Question for {source}"}
        )
        if number <= outages:
            record.tool_calls[0].classification = CallClassification.INFRASTRUCTURE
        result.append(Attempt(record, GRADED.model_copy(), QUESTION, number, key))
    return result


def test_integrated_rerun_retains_valid_failures_and_uses_each_models_prompt_and_key() -> None:
    first = batch("original", "a", outages=3)
    second = batch("original", "b", outages=2)
    second[-1].grade.outcome = Outcome.FAIL
    fresh = batch("rerun", "a", outages=1)
    assert first[0].key and fresh[0].key
    keys = RunAnswerKeys(keys=[first[0].key], excluded={})
    new_keys = RunAnswerKeys(keys=[fresh[0].key], excluded={})
    selected, restored = comparison.integrate_rerun(
        first + second, keys, fresh + batch("rerun", "b"), new_keys, 3
    )
    assert not restored
    data = html_report.from_attempts(selected, {})
    q = data["questions"][0]
    assert [s["id"] for s in q["sessions"]] == [a.record.id for a in fresh + second]
    assert [v["pass_rate"] for v in data["variants"]] == [1.0, 0.0]
    assert "100% (2 of 2)" in report([a.trial for a in selected])
    for variant, source in [("a", "rerun"), ("b", "original")]:
        context = q["by_model"][variant]
        assert context["asked"] == f"Question for {source}"
        assert context["rubric"]["checks"][0]["text"] == source


def test_rerun_requires_its_own_eligible_data_and_cannot_rescore_another_model() -> None:
    original = batch("original", "a") + batch("original", "b")
    good = batch("rerun", "a")
    assert original[0].key and good[0].key
    excluded = RunAnswerKeys(keys=[original[0].key], excluded={QUESTION.id: "excess logs"})
    valid = RunAnswerKeys(keys=[good[0].key], excluded={})
    selected, restored = comparison.integrate_rerun(original, excluded, good, excluded, 3)
    assert selected == original and not restored
    with pytest.raises(ValueError, match="incomplete model coverage"):
        comparison.integrate_rerun(original, excluded, good, valid, 3)
    other = batch("rerun", "b", outages=3)
    selected, restored = comparison.integrate_rerun(original, excluded, good + other, valid, 3)
    assert selected == good + other and restored == {QUESTION.id}
    assert all(not attempt.trial.quality_eligible for attempt in selected[3:])


def test_rerun_rejects_incomplete_batches_repeated_sessions_and_changed_clients() -> None:
    original = batch("original", "a")
    fresh = batch("rerun", "a")
    assert fresh[0].key
    keys = RunAnswerKeys(keys=[fresh[0].key], excluded={})
    with pytest.raises(ValueError, match="incomplete rerun"):
        comparison.integrate_rerun(original, keys, fresh[:2], keys, 3)
    with pytest.raises(ValueError, match="duplicate session"):
        comparison.integrate_rerun(original, keys, fresh + fresh, keys, 3)
    fresh[0].record.client_version = "different"
    with pytest.raises(ValueError, match="client"):
        comparison.integrate_rerun(original, keys, fresh, keys, 3)


@pytest.mark.parametrize(
    "change, message",
    [
        ("run", "mixed workloads"),
        ("text", "mixed workloads"),
        ("--effort", "client settings"),
        ("--allowedTools", "client settings"),
        ("usage_complete", "incomplete rerun"),
        ("model_verified", "unverified model"),
        ("result_recorded", "incomplete rerun"),
    ],
)
def test_rerun_rejects_inconsistent_or_unverified_attempts(change: str, message: str) -> None:
    original = batch("original", "a", outages=3)
    fresh = batch("rerun", "a")
    assert fresh[0].key
    keys = RunAnswerKeys(keys=[fresh[0].key], excluded={})
    last = fresh[-1].record
    if change == "run":
        last.run_id = "other-workload"
    elif change == "text":
        last.rendered_question = last.rendered_question.model_copy(update={"text": "Other window"})
    elif change.startswith("--"):
        last.command_line[last.command_line.index(change) + 1] = "changed"
    else:
        setattr(last, change, False)
    with pytest.raises(ValueError, match=message):
        comparison.integrate_rerun(original, keys, fresh, keys, 3)


@pytest.mark.parametrize(
    ("stderr", "gap"),
    [
        ("syntax error", 5),
        ("HTTP 429", 60),
        ("API request failed (429) Retry-After: 30ms", 60),
        ("HTTP 429 retry after 75 seconds", 75),
        ("HTTP 429 retry-after: 1.5 minutes", 90),
    ],
)
def test_cli_cooldown_uses_native_rate_limit_advice(stderr: str, gap: int) -> None:
    record = RECORD.model_copy(deep=True)
    call = record.tool_calls[0]
    call.name = cx_cli.TOOL
    call.raw_result_text = json.dumps({"exit_code": 0, "stdout": stderr})
    assert cx_cli.post_run_gap(record) == 5
    call.raw_result_text = json.dumps({"exit_code": 1, "stderr": stderr})
    assert cx_cli.post_run_gap(record) == gap


def test_cli_exit_rate_includes_discovery_and_omits_denials_and_infrastructure() -> None:
    record = RECORD.model_copy(deep=True)
    for call, result in zip(
        record.tool_calls,
        [
            {"exit_code": 0},
            {"exit_code": 1, "stderr": "bad syntax"},
            {"exit_code": 1, "stderr": "HTTP 429"},
            {"launcher_error": "denied"},
            {"exit_code": 1, "stderr": "timeout"},
        ],
        strict=False,
    ):
        call.name = cx_cli.TOOL
        call.raw_result_text = json.dumps(result)
    record.tool_calls[0].discovery = True
    record.tool_calls[4].classification = CallClassification.INFRASTRUCTURE
    assert cx_cli.command_counts([record]) == {record.question_id: (1, 2)}


def test_comparison_checks_only_opted_in_reports_without_a_rerun(
    comparison_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    config, output = comparison_files
    args = ["bench", "comparison", "--config", str(config), "--output", str(output)]
    monkeypatch.setattr(sys, "argv", args)
    markdown = config.parent / "run/report.md"
    html = markdown.with_suffix(".html")
    markdown.write_text("original")
    cli.main()
    assert markdown.read_text() == "original" and not html.exists()

    settings = yaml.safe_load(config.read_text())
    settings["datasets"][0].update(rebuild_reports=True, configuration_note="One workload")
    config.write_text(yaml.safe_dump(settings))
    cli.main()
    assert "One workload" in markdown.read_text() and "One workload" in html.read_text()
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    cli.main()
    for path in (markdown, html):
        fresh = path.read_text()
        path.write_text("stale")
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == 1 and path.read_text() == "stale"
        path.write_text(fresh)


def test_comparison_checks_the_linked_reports_for_reruns(
    comparison_files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    config, output = comparison_files
    settings = yaml.safe_load(config.read_text())
    dataset = settings["datasets"][0]
    dataset["rerun"] = {"records": "retry/sessions", "keys": "retry/keys.json", "passes": 1}
    config.write_text(yaml.safe_dump(settings))
    original = config.parent / dataset["records"] / RECORD.variant_id
    retry = config.parent / "retry/sessions" / RECORD.variant_id
    retry.mkdir(parents=True)
    shutil.copyfile(config.parent / "keys.json", config.parent / "retry/keys.json")
    record = SessionRecord.model_validate_json((original / "infrastructure-1.json").read_text())
    record.id = "recovered"
    record.run_id = "new-workload"
    record.tool_list = RECORD.tool_list
    record.final_answer = "Answer after connection recovered"
    (retry / "infrastructure-1.json").write_text(record.model_dump_json())
    shutil.copyfile(original / "infrastructure-1.grade.json", retry / "infrastructure-1.grade.json")

    args = ["bench", "comparison", "--config", str(config), "--output", str(output)]
    monkeypatch.setattr(sys, "argv", args)
    cli.main()
    run = original.parent.parent
    html = (run / "report.html").read_text()
    assert record.final_answer in html
    payload = html.split('<script id="bench-data" type="application/json">')[1]
    assert json.loads(payload.split("</script>")[0])["run"]["original_ids"] == [RECORD.run_id]
    assert "67% (3 of 4)" in (run / "report.md").read_text()
    page = output.read_text().split('<script id="comparison-data" type="application/json">')[1]
    row = json.loads(page.split("</script>")[0])["rows"][0]
    assert (row["questions"], row["eligible"], row["passed"]) == (3, 4, 3)
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    cli.main()
    (run / "report.md").write_text("stale")
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert (run / "report.md").read_text() == "stale"


@pytest.mark.skipif(shutil.which("node") is None, reason="report JavaScript requires Node.js")
def test_switching_models_updates_the_reference_and_eligible_population() -> None:
    subprocess.run(["node", "tests/comparison_population.js"], cwd=ROOT, check=True)
