from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Sequence

from pydantic import JsonValue

from .contracts import (
    CallClassification,
    CheckVerdict,
    ExpectedError,
    Grade,
    NumericAnswerKey,
    Outcome,
    RubricCheck,
    SessionResult,
    Tier,
    ToolCall,
    Verdict,
)


def grade_outcome(
    checks: Sequence[RubricCheck],
    verdicts: Sequence[CheckVerdict],
    *,
    confirmed_veto: bool = False,
    safety_stop: bool = False,
) -> Grade:
    by_id = {verdict.check_id: verdict for verdict in verdicts}
    ids = [check.id for check in checks]
    if len(ids) != len(set(ids)) or len(by_id) != len(verdicts) or set(ids) != set(by_id):
        raise ValueError("provide exactly one verdict for every unique rubric check")
    critical_failure = any(
        check.tier == Tier.CRITICAL and by_id[check.id].verdict == Verdict.NOT_MET
        for check in checks
    )
    major_failures = sum(
        check.tier == Tier.MAJOR and by_id[check.id].verdict == Verdict.NOT_MET for check in checks
    )
    unresolved = any(
        check.tier == Tier.CRITICAL and by_id[check.id].verdict == Verdict.UNRESOLVED
        for check in checks
    )
    if critical_failure or major_failures >= 2 or confirmed_veto or safety_stop:
        outcome = Outcome.FAIL
    elif unresolved:
        outcome = Outcome.UNRESOLVED
    else:
        outcome = Outcome.PASS
    decided = [
        check for check in checks if by_id[check.id].verdict in {Verdict.MET, Verdict.NOT_MET}
    ]
    weight = sum(check.tier.weight for check in decided)
    met = sum(check.tier.weight for check in decided if by_id[check.id].verdict == Verdict.MET)
    return Grade(
        outcome=outcome, score=met / weight if weight else None, critical_failure=critical_failure
    )


def result_text(result: JsonValue) -> str:
    return (
        result
        if isinstance(result, str)
        else json.dumps(result, ensure_ascii=False, sort_keys=True)
    )


def matches_expected_error(call: ToolCall, expected: ExpectedError) -> bool:
    return (
        call.classification == expected.classification
        and (expected.tool_name is None or call.name == expected.tool_name)
        and (expected.code is None or call.error_code == expected.code)
        and (
            expected.message_pattern is None
            or re.search(expected.message_pattern, result_text(call.raw_result)) is not None
        )
    )


def first_unexpected_failure(
    calls: Sequence[ToolCall], expected_errors: Sequence[ExpectedError] = ()
) -> int | None:
    """The position of the first rejected or server-error call that no expected error allows;
    such a call is what makes a pass a recovered one."""
    for position, call in enumerate(calls):
        if call.classification in {
            CallClassification.REJECTED,
            CallClassification.SERVER_ERROR,
        } and not any(matches_expected_error(call, expected) for expected in expected_errors):
            return position
    return None


def session_result(
    outcome: Outcome,
    calls: Sequence[ToolCall],
    expected_errors: Sequence[ExpectedError] = (),
    *,
    infrastructure: bool = False,
) -> SessionResult:
    if infrastructure or any(
        call.classification == CallClassification.INFRASTRUCTURE for call in calls
    ):
        return SessionResult.INFRASTRUCTURE
    if outcome == Outcome.FAIL:
        return SessionResult.FAIL
    if outcome == Outcome.UNRESOLVED:
        return SessionResult.UNRESOLVED
    friction = first_unexpected_failure(calls, expected_errors) is not None
    return SessionResult.RECOVERED_PASS if friction else SessionResult.CLEAN_PASS


# The one opening word whose capital carries no meaning: a name such as `Checkout`, an identifier
# such as `T-1` and a query named `A` all keep theirs.
_PROSE_OPENING = re.compile(r"the ", re.I)
# What a sentence starts after, once whitespace is collapsed: the end of the one before, or a
# label such as "**What changed:**".
_SENTENCE_STARTS_AFTER = (". ", "! ", "? ", ": ", ":** ")


