from __future__ import annotations

import contextlib
import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from string import Formatter

import yaml

from .contracts import AbsoluteWindow, Question, RenderedQuestion, Tier, utc_datetime

_METHOD_PATTERNS = [
    re.compile(r"\b(?:call\w*|invok\w*|execut\w*)\b.{0,60}\b(?:tool\w*|mcp|sql)\b", re.I),
    re.compile(r"\buses?\s+(?:(?:the|a|an)\s+)?tool(?:\s+(?:output|results?))?\b", re.I),
    re.compile(r"\b(?:must|should)\s+(?:query|search|fetch|retrieve)\s+(?:using|with|via)\b", re.I),
]


def _template_fields(template: str) -> list[str]:
    fields = []
    for _, name, spec, conversion in Formatter().parse(template):
        if name is not None:
            if spec or conversion:
                raise ValueError("window placeholders do not support formatting or conversions")
            fields.append(name)
    return fields


def lint_question(question: Question) -> list[str]:
    errors: list[str] = []
    checks = [*question.checks, *question.expected_saved_state]
    if not any(check.tier == Tier.CRITICAL for check in question.checks):
        errors.append("rubric needs at least one critical check")
    ids = [check.id for check in checks]
    if len(ids) != len(set(ids)):
        errors.append("rubric check IDs must be unique, including reserved saved-state checks")
    paths = [query.id for query in question.reference_queries]
    if len(paths) != len(set(paths)):
        errors.append("reference-query data path IDs must be unique")
    claims = [claim.id for claim in question.forbidden_claims]
    if len(claims) != len(set(claims)):
        errors.append("forbidden-claim IDs must be unique")
    for check in checks:
        if any(pattern.search(check.text) for pattern in _METHOD_PATTERNS):
            errors.append(f"check {check.id}: grade correctness, not tool-use method")
    numeric_ids = {check.id for check in question.checks if check.numeric}
    for query in question.reference_queries:
        if set(query.answer_keys) != numeric_ids:
            errors.append(f"path {query.id}: provide answer keys for exactly the numeric checks")
    allowed = {
        field for name in question.windows for field in (name, f"{name}.start", f"{name}.end")
    } | set(question.values)
    if set(question.windows) & set(question.values):
        errors.append("window and value placeholders must have different names")
    templates = [question.text, *(query.sql for query in question.reference_queries)]
    for template in templates:
        try:
            unknown = set(_template_fields(template)) - allowed
            if unknown:
                errors.append(f"unknown window placeholders: {', '.join(sorted(unknown))}")
        except ValueError as exc:
            errors.append(f"invalid window template: {exc}")
    windows = allowed - set(question.values)
    with contextlib.suppress(ValueError):
        if question.ask and set(_template_fields(question.text)) & windows:
            errors.append("a live question names times relative to when it's asked, not windows")
    # A fact a check names must come from every data path, as numeric answer keys do.
    facts = set.intersection(*(set(query.facts) for query in question.reference_queries))
    for check in checks:
        try:
            unknown = set(_template_fields(check.text)) - facts
            if unknown:
                errors.append(f"check {check.id}: facts not on every path: {sorted(unknown)}")
        except ValueError as exc:
            errors.append(f"check {check.id}: invalid fact template: {exc}")
    return errors


class _UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[object, object]:
        result: dict[object, object] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in result:
                raise ValueError(f"duplicate YAML key: {key}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def load_question(path: Path) -> Question:
    try:
        raw = yaml.load(path.read_text(), Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid question YAML: {exc}") from exc
    question = Question.model_validate(raw)
    errors = lint_question(question)
    if errors:
        raise ValueError("; ".join(errors))
    return question


def format_utc(value: datetime) -> str:
    return utc_datetime(value).isoformat(timespec="seconds").replace("+00:00", "Z")


def _to_second(value: datetime) -> datetime:
    # People name times to the second, so every window starts and ends on a whole second;
    # rounding every boundary down keeps adjacent windows adjacent.
    return utc_datetime(value).replace(microsecond=0)


def render_question(
    question: Question,
    schedule: Mapping[str, datetime],
    values: Mapping[str, str] | None = None,
) -> RenderedQuestion:
    """Resolve windows from the schedule's anchors and values from the actuator's log."""
    errors = lint_question(question)
    if errors:
        raise ValueError("; ".join(errors))
    windows = {}
    replacements = {}
    for name, offset in question.windows.items():
        for anchor_name in (offset.anchor, offset.end_anchor or offset.anchor):
            if anchor_name not in schedule:
                raise ValueError(f"missing fault-schedule anchor: {anchor_name}")
        anchor = utc_datetime(schedule[offset.anchor])
        end_anchor = utc_datetime(schedule[offset.end_anchor or offset.anchor])
        window = AbsoluteWindow(
            start=_to_second(anchor + timedelta(seconds=offset.start_offset_seconds)),
            end=_to_second(end_anchor + timedelta(seconds=offset.end_offset_seconds)),
        )
        windows[name] = window
        start, end = format_utc(window.start), format_utc(window.end)
        replacements.update({name: f"[{start}, {end})", f"{name}.start": start, f"{name}.end": end})
    asked_at = None
    if question.ask:
        if question.ask.anchor not in schedule:
            raise ValueError(f"missing fault-schedule anchor: {question.ask.anchor}")
        asked_at = _to_second(
            utc_datetime(schedule[question.ask.anchor])
            + timedelta(seconds=question.ask.offset_seconds)
        )
        late = sorted(name for name, window in windows.items() if window.end > asked_at)
        if late:
            raise ValueError(f"windows end after the question is asked: {', '.join(late)}")
    for name, reference in question.values.items():
        if reference not in (values or {}):
            raise ValueError(f"missing scripted-traffic value: {reference}")
        replacements[name] = (values or {})[reference]

    def render(template: str) -> str:
        return "".join(
            literal + (replacements[field] if field is not None else "")
            for literal, field, _, _ in Formatter().parse(template)
        )

    return RenderedQuestion(
        question_id=question.id,
        text=render(question.text),
        windows=windows,
        asked_at=asked_at,
        reference_queries={query.id: render(query.sql) for query in question.reference_queries},
    )
