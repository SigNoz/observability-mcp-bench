"""Sentry as a benchmark vendor: its MCP server (run locally, or Sentry's hosted one), monitors
for the benchmark's alert rules, and the per-minute counts the parity check compares with our copy.

Sentry takes OTLP traces and logs but not metrics, and drops span events. A local server runs the
pinned `@sentry/mcp-server` over stdio with only the `inspect` skill and no LLM key, so its search
tools pass the agent's Sentry query syntax through instead of translating questions with Sentry's
model; the org's "Hide AI features" setting also keeps Seer from translating them. The server
picks a model by itself if `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or `OPENROUTER_API_KEY` is in
its environment, so sessions authenticate Claude Code with `CLAUDE_CODE_OAUTH_TOKEN` and leave
all three unset. Sentry's hosted server (`hosted_connection`) runs its own model for searches
written in plain English, and limits requests per Sentry user."""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Collection, Sequence
from datetime import UTC, datetime
from http.client import HTTPMessage
from pathlib import Path
from typing import IO, Any

from pydantic import JsonValue

from ..alerts import AlertRule, AlertRules
from ..config import EnvironmentHeader, HTTPConnection, StdioConnection
from ..contracts import CallClassification
from ..harness.classification import SCHEMA_NOTE, CallEvidence, Classification
from ..parity import Queries

PACKAGE = "@sentry/mcp-server"
# npm's `latest` on 2026-11-21. Since 0.42.0 the package has become the Sentry CLI's `sentry mcp`
# server in one file. It lists every tool of the granted skills by name (`search_sentry_tools`
# and `execute_sentry_tool` are gone), takes `--org` and `--project` and its token as
# `SENTRY_AUTH_TOKEN`, keeps a database and a cache of API reads under the home directory, and
# reports each command to Sentry's own project unless told not to.
VERSION = "0.50.0"
# Access to issues, events, traces, logs, releases and monitors. `seer` (Sentry's AI debugger),
# `triage` and `project-management` write or hand the question to Sentry's model.
SKILLS = ("inspect",)
# The first two are listed under `inspect` and aren't read-only: one reports to Sentry's
# onboarding page, the other sends feedback to the server's maintainers. The rest are every
# other tool of 0.50.0 that isn't read-only; `inspect` doesn't grant them, so they only guard
# the catalog.
EXCLUDED_TOOLS = (
    "onboarding_status_update",
    "submit_feedback_to_sentry_team",
    "add_issue_note",
    "add_team_to_project",
    "analyze_issue_with_seer",
    "create_alert_rule",
    "create_dsn",
    "create_metric_monitor",
    "create_monitor",
    "create_team",
    "create_uptime_monitor",
    "delete_alert_rule",
    "delete_metric_monitor",
    "delete_monitor_environment",
    "delete_uptime_monitor",
    "link_issue",
    "remove_team_from_project",
    "unlink_issue",
    "update_alert_rule",
    "update_dsn",
    "update_issue",
    "update_metric_monitor",
    "update_project",
    "update_uptime_monitor",
)
# The run config's variable for the session's read-only token, set as the server's own.
TOKEN_VARIABLE = "SENTRY_MCP_TOKEN"
# Set in the server's own process. By default 0.50.0 sends a trace of every command, tagged with
# the org, the project, the user's ID and the calling agent, to a project of Sentry's.
SERVER_SETTINGS = {"SENTRY_CLI_NO_TELEMETRY": "1"}
# A session's environment holds only credentials, by variable name, and the runner redacts each
# value from the transcript, so a setting of "1" can't travel that way: `env` sets it instead.
ENV = Path("/usr/bin/env")
API_URL = "https://sentry.io"
ROOT = Path.home() / ".local" / "share" / "observability-mcp-bench" / "sentry-mcp"

Request = Callable[[str, str, Any], Any]
Runner = Callable[[str], list[dict[str, JsonValue]]]
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def valid_slug(slug: str) -> str:
    if not _SLUG.fullmatch(slug):
        raise ValueError(f"{slug!r} is not a Sentry organization slug")
    return slug


