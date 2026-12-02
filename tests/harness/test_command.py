import json
import os
import uuid
from pathlib import Path

import pytest

from observability_mcp_bench.config import (
    EnvironmentHeader,
    HTTPConnection,
    StdioConnection,
    Variant,
)
from observability_mcp_bench.harness import claude_code
from observability_mcp_bench.harness.command import (
    HarnessError,
    mcp_config,
    prepare_session,
)
from observability_mcp_bench.harness.runner import verify_client


def test_mcp_config_and_environment_keep_secret_values_out_of_files_and_proxy_state(
    variant: Variant,
    tmp_path: Path,
) -> None:
    assert variant.harness is not None
    variant.harness.connection = HTTPConnection(
        url="https://example.invalid/mcp",
        headers={
            "Authorization": EnvironmentHeader(variable="BENCH_VENDOR_TOKEN", prefix="Bearer ")
        },
    )
    prepared = prepare_session(
        variant,
        tmp_path,
        str(uuid.uuid4()),
        source_environment={
            "ANTHROPIC_API_KEY": "synthetic-api-secret",
            "BENCH_VENDOR_TOKEN": "synthetic-vendor-secret",
            "ANTHROPIC_BASE_URL": "http://proxy.invalid",
            "HTTPS_PROXY": "http://proxy.invalid",
            "ENABLE_TOOL_SEARCH": "false",
            "NODE_OPTIONS": "--require=untrusted",
            "CLAUDE_CODE_OAUTH_TOKEN": "synthetic-oauth-secret",
        },
    )
    assert prepared.command[0] == str(variant.client.binary_path)
    assert prepared.environment["ANTHROPIC_API_KEY"] == "synthetic-api-secret"
    assert prepared.environment["BENCH_VENDOR_TOKEN"] == "synthetic-vendor-secret"
    assert "ANTHROPIC_BASE_URL" not in prepared.environment
    assert (
        "HTTPS_PROXY" not in prepared.environment
        and "ENABLE_TOOL_SEARCH" not in prepared.environment
    )
    assert "NODE_OPTIONS" not in prepared.environment
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in prepared.environment
    config = json.loads((tmp_path / "mcp.json").read_text())
    assert config["mcpServers"]["probe"]["headers"] == {
        "Authorization": "Bearer ${BENCH_VENDOR_TOKEN}",
    }
    assert "synthetic-api-secret" not in repr(prepared)
    assert all("synthetic-vendor-secret" not in p.read_text() for p in tmp_path.glob("*.json"))
    assert prepared.environment["CLAUDE_CONFIG_DIR"] == str(tmp_path / ".claude")


@pytest.mark.parametrize(
    "variable",
    [
        "ANTHROPIC_BASE_URL",
        "GIT_DIR",
        "GIT_CONFIG_COUNT",
        "XDG_CONFIG_HOME",
        "SYSTEM_REMINDER_MEMORY_CONTEXT",
    ],
)
def test_vendor_headers_cannot_override_client_or_isolation_configuration(
    variant: Variant, tmp_path: Path, variable: str
) -> None:
    assert variant.harness is not None
    variant.harness.connection = HTTPConnection(
        url="https://example.invalid/mcp",
        headers={"Authorization": EnvironmentHeader(variable=variable)},
    )
    with pytest.raises(HarnessError, match="vendor-specific"):
        prepare_session(variant, tmp_path, str(uuid.uuid4()), source_environment={})


def test_fixed_client_rejects_additional_flags_that_can_weaken_isolation(
    variant: Variant,
    tmp_path: Path,
) -> None:
    variant.client.flags = ["--dangerously-skip-permissions"]
    with pytest.raises(HarnessError, match="cannot override"):
        prepare_session(variant, tmp_path, str(uuid.uuid4()))


def test_http_urls_cannot_embed_credentials(variant: Variant) -> None:
    assert variant.harness is not None
    connection = HTTPConnection(url="https://example.invalid/mcp")
    connection.url = "https://user:synthetic-secret@example.invalid/mcp"
    variant.harness.connection = connection
    with pytest.raises(HarnessError, match="must not contain"):
        mcp_config(variant)


def test_http_connection_retains_nonsecret_server_configuration_in_the_url(
    variant: Variant,
) -> None:
    assert variant.harness is not None
    variant.harness.connection = HTTPConnection(url="https://example.invalid/mcp?toolsets=metrics")
    config = mcp_config(variant)
    assert config["mcpServers"] == {
        "probe": {
            "type": "http",
            "timeout": 60000,
            "url": "https://example.invalid/mcp?toolsets=metrics",
            "headers": {},
        },
    }


