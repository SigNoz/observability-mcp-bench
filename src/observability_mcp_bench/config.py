from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, JsonValue, field_validator

from .contracts import Contract, Identifier, NonEmpty


class GitBuild(Contract):
    kind: Literal["git"]
    ref: NonEmpty
    repository: str | None = None


class ImageBuild(Contract):
    kind: Literal["image"]
    image: NonEmpty


class URLBuild(Contract):
    kind: Literal["url"]
    url: Annotated[str, Field(pattern=r"^https?://[^\s]+$")]


ServerBuild = Annotated[GitBuild | ImageBuild | URLBuild, Field(discriminator="kind")]


class Client(Contract):
    binary_path: Path
    version: NonEmpty
    flags: list[str] = Field(default_factory=list)

    @field_validator("binary_path")
    @classmethod
    def absolute_path(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError("client binary_path must be absolute; shell aliases are not pinned")
        return value


class EnvironmentHeader(Contract):
    variable: Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]
    # `Sentry-Bearer ` is Sentry's hosted MCP server's scheme for a Sentry user token.
    prefix: Literal["", "Bearer ", "Basic ", "Sentry-Bearer "] = ""


class HTTPConnection(Contract):
    type: Literal["http"] = "http"
    url: Annotated[str, Field(pattern=r"^https?://[^\s]+$")]
    headers: dict[NonEmpty, EnvironmentHeader] = Field(default_factory=dict)
    # A public protocol switch, separate from the credentials redacted from transcripts.
    public_headers: dict[Literal["mcp-read-only"], Literal["true"]] = Field(default_factory=dict)

    @field_validator("headers")
    @classmethod
    def credential_headers(
        cls, headers: dict[str, EnvironmentHeader]
    ) -> dict[str, EnvironmentHeader]:
        if any(name.lower() == "mcp-read-only" for name in headers):
            raise ValueError("set mcp-read-only in public_headers")
        return headers


class StdioConnection(Contract):
    type: Literal["stdio"] = "stdio"
    command: Path
    args: list[str] = Field(default_factory=list)
    # The server's credentials, by environment variable name like HTTP headers: the generated
    # config holds `${VARIABLE}` and only the session environment holds the value.
    env: dict[NonEmpty, EnvironmentHeader] = Field(default_factory=dict)

    @field_validator("command")
    @classmethod
    def absolute_command(cls, value: Path) -> Path:
        return Client.absolute_path(value)


class CxConnection(Contract):
    """One local argv tool. Credentials are read only by the launcher."""

    type: Literal["cx"]
    binary: Path
    credential: Path
    region: Literal["eu2"]

    @field_validator("binary", "credential")
    @classmethod
    def absolute_file(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError("cx paths must be absolute")
        return value


MCPConnection = Annotated[
    HTTPConnection | StdioConnection | CxConnection, Field(discriminator="type")
]


class HarnessSettings(Contract):
    cost_cap_usd: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    connection: MCPConnection | None = None
    server_name: Identifier | None = None
    wall_clock_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 1800
    mcp_timeout_ms: Annotated[int, Field(ge=1000)] = 60000
    interrupt_grace_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 10
    terminate_grace_seconds: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 5
    # The MCP tools a session may call, by unqualified name; the rest of the server's tools stay
    # listed but every call is refused. None allows every tool the server lists.
    allowed_tools: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]] | None = None


class Settings(Contract):
    vendor: NonEmpty
    server: ServerBuild
    client: Client
    model: NonEmpty
    effort: NonEmpty
    enabled_toolsets: list[NonEmpty] = Field(default_factory=list)
    excluded_tools: list[NonEmpty] = Field(default_factory=list)
    extra_settings: dict[str, JsonValue] = Field(default_factory=dict)
    skills_enabled: bool = False
    harness: HarnessSettings | None = None


class ClientPatch(Contract):
    binary_path: Path | None = None
    version: NonEmpty | None = None
    flags: list[str] | None = None


class VariantPatch(Contract):
    vendor: NonEmpty | None = None
    server: ServerBuild | None = None
    client: ClientPatch | None = None
    model: NonEmpty | None = None
    effort: NonEmpty | None = None
    enabled_toolsets: list[NonEmpty] | None = None
    excluded_tools: list[NonEmpty] | None = None
    extra_settings: dict[str, JsonValue] | None = None
    skills_enabled: bool | None = None
    harness: HarnessSettings | None = None


class Variant(Settings):
    id: Identifier


class BenchmarkConfig(Contract):
    base: Settings
    variants: dict[Identifier, VariantPatch] = Field(min_length=1)

    def resolve(self, variant_id: str) -> Variant:
        patch = self.variants[variant_id].model_dump(exclude_unset=True)
        merged = self.base.model_dump()
        for key, value in patch.items():
            if key in {"client", "extra_settings"} and isinstance(value, dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        return Variant.model_validate({**merged, "id": variant_id})