# How the server starts a result when the call's own input was at fault. A rate limit has a heading
# of its own, `**Rate Limited**`.
_INPUT_ERROR = re.compile(r"\s*(?:<tool_use_error>)?\s*\*\*Input Error\*\*", re.I)


def classify(evidence: CallEvidence, generic: Classification) -> Classification | None:
    """The classification hook for Sentry's tools. The server heads a result `**Input Error**`
    when the call's input was at fault, then explains with examples of its search syntax and the
    query it was given. Its explanation of an `OR` it couldn't rewrite lists `(error OR timeout)`,
    and on 2026-11-22 eleven such calls were read as transport failures, which leaves a session
    out of the pass rate. An input error is the agent's call rejected, whatever its text quotes."""
    if generic.outcome != CallClassification.INFRASTRUCTURE or not _INPUT_ERROR.match(
        evidence.text
    ):
        return None
    return Classification(
        CallClassification.REJECTED,
        "Sentry input error",
        discovery=generic.discovery,
        error_code=generic.error_code,
        status_code=generic.status_code,
    )


def pinned_binary(root: Path = ROOT) -> Path:
    return root / VERSION / "node_modules" / ".bin" / "sentry-mcp"


def install(root: Path = ROOT) -> Path:
    """Install the pinned server with npm into its own directory, without install scripts;
    reuses an existing install of the same version."""
    binary = pinned_binary(root)
    if not binary.is_file():
        target = root / VERSION
        target.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "npm",
                "install",
                "--prefix",
                str(target),
                "--no-audit",
                "--no-fund",
                "--ignore-scripts",
                "--save-exact",
                f"{PACKAGE}@{VERSION}",
            ],
            check=True,
            capture_output=True,
            timeout=900,
        )
    manifest = json.loads((root / VERSION / "node_modules" / PACKAGE / "package.json").read_text())
    if manifest["version"] != VERSION:
        raise RuntimeError(f"installed {PACKAGE} is {manifest['version']}, not {VERSION}")
    return binary


def connection(binary: Path, organization: str, project: str | None = None) -> StdioConnection:
    """The session's MCP server: the pinned binary run through `env` with `SERVER_SETTINGS`, the
    `inspect` skill, one organization and, given its slug, one project. Without a project,
    searches span every project in the org, so other projects' data shows in their results."""
    args = [
        *(f"{name}={value}" for name, value in SERVER_SETTINGS.items()),
        str(binary),
        f"--skills={','.join(SKILLS)}",
        f"--org={valid_slug(organization)}",
    ]
    if project is not None:
        args.append(f"--project={valid_slug(project)}")
    return StdioConnection(
        command=ENV,
        args=args,
        env={"SENTRY_AUTH_TOKEN": EnvironmentHeader(variable=TOKEN_VARIABLE)},
    )


# Sentry's hosted MCP server. A Sentry user token in `Authorization: Sentry-Bearer <token>` skips
# its OAuth; the URL fixes the organization and project, and `skills` the tools it lists. With a
# token of only read scopes, Sentry's API itself refuses any write a tool might attempt.
HOSTED_URL = "https://mcp.sentry.dev/mcp"
# Listed under `inspect` and not read-only: one writes the org's onboarding status, the other
# sends feedback to Sentry's own project.
HOSTED_EXCLUDED_TOOLS = ("onboarding_status_update", "submit_feedback_to_sentry_team")
# The hosted server allows 60 authenticated /mcp requests a minute per Sentry user, every session
# with the same token sharing them; over that it answers HTTP 429 "Rate limit exceeded", without a
# Retry-After. A result headed `**Rate Limited**` is Sentry's API limiting the server's own call.
# Never a bare `429`: trace and span IDs hold it.
_RATE_LIMITED = re.compile(
    r"\bHTTP(?:/\d(?:\.\d)?)?\s+429\b|\btoo many requests\b|\brate limit exceeded\b"
    r"|\*\*Rate Limited\*\*",
    re.I,
)


def hosted_url(organization: str, project: str) -> str:
    return (
        f"{HOSTED_URL}/{valid_slug(organization)}/{valid_slug(project)}?skills={','.join(SKILLS)}"
    )


