from __future__ import annotations

import json
import os
import re
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from ..config import CxConnection, HTTPConnection, MCPConnection, URLBuild, Variant

BUILTIN_TOOLS = ("Read", "ToolSearch", "ListMcpResourcesTool", "ReadMcpResourceTool")
REQUIRED_FLAGS = (
    "-p",
    "--output-format",
    "--verbose",
    "--strict-mcp-config",
    "--mcp-config",
    "--tools",
    "--allowedTools",
    "--permission-mode",
    "--permission-prompts",
    "--no-session-persistence",
    "--model",
    "--effort",
    "--settings",
    "--setting-sources",
    "--disable-slash-commands",
    "--no-chrome",
    "--session-id",
    "--add-dir",
)


# --bare reads only ANTHROPIC_API_KEY, so a subscription's OAuth token needs the client without
# it; these switch off what --bare did that the flags and session config directory don't.
ISOLATION_ENVIRONMENT = {
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "1",
    "CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_ORG_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}
# One credential reaches the client, the API key first.
CREDENTIALS = ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")
# Environment names whose values aren't secret; the runner redacts every other value.
PUBLIC_ENVIRONMENT = frozenset(
    {
        "HOME",
        "PATH",
        "LANG",
        "CLAUDE_CONFIG_DIR",
        "TMPDIR",
        "MCP_TIMEOUT",
        "MCP_TOOL_TIMEOUT",
        "ENABLE_TOOL_SEARCH",
        "XDG_CONFIG_HOME",
        "XDG_CACHE_HOME",
        "GIT_CEILING_DIRECTORIES",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_NOSYSTEM",
    }
    | set(ISOLATION_ENVIRONMENT)
)


class HarnessError(ValueError):
    pass


class AuthenticationUnavailable(HarnessError):
    pass


@dataclass(frozen=True)
class PreparedSession:
    command: tuple[str, ...]
    environment: dict[str, str] = field(repr=False)
    cwd: Path
    config_dir: Path
    mcp_config: dict[str, object]
    settings: dict[str, object]


def connection_for(variant: Variant) -> MCPConnection:
    options = variant.harness
    if options is None:
        raise HarnessError("variant.harness must specify a per-session cost cap")
    if options.connection is not None:
        return options.connection
    if isinstance(variant.server, URLBuild):
        return HTTPConnection(url=variant.server.url)
    raise HarnessError("a built server needs variant.harness.connection")


def server_name_for(variant: Variant) -> str:
    name = variant.harness.server_name if variant.harness else None
    name = name or variant.vendor
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", name):
        raise HarnessError("MCP server name must be an identifier")
    return name


def mcp_config(variant: Variant, session: Path | None = None) -> dict[str, object]:
    connection = connection_for(variant)
    assert variant.harness is not None
    server: dict[str, object] = {"type": connection.type, "timeout": variant.harness.mcp_timeout_ms}
    if isinstance(connection, CxConnection):
        if (
            session is None
            or variant.vendor != "coralogix"
            or variant.harness.server_name
            or variant.harness.allowed_tools != ["cx"]
            or variant.excluded_tools
        ):
            raise HarnessError("cx requires one local Coralogix tool and a private session")
        server.update(
            type="stdio",
            command=sys.executable,
            args=[
                "-I",
                "-m",
                "observability_mcp_bench.vendors.cx_cli",
                str(connection.binary),
                str(connection.credential),
                str(session / "commands.jsonl"),
            ],
        )
    elif isinstance(connection, HTTPConnection):
        parts = urlsplit(connection.url)
        if not parts.hostname or parts.username or parts.password or parts.fragment:
            raise HarnessError("MCP URL must not contain credentials or fragments")
        server.update(
            url=connection.url,
            headers=dict(connection.public_headers)
            | {
                key: f"{header.prefix}${{{header.variable}}}"
                for key, header in connection.headers.items()
            },
        )
    else:
        server.update(
            command=str(connection.command),
            args=connection.args,
            env={
                key: f"{value.prefix}${{{value.variable}}}" for key, value in connection.env.items()
            },
        )
    return {"mcpServers": {server_name_for(variant): server}}


def minimal_environment(variant: Variant, session: Path, source: dict[str, str]) -> dict[str, str]:
    assert variant.harness is not None
    env = {
        "HOME": str(session / "home"),
        "XDG_CONFIG_HOME": str(session / "home/.config"),
        "XDG_CACHE_HOME": str(session / "home/.cache"),
        "GIT_CEILING_DIRECTORIES": str(session),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin",
        "LANG": "en_US.UTF-8",
        "CLAUDE_CONFIG_DIR": str(session / ".claude"),
        "TMPDIR": str(session / "tmp"),
        "MCP_TIMEOUT": str(variant.harness.mcp_timeout_ms),
        "MCP_TOOL_TIMEOUT": str(variant.harness.mcp_timeout_ms),
        **ISOLATION_ENVIRONMENT,
    }
    credential = next((name for name in CREDENTIALS if source.get(name)), None)
    if credential:
        env[credential] = source[credential]
    connection = connection_for(variant)
    if isinstance(connection, CxConnection):
        # One eager tool. No deferred schema search or other client capabilities.
        env["ENABLE_TOOL_SEARCH"] = "false"
        return env
    if isinstance(connection, HTTPConnection):
        variables = [header.variable for header in connection.headers.values()]
        # A stdio server's own variables are set in its process, so their names count too.
        names = variables
    else:
        variables = [value.variable for value in connection.env.values()]
        names = [*variables, *connection.env]
    for name in names:
        if (
            name.upper().startswith(
                (
                    "ANTHROPIC_",
                    "CLAUDE_",
                    "AWS_",
                    "GOOGLE_",
                    "GCLOUD_",
                    "MCP_",
                    "MAX_MCP_",
                    "ENABLE_",
                    "DISABLE_",
                    "LD_",
                    "DYLD_",
                    "GIT_",
                    "XDG_",
                )
            )
            or name.upper() in env
            or "PROXY" in name.upper()
            or name.upper()
            in {
                "ENABLE_TOOL_SEARCH",
                "NODE_OPTIONS",
                "BUN_OPTIONS",
                "SYSTEM_REMINDER_MEMORY_CONTEXT",
            }
        ):
            raise HarnessError("MCP credentials must reference vendor-specific environment names")
    for name in variables:
        if not source.get(name):
            raise HarnessError(f"missing MCP credential environment variable {name}")
        env[name] = source[name]
    return env


def prepare_session(
    variant: Variant,
    cwd: Path,
    session_id: str,
    *,
    source_environment: dict[str, str] | None = None,
) -> PreparedSession:
    if variant.skills_enabled:
        raise HarnessError("skills are outside the fixed v1 client contract")
    if variant.client.flags:
        raise HarnessError("client.flags cannot override the fixed v1 command")
    if variant.extra_settings not in ({}, {"tool_search": True}):
        raise HarnessError("unsupported extra_settings for the fixed v1 command")
    if variant.effort not in {"low", "medium", "high", "xhigh", "max"}:
        raise HarnessError("unsupported Claude Code effort")
    try:
        uuid.UUID(session_id)
    except ValueError as exc:
        raise HarnessError("session_id must be a UUID") from exc
    connection_for(variant)
    # The client works in an empty directory. Its config directory, temp files and the session's
    # config files sit beside it, out of reach; only the config's projects folder, which holds
    # nothing but this session's oversized tool results, is added as a working directory.
    # (2.1.314 lets a Read deny beat both an allow and a "!" carve-out, so denying the working
    # directory while reopening tool-results inside it doesn't work.)
    session = cwd.resolve()
    workspace = session / "workspace"
    config_dir = session / ".claude"
    projects = config_dir / "projects"
    home = session / "home"
    for path in (
        workspace,
        config_dir,
        projects,
        session / "tmp",
        home,
        home / ".config",
        home / ".cache",
    ):
        path.mkdir(mode=0o700)
    name = server_name_for(variant)
    settings: dict[str, object] = {
        "autoMemoryEnabled": False,
        "includeGitInstructions": False,
        "disableAllHooks": True,
        "permissions": {
            "defaultMode": "dontAsk",
            "blockReadsOutsideWorkingDirectories": True,
            "allow": [f"Read(//{projects.as_posix().lstrip('/')}/*/{session_id}/tool-results/**)"],
        },
    }
    config = mcp_config(variant, session)
    builtins = ("Read",) if isinstance(connection_for(variant), CxConnection) else BUILTIN_TOOLS
    # The server's tools the client may call without asking (and, in dontAsk mode, at all).
    assert variant.harness is not None
    allowed = variant.harness.allowed_tools
    mcp_allowed = [f"mcp__{name}__*"] if allowed is None else [f"mcp__{name}__{t}" for t in allowed]
    config_path, settings_path = session / "mcp.json", session / "settings.json"
    for path, value in ((config_path, config), (settings_path, settings)):
        path.write_text(json.dumps(value, indent=2) + "\n")
        path.chmod(0o600)
    command = [
        str(variant.client.binary_path),
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--strict-mcp-config",
        "--mcp-config",
        str(config_path),
        "--tools",
        ",".join(builtins),
        "--allowedTools",
        ",".join((*builtins[1:], *mcp_allowed)),
        "--permission-mode",
        "dontAsk",
        "--permission-prompts",
        "none",
        # No --max-budget-usd: with it the client tells the model its spend every turn
        # ("USD budget: $0.0007/$1.5; $1.4993 remaining"), and agents that read the first figure
        # as what is left stop before querying. The normalizer applies the cap instead.
        "--no-session-persistence",
        "--model",
        variant.model,
        "--effort",
        variant.effort,
        "--settings",
        str(settings_path),
        "--setting-sources",
        "",
        "--disable-slash-commands",
        "--no-chrome",
        "--session-id",
        session_id,
        "--add-dir",
        str(projects),
    ]
    if variant.excluded_tools:
        tools = []
        for tool in variant.excluded_tools:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", tool):
                raise HarnessError("excluded tools must be unqualified MCP tool names")
            tools.append(f"mcp__{name}__{tool}")
        command.extend(["--disallowedTools", ",".join(tools)])
    return PreparedSession(
        tuple(command),
        minimal_environment(
            variant,
            session,
            source_environment if source_environment is not None else dict(os.environ),
        ),
        workspace,
        config_dir,
        config,
        settings,
    )
