import email.message
import io
import json
import urllib.request
import urllib.response
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from observability_mcp_bench.alerts import AlertRule, load_alert_rules
from observability_mcp_bench.config import Client, HarnessSettings, URLBuild, Variant
from observability_mcp_bench.contracts import CallClassification
from observability_mcp_bench.harness import claude_code
from observability_mcp_bench.harness.classification import (
    SCHEMA_NOTE,
    CallEvidence,
    classify_call,
)
from observability_mcp_bench.harness.command import HarnessError, mcp_config, minimal_environment
from observability_mcp_bench.vendors import sentry

ROOT = Path(__file__).parents[1]
RULES = load_alert_rules(ROOT / "environment/alerts.yaml")
START = datetime(2026, 11, 4, 9, 24, tzinfo=UTC)
END = datetime(2026, 11, 4, 9, 26, tzinfo=UTC)
MINUTE = int(START.timestamp())


def test_sessions_run_the_pinned_server_with_only_the_read_skill_and_a_token_variable() -> None:
    binary = sentry.pinned_binary(Path("/opt/omb"))
    assert binary == Path("/opt/omb/0.50.0/node_modules/.bin/sentry-mcp")
    connection = sentry.connection(binary, "example-org")
    # `env` runs the server with its own reporting to Sentry switched off.
    assert connection.command == Path("/usr/bin/env")
    assert connection.args == [
        "SENTRY_CLI_NO_TELEMETRY=1",
        str(binary),
        "--skills=inspect",
        "--org=example-org",
    ]
    assert {k: v.variable for k, v in connection.env.items()} == {
        "SENTRY_AUTH_TOKEN": "SENTRY_MCP_TOKEN"
    }
    with pytest.raises(ValueError):
        sentry.connection(binary, "example org; rm")
    # A run pins its project, so other projects' data stays out of searches.
    pinned = sentry.connection(binary, "example-org", "demo-project")
    assert pinned.args[-1] == "--project=demo-project"
    # The two tools `inspect` lists that aren't read-only are kept from the agent.
    assert {"onboarding_status_update", "submit_feedback_to_sentry_team"} <= set(
        sentry.EXCLUDED_TOOLS
    )


def test_parity_counts_spans_and_logs_per_minute_without_extrapolation() -> None:
    sent: list[str] = []

    def request(method: str, path: str, body: Any) -> Any:
        sent.append(path)
        values = [
            {"timestamp": MINUTE * 1000, "value": 794, "incomplete": False},
            {"timestamp": (MINUTE + 60) * 1000, "value": 0, "incomplete": False},
        ]
        return {"timeSeries": [{"yAxis": "count()", "values": values}]}

    run = sentry.parity_runner(request, "example-org", "42")
    assert run(sentry.PARITY.spans(START, END)) == [{"minute": MINUTE, "rows": 794}]
    run(sentry.PARITY.logs(START, END))
    spans, logs = (parse_qs(urlsplit(path).query) for path in sent)
    assert urlsplit(sent[0]).path == "/api/0/organizations/example-org/events-timeseries/"
    assert spans["dataset"] == ["spans"] and logs["dataset"] == ["logs"]
    assert spans["start"] == ["2026-11-04T09:24:00"] and spans["end"] == ["2026-11-04T09:26:00"]
    assert spans["interval"] == ["1m"] and spans["project"] == ["42"]
    assert spans["disableAggregateExtrapolation"] == ["1"]
    with pytest.raises(ValueError, match="no OTLP metrics"):
        sentry.PARITY.metric("container.memory.working_set", START, END)


def test_monitors_count_error_server_spans_and_their_p95_with_no_alert_linked() -> None:
    window = RULES.evaluation.window_seconds
    payloads = {
        rule.id: sentry.rule_payload(rule, window)
        for rule in RULES.rules
        if isinstance(rule, AlertRule)
    }
    errors = payloads["checkout-error-rate"]["dataSources"][0]
    latency = payloads["product-catalog-latency"]["dataSources"][0]
    assert errors["query"] == "resource.service.name:checkout span.kind:server span.status:error"
    assert errors["aggregate"] == "count(span.duration)" and errors["timeWindow"] == 300
    assert errors["environment"] is None  # Sentry requires the key; null is every environment
    assert latency["aggregate"] == "p95(span.duration)"
    assert "span.status" not in latency["query"]
    threshold = payloads["product-catalog-latency"]["conditionGroup"]["conditions"][0]
    assert threshold == {"type": "gt", "comparison": 1000, "conditionResult": 75}
    assert all(p["workflowIds"] == [] for p in payloads.values())  # nothing is notified


