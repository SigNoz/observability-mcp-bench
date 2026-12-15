"""The local profile's Compose names. A pin set that names no projects renders the default
names; one that names its own renders those in every file `prepare` writes."""

import importlib
import io
import json
import re
import sys
import urllib.error
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

ENVIRONMENT = Path(__file__).parents[1] / "environment"
DEFAULT_PINS = ENVIRONMENT / "local/pins.json"
DATED_PINS = ENVIRONMENT / "local/signoz-v0.151.0-20261123/pins.json"
V117_PINS = ENVIRONMENT / "local/signoz-v0.117.0-20261124b/pins.json"

DEFAULT = {
    "copy": "bench-copy",
    "copy_network": "bench-copy_default",
    "copy_volumes": {"bench-copy_archive", "bench-copy_clickhouse-data"},
    "signoz": "bench-signoz",
    "signoz_service": "bench-signoz-signoz-0",
    "signoz_volumes": {
        "bench-signoz-metastore-sqlite-0-data",
        "bench-signoz-telemetrystore-0-0-data",
    },
    "signoz_networks": {"bench-signoz-network"},
    "demo": "bench-demo",
    "demo_network": "bench-demo_default",
}
# A pin set that names its own projects; the demo keeps the default.
DATED = {
    "copy": "bench-copy-20261123",
    "copy_network": "bench-copy-20261123_default",
    "copy_volumes": {"bench-copy-20261123_archive", "bench-copy-20261123_clickhouse-data"},
    "signoz": "bench-signoz-20261123",
    "signoz_service": "bench-signoz-20261123-signoz-0",
    "signoz_volumes": {
        "bench-signoz-20261123-metastore-sqlite-0-data",
        "bench-signoz-20261123-telemetrystore-0-0-data",
    },
    "signoz_networks": {"bench-signoz-20261123-network"},
    "demo": "bench-demo",
    "demo_network": "bench-demo_default",
}


