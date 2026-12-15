from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import psutil

from ..config import CxConnection, Variant
from ..contracts import RenderedQuestion, SessionRecord
from .classification import VendorHook
from .command import (
    CREDENTIALS,
    PUBLIC_ENVIRONMENT,
    REQUIRED_FLAGS,
    AuthenticationUnavailable,
    HarnessError,
    PreparedSession,
    prepare_session,
)
from .normalizer import SessionContext, normalize_transcript, parse_stream


@dataclass(frozen=True)
class ProcessResult:
    stdout: str
    stderr: str
    returncode: int
    stop_reason: str | None
    signals: tuple[str, ...]


@dataclass(frozen=True)
class SessionRun:
    record: SessionRecord
    stream_json: str
    result_files: dict[str, str] = field(default_factory=dict)


def _alive(process: psutil.Process) -> bool:
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def execute_owned(
    command: tuple[str, ...],
    *,
    cwd: Path,
    environment: dict[str, str],
    stdin: str = "",
    wall_clock_seconds: float = 30,
    interrupt_grace_seconds: float = 10,
    terminate_grace_seconds: float = 5,
) -> ProcessResult:
    if os.name != "posix":
        raise HarnessError("the session supervisor currently requires POSIX signals")
    tracked: dict[int, psutil.Process] = {}
    sent: list[str] = []
    stop: str | None = None
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    owner = psutil.Process(process.pid)
    tracked[owner.pid] = owner

    def discover() -> None:
        for parent in list(tracked.values()):
            if _alive(parent):
                with contextlib.suppress(psutil.NoSuchProcess):
                    for child in parent.children(recursive=True):
                        tracked[child.pid] = child

    def wait_until(deadline: float, prompt: str | None = None) -> bool:
        while True:
            discover()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return process.poll() is not None
            try:
                process.communicate(
                    input=prompt.encode() if prompt is not None else None,
                    timeout=min(0.05, remaining),
                )
                return True
            except subprocess.TimeoutExpired:
                prompt = None
                # Inherited pipes must not let a leftover child delay parent-exit cleanup.
                if process.poll() is not None:
                    return True

    try:
        finished = wait_until(time.monotonic() + wall_clock_seconds, stdin)
        if not finished:
            stop = "wall_clock"
            sent.append("SIGINT")
            with contextlib.suppress(ProcessLookupError):
                process.send_signal(signal.SIGINT)
            wait_until(time.monotonic() + interrupt_grace_seconds)
    finally:
        for candidate in psutil.process_iter():
            with contextlib.suppress(ProcessLookupError, PermissionError, psutil.NoSuchProcess):
                if os.getpgid(candidate.pid) == process.pid:
                    tracked[candidate.pid] = candidate
        discover()
        survivors = [child for child in tracked.values() if _alive(child)]
        if survivors:
            sent.append("SIGTERM")
            # The process group catches unobserved children; identities catch detached children.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)
            for child in survivors:
                with contextlib.suppress(psutil.NoSuchProcess):
                    child.terminate()
            deadline = time.monotonic() + terminate_grace_seconds
            while any(_alive(child) for child in survivors) and time.monotonic() < deadline:
                time.sleep(0.02)
            survivors = [child for child in survivors if _alive(child)]
            if survivors:
                sent.append("SIGKILL")
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                for child in survivors:
                    with contextlib.suppress(psutil.NoSuchProcess):
                        child.kill()
        process.wait(timeout=5)
        deadline = time.monotonic() + 5
        while any(_alive(child) for child in tracked.values()) and time.monotonic() < deadline:
            time.sleep(0.02)
        if any(_alive(child) for child in tracked.values()):
            raise HarnessError("owned child process survived cleanup")
    stdout, stderr = process.communicate(timeout=5)
    return ProcessResult(
        stdout.decode("utf-8", errors="replace"),
        stderr.decode("utf-8", errors="replace"),
        process.returncode,
        stop,
        tuple(sent),
    )


def verify_client(variant: Variant, prepared: PreparedSession) -> str:
    for argument in ("--version", "--help"):
        result = execute_owned(
            (str(variant.client.binary_path), argument),
            cwd=prepared.cwd,
            environment=prepared.environment,
        )
        if result.returncode or result.stop_reason:
            raise HarnessError(f"Claude Code {argument} failed")
        if argument == "--version":
            version = result.stdout.strip().removesuffix(" (Claude Code)")
            if version != variant.client.version:
                raise HarnessError(f"Claude Code version {version!r} differs from pinned version")
        else:
            missing = [
                flag
                for flag in REQUIRED_FLAGS
                if not re.search(rf"(?<![\w-]){re.escape(flag)}(?=[\s,])", result.stdout)
            ]
            if variant.excluded_tools and "--disallowedTools" not in result.stdout:
                missing.append("--disallowedTools")
            if missing:
                raise HarnessError(f"pinned Claude Code lacks required flags: {', '.join(missing)}")
            if "dontAsk" not in result.stdout or "stream-json" not in result.stdout:
                raise HarnessError("pinned client lacks dontAsk or stream-json")
    return version


