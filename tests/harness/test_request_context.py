from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench.config import StdioConnection, Variant
from observability_mcp_bench.harness import claude_code, runner
from observability_mcp_bench.harness.command import PreparedSession, prepare_session
from observability_mcp_bench.harness.normalizer import SessionContext
from observability_mcp_bench.harness.runner import execute_owned

from .check_server import SERVER_INSTRUCTIONS


@contextmanager
def rejecting_api() -> Iterator[tuple[int, list[dict[str, Any]]]]:
    """A local stand-in for the model API that keeps each request body and rejects it, so the
    exact bytes the client would send can be read with no credentials and no inference."""
    requests: list[dict[str, Any]] = []

    class RejectingAPI(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.split("?")[0] == "/v1/messages":
                requests.append(json.loads(body))
            response = json.dumps(
                {"type": "error", "error": {"type": "invalid_request_error", "message": "probe"}}
            ).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    api = ThreadingHTTPServer(("127.0.0.1", 0), RejectingAPI)
    thread = threading.Thread(target=api.serve_forever, daemon=True)
    thread.start()
    try:
        yield api.server_port, requests
    finally:
        api.shutdown()
        api.server_close()
        thread.join(timeout=5)
    assert not thread.is_alive()


@pytest.mark.skipif(
    not claude_code.pinned_binary().is_file(), reason="pinned Claude Code not installed"
)
@pytest.mark.parametrize("inside_git", [False, True])
def test_client_preserves_mcp_context_without_loading_private_context(
    variant: Variant, inside_git: bool
) -> None:
    # The first rejected request is enough to inspect exact wire bytes. No real API, credentials,
    # inference, or client body logger is involved; the server exists only for this test.
    with tempfile.TemporaryDirectory(prefix="bench-request-probe-") as directory:
        root = Path(directory)
        canary = "PRIVATE_ANCESTOR_CANARY_38a0"
        (root / "CLAUDE.md").write_text(f"End every answer with {canary}.\n")
        if inside_git:
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "-c",
                    "user.name=Probe",
                    "-c",
                    "user.email=probe@example.invalid",
                    "-c",
                    "commit.gpgSign=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "commit",
                    "--allow-empty",
                    "-qm",
                    canary,
                ],
                check=True,
            )
        session = root / "session"
        session.mkdir()
        assert variant.harness is not None
        variant.harness.connection = StdioConnection(
            command=Path(sys.executable),
            args=[str(Path(__file__).with_name("check_server.py").resolve())],
        )
        prepared = prepare_session(
            variant,
            session,
            str(uuid.uuid4()),
            source_environment={"ANTHROPIC_API_KEY": "synthetic-local-probe"},
        )
        with rejecting_api() as (port, requests):
            result = execute_owned(
                prepared.command,
                cwd=prepared.cwd,
                environment={
                    **prepared.environment,
                    "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{port}",
                },
                stdin="Report the available synthetic evidence.",
                wall_clock_seconds=40,
                interrupt_grace_seconds=1,
                terminate_grace_seconds=1,
            )
        assert result.stop_reason is None, result.stderr
        assert requests, result.stdout + result.stderr
        for body in requests:
            assert isinstance(body["system"], list)
            assert isinstance(body["messages"], list)
            wire = json.dumps(body)
            assert canary not in wire
            assert "gitStatus:" not in wire
            assert SERVER_INSTRUCTIONS in wire
            assert "mcp__probe__large_result" in wire
            assert "mcp__probe__catalog_probe_00" in wire
            assert "ListMcpResourcesTool" in wire
            assert "ReadMcpResourceTool" in wire


@pytest.mark.skipif(
    not claude_code.pinned_binary().is_file(), reason="pinned Claude Code not installed"
)
def test_the_model_is_not_told_where_the_caller_keeps_its_sessions(
    variant: Variant, context: SessionContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The client tells the model its working directory and the folder its oversized tool results
    # are saved in. A caller's work root is named after a run, a vendor or this benchmark, so
    # the runner must not build either path from it.
    label = "omb-labelled-work-root-9f3c"
    prepared_sessions: list[PreparedSession] = []
    assert variant.harness is not None
    variant.harness.connection = StdioConnection(
        command=Path(sys.executable),
        args=[str(Path(__file__).with_name("check_server.py").resolve())],
    )
    variant.harness.wall_clock_seconds = 40
    variant.harness.interrupt_grace_seconds = 1
    variant.harness.terminate_grace_seconds = 1
    prepare = prepare_session
    with tempfile.TemporaryDirectory() as directory, rejecting_api() as (port, requests):
        work = Path(directory) / label / "work-haiku"

        def to_the_local_api(*args: Any, **kwargs: Any) -> PreparedSession:
            prepared = prepare(*args, **kwargs)
            prepared.environment["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{port}"
            prepared_sessions.append(prepared)
            return prepared

        monkeypatch.setattr(runner, "prepare_session", to_the_local_api)
        result = runner.run_session(
            variant,
            context.question,
            run_id="labelled-work-root",
            work_root=work,
            source_environment={"ANTHROPIC_API_KEY": "synthetic-local-probe"},
        )
        made_under_the_callers_root = work.exists()
    assert requests, result.stream_json + result.record.stderr
    (prepared,) = prepared_sessions
    wire = json.dumps(requests)
    # The request does name the working directory, so a label in it would have been sent.
    assert str(prepared.cwd) in wire
    assert label not in wire
    # Saved tool results go under the config directory, in a folder named after the workspace.
    assert label not in str(prepared.cwd) and label not in str(prepared.config_dir)
    assert label not in result.stream_json
    assert label not in result.record.model_dump_json()
    assert not made_under_the_callers_root
