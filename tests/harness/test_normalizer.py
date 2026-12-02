import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench import cli
from observability_mcp_bench.config import Variant
from observability_mcp_bench.contracts import CallClassification as C
from observability_mcp_bench.contracts import (
    FailureLabel,
    Outcome,
    SessionRecord,
    SessionResult,
    ToolCall,
)
from observability_mcp_bench.grading import tool_list_hash
from observability_mcp_bench.harness.normalizer import (
    SessionContext,
    TranscriptError,
    normalize_transcript,
    parse_stream,
    reclassified,
)


@pytest.fixture
def stream() -> list[dict[str, Any]]:
    return parse_stream(
        (Path(__file__).parents[1] / "fixtures/harness/synthetic-stream.jsonl").read_text()
    )


def test_normalizes_parallel_calls_utf8_usage_and_auditable_catalog(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    record = normalize_transcript(stream, context)
    assert record.final_answer == "café had 42 requests."
    assert record.tool_list == stream[0]["tools"]
    assert record.tool_list_hash == tool_list_hash(stream[0]["tools"])
    assert record.init_event["mcp_servers"] == [{"name": "probe", "status": "connected"}]
    search, rejected, accepted = record.tool_calls
    assert search.discovery
    assert rejected.classification == C.REJECTED
    assert accepted.arguments == {"filter": "good"}
    assert accepted.raw_result_text == '{"rows":[{"service":"café","count":42}]}'
    assert accepted.result_size_bytes == len(accepted.raw_result_text.encode())
    assert record.tokens.total == 324
    # Two parallel calls arrive as separate events of one model response.
    assert record.model_turns == 3
    assert record.cost_usd == 0.012
    assert record.model_verified and record.client_version == "2.1.330"
    assert record.tool_time_seconds == 3
    assert record.model_time_seconds is None
    assert SessionRecord.model_validate_json(record.model_dump_json()) == record


@pytest.mark.parametrize("location", ["init", "assistant", "modelUsage"])
def test_rejects_a_different_served_model_at_every_recorded_boundary(
    location: str,
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    if location == "init":
        stream[0]["model"] = "claude-other"
    elif location == "assistant":
        stream[1]["message"]["model"] = "claude-other"
    else:
        stream[-1]["modelUsage"]["claude-other"] = {}
    with pytest.raises(ValueError, match="differs from pinned"):
        normalize_transcript(stream, context)


def test_rejects_stream_drift_instead_of_silently_losing_tool_results(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    stream[2]["message"]["content"][0]["tool_use_id"] = "unknown"
    with pytest.raises(TranscriptError, match="no matching"):
        normalize_transcript(stream, context)
    with pytest.raises(TranscriptError, match="invalid stream JSON"):
        parse_stream('{"type":"system"}\nnot-json\n')


def test_wall_stop_preserves_partial_calls_and_never_becomes_a_pass(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    partial = stream[:2]
    raw = "\n".join(json.dumps(event) for event in partial) + '\n{"type":'
    events = parse_stream(raw, interrupted=True)
    record = normalize_transcript(events, replace(context, stop_reason="wall_clock", exit_code=130))
    assert record.stop_reason == "wall_clock"
    assert record.outcome == Outcome.FAIL and record.session_result == SessionResult.FAIL
    assert not record.result_recorded
    assert record.tool_calls[0].classification == C.INFRASTRUCTURE
    assert record.tool_calls[0].ended_at is None
    assert "missing final result record" in " ".join(record.normalization_warnings)


def test_missing_init_on_timeout_still_records_the_stop(context: SessionContext) -> None:
    record = normalize_transcript([], replace(context, stop_reason="wall_clock", exit_code=-9))
    assert record.session_result == SessionResult.FAIL
    assert record.init_event == {} and not record.model_verified


def test_reads_full_oversized_result_before_temporary_files_disappear(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    path = "/synthetic/session/.claude/projects/test/test-session/tool-results/result.txt"
    (result,) = [
        block
        for event in stream
        if event["type"] == "user"
        for block in event["message"]["content"]
        if block.get("tool_use_id") == "call_3"
    ]
    result["content"] = f"Saved to {path}"
    full = "x" * 60001
    record = normalize_transcript(stream, context, result_files={path: full})
    assert record.tool_calls[2].raw_result == full
    assert record.tool_calls[2].raw_result_text == full
    assert record.tool_calls[2].result_size_bytes == 60001


def test_budget_stop_is_a_failed_safety_stop(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    stream[-1].update(subtype="error_max_budget_usd", is_error=True)
    record = normalize_transcript(stream, context)
    assert record.stop_reason == "cost_cap"
    assert record.session_result == SessionResult.FAIL


def test_a_finished_session_over_the_cost_cap_is_a_failed_safety_stop(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    assert context.variant.harness is not None
    cap = context.variant.harness.cost_cap_usd
    stream[-1]["total_cost_usd"] = cap
    assert normalize_transcript(stream, context).stop_reason == "completed"
    stream[-1]["total_cost_usd"] = cap + 0.01
    record = normalize_transcript(stream, context)
    assert record.stop_reason == "cost_cap"
    assert record.session_result == SessionResult.FAIL
    assert record.cost_usd == cap + 0.01


@pytest.mark.parametrize("fault", ["is_error", "exit_code"])
def test_an_errored_session_over_the_cost_cap_stays_an_infrastructure_failure(
    stream: list[dict[str, Any]],
    context: SessionContext,
    fault: str,
) -> None:
    assert context.variant.harness is not None
    stream[-1]["total_cost_usd"] = context.variant.harness.cost_cap_usd + 0.01
    if fault == "is_error":
        stream[-1]["is_error"] = True
    else:
        context = replace(context, exit_code=1)
    record = normalize_transcript(stream, context)
    assert record.stop_reason == "completed"
    assert record.session_result == SessionResult.INFRASTRUCTURE


def test_a_saved_record_is_classified_again_from_what_it_kept(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    final = stream[-1]
    record = normalize_transcript(stream, context)
    assert reclassified(record, final) == record
    # A call an earlier rule read as a transport failure, and the session with it.
    search, rejected, accepted = record.tool_calls
    mistaken = rejected.model_copy(
        update={"classification": C.INFRASTRUCTURE, "classification_reason": "transport"}
    )
    saved = record.model_copy(
        update={
            "tool_calls": [search, mistaken, accepted],
            "session_result": SessionResult.INFRASTRUCTURE,
            "failure_labels": [FailureLabel.INFRASTRUCTURE],
        }
    )
    assert reclassified(saved, final) == record
    # What made a session infrastructure without any call's doing still does.
    assert reclassified(record, None).session_result == SessionResult.INFRASTRUCTURE
    crashed = record.model_copy(update={"client_exit_code": 1})
    assert reclassified(crashed, final).session_result == SessionResult.INFRASTRUCTURE
    # A call that never got a result was saved with neither a result nor its text.
    lost = accepted.model_copy(
        update={"raw_result": None, "raw_result_text": "", "classification": C.INFRASTRUCTURE}
    )
    again = reclassified(saved.model_copy(update={"tool_calls": [search, rejected, lost]}), final)
    assert again.tool_calls[2].classification == C.INFRASTRUCTURE
    assert again.session_result == SessionResult.INFRASTRUCTURE


def test_a_safety_stop_classified_again_stays_a_failed_attempt(context: SessionContext) -> None:
    record = normalize_transcript([], replace(context, stop_reason="wall_clock", exit_code=-9))
    again = reclassified(record, None)
    assert again.session_result == SessionResult.FAIL
    assert again.failure_labels == record.failure_labels


def mistaken(record: SessionRecord) -> SessionRecord:
    """The record with a call an earlier rule read as a transport failure, and its session."""
    search, rejected, accepted = record.tool_calls
    wrong = rejected.model_copy(update={"classification": C.INFRASTRUCTURE})
    updates: dict[str, Any] = {"tool_calls": [search, wrong, accepted]}
    if record.session_result != SessionResult.FAIL:
        updates |= {
            "session_result": SessionResult.INFRASTRUCTURE,
            "failure_labels": [FailureLabel.INFRASTRUCTURE],
        }
    return record.model_copy(update=updates)


def lines(events: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(event) + "\n" for event in events)


def text(record: SessionRecord) -> str:
    return record.model_dump_json(indent=2) + "\n"


def relabel(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    records: Path,
    before: Path | None = None,
) -> str:
    command = ["observability-mcp-bench", "relabel-sessions", "--records", str(records)]
    monkeypatch.setattr(sys, "argv", command + (["--write", str(before)] if before else []))
    cli.main()
    return capsys.readouterr().out


def test_relabelling_a_run_rewrites_only_the_records_that_change_and_keeps_them_as_they_were(
    stream: list[dict[str, Any]],
    context: SessionContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    record = normalize_transcript(stream, context)
    sessions = tmp_path / "sessions" / "haiku"
    sessions.mkdir(parents=True)
    for name, kept in {"right-1": record, "wrong-1": mistaken(record)}.items():
        (sessions / f"{name}.json").write_text(text(kept))
        (sessions / f"{name}.stream.jsonl").write_text(lines(stream))
    (sessions / "wrong-1.grade.json").write_text("{}")

    listed = relabel(monkeypatch, capsys, sessions.parent)
    assert (
        "haiku/wrong-1: session infrastructure -> none;"
        " mcp__probe__query infrastructure -> rejected" in listed
    )
    assert "1 records would change" in listed
    assert (sessions / "wrong-1.json").read_text() == text(mistaken(record))

    before = tmp_path / "before"
    assert "1 records rewritten" in relabel(monkeypatch, capsys, sessions.parent, before)
    assert (sessions / "wrong-1.json").read_text() == (sessions / "right-1.json").read_text()
    assert [path.relative_to(tmp_path).as_posix() for path in sorted(tmp_path.rglob("*.json"))] == [
        "before/haiku/wrong-1.json",
        "sessions/haiku/right-1.json",
        "sessions/haiku/wrong-1.grade.json",
        "sessions/haiku/wrong-1.json",
    ]
    assert (before / "haiku/wrong-1.json").read_text() == text(mistaken(record))
    assert (sessions / "wrong-1.grade.json").read_text() == "{}"
    assert "0 records rewritten" in relabel(monkeypatch, capsys, sessions.parent, before)


def test_a_relabel_stopped_between_its_two_steps_loses_nothing_and_can_be_run_again(
    stream: list[dict[str, Any]],
    context: SessionContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    record = normalize_transcript(stream, context)
    sessions, before = tmp_path / "sessions" / "haiku", tmp_path / "before"
    sessions.mkdir(parents=True)
    (sessions / "wrong-1.json").write_text(text(mistaken(record)))
    (sessions / "wrong-1.stream.jsonl").write_text(lines(stream))

    def stopped(*_: object) -> None:
        raise OSError("stopped before the record was replaced")

    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", stopped)
        with pytest.raises(OSError, match="stopped"):
            relabel(patched, capsys, sessions.parent, before)
    # The record is whole and as it was, its copy is whole, and nothing half-written is left.
    assert (sessions / "wrong-1.json").read_text() == text(mistaken(record))
    assert (before / "haiku/wrong-1.json").read_text() == text(mistaken(record))
    assert not list(tmp_path.rglob("*.part"))

    assert "1 records rewritten" in relabel(monkeypatch, capsys, sessions.parent, before)
    assert (sessions / "wrong-1.json").read_text() == text(record)
    assert (before / "haiku/wrong-1.json").read_text() == text(mistaken(record))
    # The record itself is never taken for its copy, even reached through a link.
    (sessions / "wrong-1.json").write_text(text(mistaken(record)))
    (tmp_path / "link").symlink_to(sessions.parent)
    for same in (sessions.parent, tmp_path / "link"):
        with pytest.raises(SystemExit):
            relabel(monkeypatch, capsys, sessions.parent, same)
        assert (sessions / "wrong-1.json").read_text() == text(mistaken(record))
    # A copy of some other version is never taken for this record's.
    (sessions / "wrong-1.json").write_text(text(mistaken(record)))
    (before / "haiku/wrong-1.json").write_text(text(record))
    with pytest.raises(SystemExit):
        relabel(monkeypatch, capsys, sessions.parent, before)
    assert (sessions / "wrong-1.json").read_text() == text(mistaken(record))
    assert (before / "haiku/wrong-1.json").read_text() == text(record)


def test_relabelling_leaves_a_record_whose_transcript_cannot_tell_how_the_session_ended(
    stream: list[dict[str, Any]],
    context: SessionContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    record = normalize_transcript(stream, context)
    unfinished = normalize_transcript(stream[:-1], replace(context, exit_code=1))
    assert not unfinished.result_recorded
    sessions = tmp_path / "sessions" / "haiku"
    sessions.mkdir(parents=True)
    saved = {
        # No transcript, and one cut short after the record was written.
        "untold-1": (mistaken(record), None),
        "cut-1": (mistaken(record), lines(stream[:-1])),
        # A client that really left no final event: its session stays infrastructure.
        "unfinished-1": (mistaken(unfinished), lines(stream[:-1])),
    }
    for name, (kept, transcript) in saved.items():
        (sessions / f"{name}.json").write_text(text(kept))
        if transcript is not None:
            (sessions / f"{name}.stream.jsonl").write_text(transcript)

    listed = relabel(monkeypatch, capsys, sessions.parent, tmp_path / "before")
    assert "haiku/untold-1: left as it is, its transcript can't be read" in listed
    assert "haiku/cut-1: left as it is, its transcript and its record disagree" in listed
    assert (
        "haiku/unfinished-1: session infrastructure -> infrastructure;"
        " mcp__probe__query infrastructure -> rejected" in listed
    )
    assert "1 records rewritten" in listed
    for name in ("untold-1", "cut-1"):
        assert (sessions / f"{name}.json").read_text() == text(mistaken(record))
    assert (sessions / "unfinished-1.json").read_text() == text(unfinished)


def test_relabelling_reads_a_stopped_sessions_transcript_as_the_run_did(
    stream: list[dict[str, Any]],
    context: SessionContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The harness stopped the client mid-line; the attempt stays a failed one.
    stopped = normalize_transcript(
        stream[:-1], replace(context, stop_reason="wall_clock", exit_code=-9)
    )
    assert stopped.session_result == SessionResult.FAIL
    sessions = tmp_path / "sessions" / "haiku"
    sessions.mkdir(parents=True)
    (sessions / "stopped-1.json").write_text(text(mistaken(stopped)))
    (sessions / "stopped-1.stream.jsonl").write_text(lines(stream[:-1]) + '{"type":"assist')

    listed = relabel(monkeypatch, capsys, sessions.parent, tmp_path / "before")
    assert (
        "haiku/stopped-1: session fail -> fail; mcp__probe__query infrastructure -> rejected"
        in listed
    )
    assert (sessions / "stopped-1.json").read_text() == text(stopped)


REAL_FIXTURE = Path(__file__).parents[1] / "fixtures/harness/live-client-check.json"


@pytest.mark.skipif(not REAL_FIXTURE.exists(), reason="record it with pytest --live")
def test_recorded_client_stream_normalizes_and_classifies_the_real_wire(variant: Variant) -> None:
    bundle = json.loads(REAL_FIXTURE.read_text())
    saved = SessionRecord.model_validate(bundle["record"])
    context = SessionContext(
        id=saved.id,
        run_id=saved.run_id,
        question=saved.rendered_question,
        variant=variant,
        started_at=saved.started_at,
        ended_at=saved.ended_at,
        exit_code=saved.client_exit_code,
        command_line=tuple(saved.command_line),
        stderr=saved.stderr,
    )
    normalized = normalize_transcript(
        bundle["events"], context, result_files=bundle["result_files"]
    )
    assert normalized.served_model == "claude-haiku-5-5"
    assert normalized.model_verified
    assert normalized.tool_list_hash == saved.tool_list_hash
    assert normalized.tokens == saved.tokens and normalized.cost_usd == saved.cost_usd
    assert normalized.final_answer == saved.final_answer

    # Anonymizing the fixture's paths shortened result texts after their sizes were recorded.
    def comparable(calls: list[ToolCall]) -> list[dict[str, Any]]:
        return [call.model_dump(exclude={"result_size_bytes"}) for call in calls]

    assert comparable(normalized.tool_calls) == comparable(saved.tool_calls)


def test_catalog_leaks_cannot_be_accepted_as_a_scored_session(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    stream[0]["tools"].append("Bash")
    with pytest.raises(TranscriptError, match="outside the variant's allowed set"):
        normalize_transcript(stream, context)


def test_missing_usage_cannot_be_accepted_as_a_scored_session(
    stream: list[dict[str, Any]],
    context: SessionContext,
) -> None:
    del stream[-1]["total_cost_usd"]
    with pytest.raises(TranscriptError, match="no usage or cost"):
        normalize_transcript(stream, context)