def hosted_connection(organization: str, project: str) -> HTTPConnection:
    """The session's MCP server: Sentry's hosted one, scoped to one organization and project with
    only the `inspect` skill, authenticated with the session's read-only user token."""
    header = EnvironmentHeader(variable=TOKEN_VARIABLE, prefix="Sentry-Bearer ")
    return HTTPConnection(url=hosted_url(organization, project), headers={"Authorization": header})


class RateLimited(RuntimeError):
    """The hosted MCP server answered HTTP 429."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect: the request carries the token, which goes nowhere else."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        raise urllib.error.HTTPError(req.full_url, code, f"redirect refused: {msg}", headers, fp)


def mcp_client(
    url: str,
    token: str,
    timeout: float = 120,
    *,
    handlers: Sequence[urllib.request.BaseHandler] = (),
) -> Callable[..., Any]:
    """JSON-RPC calls to the hosted MCP server over streamable HTTP: `call(method, params=None)`
    returns the call's `result`. The first call initializes, again after a failed attempt, and
    later calls carry the session the server names. An error answer, an event stream without the
    answer, a redirect or another HTTP error raises; HTTP 429 raises `RateLimited`. No message
    holds the token. `handlers` go to the opener (a test's stand-in for the network)."""
    state: dict[str, Any] = {"id": 0, "session": None, "server": None, "ready": False}
    opener = urllib.request.build_opener(_NoRedirect, *handlers)

    def redact(text: str, limit: int = 600) -> str:
        """The token out first, then the cut: a cut never leaves part of it."""
        return (text.replace(token, "[REDACTED]") if token else text)[:limit]

    def post(message: dict[str, Any]) -> Any:
        headers = {
            "Authorization": f"Sentry-Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            # Cloudflare refuses urllib's own User-Agent (error 1010) at mcp.sentry.dev.
            "User-Agent": "mcp-check/1",
        }
        if state["session"]:
            headers["Mcp-Session-Id"] = state["session"]
        call = urllib.request.Request(url, data=json.dumps(message).encode(), headers=headers)
        try:
            with opener.open(call, timeout=timeout) as response:
                state["session"] = response.headers.get("Mcp-Session-Id") or state["session"]
                kind = response.headers.get_content_type()
                text = response.read().decode()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace") if exc.fp else exc.reason
            error = RateLimited if exc.code == 429 else RuntimeError
            raise error(redact(f"{message.get('method')} returned {exc.code}: {detail}")) from None
        except (OSError, ValueError) as exc:
            raise RuntimeError(redact(f"{message.get('method')}: {exc}")) from None
        if "id" not in message:
            return None
        if kind == "text/event-stream":
            answers = [
                json.loads(line[5:])
                for line in text.splitlines()
                if line.startswith("data:") and line[5:].strip()
            ]
            found = [a for a in answers if isinstance(a, dict) and a.get("id") == message["id"]]
            if not found:
                raise RuntimeError(f"{message['method']}: no answer in the event stream")
            answer = found[0]
        else:
            answer = json.loads(text)
        if "error" in answer:
            raise RuntimeError(redact(f"{message['method']}: {json.dumps(answer['error'])}"))
        return answer.get("result")

    def send(method: str, params: Any = None, *, notify: bool = False) -> Any:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if not notify:
            state["id"] += 1
            message["id"] = state["id"]
        if params is not None:
            message["params"] = params
        return post(message)

    def call(method: str, params: Any = None) -> Any:
        if not state["ready"]:
            # A new session each attempt: one whose initialize failed is never used.
            state["session"] = None
            init = {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "mcp-check", "version": "1"},
            }
            state["server"] = send("initialize", init)
            send("notifications/initialized", notify=True)
            state["ready"] = True
        if method == "initialize":
            return state["server"]
        return send(method, params)

    return call


