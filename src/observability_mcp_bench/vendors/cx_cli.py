"""Local Claude Code tool transport for the signed Coralogix CLI. No HTTP MCP client."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from ..contracts import CallClassification as Outcome
from ..contracts import SessionRecord
from ..harness.classification import CallEvidence, Classification, classify_call

TOOL = "mcp__coralogix__cx"
DIGEST = "214fca525765b666f5daf9eaabb779d53d8dca6e3c4ef493f1a358f4bf6b0a81"
# Reviewed leaves of the signed 0.1.38 command tree. No profile management, IAM, file
# inputs, export, writes, browser, installations, assistant calls or endpoint selection.
READS = {
    "": "logs spans schema search-fields",
    "metrics": "query query-range search get-labels",
    "datasets": "list fields field-values",
    "dataprime": "list show query",
    "docs": "search fetch",
    "alerts": "list get events event-stats",
    "alerts suppression-rules": "list get",
    "usage": "summary daily logs-count spans-count capabilities query export-status",
    "dashboards": "catalog get search query-search",
    "dashboards folders": "list",
    "cases": "get deep-links linked notifications",
    "cases events": "list get",
    "views": "list get",
    "views folders": "list get",
    "slos": "list get status",
    "infra resources": "types filters list health-history config-changes config-diff raw-data",
    "service-catalog": (
        "entity-types schema entities data entity-data insights entity-insights "
        "insight-drilldown entity-insight-drilldown"
    ),
    "profiling": "services metadata filters metrics flame-graph",
}
LEAVES = {(*k.split(), leaf) for k, v in READS.items() for leaf in v.split()}
GROUPS = {path[:n] for path in LEAVES for n in range(len(path))}
HELP = {"--help", "-h", "--version", "-V"}
LOCK = threading.Lock()
# Some versions report the status only in parentheses rather than an HTTP status line.
RATE_LIMIT = re.compile(
    r"(?:API request failed \(429\)|HTTP(?:/\d(?:\.\d)?)?\s+429\b|rate limited by the API)", re.I
)


def is_cli_session(record: SessionRecord) -> bool:
    """An unavailable or late launcher may be absent from Claude Code's first event."""
    if TOOL in record.tool_list:
        return True
    if any(name.startswith("mcp__") for name in record.tool_list):
        return False
    for flag, value in pairwise(record.command_line):
        if flag == "--allowedTools":
            return value == TOOL
    return any(call.name == TOOL for call in record.tool_calls)


def allowed(argv: list[str]) -> bool:
    """Check argv without re-tokenizing or interpreting a query as shell input."""
    path: tuple[str, ...] = ()
    output = False
    for index, token in enumerate(argv):
        if "\0" in token or token.startswith(("@", "file:", "/", "~/", "../")):
            return False
        if token.startswith("--"):
            flag = token.partition("=")[0]
            if flag in {
                "--",
                "--api-key",
                "--region",
                "--profile",
                "--label",
                "--http-timeout",
                "--yes",
                "--from-file",
                "--url",
            }:
                return False
        elif token.startswith("-") and not re.fullmatch(r"-(?:[a-zA-Z]|o=?\w+)", token):
            return False
        if token == "-p" or token.startswith("-op"):
            return False
        if output:
            if token not in ("text", "json", "toon"):
                return False
            output = False
            continue
        if token in ("-o", "--output"):
            output = True
            continue
        if token in HELP | {"--no-console-link", "--read-only"} or re.fullmatch(
            r"(?:--output=|-o=?)(?:text|json|toon)", token
        ):
            continue
        if index == 0 and token == "help":
            continue
        if path in LEAVES:
            if path == ("docs", "fetch") and (
                not re.fullmatch(r"[A-Za-z0-9_./-]+", token) or ".." in token or "//" in token
            ):
                return False
            continue
        path += (token,)
        if path not in LEAVES and path not in GROUPS:
            return False
    return path in LEAVES or path in GROUPS


def verify_binary(binary: Path) -> None:
    if not stat.S_ISREG(binary.lstat().st_mode) or not os.access(binary, os.X_OK):
        raise ValueError("cx must be an executable file")
    with binary.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise ValueError("cx executable differs from the verified Apple Silicon release")


def verify_credential_file(path: Path) -> None:
    """Check file metadata before starting the model without loading the key."""
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_IMODE(info.st_mode) != 0o600
        or not info.st_size
        or not os.access(path, os.R_OK)
    ):
        raise ValueError("cx requires a readable, nonempty, mode-0600 credential file")


def read_key(path: Path) -> str:
    verify_credential_file(path)
    key = path.read_text().strip()
    if not key or any(ch.isspace() for ch in key):
        raise ValueError("invalid cx credential")
    return key


