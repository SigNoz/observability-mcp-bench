import json
from dataclasses import replace

import pytest
from pydantic import JsonValue

from observability_mcp_bench.contracts import CallClassification as C
from observability_mcp_bench.harness.classification import (
    CallEvidence,
    Classification,
    classify_call,
    result_text,
)


@pytest.mark.parametrize(
    ("result", "is_error", "expected"),
    [
        ("bad input", True, C.REJECTED),
        ("Error: unknown filter", False, C.REJECTED),
        ({"error": {"code": "BAD_FILTER", "message": "invalid filter"}}, False, C.REJECTED),
        ({"success": False, "message": "invalid"}, False, C.REJECTED),
        ("HTTP 503 service unavailable", True, C.SERVER_ERROR),
        ({"error": {"statusCode": 500}}, True, C.SERVER_ERROR),
        ("HTTP 429 too many requests", True, C.INFRASTRUCTURE),
        ("Error: connection refused", True, C.INFRASTRUCTURE),
        ("Error: request timed out", True, C.INFRASTRUCTURE),
        ("MCP error -32001: Request timed out", False, C.INFRASTRUCTURE),
        ("Error calling tool: Connection refused", True, C.INFRASTRUCTURE),
        ({"error": {"message": "connection refused"}}, False, C.INFRASTRUCTURE),
        ("<tool_use_error>Permission denied</tool_use_error>", True, C.PROTECTIVE_REJECTION),
        ("Error rate: 0.1; timeout rate: 0.2", False, C.ACCEPTED_WITH_DATA),
        ("Permission denied: outside allowed paths", True, C.PROTECTIVE_REJECTION),
        ({"status_code": 403, "error": "forbidden"}, False, C.PROTECTIVE_REJECTION),
        ([], False, C.ACCEPTED_EMPTY),
        ({"data": [], "status": "success"}, False, C.ACCEPTED_EMPTY),
        ([{"type": "text", "text": '{"rows":[]}'}], False, C.ACCEPTED_EMPTY),
        ("No results found.", False, C.ACCEPTED_EMPTY),
        ({"rows": [{"status_code": 500, "error_count": 429}]}, False, C.ACCEPTED_WITH_DATA),
        ("The log message says connection failed.", False, C.ACCEPTED_WITH_DATA),
        # Only the start of a successful result can report its failure: further down are docs
        # or log lines, as in Dash0's knowledge-base results.
        (
            "## Handling timeouts\nError: upstream timeout after 30s\nRetry.",
            False,
            C.ACCEPTED_WITH_DATA,
        ),
        ("checkout logs\nrequest failed for order 42", False, C.ACCEPTED_WITH_DATA),
        ("0", False, C.ACCEPTED_WITH_DATA),
    ],
)
def test_classifies_errors_without_penalizing_empty_data_or_observed_error_logs(
    result: JsonValue,
    is_error: bool,
    expected: C,
) -> None:
    evidence = CallEvidence("mcp__probe__query", {}, result, result_text(result), is_error=is_error)
    assert classify_call(evidence).outcome == expected


def test_generic_classification_precedes_vendor_overrides_and_discovery() -> None:
    seen: list[C] = []

    def hook(evidence: CallEvidence, generic: Classification) -> Classification:
        seen.append(generic.outcome)
        return replace(generic, discovery=evidence.name.endswith("list_fields"))

    evidence = CallEvidence("mcp__probe__list_fields", {}, "field", "field")
    decision = classify_call(evidence, hook)
    assert seen == [C.ACCEPTED_WITH_DATA]
    assert decision.discovery
    assert classify_call(replace(evidence, name="ToolSearch")).discovery


def test_ambiguous_text_is_exposed_for_later_review_without_a_model_call() -> None:
    text = "service reported an error yesterday"
    decision = classify_call(CallEvidence("query", {}, text, text))
    assert decision.outcome == C.ACCEPTED_WITH_DATA
    assert decision.ambiguous


# Claude Code 2.1.330 appends a deferred tool's whole input schema to a call that failed.
SCHEMA = (
    "\n\nThis tool's input schema was not in your prompt when you called it. The input schema is: "
)
# Sentry's answer to a query with attributes it doesn't have, 2026-11-22.
SENTRY_INPUT_ERROR = (
    "**Input Error**\n\nIt looks like there was a problem with the input you provided.\n\n"
    "Search validation failed:\nValidation Result: invalid\nValidated Query:\n"
    "- INVALID query — Unknown attribute\n  - INVALID level — Unknown attribute\n\n\n"
    "You may be able to resolve the issue by addressing the concern and trying again."
    + SCHEMA
    + '{"type":"object","properties":{"query":{"description":"Put environment and release '
    'filters here. Regex filters are unquoted RE2: `message://timeout \\\\d+ms//`.",'
    '"type":"string"}}}'
)
# ClickStack's answer to a call without a required argument, the same day.
CLICKSTACK_INVALID_ARGUMENTS = (
    "MCP error -32602: Invalid arguments for tool clickstack_event_patterns: Required at sourceId"
    + SCHEMA
    + '{"type":"object","properties":{"where":{"description":"BODY TEXT: write the term or '
    'phrase without a field name, e.g. timeout or \\"connection refused\\".","type":"string"}}}'
)
# And its summary of a batch whose two queries named the wrong connection.
CLICKSTACK_BATCH: JsonValue = {
    "summary": {"total": 2, "ok": 0, "error": 2, "timeout": 0},
    "results": [{"error": 'connectionId "a" does not match the connection of source "b"'}],
}


@pytest.mark.parametrize(
    "result",
    [
        SENTRY_INPUT_ERROR,
        CLICKSTACK_INVALID_ARGUMENTS,
        CLICKSTACK_BATCH,
        # The summary as the client hands it over: the schema after it, or in its error wrapper.
        json.dumps(CLICKSTACK_BATCH) + SCHEMA + '{"type":"object"}',
        f"<tool_use_error>{json.dumps(CLICKSTACK_BATCH)}</tool_use_error>",
        {"error": {"message": {"timeout": 0, "detail": "sourceId is required"}}},
    ],
)
def test_a_call_the_agent_got_wrong_is_not_a_transport_failure_for_what_its_result_quotes(
    result: JsonValue,
) -> None:
    evidence = CallEvidence("mcp__probe__search", {}, result, result_text(result), is_error=True)
    assert classify_call(evidence).outcome == C.REJECTED


@pytest.mark.parametrize(
    "text",
    [
        'MCP server "dash0" tool "sql" timed out after 60s',
        "Burst rate limit exceeded. Please slow down.",
        "**Configuration Error**\n\nThere appears to be a configuration issue with your setup.\n\n"
        "Unable to connect to https://sentry.io/api/0/projects/org/project/ - Connection timed "
        "out. Check network connectivity.",
        # What the tool reports still counts when the client appends the schema after it.
        "Error: request timed out" + SCHEMA + '{"type":"object"}',
    ],
)
def test_a_transport_failure_the_tool_reports_stays_infrastructure(text: str) -> None:
    evidence = CallEvidence("mcp__probe__search", {}, text, text, is_error=True)
    assert classify_call(evidence).outcome == C.INFRASTRUCTURE