def test_create_refuses_existing_names_and_delete_removes_only_ours() -> None:
    # Sentry gets no monitor for a rule on a metric, so one named like it is someone else's.
    monitors = [
        {"id": "7", "name": "Checkout error rate high"},
        {"id": "8", "name": "Accounting backlog high"},
    ]
    calls: list[tuple[str, str]] = []

    def request(method: str, path: str, body: Any) -> Any:
        calls.append((method, path))
        if method == "GET":
            return list(monitors)
        if method == "DELETE":
            monitors[:] = [m for m in monitors if f"/detectors/{m['id']}/" not in path]
        return {"id": "9"}

    alerts = sentry.SentryAlerts(request, "example-org", "42")
    with pytest.raises(RuntimeError, match="Checkout error rate high"):
        alerts.create(RULES)
    assert alerts.delete(RULES) == ["7"]
    assert ("DELETE", "/api/0/organizations/example-org/detectors/7/") in calls
    assert [m["id"] for m in monitors] == ["8"]
    created = alerts.create(RULES)
    # Sentry takes no metrics, so the rules on a metric get no monitor.
    assert set(created) == {"checkout-error-rate", "product-catalog-latency", "cart-error-rate"}
    posts = [path for method, path in calls if method == "POST"]
    assert posts == ["/api/0/organizations/example-org/projects/42/detectors/"] * 3


# Sentry's answer to a search with an `OR` it can't rewrite, 2026-11-22, shortened.
OR_INPUT_ERROR = (
    "**Input Error**\n\nIt looks like there was a problem with the input you provided.\n\n"
    "Could not rewrite OR into Sentry search syntax.\n\n"
    "Patterns that cannot be rewritten:\n  - Free-text terms without a key (error OR timeout)\n"
    "  - Different keys (level:error OR assigned:me)\n\n"
    "Sentry query: is:unresolved checkout OR payment\n\n"
    "You may be able to resolve the issue by addressing the concern and trying again."
)


def sentry_call(text: str) -> CallEvidence:
    return CallEvidence("mcp__sentry__search_issues", {}, text, text, is_error=True)


def test_an_input_error_is_the_agents_call_rejected_whatever_its_examples_quote() -> None:
    # Without the hook the example's `timeout` reads as a transport failure.
    assert classify_call(sentry_call(OR_INPUT_ERROR)).outcome == CallClassification.INFRASTRUCTURE
    for text in (
        OR_INPUT_ERROR,
        f"<tool_use_error>{OR_INPUT_ERROR}</tool_use_error>",
        # The server echoes the query, so the agent's own words can name a rate limit.
        OR_INPUT_ERROR.replace("is:unresolved checkout OR payment", '429 OR "rate limit"'),
    ):
        found = classify_call(sentry_call(text), sentry.classify)
        assert found.outcome == CallClassification.REJECTED


@pytest.mark.parametrize(
    "text",
    [
        # The server couldn't reach Sentry: not the agent's input.
        "**Configuration Error**\n\nThere appears to be a configuration issue with your setup."
        "\n\nUnable to connect to https://sentry.io/api/0/projects/org/project/ - Connection "
        "timed out. Check network connectivity.",
        # A rate limit has its own heading.
        "**Rate Limited**\n\nThe Sentry API is rate limiting these requests. Short waits are "
        "already retried automatically.\n\nRetry in 3 seconds; do not repeat the request before "
        "then. Make fewer requests in parallel.",
        "Error: request timed out",
    ],
)
def test_a_transport_failure_sentry_reports_stays_infrastructure(text: str) -> None:
    found = classify_call(sentry_call(text), sentry.classify)
    assert found.outcome == CallClassification.INFRASTRUCTURE


def hosted_variant() -> Variant:
    connection = sentry.hosted_connection("example-org", "demo-project")
    return Variant(
        id="hosted",
        vendor="sentry",
        server=URLBuild(kind="url", url=connection.url),
        client=Client(binary_path=claude_code.pinned_binary(), version=claude_code.VERSION),
        model="claude-haiku-5-5",
        effort="medium",
        excluded_tools=list(sentry.HOSTED_EXCLUDED_TOOLS),
        harness=HarnessSettings(cost_cap_usd=1.5, connection=connection),
    )