def execute(binary: Path, key: str, argv: list[str], timeout: float = 50) -> dict[str, Any]:
    if not allowed(argv):
        return {"launcher_error": "Command denied by the execution policy."}
    # Diagnostics call execute directly. Check the executable on every credentialed launch.
    verify_binary(binary)
    # No shell, inherited config, parent environment, stdin, working files or persistent home.
    with tempfile.TemporaryDirectory(prefix="command-") as home:
        env = {
            "HOME": home,
            "TMPDIR": home,
            "LANG": "en_US.UTF-8",
            "CX_REGION": "eu2",
            "CX_API_KEY": key,
        }
        try:
            proc = subprocess.run(
                [str(binary), "--read-only", *argv],
                cwd=home,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"launcher_error": "cx timed out"}
        except OSError:
            return {"launcher_error": "cx could not start"}
    if key.encode() in proc.stdout or key.encode() in proc.stderr:
        return {"launcher_error": "Credential exposure prevented."}
    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout.decode(),
        "stderr": proc.stderr.decode(),
    }


def serve(binary: Path, credential: Path, journal: Path) -> None:
    from mcp.server import MCPServer

    verify_binary(binary)
    key = read_key(credential)
    server: MCPServer[None] = MCPServer("cx", version="0.1.38")

    @server.tool()
    def cx(argv: list[str]) -> str:
        """Run cx with the supplied argument list, excluding the executable name."""
        started = datetime.now(UTC).isoformat()
        result = execute(binary, key, argv)
        event = {
            "started_at": started,
            "ended_at": datetime.now(UTC).isoformat(),
            "argv": argv,
            "result": result,
        }
        with LOCK, journal.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False).replace(key, "[REDACTED]") + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        return json.dumps(result, ensure_ascii=False)

    server.run(transport="stdio")


def command_result(text: str) -> dict[str, Any] | None:
    """Decode the SDK's structured string output, including saved oversized results."""
    try:
        payload = json.loads(text)
        if isinstance(payload, list) and len(payload) == 1:
            payload = json.loads(payload[0]["text"])
        if isinstance(payload, dict) and payload.keys() == {"result"}:
            payload = json.loads(payload["result"])
    except (ValueError, KeyError, TypeError):
        return None
    return payload if isinstance(payload, dict) else None


RETRY_AFTER = re.compile(
    r"retry[ -]after[: ]+([0-9]+(?:\.[0-9]+)?)\s*(milliseconds?|ms|seconds?|s|minutes?|m)?",
    re.I,
)


def post_run_gap(record: SessionRecord) -> float:
    """Minimum seconds between serial cx sessions. Never delay individual commands."""
    gap = 5.0
    for call in record.tool_calls:
        if call.name != TOOL:
            continue
        result = command_result(call.raw_result_text or "")
        if not result or not result.get("exit_code"):
            continue
        error = result.get("stderr", "")
        if not RATE_LIMIT.search(error):
            continue
        gap = max(gap, 60.0)
        if match := RETRY_AFTER.search(error):
            unit = (match[2] or "s").lower()
            seconds = float(match[1])
            if unit == "ms" or unit.startswith("milli"):
                seconds /= 1000
            elif unit.startswith("m"):
                seconds *= 60
            gap = max(gap, seconds)
    return gap


def command_counts(records: Iterable[SessionRecord]) -> dict[str, tuple[int, int]]:
    """Nonzero and total cx exits by question, including discovery and excluding outages."""
    counts: dict[str, tuple[int, int]] = {}
    for record in records:
        failed, total = counts.get(record.question_id, (0, 0))
        for call in record.tool_calls:
            if call.name != TOOL or call.classification == Outcome.INFRASTRUCTURE:
                continue
            result = command_result(call.raw_result_text or "")
            if not result or "exit_code" not in result:
                continue  # No native execution, e.g. a launcher denial.
            nonzero = result["exit_code"] != 0
            if nonzero and RATE_LIMIT.search(result["stderr"]):
                continue
            failed += int(nonzero)
            total += 1
        counts[record.question_id] = failed, total
    return counts


def classify(evidence: CallEvidence, generic: Classification) -> Classification | None:
    """Use CLI status for failure and infrastructure adjudication only."""
    if evidence.name != TOOL or evidence.missing_result:
        return None
    payload = command_result(evidence.text)
    if payload is None:
        return None
    if "launcher_error" in payload:
        denied = payload["launcher_error"] == "Command denied by the execution policy."
        return Classification(
            Outcome.PROTECTIVE_REJECTION if denied else Outcome.INFRASTRUCTURE,
            str(payload["launcher_error"]),
        )
    if "exit_code" not in payload:
        return None
    argv = evidence.arguments.get("argv")
    discovery = isinstance(argv, list) and any(
        isinstance(a, str) and a in HELP | {"help", "schema"} for a in argv
    )
    if payload["exit_code"] == 0:
        return Classification(
            Outcome.ACCEPTED_WITH_DATA if payload["stdout"].strip() else Outcome.ACCEPTED_EMPTY,
            "cx exited successfully",
            discovery=discovery,
        )
    failure = classify_call(replace(evidence, text=payload["stderr"], is_error=True))
    if failure.outcome != Outcome.INFRASTRUCTURE and RATE_LIMIT.search(payload["stderr"]):
        return Classification(
            Outcome.INFRASTRUCTURE, "cx rate limit", discovery=discovery, status_code=429
        )
    return replace(
        failure, reason=f"cx exit {payload['exit_code']}: {failure.reason}", discovery=discovery
    )


if __name__ == "__main__":
    os.umask(0o077)
    serve(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
