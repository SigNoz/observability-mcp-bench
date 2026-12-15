from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..config import CxConnection, Variant
from ..contracts import (
    CallClassification,
    FailureLabel,
    Outcome,
    RenderedQuestion,
    SessionRecord,
    SessionResult,
    TokenUsage,
    ToolCall,
)
from ..grading import tool_list_hash, verify_served_model
from .classification import CallEvidence, VendorHook, classify_call, result_text
from .command import BUILTIN_TOOLS, server_name_for


class TranscriptError(ValueError):
    pass


@dataclass(frozen=True)
class SessionContext:
    id: str
    run_id: str
    question: RenderedQuestion
    variant: Variant
    started_at: datetime
    ended_at: datetime
    stop_reason: str | None = None
    exit_code: int | None = None
    command_line: tuple[str, ...] = ()
    stderr: str = ""


# The stops the harness makes itself; such an attempt is a failed one, whatever its calls did.
SAFETY_STOPS = frozenset({"wall_clock", "cost_cap"})


def ended_on_infrastructure(
    final: Mapping[str, Any] | None, exit_code: int | None, calls: Iterable[ToolCall]
) -> bool:
    """Whether a session says nothing about the vendor's answers: the client failed, or left no
    final event, or one of its calls ended on infrastructure."""
    return (
        not final
        or bool(final.get("is_error"))
        or str(final.get("subtype", "")).startswith("error_")
        or bool(exit_code)
        or any(call.classification == CallClassification.INFRASTRUCTURE for call in calls)
    )


def reclassified(
    record: SessionRecord, final: Mapping[str, Any] | None, hook: VendorHook | None = None
) -> SessionRecord:
    """A saved record as the classification rules read it now: each call from what the record
    kept of it, and the session's result from those calls, the transcript's final event and the
    client's exit code, as `normalize_transcript` derives them. For a rule corrected after the
    sessions ran. The answer, the calls' results and the grade are not touched, and a safety stop
    stays a failed attempt."""
    calls = []
    for call in record.tool_calls:
        text = call.raw_result_text or ""
        evidence = CallEvidence(
            name=call.name,
            arguments=call.arguments,
            result=call.raw_result,
            text=text,
            is_error=call.is_error,
            protocol_error=call.protocol_error,
            # A call that got no result was recorded with neither a result nor its text, and
            # only then as infrastructure; an empty result that did arrive never was.
            missing_result=call.raw_result is None
            and not text
            and call.classification == CallClassification.INFRASTRUCTURE,
        )
        decision = classify_call(evidence, hook)
        calls.append(
            call.model_copy(
                update={
                    "classification": decision.outcome,
                    "classification_reason": decision.reason,
                    "classification_ambiguous": decision.ambiguous,
                    "discovery": decision.discovery,
                    "error_code": decision.error_code,
                    "status_code": decision.status_code,
                }
            )
        )
    updates: dict[str, Any] = {"tool_calls": calls}
    if record.stop_reason not in SAFETY_STOPS:
        infrastructure = ended_on_infrastructure(final, record.client_exit_code, calls)
        updates["session_result"] = SessionResult.INFRASTRUCTURE if infrastructure else None
        updates["failure_labels"] = [FailureLabel.INFRASTRUCTURE] if infrastructure else []
    return SessionRecord.model_validate(record.model_copy(update=updates).model_dump())


def parse_stream(text: str, *, interrupted: bool = False) -> list[dict[str, Any]]:
    events = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError as exc:
            if interrupted and index == len(lines) - 1:
                break
            raise TranscriptError(f"invalid stream JSON on line {index + 1}") from exc
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            raise TranscriptError(f"invalid event on line {index + 1}")
        events.append(event)
    return events