def test_hosted_sessions_send_the_read_only_token_as_a_sentry_bearer_header(tmp_path: Path) -> None:
    variant = hosted_variant()
    # The client's config holds the variable's name; only the session's environment its value.
    assert mcp_config(variant) == {
        "mcpServers": {
            "sentry": {
                "type": "http",
                "timeout": 60000,
                "url": "https://mcp.sentry.dev/mcp/example-org/demo-project?skills=inspect",
                "headers": {"Authorization": "Sentry-Bearer ${SENTRY_MCP_TOKEN}"},
            }
        }
    }
    source = {
        "CLAUDE_CODE_OAUTH_TOKEN": "a-claude-token",
        "SENTRY_MCP_TOKEN": "the-read-only-token",
        "SENTRY_API_TOKEN": "the-setup-token",
        "SENTRY_AUTH_TOKEN": "another-token",
        "SENTRY_AUTH_HEADER": "sentry sentry_key=a-dsn-key",
        "OPENAI_API_KEY": "an-openai-key",
    }
    given = minimal_environment(variant, tmp_path, source)
    assert given["SENTRY_MCP_TOKEN"] == "the-read-only-token"
    assert given["CLAUDE_CODE_OAUTH_TOKEN"] == "a-claude-token"
    leaked = {"the-setup-token", "another-token", "sentry sentry_key=a-dsn-key", "an-openai-key"}
    assert not leaked & set(given.values())
    with pytest.raises(HarnessError, match="SENTRY_MCP_TOKEN"):
        minimal_environment(variant, tmp_path, {"CLAUDE_CODE_OAUTH_TOKEN": "a-claude-token"})
    with pytest.raises(ValueError):
        sentry.hosted_url("example-org", "otel/../other")


class Reply:
    """One answer of the fake hosted server: a status, a body and its headers."""

    def __init__(
        self,
        body: str,
        kind: str = "application/json",
        session: str = "",
        code: int = 200,
        location: str = "",
    ) -> None:
        self.headers = email.message.Message()
        self.headers["Content-Type"] = kind
        if session:
            self.headers["Mcp-Session-Id"] = session
        if location:
            self.headers["Location"] = location
        self.body, self.code = body.encode(), code


class Response(urllib.response.addinfourl):
    """A response as urllib's error processor reads it: with the status line's reason."""

    msg: str


class FakeNetwork(urllib.request.BaseHandler):
    """Stands in for HTTPS ahead of urllib's own handler: each method's replies in turn. The
    rest of urllib's handlers run as they do on the network (errors, redirects)."""

    handler_order = 100

    def __init__(self, replies: dict[str, list[Reply]]) -> None:
        self.replies = replies
        self.sent: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def https_open(self, call: urllib.request.Request) -> Response:
        assert isinstance(call.data, bytes)
        message = json.loads(call.data)
        self.sent.append((call.full_url, message, dict(call.header_items())))
        reply = self.replies[message["method"]].pop(0)
        response = Response(io.BytesIO(reply.body), reply.headers, call.full_url, reply.code)
        response.msg = "OK" if reply.code < 300 else "refused"
        return response


def answer(ident: int, result: Any) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": ident, "result": result})


SERVER = {"serverInfo": {"name": "Sentry MCP", "version": "0.42.0"}, "instructions": "Use it."}
URL = "https://mcp.sentry.dev/mcp/example-org/demo-project"


def test_the_mcp_client_initializes_once_and_carries_the_servers_session() -> None:
    tools = {"tools": [{"name": "whoami"}]}
    sse = "event: message\ndata: " + json.dumps(
        {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}
    )
    sse += "\n\nevent: message\ndata: " + answer(3, {"content": [{"type": "text", "text": "ok"}]})
    network = FakeNetwork(
        {
            "initialize": [Reply(answer(1, SERVER), session="abc")],
            "notifications/initialized": [Reply("", code=202)],
            "tools/list": [Reply(answer(2, tools))],
            "tools/call": [Reply(sse + "\n\n", kind="text/event-stream")],
        }
    )
    call = sentry.mcp_client(URL, "a-token", handlers=[network])
    assert call("initialize") == SERVER
    assert call("tools/list") == tools
    # An event stream's answer is the one with the request's ID, whatever comes before it.
    assert call("tools/call", {"name": "whoami", "arguments": {}}) == {
        "content": [{"type": "text", "text": "ok"}]
    }
    sent = [(m, h) for _, m, h in network.sent]
    assert [m["method"] for m, _ in sent] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/call",
    ]
    # urllib capitalizes header names as it stores them.
    assert all(h["Authorization"] == "Sentry-Bearer a-token" for _, h in sent)
    assert all("urllib" not in h["User-agent"].lower() for _, h in sent)
    assert "Mcp-session-id" not in sent[0][1]
    assert all(h["Mcp-session-id"] == "abc" for _, h in sent[1:])
    assert "id" not in sent[1][0] and len({m["id"] for m, _ in sent if "id" in m}) == 3