def _refused_by_limit(call: dict[str, Any]) -> bool:
    text = str(call.get("raw_result_text") or "").split(SCHEMA_NOTE, 1)[0]
    raw = call.get("raw_result")
    # Evidence of its own that the call failed: a successful result (a log search's lines, say)
    # can hold any of these words, and the shared classifier reads `HTTP 429` at a line's start
    # as the call's status.
    failed = (
        call.get("is_error")
        or call.get("protocol_error")
        or (isinstance(raw, dict) and raw.get("isError") is True)
        or text.lstrip().lower().startswith("<tool_use_error>")
    )
    if not failed or _INPUT_ERROR.match(text):
        # An input error is the agent's own call rejected, whatever its echoed query says.
        return False
    return call.get("status_code") == 429 or _RATE_LIMITED.search(text) is not None


def rate_limited(tool_calls: list[dict[str, Any]]) -> int:
    """How many of a session's tool calls a rate limit refused: failed calls (an error result, a
    protocol error, or the client's tool-error envelope) with HTTP 429 or whose text says `HTTP
    429`, `Too Many Requests`, "Rate limit exceeded" (the hosted server) or `**Rate Limited**`
    (Sentry's API limiting the server's own call), whatever label the shared classifier gave
    them. Never a successful result (log lines can say anything), an input error that only
    echoes such words, or the tool schema the client appends to a failed call."""
    return sum(1 for c in tool_calls if _refused_by_limit(c))


def rate_limited_sessions(
    sessions: Path, skip: Collection[str] = (), asked: Collection[str] = ()
) -> list[tuple[str, int]]:
    """The sessions a rate limit cut into that are asked once more: each whole record under
    `sessions/<variant>/` with a call `rate_limited` counts, as `(<variant>/<question>-<n>,
    calls)`. Live questions (`skip`) are left, since they can only be asked during their
    incident, and so is any slot in `asked`, the ones asked again already: they stay as
    recorded."""
    found = []
    for path in sorted(sessions.glob("*/*.json")):
        # The stream is written after the record, so it marks a record that is whole.
        if path.name.endswith(".grade.json") or not path.with_suffix(".stream.jsonl").exists():
            continue
        slot = f"{path.parent.name}/{path.stem}"
        if slot in asked:
            continue
        record = json.loads(path.read_text())
        if record.get("question_id") in skip:
            continue
        calls = rate_limited(record.get("tool_calls") or [])
        if calls:
            found.append((slot, calls))
    return found


def http_request(api: str, token: str) -> Request:
    """Calls to Sentry's API with an auth token; a rate limit waits for its window, and a
    timeout or reset is retried twice."""

    def request(method: str, path: str, body: Any) -> Any:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        call = urllib.request.Request(api + path, data=data, method=method, headers=headers)
        for attempt in range(3):
            try:
                with urllib.request.urlopen(call, timeout=120) as response:
                    text = response.read().decode()
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace").replace(token, "[REDACTED]")[:800]
                if exc.code == 429 and attempt < 2:
                    time.sleep(int(exc.headers.get("Retry-After") or 10) + 1)
                    continue
                raise RuntimeError(f"{method} {path} returned {exc.code}: {detail}") from None
            except (TimeoutError, ConnectionError, urllib.error.URLError):
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))
        return json.loads(text) if text else None

    return request


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")


def _counts(dataset: str) -> Callable[[datetime, datetime], str]:
    def query(start: datetime, end: datetime) -> str:
        return json.dumps({"dataset": dataset, "start": _iso(start), "end": _iso(end)})

    return query


def _no_metrics(name: str, start: datetime, end: datetime) -> str:
    raise ValueError("Sentry takes no OTLP metrics; compare it with --parity-metric ''")


PARITY = Queries(spans=_counts("spans"), logs=_counts("logs"), metric=_no_metrics)