def _timestamp(event: Mapping[str, Any]) -> datetime | None:
    value = event.get("timestamp")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def normalize_transcript(
    events: Iterable[dict[str, Any]],
    context: SessionContext,
    *,
    hook: VendorHook | None = None,
    result_files: Mapping[str, str] | None = None,
) -> SessionRecord:
    init: dict[str, Any] | None = None
    final: dict[str, Any] | None = None
    calls: dict[str, dict[str, Any]] = {}
    models: set[str] = set()
    # Claude Code streams one model response as several events sharing a message ID.
    responses: set[str | int] = set()
    assistant_text: list[str] = []
    warnings: list[str] = []
    for index, event in enumerate(events):
        kind = event["type"]
        if kind == "system" and event.get("subtype") == "init":
            if init is not None:
                raise TranscriptError("multiple init events")
            init = event
        elif kind == "result":
            if final is not None:
                raise TranscriptError("multiple result events")
            final = event
        elif kind in {"assistant", "user"}:
            message = event.get("message", {})
            model = message.get("model")
            if kind == "assistant" and model and model != "<synthetic>":
                models.add(model)
                responses.add(message.get("id") or index)
            content = message.get("content", [])
            if not isinstance(content, list):
                continue
            for block in content:
                if block.get("type") == "text" and kind == "assistant":
                    assistant_text.append(block["text"])
                elif block.get("type") == "tool_use":
                    call_id = block["id"]
                    existing = calls.get(call_id)
                    if existing:
                        if (
                            existing["name"] != block["name"]
                            or existing["arguments"] != block["input"]
                        ):
                            raise TranscriptError("conflicting repeated tool use")
                        continue
                    calls[call_id] = {
                        "name": block["name"],
                        "arguments": block["input"],
                        "started_at": _timestamp(event),
                        "ended_at": None,
                    }
                elif block.get("type") == "tool_result":
                    call_id = block["tool_use_id"]
                    if call_id not in calls:
                        raise TranscriptError("tool result has no matching tool use")
                    call = calls[call_id]
                    if "raw_result" in call:
                        raise TranscriptError("duplicate tool result")
                    raw = block.get("content", "")
                    text = result_text(raw)
                    for path, full_text in (result_files or {}).items():
                        if path in text:
                            raw, text = full_text, full_text
                            break
                    metadata = event.get("tool_use_result")
                    call.update(
                        raw_result=raw,
                        raw_result_text=text,
                        is_error=bool(block.get("is_error", False)),
                        protocol_error=isinstance(metadata, dict) and bool(metadata.get("error")),
                        ended_at=_timestamp(event),
                    )
    if init is None:
        if context.stop_reason or context.exit_code:
            warnings.append("missing init event; tool catalog and served model are unverified")
            init = {}
        else:
            raise TranscriptError("missing init event; client did not initialize")
    tools = init.get("tools", [] if not init else None)
    if not isinstance(tools, list) or any(not isinstance(name, str) for name in tools):
        raise TranscriptError("init event has no tool list")
    if context.variant.harness and isinstance(context.variant.harness.connection, CxConnection):
        permitted = {"Read", "mcp__coralogix__cx"}
        if set(tools) - permitted or any(c["name"] not in permitted for c in calls.values()):
            raise TranscriptError("unexpected CLI session tool")
    server_prefix = f"mcp__{server_name_for(context.variant)}__"
    excluded = {server_prefix + name for name in context.variant.excluded_tools}
    if any(
        name in excluded or (name not in BUILTIN_TOOLS and not name.startswith(server_prefix))
        for name in tools
    ):
        raise TranscriptError("init catalog exposes tools outside the variant's allowed set")
    version = init.get("claude_code_version", context.variant.client.version if not init else None)
    if version != context.variant.client.version:
        raise TranscriptError("init CLI version differs from the pinned version")
    if init.get("model"):
        verify_served_model(context.variant.model, init["model"])
    usage_by_model = (final or {}).get("modelUsage", {})
    models.update(usage_by_model)
    for model in models:
        verify_served_model(context.variant.model, model)
    if not models and final and not final.get("is_error"):
        raise TranscriptError("successful session has no proof of served model")
    usage_complete = bool(
        final and isinstance(final.get("usage"), dict) and "total_cost_usd" in final
    )
    if final and final.get("subtype") == "success" and not usage_complete:
        raise TranscriptError("successful session has no usage or cost record")
    normalized: list[ToolCall] = []
    for call_id, call in calls.items():
        missing = "raw_result" not in call
        raw = call.get("raw_result")
        text = call.get("raw_result_text", "")
        evidence = CallEvidence(
            name=call["name"],
            arguments=call["arguments"],
            result=raw,
            text=text,
            is_error=call.get("is_error", False),
            protocol_error=call.get("protocol_error", False),
            missing_result=missing,
        )
        classification = classify_call(evidence, hook)
        normalized.append(
            ToolCall(
                id=call_id,
                name=evidence.name,
                arguments=evidence.arguments,
                raw_result=raw,
                raw_result_text=text,
                result_size_bytes=len(text.encode("utf-8")),
                is_error=evidence.is_error,
                protocol_error=evidence.protocol_error,
                started_at=call["started_at"],
                ended_at=call["ended_at"],
                classification=classification.outcome,
                classification_reason=classification.reason,
                classification_ambiguous=classification.ambiguous,
                discovery=classification.discovery,
                error_code=classification.error_code,
                status_code=classification.status_code,
            )
        )
        if missing:
            warnings.append(f"missing result for tool call {call_id}")
    if not final:
        warnings.append("missing final result record; usage and cost are incomplete")
    elif not usage_complete:
        warnings.append("final record omitted usage or cost; totals are incomplete")
    usage = (final or {}).get("usage", {})
    stop = context.stop_reason or (final or {}).get("subtype", "missing_result")
    if stop == "success":
        stop = "completed"
    elif stop == "error_max_budget_usd":
        stop = "cost_cap"
    # The client isn't given the cap (see prepare_session), so a session that completed without
    # an error over it is stopped here; the wall clock bounds what it could spend.
    cost = (final or {}).get("total_cost_usd", 0)
    cap = context.variant.harness.cost_cap_usd if context.variant.harness else None
    errored = bool((final or {}).get("is_error")) or bool(context.exit_code)
    if (
        stop == "completed"
        and not errored
        and cap is not None
        and isinstance(cost, int | float)
        and cost > cap
    ):
        stop = "cost_cap"
    safety_stop = stop in SAFETY_STOPS
    infrastructure = ended_on_infrastructure(final, context.exit_code, normalized)
    intervals = sorted(
        (call.started_at, call.ended_at)
        for call in normalized
        if call.started_at is not None and call.ended_at is not None
    )
    tool_time = 0.0
    previous_end = context.started_at
    for start, end in intervals:
        tool_time += max(0, (end - max(start, previous_end)).total_seconds())
        previous_end = max(previous_end, end)
    if len(intervals) != len(normalized):
        warnings.append("tool timing unavailable for one or more calls")
    warnings.append(
        "model time and tool-definition/result token breakdown unavailable in stream-json"
    )
    answer: str = (final or {}).get("result", "\n".join(assistant_text))
    return SessionRecord(
        id=context.id,
        run_id=context.run_id,
        question_id=context.question.question_id,
        variant_id=context.variant.id,
        rendered_question=context.question,
        served_model=next(iter(models), init.get("model", context.variant.model)),
        model_verified=bool(models),
        client_version=version,
        tool_list=tools,
        tool_list_hash=tool_list_hash(tools),
        init_event=init,
        result_recorded=final is not None,
        usage_complete=usage_complete,
        client_exit_code=context.exit_code,
        command_line=list(context.command_line),
        stderr=context.stderr,
        normalization_warnings=warnings,
        tool_calls=normalized,
        model_turns=len(responses),
        final_answer=answer,
        tokens=TokenUsage(
            input=usage.get("input_tokens", 0),
            output=usage.get("output_tokens", 0),
            cache_read=usage.get("cache_read_input_tokens", 0),
            cache_write=usage.get("cache_creation_input_tokens", 0),
        ),
        cost_usd=(final or {}).get("total_cost_usd", 0),
        model_time_seconds=None,
        tool_time_seconds=tool_time if len(intervals) == len(normalized) else None,
        started_at=context.started_at,
        ended_at=context.ended_at,
        stop_reason=stop,
        outcome=Outcome.FAIL if safety_stop else None,
        session_result=SessionResult.FAIL
        if safety_stop
        else (SessionResult.INFRASTRUCTURE if infrastructure else None),
        failure_labels=[FailureLabel.SAFETY_STOP]
        if safety_stop
        else ([FailureLabel.INFRASTRUCTURE] if infrastructure else []),
    )