def test_the_mcp_client_raises_on_a_rate_limit_an_error_or_a_missing_answer() -> None:
    error = json.dumps({"jsonrpc": "2.0", "id": 5, "error": {"code": -32602, "message": "bad"}})
    stream = "event: message\ndata: " + answer(99, {}) + "\n\n"
    network = FakeNetwork(
        {
            "initialize": [
                Reply("Rate limit exceeded", kind="text/plain", code=429),
                Reply(answer(2, SERVER), session="new"),
            ],
            "notifications/initialized": [Reply("", code=202)],
            "tools/list": [
                Reply("Rate limit exceeded", kind="text/plain", code=429),
                Reply(error),
                Reply(stream, kind="text/event-stream"),
                Reply("internal", kind="text/plain", code=500),
            ],
        }
    )
    call = sentry.mcp_client(URL, "a-token", handlers=[network])
    with pytest.raises(sentry.RateLimited, match="Rate limit exceeded"):
        call("tools/list")
    # The initialize that was refused is asked again before anything else.
    with pytest.raises(sentry.RateLimited):
        call("tools/list")
    assert [m["method"] for _, m, _ in network.sent] == [
        "initialize",
        "initialize",
        "notifications/initialized",
        "tools/list",
    ]
    with pytest.raises(RuntimeError, match="bad"):
        call("tools/list")
    with pytest.raises(RuntimeError, match="no answer"):
        call("tools/list")
    with pytest.raises(RuntimeError, match="500") as raised:
        call("tools/list")
    assert not isinstance(raised.value, sentry.RateLimited)


def test_the_mcp_client_follows_no_redirect_and_never_shows_the_token() -> None:
    token = "sntryu_the-sessions-token"
    network = FakeNetwork(
        {
            "initialize": [
                Reply("", code=302, location="https://elsewhere.example/mcp"),
                Reply(f"bad credentials: Sentry-Bearer {token}", kind="text/plain", code=401),
                Reply(answer(3, SERVER), session="s"),
            ],
            "notifications/initialized": [Reply("", code=202)],
            "tools/list": [
                Reply(json.dumps({"jsonrpc": "2.0", "id": 4, "error": {"message": token}}))
            ],
        }
    )
    call = sentry.mcp_client(URL, token, handlers=[network])
    with pytest.raises(RuntimeError, match="returned 302"):
        call("initialize")
    # The redirect wasn't followed: nothing was sent anywhere but the server's own URL.
    assert {url for url, _, _ in network.sent} == {URL}
    for _ in range(2):
        with pytest.raises(RuntimeError) as raised:
            call("tools/list")
        assert token not in str(raised.value) and "[REDACTED]" in str(raised.value)
    # Redacted before the message is cut: a token across the cut leaves no part of itself.
    for padding in range(560, 600, 7):
        network = FakeNetwork(
            {"initialize": [Reply("x" * padding + token, kind="text/plain", code=401)]}
        )
        with pytest.raises(RuntimeError) as raised:
            sentry.mcp_client(URL, token, handlers=[network])("initialize")
        assert token[:8] not in str(raised.value)


def tool_call(text: str, *, error: bool = True) -> dict[str, Any]:
    """A record's tool call as the harness writes it, classified by the harness itself."""
    evidence = CallEvidence("mcp__sentry__search_traces", {}, text, text, is_error=error)
    found = classify_call(evidence, sentry.classify)
    return {
        "name": evidence.name,
        "raw_result_text": text,
        "is_error": error,
        "classification": found.outcome.value,
        "status_code": found.status_code,
    }


