from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Protocol, cast

from pydantic import JsonValue

from ..contracts import CallClassification


@dataclass(frozen=True)
class CallEvidence:
    name: str
    arguments: dict[str, JsonValue]
    result: JsonValue
    text: str
    is_error: bool = False
    protocol_error: bool = False
    missing_result: bool = False


@dataclass(frozen=True)
class Classification:
    outcome: CallClassification
    reason: str
    discovery: bool = False
    error_code: str | None = None
    status_code: int | None = None
    ambiguous: bool = False


class VendorHook(Protocol):
    def __call__(
        self, evidence: CallEvidence, generic: Classification
    ) -> Classification | None: ...


def result_text(value: JsonValue) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(
            str(item["text"])
            if isinstance(item, dict) and item.get("type") == "text" and "text" in item
            else json.dumps(item, ensure_ascii=False, separators=(",", ":"))
            for item in value
        )
    if isinstance(value, dict) and isinstance(value.get("content"), list):
        return result_text(value["content"])
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _payload(evidence: CallEvidence) -> JsonValue:
    try:
        return cast(JsonValue, json.loads(evidence.text))
    except (ValueError, TypeError):
        return evidence.result


def _status(payload: JsonValue, text: str) -> tuple[int | None, str | None]:
    code: str | None = None
    status: int | None = None
    if isinstance(payload, dict):
        envelope = payload.get("error")
        for data in [payload, envelope if isinstance(envelope, dict) else {}]:
            if data.get("code") is not None:
                code = str(data["code"])
                if code.isdigit() and 100 <= int(code) <= 599:
                    status = int(code)
            for key in ("status_code", "statusCode", "http_status", "status"):
                value = data.get(key)
                if isinstance(value, (str, int)) and str(value).isdigit():
                    numeric = int(value)
                    if 100 <= numeric <= 599:
                        status = numeric
    match = re.search(
        r"(?im)^\s*(?:(?:error[: ]+)?HTTP(?:/\d(?:\.\d)?)?\s+|"
        r"(?:error[: ]+)?(?:status(?: code)?|request failed(?: with status(?: code)?)?)[: =]+)"
        r"([1-5]\d\d)\b",
        text,
    )
    if match:
        status = int(match[1])
    return status, code


def _empty(value: JsonValue) -> bool:
    if value is None or value == "" or value == [] or value == {}:
        return True
    if isinstance(value, list):
        return all(
            isinstance(item, dict)
            and item.get("type") == "text"
            and _empty(str(item.get("text", "")))
            for item in value
        )
    if isinstance(value, dict):
        keys = {"data", "results", "rows", "items", "series", "traces", "logs", "content"}
        data = [item for key, item in value.items() if key in keys]
        return bool(data) and all(_empty(item) for item in data)
    if isinstance(value, str):
        if re.fullmatch(
            r"\s*(?:no (?:data|results|rows|matches)(?: found)?[.!]?|\[\]|\{\}|null)\s*",
            value,
            re.I,
        ):
            return True
        try:
            parsed = json.loads(value)
        except ValueError:
            return False
        return not isinstance(parsed, str) and _empty(parsed)
    return False


# What Claude Code 2.1.330 appends to a failed call of a tool whose schema it had deferred, before
# the whole input schema.
SCHEMA_NOTE = "This tool's input schema was not in your prompt when you called it."


def _strings(value: JsonValue) -> list[str]:
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [text for item in items for text in _strings(item)]


def _reported(text: str) -> str:
    """The part of a failed call's result that can say what went wrong. Not the input schema the
    client appends, which is the tool's documentation: on 2026-11-22 Sentry's held the example
    `message://timeout \\d+ms//` and ClickStack's `e.g. timeout or "connection refused"`, and nine
    calls the agent had got wrong were read as transport failures. Not a JSON object's field
    names either: a ClickStack batch summary counted `"timeout": 0`, with the schema after it."""
    text = re.sub(r"</?tool_use_error>", "", text, flags=re.I).split(SCHEMA_NOTE, 1)[0]
    try:
        value = json.loads(text)
    except ValueError:
        return text
    return "\n".join(_strings(value)) if isinstance(value, dict) else text


