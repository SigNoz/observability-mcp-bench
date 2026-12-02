import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench import live
from observability_mcp_bench.contracts import Question
from observability_mcp_bench.schedule import Schedule

PLANNED = datetime(2026, 10, 27, 9, tzinfo=UTC)


def test_a_live_question_is_asked_its_offset_after_the_anchor_as_applied(
    question: Question, tmp_path: Path
) -> None:
    raw = question.model_dump(mode="json")
    raw["text"] = "We released checkout about 10 minutes ago. Is it healthy?"
    raw["ask"] = {"anchor": "checkout-fault.start", "offset_seconds": 600}
    asked = Question.model_validate(raw)
    schedule = Schedule(
        seed=1,
        started_at=PLANNED - timedelta(hours=1),
        ready_at=PLANNED + timedelta(hours=1),
        anchors={"checkout-fault.start": PLANNED},
        transitions=[],
        deadlines={},
    )
    log = tmp_path / "actuator.jsonl"
    applied = PLANNED + timedelta(seconds=30, microseconds=500)  # the actuator ran late
    clock = [PLANNED - timedelta(minutes=1)]

    def sleep(seconds: float) -> None:
        if not log.exists():
            entry = {"ok": True, "incident": "checkout-fault", "anchors": ["checkout-fault.start"]}
            times = {"started_at": applied.isoformat(), "applied_at": applied.isoformat()}
            log.write_text(json.dumps({**entry, **times}) + "\n")
        clock[0] += timedelta(seconds=seconds)

    rendered = live.wait_until_asked(asked, schedule, log, now=lambda: clock[0], sleep=sleep)
    assert rendered.asked_at == datetime(2026, 10, 27, 9, 10, 30, tzinfo=UTC) == clock[0]
    assert rendered.windows["fault"].end == rendered.asked_at
    # Started long after its time, "about 10 minutes ago" would be wrong, so it isn't asked.
    clock[0] += timedelta(minutes=5)
    with pytest.raises(ValueError, match="passed 300s ago"):
        live.wait_until_asked(asked, schedule, log, now=lambda: clock[0], sleep=sleep)


