import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from observability_mcp_bench import reask
from observability_mcp_bench.contracts import Question
from observability_mcp_bench.schedule import Schedule

PLANNED = datetime(2026, 10, 27, 9, tzinfo=UTC)


def attempt(sessions: Path, slot: str, text: str, *, whole: bool = True) -> None:
    variant, stem = slot.split("/")
    folder = sessions / variant
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.json").write_text(text)
    if whole:
        (folder / f"{stem}.stream.jsonl").write_text(text + "\n")


def held(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in sorted(folder.rglob("*.json*"))}


def test_a_slot_asked_again_keeps_its_first_attempt_aside_or_gets_it_back(tmp_path: Path) -> None:
    sessions, aside = tmp_path / "sessions", tmp_path / "sessions-429"
    attempt(sessions, "haiku/q-1", "first q-1")
    attempt(sessions, "haiku/q-3", "first q-3")
    attempt(sessions, "sonnet/q-2", "first sonnet q-2")
    attempt(sessions, "haiku/q-2", "untouched")
    assert reask.archive(sessions, aside, ["haiku/q-1", "haiku/q-3", "sonnet/q-2"]) == [
        "haiku/q-1",
        "haiku/q-3",
        "sonnet/q-2",
    ]
    assert held(sessions) == {
        "haiku/q-2.json": "untouched",
        "haiku/q-2.stream.jsonl": "untouched\n",
    }
    assert reask.to_ask(sessions, aside) == ["haiku/q-1", "haiku/q-3", "sonnet/q-2"]
    # Asked again: q-1's new attempt is whole, q-3's left only a record, sonnet's left nothing.
    attempt(sessions, "haiku/q-1", "second q-1")
    attempt(sessions, "haiku/q-3", "second q-3, cut short", whole=False)
    assert reask.to_ask(sessions, aside) == ["haiku/q-3", "sonnet/q-2"]
    assert reask.settle(sessions, aside) == ["haiku/q-3", "sonnet/q-2"]
    assert held(sessions) == {
        "haiku/q-1.json": "second q-1",
        "haiku/q-1.stream.jsonl": "second q-1\n",
        "haiku/q-2.json": "untouched",
        "haiku/q-2.stream.jsonl": "untouched\n",
        "haiku/q-3.json": "first q-3",
        "haiku/q-3.stream.jsonl": "first q-3\n",
        "sonnet/q-2.json": "first sonnet q-2",
        "sonnet/q-2.stream.jsonl": "first sonnet q-2\n",
    }
    # The first attempt kept, what the cut-short one left kept beside it, no record invented.
    assert held(aside) == {
        "haiku/q-1.json": "first q-1",
        "haiku/q-1.stream.jsonl": "first q-1\n",
        "haiku/q-3.reask.json": "second q-3, cut short",
    }
    assert reask.ledger(aside, reask.MOVED_BACK) == ["haiku/q-3", "sonnet/q-2"]
    # Asked once: neither archived nor asked again, and settling twice moves nothing.
    assert reask.archive(sessions, aside, ["haiku/q-1"]) == []
    assert reask.to_ask(sessions, aside) == [] and reask.settle(sessions, aside) == []


def test_moves_never_overwrite_and_a_move_cut_half_way_is_finished(tmp_path: Path) -> None:
    sessions, aside = tmp_path / "sessions", tmp_path / "sessions-429"
    attempt(sessions, "haiku/q-1", "first")
    attempt(aside, "haiku/q-1", "an earlier first")
    with pytest.raises(FileExistsError):
        reask.archive(sessions, aside, ["haiku/q-1"])
    assert reask.ledger(aside, reask.ASKED) == []
    assert held(sessions) == {"haiku/q-1.json": "first", "haiku/q-1.stream.jsonl": "first\n"}
    with pytest.raises(FileExistsError):
        reask.move(sessions / "haiku/q-1.json", aside / "haiku/q-1.json")

    # Cut while moving aside: the record went (it goes first), the transcript stayed.
    sessions, aside = tmp_path / "s2", tmp_path / "a2"
    attempt(sessions, "haiku/q-1", "first")
    reask.archive(sessions, aside, ["haiku/q-1"])
    reask.move(aside / "haiku/q-1.stream.jsonl", sessions / "haiku/q-1.stream.jsonl")
    assert reask.to_ask(sessions, aside) == []  # --resume would skip it anyway
    assert reask.reconcile(sessions, aside) == [
        "haiku/q-1: finished moving the first attempt aside"
    ]
    assert held(sessions) == {} and reask.to_ask(sessions, aside) == ["haiku/q-1"]

    # Cut while moving back: the transcript returned (it goes first), the record stayed aside.
    reask.settle(sessions, aside)
    reask.move(sessions / "haiku/q-1.json", aside / "haiku/q-1.json")
    assert reask.reconcile(sessions, aside) == ["haiku/q-1: finished moving the first attempt back"]
    assert held(sessions) == {"haiku/q-1.json": "first", "haiku/q-1.stream.jsonl": "first\n"}
    assert held(aside) == {} and reask.reconcile(sessions, aside) == []

    # Settled straight after a move cut half way (nothing asked): the first attempt comes back
    # whole, not left as a transcript without its record.
    sessions, aside = tmp_path / "s3", tmp_path / "a3"
    attempt(sessions, "sonnet/q-2", "first")
    reask.archive(sessions, aside, ["sonnet/q-2"])
    reask.move(aside / "sonnet/q-2.stream.jsonl", sessions / "sonnet/q-2.stream.jsonl")
    assert reask.settle(sessions, aside) == ["sonnet/q-2"]
    assert held(sessions) == {"sonnet/q-2.json": "first", "sonnet/q-2.stream.jsonl": "first\n"}