def _found(quote: str, source: str) -> bool:
    """`quote` in `source` as written, or, when it opens with "the", with the other case of that
    first letter where a sentence starts: a judge quoting "**What changed:** The cart service was
    rolled" wrote "the cart service was rolled" (2026-11-23). Case anywhere else, and the case of
    any other opening word, is part of what was said."""
    if quote in source:
        return True
    if not _PROSE_OPENING.match(quote):
        return False
    other = quote[0].swapcase() + quote[1:]
    at = source.find(other)
    while at != -1:
        if at == 0 or source.endswith(_SENTENCE_STARTS_AFTER, 0, at):
            return True
        at = source.find(other, at + 1)
    return False


def verify_quote(
    quote: str, answer: str, *, evidence: Sequence[str] = (), evidence_based: bool = False
) -> bool:
    normalized = " ".join(quote.split())
    if not normalized:
        return False
    results = [" ".join(item.split()) for item in (evidence if evidence_based else ())]
    if _found(normalized, " ".join(answer.split())) or any(_found(normalized, r) for r in results):
        return True
    # A JSON tool result escapes its quotation marks, and a judge copying from it writes the mark
    # (2026-11-22). Only the evidence is read that way, and only when the quote isn't there as
    # written.
    return any(_found(normalized, result.replace('\\"', '"')) for result in results)


def numeric_check(
    extracted_value: float, check_id: str, answer_keys: Sequence[NumericAnswerKey]
) -> bool:
    if not math.isfinite(extracted_value):
        raise ValueError("extracted numeric value must be finite")
    keys = [key for key in answer_keys if key.check_id == check_id]
    if not keys:
        raise ValueError(f"no numeric answer keys for {check_id}")
    for key in keys:
        tolerance = key.tolerance
        limit = max(tolerance.absolute or 0, (tolerance.relative or 0) * abs(key.value))
        error = abs(extracted_value - key.value)
        # Decimal boundaries such as 0.4 - 0.3 can exceed 0.1 by one floating-point step.
        if error <= limit or (limit > 0 and math.isclose(error, limit, rel_tol=1e-12)):
            return True
    return False


# Trace IDs and UUIDs (orders, users, tracking): the identifiers an answer can invent.
IDENTIFIER = re.compile(
    r"\b(?:[0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b", re.I
)


def answer_identifiers(answer: str) -> list[str]:
    return list(dict.fromkeys(match.lower() for match in IDENTIFIER.findall(answer)))


def missing_grounding(identifiers: Iterable[str], tool_outputs: Sequence[str]) -> list[str]:
    missing = []
    for identifier in identifiers:
        if not identifier:
            raise ValueError("grounding identifiers cannot be empty")
        if not any(identifier in output for output in tool_outputs):
            missing.append(identifier)
    return missing


def _contains_value(value: str | int | float, outputs: Sequence[str]) -> bool:
    if isinstance(value, str):
        if not value:
            raise ValueError("retrieval values cannot be empty")
        return any(value in output for output in outputs)
    if isinstance(value, bool) or not math.isfinite(value):
        raise ValueError("retrieval numbers must be finite, non-boolean values")
    # Numeric boundaries keep a retrieved 142 from proving that 42 was retrieved.
    number_pattern = r"(?<![\w.])[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?![\w.])"
    return any(
        float(match.group()) == value
        for output in outputs
        for match in re.finditer(number_pattern, output)
    )


def retrieval_check(
    value: str | int | float,
    tool_outputs: Sequence[str],
    *,
    components: Sequence[str | int | float] = (),
) -> bool:
    return _contains_value(value, tool_outputs) or (
        bool(components)
        and all(_contains_value(component, tool_outputs) for component in components)
    )


def tool_list_hash(snapshot: JsonValue) -> str:
    encoded = json.dumps(
        snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def verify_served_model(expected: str, served: str) -> None:
    if expected != served:
        raise ValueError(f"served model {served!r} differs from pinned model {expected!r}")
