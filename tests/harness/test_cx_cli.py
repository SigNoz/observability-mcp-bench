import hashlib
import json
import sys
import uuid
from pathlib import Path

import pytest

from observability_mcp_bench.cli import HOOKS
from observability_mcp_bench.config import CxConnection
from observability_mcp_bench.contracts import CallClassification
from observability_mcp_bench.harness import (
    CallEvidence,
    SessionContext,
    classify_call,
    prepare_session,
    run_session,
)
from observability_mcp_bench.harness.command import HarnessError
from observability_mcp_bench.harness.runner import session_prompt
from observability_mcp_bench.vendors import cx_cli as cli


@pytest.mark.parametrize(
    "line",
    [
        "olly ask prompt",
        "iam roles list",
        "profiles list",
        "init",
        "skills install",
        "cleanup",
        "alerts delete id",
        "alerts --output json enable id",
        "views folders create",
        "service-catalog insight-types archive",
        "usage query --from-file=private",
        "usage query --from-file -",
        "logs -pprod",
        "logs -p other",
        "logs --profile=other",
        "spans -hpother",
        "metrics query --api-key key",
        "logs --region=us1",
        "--label=prod logs",
        "docs fetch https://example.invalid",
        "docs fetch ../key",
        "docs fetch %2f..",
        "dataprime query @secret",
        "logs -- --api-key",
        "sh -c true",
    ],
)
def test_disallowed_commands_never_start(line: str) -> None:
    assert cli.execute(Path("/missing"), "fake", line.split()) == {
        "launcher_error": "Command denied by the execution policy."
    }


@pytest.mark.parametrize(
    "argv",
    [
        ["--help"],
        ["schema"],
        ["help", "alerts"],
        ["dataprime", "query", "--help"],
        ["--output", "json", "metrics", "query", "count(metric)"],
        ["alerts", "events", "--start", "now-5m", "--end", "now"],
        ["usage", "query", "--query", "{}"],
        ["docs", "fetch", "path/to/doc.md"],
        ["logs", "filter $d.message ~ 'hello' | limit 1", "-ojson"],
    ],
)
def test_native_discovery_and_query_paths(argv: list[str]) -> None:
    assert cli.allowed(argv)


def test_exec_preserves_argv_exit_and_both_streams_without_shell_or_parent_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "parent-token")
    exe = tmp_path / "fixture"
    exe.write_text(f"""#!{sys.executable}
import os, sys
assert "CLAUDE_CODE_OAUTH_TOKEN" not in os.environ
assert os.environ["CX_REGION"] == "eu2"
assert os.getcwd() == os.path.realpath(os.environ["HOME"])
assert sys.stdin.read() == ""
print("|".join(sys.argv[1:]))
print("native error", file=sys.stderr)
sys.exit(2)
""")
    exe.chmod(0o700)
    arg = f"$(touch {tmp_path}/file); $HOME | limit 1"
    monkeypatch.setattr(cli, "DIGEST", hashlib.sha256(exe.read_bytes()).hexdigest())
    result = cli.execute(exe, "private-credential", ["logs", arg])
    assert result == {
        "exit_code": 2,
        "stdout": f"--read-only|logs|{arg}\n",
        "stderr": "native error\n",
    }
    assert not (tmp_path / "file").exists()
    exe.write_text(f"#!{sys.executable}\nraise AssertionError('must not run')")
    with pytest.raises(ValueError, match="differs"):
        cli.execute(exe, "private-credential", ["logs", arg])


def test_timeout_and_secret_protection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = tmp_path / "fixture"
    exe.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(20)")
    exe.chmod(0o700)
    monkeypatch.setattr(cli, "DIGEST", hashlib.sha256(exe.read_bytes()).hexdigest())
    assert cli.execute(exe, "secret", ["logs"], timeout=0.1) == {"launcher_error": "cx timed out"}
    exe.write_text(f'#!{sys.executable}\nimport os\nprint(os.environ["CX_API_KEY"])')
    monkeypatch.setattr(cli, "DIGEST", hashlib.sha256(exe.read_bytes()).hexdigest())
    assert cli.execute(exe, "private-credential", ["logs"]) == {
        "launcher_error": "Credential exposure prevented."
    }


