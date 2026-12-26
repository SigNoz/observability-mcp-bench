"""Replay published evidence offline, including results stored outside the client stream."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from observability_mcp_bench import cli
from observability_mcp_bench.actuator import scripted_values
from observability_mcp_bench.answer_keys import RunAnswerKeys, judge_input
from observability_mcp_bench.config import BenchmarkConfig, Variant
from observability_mcp_bench.contracts import SessionRecord
from observability_mcp_bench.grading import answer_identifiers, missing_grounding
from observability_mcp_bench.harness import SessionContext, normalize_transcript, parse_stream
from observability_mcp_bench.judge import JudgeReply, grade, mask, needs_veto
from observability_mcp_bench.questions import load_question
from observability_mcp_bench.report import Attempt, load_attempts
from observability_mcp_bench.schedule import Schedule


def check_stream(path: Path, record: SessionRecord, variant: Variant) -> None:
    stream = path.with_suffix(".stream.jsonl").read_text()
    events = parse_stream(stream)
    assert all(e["type"] != "rate_limit_event" for e in events)
    assert all("rate_limit_info" not in (e.get("api_error_params") or {}) for e in events)
    context = SessionContext(
        id=record.id,
        run_id=record.run_id,
        question=record.rendered_question,
        variant=variant,
        started_at=record.started_at,
        ended_at=record.ended_at,
        exit_code=record.client_exit_code,
        command_line=tuple(record.command_line),
        stderr=record.stderr,
    )
    # Paths in the stream are lookup keys only. Never open a file named by the client.
    saved = path.parents[2] / "large-results" / path.name
    files = json.loads(saved.read_text()) if saved.exists() else {}
    for name, text in files.items():
        assert name in stream and any(c.raw_result_text == text for c in record.tool_calls)
    actual = normalize_transcript(
        events, context, hook=cli.HOOKS.get(variant.vendor), result_files=files
    )
    assert actual == record, path


def check_grade(attempt: Attempt) -> None:
    record, saved, key = attempt.record, attempt.grade, attempt.key
    assert key is not None
    outputs = [call.raw_result_text or "" for call in record.tool_calls]
    evidence = []
    if any(check.evidence_based for check in key.checks):
        evidence = mask(outputs, attempt.trial.vendor, answer=record.final_answer)
    inputs = judge_input(
        attempt.question, record.rendered_question, key, record.final_answer, evidence
    )
    reply = JudgeReply(verdicts=saved.verdicts, backstop=saved.backstop, forbidden=saved.forbidden)
    assert needs_veto(reply) == (saved.veto is not None)
    replay = grade(
        attempt.question,
        key,
        inputs,
        reply,
        judge_model="gpt-6.2-sol",
        veto=saved.veto,
        veto_model="gpt-6.2-astra",
    )
    sources = [record.rendered_question.text.lower(), *(out.lower() for out in outputs)]
    replay.ungrounded = missing_grounding(answer_identifiers(record.final_answer), sources)
    assert replay == saved, record.id


@pytest.mark.parametrize(
    "name",
    ["datadog-opus-2026-12-15", "grafana-opus-2026-12-16", "signoz-opus-2026-12-15"],
)
def test_saved_opus_sessions_and_grades(name: str) -> None:
    run = Path("runs") / name
    config = BenchmarkConfig.model_validate(yaml.safe_load((run / "config.yaml").read_text()))
    variant = config.resolve("opus")
    keys = RunAnswerKeys.model_validate_json((run / "keys.json").read_text())
    ids = {key.question_id for key in keys.keys} | set(keys.excluded)
    assert len(ids) == 65
    catalog = {qid: load_question(Path("questions/public") / f"{qid}.yaml") for qid in ids}
    sources = {run: keys}
    if keys.excluded:
        recovery = run / "recovery"
        sources[recovery] = RunAnswerKeys.model_validate_json((recovery / "keys.json").read_text())
    slots = set()
    records = {}
    for source, workload_keys in sources.items():
        if variant.vendor == "datadog":
            # This run stores one set of keys and a source map for two disjoint batches.
            provenance = json.loads((source / "keys-provenance.json").read_text())
            digest = hashlib.sha256((source / "keys.json").read_bytes()).hexdigest()
            assert digest == provenance["sha256"]["keys.json"]["combined"]
            assert set(provenance["source_by_question"]) == ids
        else:
            if source != run:
                scope = json.loads((source / "scope.json").read_text())
                assert set(scope["questions"]) == set(keys.excluded)
            log = source / "actuator.jsonl"
            schedule = Schedule.model_validate_json((source / "schedule.json").read_text())
            values = scripted_values(log)
        for attempt in load_attempts(source / "sessions", catalog, workload_keys):
            record, question = attempt.record, attempt.question
            assert (question.id in keys.excluded) == (source != run)
            if variant.vendor == "datadog":
                batch = "second" if "-second-" in record.run_id else "first"
                assert provenance["source_by_question"][question.id] == batch
            else:
                assert record.rendered_question == cli.render_for_run(
                    question, schedule, log, values
                )
            slot = (question.id, attempt.number)
            assert slot not in slots
            slots.add(slot)
            path = source / "sessions/opus" / f"{question.id}-{attempt.number}.json"
            records[path] = record
            check_stream(path, record, variant)
            check_grade(attempt)
    assert slots == {(qid, number) for qid in ids for number in (1, 2, 3)}
    ungraded = set()
    if variant.vendor != "datadog":
        ungraded.add(run / "smoke/opus/smoke-services-1.json")
    if variant.vendor == "signoz":
        ungraded.update(run / f"unkeyed/opus/i8-release-check-{n}.json" for n in (1, 2, 3))
    for path in ungraded:
        assert not path.with_suffix(".grade.json").exists()
        records[path] = SessionRecord.model_validate_json(path.read_text())
        check_stream(path, records[path], variant)
    assert set(run.rglob("opus/*.stream.jsonl")) == {
        p.with_suffix(".stream.jsonl") for p in records
    }
    assert len({r.id for r in records.values()}) == len(records)
    if variant.vendor != "datadog":
        check_attempt_journal(run, records)


def check_attempt_journal(run: Path, records: dict[Path, SessionRecord]) -> None:
    # The three unkeyed timed attempts were moved after the journal was written.
    attempts = {
        str(p.relative_to(run).with_suffix("")).replace("unkeyed/", "sessions/"): record
        for p, record in records.items()
    }
    starts, finishes = set(), set()
    for line in (run / "attempts.jsonl").read_text().splitlines():
        event = json.loads(line)
        assert "limits" not in event and "subscription_hold" not in event
        name = event["attempt"]
        record = attempts[name]
        if "started" in event:
            assert (
                name not in starts and datetime.fromisoformat(event["started"]) == record.started_at
            )
            starts.add(name)
        elif "ended" in event:
            assert name in starts and name not in finishes
            assert datetime.fromisoformat(event["ended"]) == record.ended_at
            assert event["calls"] == len(record.tool_calls) and event["cost_usd"] == record.cost_usd
            finishes.add(name)
        else:
            assert name in finishes and name.startswith("smoke/") and "halt" in event
    assert starts == finishes == attempts.keys()