# The hosted server's refusal as the client reports it is unknown until a session meets one;
# these are its HTTP status, its body, and the old server's heading for Sentry's API limiting it.
LIMITED = {
    "status": tool_call("HTTP 429 Too Many Requests"),
    "body": tool_call("Error POSTing to endpoint: Rate limit exceeded"),
    "heading": tool_call(
        "**Rate Limited**\n\nThe Sentry API is rate limiting these requests. Retry in 3 seconds."
    ),
    # Inside an envelope the shared classifier reads as the agent's call rejected.
    "envelope": tool_call('{"error": {"code": "bad_request", "message": "Too Many Requests"}}'),
    "status line": tool_call("MCP error -32603: Error POSTing to endpoint (HTTP 429)"),
}
CLEAN = tool_call('{"results": [{"values": {"count()": 12}}]}', error=False)
# The agent's own query that only quotes a limit: the call was rejected, not rate limited.
QUOTED = tool_call(
    OR_INPUT_ERROR.replace("is:unresolved checkout OR payment", '"Rate limit exceeded" OR 429')
)
# A trace ID and log lines can say anything; only a failed call counts.
TRACE = tool_call("Error: trace 429a0c4290b2 not found")
LOG_LINES = tool_call(
    '{"results": [{"message": "upstream: Rate limit exceeded (HTTP 429)"}]}', error=False
)


def test_rate_limited_counts_failed_calls_a_rate_limit_refused_whatever_their_label() -> None:
    assert LIMITED["status"]["status_code"] == 429
    assert LIMITED["envelope"]["classification"] == "rejected"
    assert QUOTED["classification"] == "rejected"
    assert sentry.rate_limited([*LIMITED.values(), CLEAN, QUOTED, TRACE, LOG_LINES]) == 5
    timeout = tool_call("Error: request timed out")
    assert timeout["classification"] == "infrastructure"
    assert sentry.rate_limited([CLEAN, QUOTED, timeout, TRACE, LOG_LINES]) == 0
    # The tool schema the client appends to a failed call of a deferred tool isn't the error.
    appended = tool_call(
        "Error: unknown field\n" + SCHEMA_NOTE + ' {"description": "on Too Many Requests, wait"}'
    )
    assert sentry.rate_limited([appended]) == 0
    # A log search's lines from the load generator's flood: a successful result, which the shared
    # classifier reads as HTTP 429 from its line start. Never a refused call.
    flood = tool_call("12 log lines\nHTTP 429 Too Many Requests from frontend-proxy", error=False)
    assert flood["status_code"] == 429
    assert sentry.rate_limited([flood]) == 0
    # The client's own tool-error envelope is failure evidence even without the error flag.
    wrapped = tool_call("<tool_use_error>HTTP 429 Too Many Requests</tool_use_error>", error=False)
    assert sentry.rate_limited([wrapped]) == 1


def test_the_429_pass_asks_again_once_only_non_live_sessions_a_limit_cut_into(
    tmp_path: Path,
) -> None:
    sessions = tmp_path / "sessions"

    def record(name: str, question: str, *calls: dict[str, Any], whole: bool = True) -> None:
        path = sessions / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_suffix(".json").write_text(
            json.dumps({"question_id": question, "tool_calls": list(calls)})
        )
        if whole:
            path.with_suffix(".stream.jsonl").write_text("{}\n")

    record("haiku/q-status-1", "q-status", CLEAN, LIMITED["status"])
    record("haiku/q-body-2", "q-body", LIMITED["body"], LIMITED["body"])
    record("sonnet/q-heading-1", "q-heading", LIMITED["heading"])
    record("sonnet/q-clean-1", "q-clean", CLEAN, QUOTED, LOG_LINES)
    record("sonnet/live-q-1", "live-q", LIMITED["status"])
    record("sonnet/q-writing-1", "q-writing", LIMITED["body"], whole=False)
    record("haiku/q-again-3", "q-again", LIMITED["body"])
    (sessions / "haiku/q-status-1.grade.json").write_text("{}")
    found = sentry.rate_limited_sessions(sessions, {"live-q"}, {"haiku/q-again-3"})
    assert found == [("haiku/q-body-2", 2), ("haiku/q-status-1", 1), ("sonnet/q-heading-1", 1)]
    # Without the ledger, the session asked again would be asked once more.
    assert ("haiku/q-again-3", 1) in sentry.rate_limited_sessions(sessions, {"live-q"})