def test_cli_files_checked_before_starting_client(
    context: SessionContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    variant = context.variant
    variant.vendor = "coralogix"
    assert variant.harness
    binary, key = tmp_path / "cx", tmp_path / "key"
    variant.harness.connection = CxConnection(
        type="cx", binary=binary, credential=key, region="eu2"
    )
    variant.harness.allowed_tools = ["cx"]
    monkeypatch.setattr(
        "observability_mcp_bench.harness.runner.verify_client",
        lambda *_: pytest.fail("client ran before checking CLI files"),
    )
    binary.write_bytes(b"fixture")
    binary.chmod(0o700)
    with pytest.raises(ValueError, match="differs"):
        run_session(variant, context.question, run_id="check")
    monkeypatch.setattr(cli, "DIGEST", hashlib.sha256(binary.read_bytes()).hexdigest())
    with pytest.raises(FileNotFoundError):
        run_session(variant, context.question, run_id="check")
    key.write_text("fixture")
    key.chmod(0o644)
    with pytest.raises(ValueError, match="0600"):
        run_session(variant, context.question, run_id="check")
    key.chmod(0o600)
    assert cli.read_key(key) == "fixture"


def test_only_the_local_tool_and_restricted_read(context: SessionContext, tmp_path: Path) -> None:
    v = context.variant
    v.vendor = "coralogix"
    assert v.harness
    v.harness.connection = CxConnection(
        type="cx", binary=tmp_path / "cx", credential=tmp_path / "secret", region="eu2"
    )
    v.harness.allowed_tools = ["cx"]
    session = prepare_session(
        v,
        tmp_path,
        str(uuid.uuid4()),
        source_environment={
            "CLAUDE_CODE_OAUTH_TOKEN": "oauth",
            "CORALOGIX_READ_KEY": "secret-value",
            "CX_API_KEY": "wrong-key",
            "CORALOGIX_SEND_KEY": "ingest",
        },
    )
    args = session.command
    assert args[args.index("--tools") + 1] == "Read"
    assert args[args.index("--allowedTools") + 1] == cli.TOOL
    assert set(session.environment.values()).isdisjoint({"secret-value", "wrong-key", "ingest"})
    assert session.environment["CLAUDE_CODE_OAUTH_TOKEN"] == "oauth"
    assert session.environment["ENABLE_TOOL_SEARCH"] == "false"
    config = json.loads((tmp_path / "mcp.json").read_text())["mcpServers"]
    assert list(config) == ["coralogix"] and config["coralogix"]["type"] == "stdio"
    assert "url" not in config["coralogix"]
    normal = session_prompt(context.question, context.started_at)
    assert session_prompt(context.question, context.started_at, cx_cli=True) == normal.replace(
        "available MCP server", "cx CLI"
    )
    v.harness.allowed_tools = None
    (tmp_path / "another").mkdir()
    with pytest.raises(HarnessError):
        prepare_session(v, tmp_path / "another", str(uuid.uuid4()))


@pytest.mark.parametrize(
    ("exit_code", "err", "expected"),
    [
        (0, "documentation: timeout", CallClassification.ACCEPTED_WITH_DATA),
        (2, "invalid syntax", CallClassification.REJECTED),
        (1, "connection refused", CallClassification.INFRASTRUCTURE),
        (1, "HTTP 429", CallClassification.INFRASTRUCTURE),
        (1, "API request failed (429)", CallClassification.INFRASTRUCTURE),
        (1, "error from server: HTTP/2 429", CallClassification.INFRASTRUCTURE),
        (2, "unexpected argument 429", CallClassification.REJECTED),
    ],
)
def test_cli_status_from_native_result(
    exit_code: int, err: str, expected: CallClassification
) -> None:
    result = json.dumps({"exit_code": exit_code, "stdout": "text", "stderr": err})
    evidence = CallEvidence(cli.TOOL, {"argv": ["logs"]}, result, result)
    assert classify_call(evidence, cli.classify).outcome == expected
    # Both run-session and relabel-sessions look up the vendor by its shared name.
    assert classify_call(evidence, HOOKS["coralogix"]).outcome == expected


@pytest.mark.parametrize("structured", [True, False])
def test_nested_result_matches_original_exit_and_streams(structured: bool) -> None:
    original = {"exit_code": 2, "stdout": "", "stderr": "invalid syntax\n"}
    encoded = json.dumps({"result": json.dumps(original)})
    if not structured:
        encoded = json.dumps([{"type": "text", "text": encoded}])
    assert cli.command_result(encoded) == original
    evidence = CallEvidence(cli.TOOL, {"argv": ["logs", "bad"]}, encoded, encoded)
    assert classify_call(evidence, cli.classify).outcome == CallClassification.REJECTED
    assert cli.command_result("invalid") is None