def classify_call(evidence: CallEvidence, hook: VendorHook | None = None) -> Classification:
    payload = _payload(evidence)
    status, code = _status(payload, evidence.text)
    # What an error envelope says in its own words.
    stated: list[JsonValue] = []
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            stated.append(error.get("message", ""))
        elif isinstance(error, str):
            stated.append(error)
        if evidence.is_error or error or payload.get("success") is False:
            stated.append(payload.get("message", ""))
    signal_text = re.sub(
        r"</?tool_use_error>",
        "",
        evidence.text + "".join("\n" + str(item) for item in stated),
        flags=re.I,
    )
    reported = "\n".join([_reported(evidence.text), *_strings(stated)])
    flags = re.I | re.M
    # A tool reports its own failure at the start of its result. A successful result can hold
    # any text further down (log lines, docs about timeouts), so only the start counts.
    error_context = (
        evidence.is_error
        or evidence.protocol_error
        or bool(
            re.match(
                r"\s*(?:error(?:\s*\[[^\]]+\])?\s*:|"
                r"error (?:executing|calling)\b|MCP error\b)",
                signal_text,
                re.I,
            )
        )
        or (
            isinstance(payload, dict)
            and (bool(payload.get("error")) or payload.get("success") is False)
        )
    )
    transport = (
        r"(?:timed? ?out|timeout|connection (?:failed|refused|reset|closed)|"
        r"failed to (?:connect|fetch)|ECONN\w+|ENOTFOUND|rate limit(?:ed| exceeded)?)\b"
    )
    protective = (
        r"(?:permission denied|access denied|forbidden|unauthorized|not authorized|"
        r"safety (?:refusal|policy)|request (?:denied|blocked)|"
        r"(?:Claude )?(?:requested|was denied) permissions?|tool use (?:denied|rejected)|"
        # Claude Code 2.1.314's own read denials.
        r"denied by your permission settings|blocks reads outside the working director(?:y|ies))\b"
    )
    if (
        evidence.missing_result
        or status == 429
        or (
            re.search(r"\b" + transport, reported, flags)
            if error_context
            else re.match(r"\s*(?:request )?" + transport, signal_text, re.I)
        )
    ):
        outcome, reason = (
            CallClassification.INFRASTRUCTURE,
            "missing result or transport/rate limit",
        )
    elif status in {401, 403} or re.search(
        (r"\b" if error_context else r"^\s*") + protective,
        signal_text,
        flags,
    ):
        outcome, reason = CallClassification.PROTECTIVE_REJECTION, "permission or safety refusal"
    elif status is not None and 500 <= status <= 599:
        outcome, reason = CallClassification.SERVER_ERROR, "HTTP 5xx"
    elif (
        evidence.is_error
        or evidence.protocol_error
        or re.match(
            r"\s*(?:error(?:\s*\[[^\]]+\])?\s*:|"
            r"error (?:executing|calling)\b|MCP error\b|"
            r"(?:invalid|unknown|missing|required) "
            r"(?:argument|parameter|field|filter|tool|attribute)\b|"
            r"validation (?:error|failed)\b|request failed\b)",
            signal_text,
            re.I,
        )
        or (
            isinstance(payload, dict)
            and (
                bool(payload.get("error"))
                or payload.get("success") is False
                or payload.get("status") in ("error", "failed", "failure")
            )
        )
        or (status is not None and 400 <= status <= 499)
    ):
        outcome, reason = (
            CallClassification.REJECTED,
            "error flag, protocol error, or error envelope",
        )
    elif _empty(payload):
        outcome, reason = CallClassification.ACCEPTED_EMPTY, "successful empty response"
    else:
        outcome, reason = CallClassification.ACCEPTED_WITH_DATA, "successful response with data"
    generic = Classification(
        outcome,
        reason,
        discovery=evidence.name in {"ToolSearch", "ListMcpResourcesTool"},
        error_code=code,
        status_code=status,
        # A future offline reviewer can inspect these without changing deterministic rules.
        ambiguous=outcome == CallClassification.ACCEPTED_WITH_DATA
        and re.search(r"\b(?:error|failed|refused|denied)\b", evidence.text, re.I) is not None,
    )
    override = hook(evidence, generic) if hook else None
    return override or generic