def load(name: str, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.syspath_prepend(str(ENVIRONMENT))
    return importlib.import_module(name)


@pytest.fixture
def profile(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    module = load("local_profile", monkeypatch)
    local = tmp_path / ".local"
    monkeypatch.setattr(module, "PROJECTS", dict(module.DEFAULT_PROJECTS))
    monkeypatch.setattr(module, "PINS", module.PINS)
    monkeypatch.setattr(module, "LOCAL", local)
    monkeypatch.setattr(module, "PREPARED_PINS", local / "pins.json")
    monkeypatch.setattr(module, "ENV", tmp_path / ".env.local")
    monkeypatch.setattr(module, "prepare_mcp", lambda *args: None)
    monkeypatch.setattr(module, "memory_budget", lambda: 1 << 40)
    return module


def casting_name(pins_path: Path) -> str:
    pins = json.loads(pins_path.read_text())
    casting = ENVIRONMENT / pins.get("casting", "local/casting.yaml")
    return str(yaml.safe_load(casting.read_text())["metadata"]["name"])


def renders(name: str) -> dict[str, dict[str, Any]]:
    """`docker compose config` output, reduced to what `prepare` reads: Foundry names SigNoz's
    project, services, volumes and network after the casting (as v0.5.0 renders
    local/casting.yaml)."""
    network = f"{name}-network"
    signoz = {
        "name": name,
        "services": {
            f"{name}-signoz-0": {"environment": [], "networks": [network]},
            "ingester": {
                "command": ["/signoz-otel-collector --config=/c.yaml"],
                "environment": [],
                "networks": [network],
            },
            f"{name}-telemetrystore-clickhouse-0-0": {
                "environment": ["CLICKHOUSE_CONFIG=/etc/clickhouse-server/config-0-0.yaml"],
                "volumes": [],
            },
        },
        "networks": {network: {"name": network}},
        "volumes": {
            f"{name}-{v}": {"name": f"{name}-{v}"}
            for v in ("metastore-sqlite-0-data", "telemetrystore-0-0-data")
        },
    }
    copy = {
        "services": {
            "clickhouse": {"volumes": [], "mem_limit": "2048m"},
            "collector": {"command": [], "environment": {}, "mem_limit": "384m"},
        },
        "networks": {"default": {}},
        "volumes": {"clickhouse-data": {}, "archive": {}},
    }
    demo_services = ["frontend-proxy", "load-generator", "otel-collector"]
    demo = {
        "services": {
            **{s: {"image": "otel/x", "environment": {}} for s in demo_services},
            "flagd-ui": {"image": "x"},
            "telemetry-docs": {"image": "x"},
        }
    }
    return {"signoz": signoz, "copy": copy, "demo": demo}


def fake_run(name: str, running: str | None = None, foundry: str = "v0.5.0") -> Any:
    def run(args: list[Any], **kwargs: Any) -> str:
        words = [str(a) for a in args]
        if words[:2] == ["docker", "ps"]:
            return "abc123\n" if running and words[-1].endswith(f"={running}") else ""
        if Path(words[0]).name.startswith("foundryctl"):
            return f"Version:  {foundry}" if "version" in words else ""
        if words[:2] == ["docker", "compose"] and "config" in words:
            file = words[words.index("-f") + 1]
            stack = (
                "signoz"
                if file.endswith("pours/deployment/compose.yaml")
                else "copy"
                if file == str(ENVIRONMENT / "compose.yaml")
                else "demo"
            )
            return json.dumps(renders(name)[stack])
        raise AssertionError(f"unexpected command {words}")

    return run


def prepared(profile: ModuleType, pins: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    foundry = json.loads(pins.read_text())["foundry_version"]
    (profile.LOCAL / "demo").mkdir(parents=True, exist_ok=True)
    (profile.LOCAL / f"foundryctl-{foundry}").touch()
    monkeypatch.setattr(profile, "run", fake_run(casting_name(pins), foundry=foundry))
    profile.prepare("/nowhere", pins=pins)
    written = {
        s: json.loads((profile.LOCAL / f"{s}.json").read_text()) for s in ("signoz", "copy", "demo")
    }
    copy, demo, signoz = written["copy"], written["demo"], written["signoz"]
    return {
        "copy": copy["name"],
        "copy_network": copy["networks"]["default"]["name"],
        "copy_volumes": {volume["name"] for volume in copy["volumes"].values()},
        "signoz": signoz["name"],
        "signoz_service": profile.signoz_service(),
        "signoz_volumes": {volume["name"] for volume in signoz["volumes"].values()},
        "signoz_networks": {n["name"] for k, n in signoz["networks"].items() if k != "pipeline"},
        "demo": demo["name"],
        "demo_network": demo["networks"]["default"]["name"],
        # Every place a stack names another: SigNoz's and the demo's pipeline network, and the
        # MCP server's SigNoz URL.
        "links": {
            signoz["networks"]["pipeline"]["name"],
            demo["networks"]["pipeline"]["name"],
            copy["services"]["mcp"]["environment"]["SIGNOZ_URL"],
        },
        "services": set(signoz["services"]),
    }


def test_a_pin_set_without_projects_renders_the_default_names(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = prepared(profile, DEFAULT_PINS, monkeypatch)
    assert {key: names[key] for key in DEFAULT} == DEFAULT
    assert names["links"] == {"bench-copy_default", "http://bench-signoz-signoz-0:8080"}
    assert names["signoz_service"] in names["services"]


def test_a_pin_set_with_projects_renders_them_everywhere_the_stacks_name_each_other(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = DATED
    names = prepared(profile, DATED_PINS, monkeypatch)
    assert {key: names[key] for key in expected} == expected
    assert names["links"] == {
        expected["copy_network"],
        f"http://{expected['signoz_service']}:8080",
    }
    assert names["signoz_service"] in names["services"]
    assert json.loads(profile.PREPARED_PINS.read_text())["projects"]["copy"] == expected["copy"]


def test_the_dated_pin_set_is_the_default_one_with_projects_of_its_own() -> None:
    dated, base = json.loads(DATED_PINS.read_text()), json.loads(DEFAULT_PINS.read_text())
    assert dated.pop("projects") == {
        "signoz": "bench-signoz-20261123",
        "copy": "bench-copy-20261123",
    }
    assert dated.pop("casting") == "local/signoz-v0.151.0-20261123/casting.yaml"
    # Every other pin the same: SigNoz, its collector, the MCP commit, Foundry and their digests.
    assert dated == base
    # The casting and its lock differ from the default's only in the name.
    for name in ("casting.yaml", "casting.yaml.lock"):
        new = (DATED_PINS.parent / name).read_text()
        old = (DEFAULT_PINS.parent / name).read_text()
        assert "bench-signoz-20261123" in new
        assert new.replace("bench-signoz-20261123", "bench-signoz") == old


@pytest.mark.parametrize("pins", sorted(ENVIRONMENT.glob("local/**/pins.json")), ids=str)
def test_each_pin_sets_signoz_project_is_its_castings_name(profile: ModuleType, pins: Path) -> None:
    assert profile.projects(json.loads(pins.read_text()))["signoz"] == casting_name(pins)


def test_prepare_refuses_a_casting_named_otherwise_than_the_pins_say(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pins = json.loads(DATED_PINS.read_text())
    pins["casting"] = "local/casting.yaml"
    path = tmp_path / "pins.json"
    path.write_text(json.dumps(pins))
    with pytest.raises(RuntimeError, match="must agree"):
        prepared(profile, path, monkeypatch)


def test_prepare_refuses_while_a_stack_of_the_new_pin_sets_projects_runs(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(profile, "run", fake_run("bench-signoz-20261123", "bench-copy-20261123"))
    with pytest.raises(RuntimeError, match="already running"):
        profile.prepare("/nowhere", pins=DATED_PINS)


def test_the_cluster_profile_takes_signozs_copy_project_from_the_local_profile_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    k8s = load("k8s_profile", monkeypatch)
    monkeypatch.setattr(k8s, "copy_stack", lambda name: {"name": name, "new": True})
    default = {"name": "bench-copy"}
    own = {"name": "bench-copy-20261123"}
    assert k8s.DEFAULT_PROJECT == "bench-copy"
    assert k8s.copy_config(own, True, "bench-copy") == (own, "bench-copy-20261123")
    assert k8s.copy_config(default, True, "bench-copy") == (default, "bench-copy")
    assert k8s.copy_config(default, False, "bench-copy") == (default, "bench-copy")
    # Another vendor never takes a SigNoz run's copy: its default is the default copy, rendered.
    assert k8s.copy_config(own, False, "bench-copy") == (
        {"name": "bench-copy", "new": True},
        "bench-copy",
    )
    assert k8s.copy_config(default, False, "bench-x") == (
        {"name": "bench-x", "new": True},
        "bench-x",
    )


def recorder(calls: list[list[str]]) -> Any:
    def run(args: list[Any], **kwargs: Any) -> str:
        calls.append([str(a) for a in args])
        return ""

    return run


def test_files_rendered_for_the_pin_set_in_force_pass_the_check(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The default pin set's files and names agree.
    prepared(profile, DEFAULT_PINS, monkeypatch)
    profile.check_rendered()
    assert profile.compose("copy", "up")[:6] == [
        "docker",
        "compose",
        "--env-file",
        profile.ENV,
        "-p",
        "bench-copy",
    ]


@pytest.mark.parametrize(
    ("rendered", "in_force"),
    [(DEFAULT_PINS, DATED_PINS), (DATED_PINS, DEFAULT_PINS)],
    ids=["default files, dated pins", "dated files, default pins"],
)
def test_a_profile_whose_files_and_pins_disagree_runs_nothing(
    profile: ModuleType, rendered: Path, in_force: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hand re-prepare, one that failed part-way or a `.local` from another checkout: Compose
    with the new project on files naming the old volumes would write to them, or `down -v` them."""
    prepared(profile, rendered, monkeypatch)
    profile.PROJECTS.update(profile.projects(json.loads(in_force.read_text())))
    calls: list[list[str]] = []
    monkeypatch.setattr(profile, "run", recorder(calls))
    for command in (profile.up, profile.down, lambda: profile.compose("copy", "down", "-v")):
        with pytest.raises(RuntimeError, match="disagree"):
            command()
    assert calls == []


def mismatch(config: dict[str, Any], stack: str, kind: str) -> None:
    """One volume or one network of another project in a rendered file, its project unchanged."""
    if stack == "copy" and kind == "volume":
        config["volumes"]["archive"]["name"] = "bench-copy_archive"
    elif stack == "copy":
        config["networks"]["default"]["name"] = "bench-copy_default"
    elif kind == "volume":
        first = next(iter(config["volumes"]))
        config["volumes"][first]["name"] = "bench-signoz-telemetrystore-0-0-data"
    else:
        config["networks"]["pipeline"]["name"] = "bench-copy_default"


@pytest.mark.parametrize(
    ("stack", "kind"),
    [("copy", "volume"), ("copy", "network"), ("signoz", "volume"), ("signoz", "network")],
)
def test_one_volume_or_network_of_another_project_is_enough_to_run_nothing(
    profile: ModuleType, stack: str, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared(profile, DATED_PINS, monkeypatch)
    path = profile.LOCAL / f"{stack}.json"
    config = json.loads(path.read_text())
    mismatch(config, stack, kind)
    path.write_text(json.dumps(config))
    assert config["name"] == profile.PROJECTS[stack]
    calls: list[list[str]] = []
    monkeypatch.setattr(profile, "run", recorder(calls))
    for command in (profile.up, profile.down, lambda: profile.compose(stack, "down", "-v")):
        with pytest.raises(RuntimeError, match="disagree"):
            command()
    assert calls == []


def cluster(
    profile: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    settings: dict[str, Any],
    copy: dict[str, Any],
) -> tuple[ModuleType, list[list[str]]]:
    """k8s_profile prepared with these settings and copy stack, every command recorded."""
    k8s = load("k8s_profile", monkeypatch)
    folder = tmp_path / "k8s"
    folder.mkdir()
    (folder / "demo.yaml").write_text("")
    (folder / "profile.json").write_text(json.dumps(settings))
    (folder / "copy.json").write_text(json.dumps(copy))
    monkeypatch.setattr(k8s, "K8S", folder)
    monkeypatch.setattr(k8s, "COPY", folder / "copy.json")
    calls: list[list[str]] = []
    kubectl = recorder(calls)
    monkeypatch.setattr(k8s, "kubectl", lambda *args, **kwargs: kubectl(["kubectl", *args]))
    monkeypatch.setattr(profile, "run", recorder(calls))
    return k8s, calls


def copy_render(project: str) -> dict[str, Any]:
    return {
        "name": project,
        "services": {},
        "networks": {"default": {"name": f"{project}_default"}},
        "volumes": {v: {"name": f"{project}_{v}"} for v in ("archive", "clickhouse-data")},
    }


def test_the_cluster_profile_refuses_signoz_on_a_copy_the_local_profile_did_not_prepare(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    profile.PROJECTS.update(profile.projects(json.loads(DATED_PINS.read_text())))
    settings = {"signoz": True, "project": "bench-copy"}
    k8s, calls = cluster(profile, monkeypatch, tmp_path, settings, copy_render("bench-copy"))
    for command in (k8s.up, k8s.down):
        with pytest.raises(RuntimeError, match="prepare both again"):
            command()
    assert calls == []


@pytest.mark.parametrize("kind", ["volume", "network"])
def test_a_cluster_copy_stack_naming_another_projects_volume_or_network_runs_nothing(
    profile: ModuleType, kind: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    copy = copy_render("bench-x")
    mismatch(copy, "copy", kind)
    settings = {"signoz": False, "project": "bench-x"}
    k8s, calls = cluster(profile, monkeypatch, tmp_path, settings, copy)
    for command in (k8s.up, k8s.down, lambda: k8s.copy("down", "-v")):
        with pytest.raises(RuntimeError, match="disagrees with its project"):
            command()
    assert calls == []


def test_the_cluster_profile_checks_signozs_local_files_before_any_kubectl(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The namespace was deleted before the local files were checked; now nothing runs first.
    prepared(profile, DATED_PINS, monkeypatch)
    path = profile.LOCAL / "copy.json"
    config = json.loads(path.read_text())
    mismatch(config, "copy", "volume")
    path.write_text(json.dumps(config))
    settings = {"signoz": True, "project": "bench-copy-20261123"}
    k8s, calls = cluster(
        profile, monkeypatch, tmp_path, settings, copy_render("bench-copy-20261123")
    )
    for command in (k8s.up, k8s.down):
        with pytest.raises(RuntimeError, match="disagree"):
            command()
    assert calls == []


def test_the_v0_117_0_pin_set_holds_its_release_images_and_mcp_v0_1_0() -> None:
    pins = json.loads(V117_PINS.read_text())
    assert pins["projects"] == {"signoz": "bench-signoz-20261124b", "copy": "bench-copy-20261124b"}
    assert (pins["signoz_version"], pins["signoz_collector_version"]) == ("v0.117.0", "v0.144.2")
    assert (pins["foundry_version"], pins["mcp_version"]) == ("v0.2.6", "v0.1.0")
    assert pins["mcp_sha"] == "7b68d0d2c78d518b44974cc9a665585969f256ba"
    for key in ("mcp_linux_arm64_sha256", "mcp_checksums_sha256", "mcp_linux_arm64_binary_sha256"):
        assert re.fullmatch("[0-9a-f]{64}", pins[key])
    # The casting and the lock Foundry forged from it carry the pinned images, by digest.
    lock = (V117_PINS.parent / "casting.yaml.lock").read_text()
    for key in ("signoz_image", "signoz_collector_image"):
        assert re.fullmatch(r"signoz/[a-z-]+@sha256:[0-9a-f]{64}", pins[key])
        assert f"image: {pins[key]}" in lock


# What v0.117.0 answers GET /api/v1/service_accounts with.
NO_TABLE = (
    b'{"status":"error","error":{"code":"unknown","message":'
    b'"SQL logic error: no such table: service_account (1)"}}'
)


def failing_accounts(profile: ModuleType, body: bytes) -> tuple[Any, list[dict[str, Any]]]:
    """SigNoz's API with GET /api/v1/service_accounts answering 500 with this body."""
    posted: list[dict[str, Any]] = []
    taken = {"mcp-server"}

    def http(method: str, path: str, payload: Any = None, **_: Any) -> Any:
        if path.startswith("/api/v2/sessions/context"):
            return {"data": {"orgs": [{"id": "org"}]}}
        if path == "/api/v2/sessions/email_password":
            return {"data": {"accessToken": "session"}}
        if path == "/api/v1/service_accounts":
            raise urllib.error.HTTPError(path, 500, "Internal Server Error", {}, io.BytesIO(body))  # type: ignore[arg-type]
        if (method, path) == ("POST", "/api/v1/pats"):
            posted.append(payload)
            if payload["name"] in taken:
                raise urllib.error.HTTPError(path, 409, "exists", {}, None)  # type: ignore[arg-type]
            return {"data": {"token": "the-token"}}
        raise AssertionError(f"unexpected {method} {path}")

    return http, posted


def test_a_release_without_service_accounts_gets_an_admin_personal_access_token(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """v0.117.0 routes service accounts but has no table for them (500); its keys are tokens."""
    profile.save_env({"BENCH_ROOT_PASSWORD": "Pw-1x"})
    http, posted = failing_accounts(profile, NO_TABLE)
    monkeypatch.setattr(profile, "http", http)
    profile.provision_key()
    assert profile.read_env()["SIGNOZ_API_KEY"] == "the-token"
    # A restored SigNoz that already has the token's name gets another, dated name.
    assert [p["name"] == "mcp-server" for p in posted] == [True, False]
    assert all((p["role"], p["expiresInDays"]) == ("ADMIN", 0) for p in posted)


def test_any_other_service_account_failure_stops_the_bring_up_without_a_token(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile.save_env({"BENCH_ROOT_PASSWORD": "Pw-1x"})
    http, posted = failing_accounts(profile, b'{"error":{"message":"database is locked"}}')
    monkeypatch.setattr(profile, "http", http)
    with pytest.raises(urllib.error.HTTPError) as raised:
        profile.provision_key()
    assert raised.value.code == 500
    assert posted == []
    assert "SIGNOZ_API_KEY" not in profile.read_env()


def test_coralogix_cannot_mix_with_existing_stacks(monkeypatch: pytest.MonkeyPatch) -> None:
    profile = load("k8s_profile", monkeypatch)
    with pytest.raises(RuntimeError, match="separate --project"):
        profile.prepare(True, coralogix=True)
    with pytest.raises(RuntimeError, match="no other vendor"):
        profile.prepare(True, name="copy-coralogix", coralogix=True, grafana=True)


def test_coralogix_prepares_only_the_selected_region_and_defers_credentials(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = "copy-coralogix"
    copy = copy_render(project)
    copy["services"]["collector"] = {"command": []}
    k8s, calls = cluster(profile, monkeypatch, tmp_path, {}, copy)
    monkeypatch.setattr(k8s, "copy_stack", lambda name: copy)
    monkeypatch.setattr(k8s, "render", lambda fork: None)
    monkeypatch.setenv("CORALOGIX_SEND_KEY", "fixture")
    monkeypatch.setenv("CORALOGIX_OTLP_ENDPOINT", "other.invalid:443")
    with pytest.raises(RuntimeError, match="unsupported Coralogix region"):
        k8s.prepare(True, name=project, coralogix="other.invalid")
    k8s.prepare(True, name=project, coralogix="eu2")
    collector = json.loads(k8s.COPY.read_text())["services"]["collector"]
    assert collector["environment"]["CORALOGIX_OTLP_ENDPOINT"] == "ingress.eu2.coralogix.com:443"
    assert collector["environment"]["CORALOGIX_SEND_KEY"] == "${CORALOGIX_SEND_KEY}"
    assert "fixture" not in k8s.COPY.read_text()
    assert not calls


def test_coralogix_rejects_a_collector_pointing_at_another_region(
    profile: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = {"project": "copy-coralogix", "coralogix": "eu1"}
    copy = copy_render("copy-coralogix")
    copy["services"]["collector"] = {
        "environment": {"CORALOGIX_OTLP_ENDPOINT": "ingress.ap1.coralogix.com:443"}
    }
    k8s, calls = cluster(profile, monkeypatch, tmp_path, settings, copy)
    monkeypatch.setenv("CORALOGIX_SEND_KEY", "fixture")
    with pytest.raises(RuntimeError, match="region"):
        k8s.up()
    assert not calls
