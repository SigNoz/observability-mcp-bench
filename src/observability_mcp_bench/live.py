"""Live questions: asked during the run, a set time after an anchor the actuator applies, in
words relative to that moment ("we released payment about 10 minutes ago")."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .actuator import applied_anchors, failed_incidents, scripted_values
from .contracts import Question, RenderedQuestion
from .questions import render_question
from .schedule import Schedule

POLL_SECONDS = 5.0
# Started this late, "about 10 minutes ago" would no longer be true; the question is skipped.
LATE = timedelta(minutes=2)


class LateStart(ValueError):
    """A live attempt that would start more than LATE after its question's time."""


def clock() -> datetime:
    """Now, in UTC: what a live attempt's start is timed by."""
    return datetime.now(UTC)


def _applied(log: Path) -> set[str]:
    names: set[str] = set()
    for line in log.read_text().splitlines() if log.exists() else []:
        entry = json.loads(line)
        if entry.get("ok") and entry.get("anchors"):
            names.update(entry["anchors"])
    return names


def wait_until_asked(
    question: Question,
    schedule: Schedule,
    log: Path,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> RenderedQuestion:
    """Block until the actuator has applied the question's anchor and its time has come, then
    render it from the anchors as applied. ValueError when it can't be asked: its incident failed
    to inject, its anchor wasn't applied before the run ended, or its time passed long ago."""
    if question.ask is None:
        raise ValueError("not a live question")
    while True:
        if question.tags.incident in (failed_incidents(log) if log.exists() else set()):
            raise ValueError(f"incident {question.tags.incident} failed to inject")
        if question.ask.anchor in _applied(log):
            rendered = render_question(
                question, applied_anchors(schedule, log), scripted_values(log)
            )
            assert rendered.asked_at is not None
            wait = (rendered.asked_at - now()).total_seconds()
            if wait <= 0:
                if -wait > LATE.total_seconds():
                    raise ValueError(f"its time passed {round(-wait)}s ago")
                return rendered
            sleep(wait)
            continue
        if now() > schedule.ready_at:
            raise ValueError(f"{question.ask.anchor} wasn't applied before the run ended")
        sleep(POLL_SECONDS)