@pytest.mark.parametrize("use_cx", [False, True])
def test_run_questions_only_asks_exactly_the_named_attempts(
    question: Question, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_cx: bool
) -> None:
    """--only asks the named attempts and no other: with passes 1 and 3 of a question named,
    pass 2 isn't asked, even with --resume and nothing recorded for it."""
    from observability_mcp_bench import cli

    paths = []
    for name in ("q-a", "q-b"):
        raw = question.model_dump(mode="json", exclude_none=True)
        raw["id"] = name
        paths.append(tmp_path / f"{name}.yaml")
        paths[-1].write_text(yaml.safe_dump(raw))
    schedule = Schedule(
        seed=1,
        started_at=PLANNED - timedelta(hours=1),
        ready_at=PLANNED + timedelta(hours=1),
        anchors={"checkout-fault.start": PLANNED},
        transitions=[],
        deadlines={},
    )
    (tmp_path / "schedule.json").write_text(schedule.model_dump_json())
    (tmp_path / "log.jsonl").write_text("")
    sessions = tmp_path / "sessions"
    attempt(sessions, "candidate/q-a-1", "already recorded")
    asked: list[tuple[str, str]] = []

    def session(variant: Any, rendered: Any, **_: object) -> SimpleNamespace:
        asked.append((variant.id, rendered.question_id))
        tokens = SimpleNamespace(input=1, output=1, cache_read=0)
        record = SimpleNamespace(
            model_dump_json=lambda indent: json.dumps({"variant": variant.id}),
            stop_reason=None,
            model_turns=1,
            tool_calls=[],
            tokens=tokens,
            cost_usd=0.0,
            started_at=PLANNED,
            ended_at=PLANNED,
        )
        return SimpleNamespace(record=record, stream_json="{}\n")

    monkeypatch.setattr(cli, "run_session", session)
    config = Path(__file__).parents[1] / "examples/config.yaml"
    gaps: list[float] = []
    monkeypatch.setattr(cli, "time", SimpleNamespace(monotonic=lambda: 100.0, sleep=gaps.append))
    if use_cx:
        settings = yaml.safe_load(config.read_text())
        settings["base"]["vendor"] = "coralogix"
        settings["base"]["harness"] = {
            "cost_cap_usd": 1.5,
            "allowed_tools": ["cx"],
            "connection": {
                "type": "cx",
                "binary": "/example/cx",
                "credential": "/example/key",
                "region": "eu2",
            },
        }
        config = tmp_path / "cx.yaml"
        config.write_text(yaml.safe_dump(settings))
    only = [
        "baseline/q-a-1",
        "baseline/q-a-3",
        "candidate/q-a-1",
        "candidate/q-a-2",
        "candidate/q-b-2",
        "x/q-z-1",
    ]
    argv = ["observability-mcp-bench", "run-questions", *map(str, paths), "--config", str(config)]
    argv += ["--variants", "baseline", "candidate", "--passes", "3", "--resume", "--only", *only]
    argv += ["--schedule", str(tmp_path / "schedule.json"), "--log", str(tmp_path / "log.jsonl")]
    argv += ["--run-id", "test", "--output-dir", str(sessions)]
    monkeypatch.setattr(sys, "argv", argv)
    cli.main()
    # Only gaps between executed CLI sessions incur a pause.
    assert gaps == ([5.0] * 3 if use_cx else [])
    # candidate/q-a-1 is already recorded, so --resume leaves it; the unknown slot is reported.
    first = ("baseline", "q-a")
    middle = [("candidate", "q-a"), first]
    assert asked == [first, *(middle if use_cx else reversed(middle)), ("candidate", "q-b")]
    written = sorted(str(p.relative_to(sessions)) for p in sessions.glob("*/*.stream.jsonl"))
    assert written == [
        "baseline/q-a-1.stream.jsonl",
        "baseline/q-a-3.stream.jsonl",
        "candidate/q-a-1.stream.jsonl",
        "candidate/q-a-2.stream.jsonl",
        "candidate/q-b-2.stream.jsonl",
    ]
    monkeypatch.setattr(sys, "argv", [*argv, "--live"])
    with pytest.raises(SystemExit):
        cli.main()


def test_each_slot_is_settled_as_it_is_asked_and_a_begun_one_is_never_asked_again(
    tmp_path: Path,
) -> None:
    sessions, aside = tmp_path / "sessions", tmp_path / "sessions-429"
    for slot in ("haiku/q-1", "haiku/q-2", "sonnet/q-3"):
        attempt(sessions, slot, f"first {slot}")
    reask.archive(sessions, aside, ["haiku/q-1", "haiku/q-2", "sonnet/q-3"])
    # q-1 asked and settled on its own: its new attempt kept, the others untouched.
    reask.begin(aside, "haiku/q-1")
    attempt(sessions, "haiku/q-1", "second q-1")
    assert reask.settle(sessions, aside, ["haiku/q-1"]) == []
    assert reask.ledger(aside, reask.SETTLED) == ["haiku/q-1"]
    # q-2 begun, then a stop before its new attempt wrote anything: it isn't asked again.
    reask.begin(aside, "haiku/q-2")
    assert reask.to_ask(sessions, aside) == ["sonnet/q-3"]
    # The pass's last settle gives q-2 its first attempt back; q-3, never begun, is left to ask.
    assert reask.settle(sessions, aside, ["haiku/q-2"]) == ["haiku/q-2"]
    assert held(sessions)["haiku/q-2.json"] == "first haiku/q-2"
    assert reask.to_ask(sessions, aside) == ["sonnet/q-3"]
    with pytest.raises(ValueError):
        reask.begin(aside, "haiku/q-9")