@pytest.mark.parametrize(("limit", "most"), [(["--max-concurrent", "1"], 1), ([], 12)])
def test_run_questions_holds_live_sessions_to_the_limit(
    question: Question,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limit: list[str],
    most: int,
) -> None:
    """Every variant and pass of every live question is asked together unless --max-concurrent
    holds them to a number at once (Sentry's hosted server: two, its rate limit being per user)."""
    import sys
    import threading
    import time

    import yaml

    from observability_mcp_bench import cli
    from observability_mcp_bench.questions import render_question

    paths = []
    for name in ("first", "second"):
        raw = question.model_dump(mode="json", exclude_none=True)
        raw.update(id=name, text="We released checkout about 10 minutes ago. Is it healthy?")
        raw["ask"] = {"anchor": "checkout-fault.start", "offset_seconds": 600}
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
    config = Path(__file__).parents[1] / "examples/config.yaml"
    monkeypatch.setattr(
        live, "wait_until_asked", lambda asked, _s, _l: render_question(asked, schedule.anchors)
    )
    # Every attempt starts on time: the clock stays at the moment the questions are asked.
    monkeypatch.setattr(live, "clock", lambda: PLANNED + timedelta(seconds=600))
    running, seen, lock = [0], [0], threading.Lock()

    def session(*_: object, **__: object) -> None:
        with lock:
            running[0] += 1
            seen[0] = max(seen[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        raise OSError("no client here")

    monkeypatch.setattr(cli, "run_session", session)
    argv = ["observability-mcp-bench", "run-questions", *map(str, paths), "--config", str(config)]
    argv += ["--variants", "baseline", "candidate", "--passes", "3", "--live", *limit]
    argv += ["--schedule", str(tmp_path / "schedule.json"), "--log", str(tmp_path / "log.jsonl")]
    argv += ["--run-id", "test", "--output-dir", str(tmp_path / "sessions")]
    monkeypatch.setattr(sys, "argv", argv)
    cli.main()
    asked = (tmp_path / "sessions/sessions.jsonl").read_text().splitlines()
    assert len(asked) == 12  # two questions, two variants, three passes: each asked once
    assert seen[0] == most if limit else seen[0] > 1


def test_live_attempts_go_pass_by_pass_and_one_that_would_start_late_is_not_asked(
    question: Question, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With --max-concurrent 2 a live question's attempts go two at a time in pass order (both
    variants' first pass, then their second, ...), each timed from when it starts: one that would
    start more than live.LATE after the question's time is logged as not asked, and no record is
    written for it."""
    import sys
    import threading
    import time

    import yaml

    from observability_mcp_bench import cli
    from observability_mcp_bench.questions import render_question

    raw = question.model_dump(mode="json", exclude_none=True)
    raw.update(id="live-one", text="We released checkout about 10 minutes ago. Is it healthy?")
    raw["ask"] = {"anchor": "checkout-fault.start", "offset_seconds": 600}
    path = tmp_path / "live-one.yaml"
    path.write_text(yaml.safe_dump(raw))
    schedule = Schedule(
        seed=1,
        started_at=PLANNED - timedelta(hours=1),
        ready_at=PLANNED + timedelta(hours=1),
        anchors={"checkout-fault.start": PLANNED},
        transitions=[],
        deadlines={},
    )
    (tmp_path / "schedule.json").write_text(schedule.model_dump_json())
    config = Path(__file__).parents[1] / "examples/config.yaml"
    monkeypatch.setattr(
        live, "wait_until_asked", lambda asked, _s, _l: render_question(asked, schedule.anchors)
    )
    asked_at = PLANNED + timedelta(seconds=600)
    # Each session takes 45 s of the fake clock: the second pass starts at most 90 s after the
    # question's time, the third at least 135 s after, past live.LATE (120 s).
    clock, lock = [asked_at], threading.Lock()
    monkeypatch.setattr(live, "clock", lambda: clock[0])
    started: list[str] = []
    running, seen = [0], [0]

    def session(variant: Any, *_: object, **__: object) -> None:
        with lock:
            started.append(variant.id)
            running[0] += 1
            seen[0] = max(seen[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
            clock[0] += timedelta(seconds=45)
        raise OSError("no client here")

    monkeypatch.setattr(cli, "run_session", session)
    argv = ["observability-mcp-bench", "run-questions", str(path), "--config", str(config)]
    argv += ["--variants", "baseline", "candidate", "--passes", "3", "--live"]
    argv += ["--max-concurrent", "2", "--schedule", str(tmp_path / "schedule.json")]
    argv += ["--log", str(tmp_path / "log.jsonl"), "--run-id", "test"]
    argv += ["--output-dir", str(tmp_path / "sessions")]
    monkeypatch.setattr(sys, "argv", argv)
    cli.main()
    lines = [json.loads(x) for x in (tmp_path / "sessions/sessions.jsonl").read_text().splitlines()]
    by_slot = {(x["variant"], x["pass"]): x for x in lines}
    assert len(lines) == len(by_slot) == 6  # each attempt accounted for once
    assert seen[0] == 2
    # Pass order: both variants' first pass, then both second passes.
    assert sorted(started[:2]) == sorted(started[2:4]) == ["baseline", "candidate"]
    assert len(started) == 4
    for variant in ("baseline", "candidate"):
        assert by_slot[(variant, 1)]["start_lag_seconds"] == 0
        assert 0 < by_slot[(variant, 2)]["start_lag_seconds"] <= 90
        assert by_slot[(variant, 2)]["error"] == "no client here"  # asked
        late = by_slot[(variant, 3)]
        assert late["start_lag_seconds"] >= 135
        assert late["error"].startswith("not asked: late")
    # Nothing is written for an attempt that wasn't asked.
    assert not list((tmp_path / "sessions").glob("*/*.json"))

    # Set up on time, but the setup (the client's checks) took long: at launch, by the prompt's own
    # moment, it is late, so the client isn't started and no record is written.
    clock[0] = asked_at

    def slow_setup(variant: Any, *_: object, before_launch: Any = None, **__: object) -> None:
        with lock:
            started.append(variant.id)
            clock[0] += timedelta(seconds=150)
            moment = clock[0]
        before_launch(moment)
        raise AssertionError("the client was started")

    monkeypatch.setattr(cli, "run_session", slow_setup)
    (tmp_path / "sessions/sessions.jsonl").unlink()
    cli.main()
    lines = [json.loads(x) for x in (tmp_path / "sessions/sessions.jsonl").read_text().splitlines()]
    assert len(lines) == 6 and all(x["error"].startswith("not asked: late") for x in lines)
    # The first to start passed the check before setup and was refused at launch.
    assert any("at launch" in x["error"] for x in lines) and started
    assert all(x["start_lag_seconds"] >= 150 for x in lines)
    assert not list((tmp_path / "sessions").glob("*/*.json"))

    # A question already late when its time is reached: each of its attempts is logged as not
    # asked (late), and none is asked.
    def too_late(asked: Question, _s: object, _l: object) -> None:
        raise ValueError("its time passed 300s ago")

    monkeypatch.setattr(live, "wait_until_asked", too_late)
    (tmp_path / "sessions/sessions.jsonl").unlink()
    started.clear()
    cli.main()
    lines = [json.loads(x) for x in (tmp_path / "sessions/sessions.jsonl").read_text().splitlines()]
    assert sorted((x["variant"], x["pass"]) for x in lines) == [
        (v, n) for v in ("baseline", "candidate") for n in (1, 2, 3)
    ]
    assert all(x["error"].startswith("not asked: late") for x in lines) and not started
