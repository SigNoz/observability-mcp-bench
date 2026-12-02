"""Attempts asked once more: the first moved aside and kept, a new one asked in its place, and
the first moved back when the new one left no record.

A slot is `<variant>/<question>-<n>`. Its attempt is the record `<question>-<n>.json` and the
transcript `<question>-<n>.stream.jsonl` under `<sessions>/<variant>/`, the transcript written
last, so a transcript marks a whole record and `run-questions --resume` skips its slot. Every move
links the file into place and then unlinks the old name, so nothing is ever overwritten.

Two ledgers in the aside folder say where a move cut half way was going: `asked.txt` lists the
slots moved aside, written before any of them moves, and `settled.txt` the slots whose new attempt
has been asked, written before any first attempt moves back. A third, `begun.txt`, lists each
slot as its new attempt is started, so a stop never has a slot asked again twice. Aside, the
record moves first; back, the transcript does: so a slot never has its first record in place
without its transcript, and `--resume` can't ask over it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Collection, Iterable
from pathlib import Path

ASKED = "asked.txt"
SETTLED = "settled.txt"
MOVED_BACK = "moved-back.txt"
BEGUN = "begun.txt"
_SLOT = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+-\d+$")


def _paths(folder: Path, slot: str) -> tuple[Path, Path, Path]:
    """A slot's record, transcript and grade under `folder`."""
    if not _SLOT.fullmatch(slot):
        raise ValueError(f"{slot!r} isn't <variant>/<question>-<n>")
    variant, stem = slot.split("/", 1)
    base = folder / variant
    return (base / f"{stem}.json", base / f"{stem}.stream.jsonl", base / f"{stem}.grade.json")


def ledger(aside: Path, name: str) -> list[str]:
    path = aside / name
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]


def _note(aside: Path, name: str, slots: Iterable[str]) -> None:
    aside.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (aside / name).open("a") as out:
        out.writelines(f"{slot}\n" for slot in slots)
        out.flush()
        os.fsync(out.fileno())


def move(source: Path, target: Path) -> None:
    """Move a file without ever replacing one: FileExistsError when the target is there."""
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.link(source, target)
    os.unlink(source)


def archive(sessions: Path, aside: Path, slots: Iterable[str]) -> list[str]:
    """Move each slot's whole attempt (and any grade) aside, for it to be asked once more. A slot
    already in the ledger is left. Refuses, before moving anything, a slot that isn't whole or
    whose files are already aside. Returns the slots moved."""
    done = set(ledger(aside, ASKED))
    chosen = [slot for slot in dict.fromkeys(slots) if slot not in done]
    for slot in chosen:
        record, transcript, _ = _paths(sessions, slot)
        if not (record.exists() and transcript.exists()):
            raise FileNotFoundError(f"{slot} has no whole attempt in {sessions}")
        there = [p.name for p in _paths(aside, slot) if p.exists()]
        if there:
            raise FileExistsError(f"{aside} already holds {there} of {slot}")
    _note(aside, ASKED, chosen)
    for slot in chosen:
        for here, away in zip(_paths(sessions, slot), _paths(aside, slot), strict=True):
            if here.exists():
                move(here, away)
    return chosen


def reconcile(sessions: Path, aside: Path) -> list[str]:
    """Finish any move a stop cut half way: a slot whose record is aside and transcript in
    place. Moving aside, the transcript follows; moving back (the slot is settled), the record
    returns. Returns what was done."""
    settled = set(ledger(aside, SETTLED))
    done = []
    for slot in ledger(aside, ASKED):
        record, transcript, _ = _paths(sessions, slot)
        kept_record, kept_transcript, _ = _paths(aside, slot)
        if kept_record.exists() and transcript.exists():
            if kept_transcript.exists() or record.exists():
                continue
            if slot in settled:
                move(kept_record, record)
                done.append(f"{slot}: finished moving the first attempt back")
            else:
                move(transcript, kept_transcript)
                done.append(f"{slot}: finished moving the first attempt aside")
    return done


def begin(aside: Path, slot: str) -> None:
    """Note a slot's new attempt as started, before it is: whatever stops it, it isn't started
    again, and `settle` decides what stays."""
    if slot not in ledger(aside, ASKED):
        raise ValueError(f"{slot} wasn't moved aside to be asked again")
    _note(aside, BEGUN, [slot])


def to_ask(sessions: Path, aside: Path) -> list[str]:
    """The slots moved aside whose new attempt is still to be asked: never one begun already."""
    done = set(ledger(aside, SETTLED)) | set(ledger(aside, BEGUN))
    found = []
    for slot in ledger(aside, ASKED):
        kept = _paths(aside, slot)
        if slot not in done and kept[0].exists() and kept[1].exists():
            if not _paths(sessions, slot)[1].exists():
                found.append(slot)
    return found


def settle(sessions: Path, aside: Path, slots: Collection[str] | None = None) -> list[str]:
    """After the new attempts were asked: a slot whose new attempt left no whole record gets its
    first attempt back, which stays the one graded; what the new attempt left of a record is kept
    aside as `<question>-<n>.reask.json`. Nothing is invented. Returns the slots moved back, which
    `moved-back.txt` lists too. A move a stop cut half way is finished first, so a slot whose
    record went aside isn't taken for a new attempt by its transcript. With `slots`, only those."""
    reconcile(sessions, aside)
    settled = set(ledger(aside, SETTLED))
    back = []
    for slot in ledger(aside, ASKED):
        if slot in settled or (slots is not None and slot not in slots):
            continue
        _note(aside, SETTLED, [slot])
        record, transcript, grade = _paths(sessions, slot)
        if transcript.exists():
            continue
        kept_record, kept_transcript, kept_grade = _paths(aside, slot)
        if record.exists():
            move(record, kept_record.with_suffix(".reask.json"))
        if kept_transcript.exists():
            move(kept_transcript, transcript)
        if kept_record.exists():
            move(kept_record, record)
        if kept_grade.exists():
            move(kept_grade, grade)
        _note(aside, MOVED_BACK, [slot])
        back.append(slot)
    return back