@pytest.mark.skipif(
    not claude_code.pinned_binary().is_file(),
    reason="pinned Claude Code not installed; run observability-mcp-bench install-claude-code",
)
def test_installed_cli_matches_the_pin_and_advertises_every_command_flag(
    variant: Variant,
    tmp_path: Path,
) -> None:
    prepared = prepare_session(variant, tmp_path, str(uuid.uuid4()), source_environment={})
    assert verify_client(variant, prepared) == claude_code.VERSION
    assert "ANTHROPIC_API_KEY" not in prepared.environment
    assert all("PROXY" not in name for name in prepared.environment)
    assert os.name == "posix"


def test_the_client_is_not_told_the_cost_cap(variant: Variant, tmp_path: Path) -> None:
    # Given the cap, the client reports the spend to the model on every turn.
    prepared = prepare_session(variant, tmp_path, str(uuid.uuid4()), source_environment={})
    assert "--max-budget-usd" not in prepared.command


def test_a_subscription_token_reaches_the_client_without_bare_or_claude_md_files(
    variant: Variant,
    tmp_path: Path,
) -> None:
    (tmp_path / "oauth").mkdir()
    prepared = prepare_session(
        variant,
        tmp_path / "oauth",
        str(uuid.uuid4()),
        source_environment={"CLAUDE_CODE_OAUTH_TOKEN": "synthetic-oauth-secret"},
    )
    # --bare never reads an OAuth token; CLAUDE.md discovery is what it turned off that matters.
    assert prepared.environment["CLAUDE_CODE_OAUTH_TOKEN"] == "synthetic-oauth-secret"
    assert "--bare" not in prepared.command
    assert prepared.environment["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1"
    variant.client.flags = ["--bare"]
    with pytest.raises(HarnessError, match="client.flags"):
        prepare_session(variant, tmp_path / "bare", str(uuid.uuid4()), source_environment={})


def test_stdio_servers_get_credentials_by_variable_name_only(
    variant: Variant, tmp_path: Path
) -> None:
    assert variant.harness is not None
    variant.harness.connection = StdioConnection(
        command=Path("/usr/bin/true"),
        args=["--read-only"],
        env={"SENTRY_ACCESS_TOKEN": EnvironmentHeader(variable="SENTRY_ACCESS_TOKEN")},
    )
    prepared = prepare_session(
        variant,
        tmp_path,
        str(uuid.uuid4()),
        source_environment={"SENTRY_ACCESS_TOKEN": "synthetic-sentry-secret"},
    )
    server = json.loads((tmp_path / "mcp.json").read_text())["mcpServers"]["probe"]
    assert server["env"] == {"SENTRY_ACCESS_TOKEN": "${SENTRY_ACCESS_TOKEN}"}
    assert prepared.environment["SENTRY_ACCESS_TOKEN"] == "synthetic-sentry-secret"
    assert all("synthetic-sentry-secret" not in p.read_text() for p in tmp_path.glob("*.json"))
    # The server's own variable names can't reach the client's or the runtime's settings.
    variant.harness.connection = StdioConnection(
        command=Path("/usr/bin/true"),
        env={"NODE_OPTIONS": EnvironmentHeader(variable="SENTRY_ACCESS_TOKEN")},
    )
    (tmp_path / "second").mkdir()
    with pytest.raises(HarnessError, match="vendor-specific"):
        prepare_session(variant, tmp_path / "second", str(uuid.uuid4()), source_environment={})


def test_an_allowlist_lets_the_client_call_only_the_named_tools(
    variant: Variant, tmp_path: Path
) -> None:
    """Without an allowlist every tool of the server may be called; with one, exactly the named
    tools, so a tool the server adds later is listed but its calls are refused."""
    from pydantic import ValidationError

    from observability_mcp_bench.config import HarnessSettings
    from observability_mcp_bench.harness.command import BUILTIN_TOOLS

    def allowed(prepared_in: Path) -> list[str]:
        prepared_in.mkdir()
        prepared = prepare_session(variant, prepared_in, str(uuid.uuid4()), source_environment={})
        command = list(prepared.command)
        return command[command.index("--allowedTools") + 1].split(",")

    tools = allowed(tmp_path / "open")
    assert tools == [*BUILTIN_TOOLS[1:], "mcp__probe__*"]
    assert variant.harness is not None
    variant.harness.allowed_tools = ["search_traces", "whoami"]
    tools = allowed(tmp_path / "listed")
    assert [t for t in tools if t.startswith("mcp__")] == [
        "mcp__probe__search_traces",
        "mcp__probe__whoami",
    ]
    assert tools[: len(BUILTIN_TOOLS) - 1] == list(BUILTIN_TOOLS[1:])
    with pytest.raises(ValidationError):
        HarnessSettings(cost_cap_usd=1, allowed_tools=["mcp__probe__*"])