def session_prompt(question: RenderedQuestion, now: datetime, *, cx_cli: bool = False) -> str:
    if now.tzinfo is None:
        raise HarnessError("prompt time must include a UTC offset")
    source = "cx CLI" if cx_cli else "available MCP server"
    return (
        f"Current time (UTC): {now.astimezone(UTC).isoformat().replace('+00:00', 'Z')}\n\n"
        f"{question.text}\n\n"
        f"Answer the question with supporting evidence from the {source}. "
        "Nobody can answer follow-up questions; use the information provided and state "
        "any uncertainty."
    )


def session_parent() -> Path:
    """Where every session directory is made: the system temporary directory, whatever work root
    the caller names. The client sends the model its working directory, and it saves oversized
    tool results in a folder named after that directory, so a parent named after a run, a vendor
    or this benchmark would tell the model what it is part of."""

    def in_repository(path: Path) -> bool:
        for parent in (path, *path.parents):
            marker = parent / ".git"
            if marker.exists() or marker.is_symlink():
                return True
            if (parent / "HEAD").is_file() and (parent / "objects").is_dir():
                return True
        return False

    parent = Path(tempfile.gettempdir()).resolve()
    if in_repository(parent):
        raise HarnessError(
            "session temporary directory must be outside Git repositories; set TMPDIR"
        )
    return parent


@contextlib.contextmanager
def saved_tool_results(config_dir: Path) -> Iterator[dict[str, str]]:
    """The client's saved oversized tool results, copied while the session runs. Claude Code
    2.1.323 and later delete them when a `--no-session-persistence` session ends, so a read after
    the client exits finds nothing and the record would hold only the note that names the file."""
    files: dict[str, str] = {}
    seen: dict[str, tuple[int, int]] = {}
    done = threading.Event()

    def copy() -> None:
        for path in config_dir.glob("projects/*/*/tool-results/*"):
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                stamp = (stat.st_size, stat.st_mtime_ns)
                if seen.get(str(path)) != stamp:
                    files[str(path)] = path.read_text(encoding="utf-8", errors="replace")
                    seen[str(path)] = stamp
            except OSError:
                # Removed between the listing and the read; the copy already taken stands.
                continue

    def watch() -> None:
        while not done.wait(0.2):
            copy()

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield files
    finally:
        done.set()
        watcher.join()
        # Earlier clients leave the files in place, and a short session can end between polls.
        copy()


def run_session(
    variant: Variant,
    question: RenderedQuestion,
    *,
    run_id: str,
    # Accepted so existing callers keep working. It no longer places the session: see
    # `session_parent`.
    work_root: Path | None = None,
    session_id: str | None = None,
    hook: VendorHook | None = None,
    source_environment: dict[str, str] | None = None,
    before_launch: Callable[[datetime], None] | None = None,
) -> SessionRun:
    """`before_launch` gets the moment the prompt states, just before the client starts; if it
    raises, no client is started (a live question's attempt that would start late)."""
    session_id = session_id or str(uuid.uuid4())
    if variant.harness and isinstance(variant.harness.connection, CxConnection):
        from ..vendors import cx_cli

        cx_cli.verify_binary(variant.harness.connection.binary)
        cx_cli.verify_credential_file(variant.harness.connection.credential)
    with tempfile.TemporaryDirectory(prefix="session-", dir=session_parent()) as directory:
        cwd = Path(directory)
        prepared = prepare_session(variant, cwd, session_id, source_environment=source_environment)
        verify_client(variant, prepared)
        if not any(prepared.environment.get(name) for name in CREDENTIALS):
            raise AuthenticationUnavailable(
                "set ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN; the keychain is not read"
            )
        options = variant.harness
        assert options is not None
        is_cli = isinstance(options.connection, CxConnection)
        started = datetime.now(UTC)
        if before_launch is not None:
            before_launch(started)
        with saved_tool_results(prepared.config_dir) as saved:
            result = execute_owned(
                prepared.command,
                cwd=prepared.cwd,
                environment=prepared.environment,
                stdin=session_prompt(question, started, cx_cli=is_cli),
                wall_clock_seconds=options.wall_clock_seconds,
                interrupt_grace_seconds=options.interrupt_grace_seconds,
                terminate_grace_seconds=options.terminate_grace_seconds,
            )
        ended = datetime.now(UTC)
        stream, stderr = result.stdout, result.stderr
        secrets = [
            value for name, value in prepared.environment.items() if name not in PUBLIC_ENVIRONMENT
        ]
        for secret in secrets:
            stream, stderr = (
                stream.replace(secret, "[REDACTED]"),
                stderr.replace(secret, "[REDACTED]"),
            )
        files = {}
        for path, content in saved.items():
            for secret in secrets:
                content = content.replace(secret, "[REDACTED]")
            files[path] = content
        events = parse_stream(stream, interrupted=result.stop_reason is not None)
        record = normalize_transcript(
            events,
            SessionContext(
                id=session_id,
                run_id=run_id,
                question=question,
                variant=variant,
                started_at=started,
                ended_at=ended,
                stop_reason=result.stop_reason,
                exit_code=result.returncode,
                command_line=prepared.command,
                stderr=stderr,
            ),
            hook=hook,
            result_files=files,
        )
        return SessionRun(record, stream, files)