def parity_runner(request: Request, organization: str, project: str) -> Runner:
    """Runs the queries `PARITY` builds through the Explore timeseries API, one minute per
    bucket, with extrapolation off so `count()` counts what's stored. Sentry exposes no identity
    to count distinct items, so a retried span or log shows only as more rows."""
    path = f"/api/0/organizations/{valid_slug(organization)}/events-timeseries/"

    def run(query: str) -> list[dict[str, JsonValue]]:
        spec = json.loads(query)
        params = urllib.parse.urlencode(
            {
                "dataset": spec["dataset"],
                "yAxis": "count()",
                "interval": "1m",
                "start": spec["start"],
                "end": spec["end"],
                "project": project,
                "disableAggregateExtrapolation": "1",
                "referrer": "omb-parity",
            }
        )
        reply = request("GET", f"{path}?{params}", None)
        counts: dict[int, int] = {}
        for series in reply.get("timeSeries") or []:
            for point in series.get("values") or []:
                if point.get("value"):
                    minute = int(point["timestamp"]) // 1000
                    counts[minute] = counts.get(minute, 0) + round(float(point["value"]))
        return [{"minute": minute, "rows": n} for minute, n in sorted(counts.items())]

    return run


def rule_query(rule: AlertRule) -> str:
    """Server spans of the rule's service; OTLP resource attributes are `resource.*` fields."""
    errors = " span.status:error" if rule.measure == "error_count" else ""
    return f"resource.service.name:{rule.service} span.kind:{rule.span_kind}{errors}"


def rule_payload(rule: AlertRule, window_seconds: int) -> dict[str, Any]:
    """A metric monitor (detector) over spans with no linked alert, so it opens issues but
    notifies no one. Monitors with windows under 30 minutes are evaluated every minute, and span
    durations are milliseconds, the rule's unit."""
    assert rule.above is not None
    aggregate = "count(span.duration)" if rule.measure == "error_count" else "p95(span.duration)"
    return {
        "name": rule.name,
        "type": "metric_issue",
        "workflowIds": [],
        "dataSources": [
            {
                "dataset": "events_analytics_platform",
                "eventTypes": ["trace_item_span"],
                "aggregate": aggregate,
                "queryType": 1,
                "timeWindow": window_seconds,
                "query": rule_query(rule),
                # Required; null watches every environment.
                "environment": None,
            }
        ],
        "config": {"detectionType": "static"},
        "conditionGroup": {
            "logicType": "any",
            "conditions": [
                {"type": "gt", "comparison": rule.above, "conditionResult": 75},
                {"type": "lte", "comparison": rule.above, "conditionResult": 0},
            ],
        },
    }


def span_rules(rules: AlertRules) -> list[AlertRule]:
    """The rules Sentry can hold: it takes no metrics, so none on a metric. Setup and teardown
    both leave a monitor named like one of those alone."""
    return [rule for rule in rules.rules if isinstance(rule, AlertRule)]


class SentryAlerts:
    def __init__(self, request: Request, organization: str, project: str) -> None:
        self.request = request
        self.org = valid_slug(organization)
        self.project = project

    def existing(self) -> list[dict[str, Any]]:
        path = f"/api/0/organizations/{self.org}/detectors/?project={self.project}&per_page=100"
        return list(self.request("GET", path, None) or [])

    def create(self, rules: AlertRules) -> dict[str, str]:
        """Create a monitor for every span rule; refuses when one of the same name exists.
        Returns their IDs."""
        names = {rule.name for rule in span_rules(rules)}
        clash = sorted(names & {d.get("name") for d in self.existing()})
        if clash:
            raise RuntimeError(f"monitors already exist: {', '.join(clash)}; delete them first")
        path = f"/api/0/organizations/{self.org}/projects/{self.project}/detectors/"
        created = {}
        for rule in span_rules(rules):
            reply = self.request("POST", path, rule_payload(rule, rules.evaluation.window_seconds))
            created[rule.id] = str(reply["id"])
        return created

    def delete(self, rules: AlertRules) -> list[str]:
        """Delete every monitor named like one of ours and confirm none is left."""
        names = {rule.name for rule in span_rules(rules)}
        ours = [d for d in self.existing() if d.get("name") in names]
        for detector in ours:
            self.request(
                "DELETE", f"/api/0/organizations/{self.org}/detectors/{detector['id']}/", None
            )
        left = sorted(d["name"] for d in self.existing() if d.get("name") in names)
        if left:
            raise RuntimeError(f"monitors still present after delete: {', '.join(left)}")
        return sorted(str(detector["id"]) for detector in ours)
