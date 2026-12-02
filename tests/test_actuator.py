import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from observability_mcp_bench.actuator import (
    SERVED,
    ComposeBackend,
    FlagFile,
    KubernetesBackend,
    applied_anchors,
    failed_incidents,
    released_environment,
    run_schedule,
    scripted_values,
)
from observability_mcp_bench.schedule import (
    Action,
    Card,
    Catalog,
    CheckoutAction,
    FlagAction,
    ReleaseAction,
    Timeline,
    build_schedule,
)

FLAGS = {
    "flags": {
        "paymentFailure": {"defaultVariant": "off", "variants": {"off": 0, "50%": 0.5}},
        "productCatalogFailure": {
            "defaultVariant": "off",
            "variants": {"off": False, "on": True},
            "targeting": {"if": [{"==": [{"var": "product_id"}, "X1"]}, "off", "off"]},
        },
    }
}


def served_variant(text: str, flag: str, request: str) -> str:
    """What a flagd loaded with `text` serves for an OFREP request (one `==` targeting rule)."""
    spec = json.loads(text)["flags"][flag]
    rule = spec.get("targeting", {}).get("if")
    if rule is None:
        return str(spec["defaultVariant"])
    variable, value = rule[0]["=="]
    return str(rule[1] if json.loads(request)["context"].get(variable["var"]) == value else rule[2])


@pytest.fixture
def flag_file(tmp_path: Path) -> FlagFile:
    path = tmp_path / "demo.flagd.json"
    path.write_text(json.dumps(FLAGS))
    return FlagFile(path)


def test_flag_file_switches_default_and_targeting_variants(flag_file: FlagFile) -> None:
    flag_file.apply(FlagAction(flag="paymentFailure", variant="50%"))
    flag_file.apply(FlagAction(flag="productCatalogFailure", variant="on", target="targeting"))
    flags = json.loads(flag_file.path.read_text())["flags"]
    assert flags["paymentFailure"]["defaultVariant"] == "50%"
    assert flags["productCatalogFailure"]["defaultVariant"] == "off"
    assert flags["productCatalogFailure"]["targeting"]["if"][1:] == ["on", "off"]
    with pytest.raises(ValueError, match="no variant"):
        flag_file.apply(FlagAction(flag="paymentFailure", variant="99%"))


def test_compose_flags_are_confirmed_by_asking_flagd_from_the_load_generator(
    tmp_path: Path, flag_file: FlagFile
) -> None:
    compose = tmp_path / "demo.json"
    compose.write_text(json.dumps({"services": {}}))
    asked: list[list[str]] = []

    def run(args: list[str], stdin: str | None) -> str:
        asked.append(args)
        return served_variant(flag_file.path.read_text(), args[-2], args[-1]) + "\n"

    backend = ComposeBackend(flag_file, compose, "bench-demo", run=run, sleep=lambda _: None)
    backend.apply(FlagAction(flag="productCatalogFailure", variant="on", target="targeting"))
    assert len(asked) == 1
    assert asked[0][-5:-1] == ["load-generator", "python", "-", "productCatalogFailure"]
    assert json.loads(asked[0][-1]) == {"context": {"product_id": "X1"}}


def test_releases_replace_only_the_version_and_drop_env_a_later_release_omits() -> None:
    base = {
        "OTEL_RESOURCE_ATTRIBUTES": (
            "service.namespace=demo,service.version=3.1.0,service.criticality=low"
        ),
        "PORT": "8080",
    }
    stopped = released_environment(
        base, ReleaseAction(component="quote", version="3.1.1", env={"OTEL_LOGS_EXPORTER": "none"})
    )
    assert stopped["OTEL_RESOURCE_ATTRIBUTES"] == (
        "service.version=3.1.1,service.namespace=demo,service.criticality=low"
    )
    assert stopped["OTEL_LOGS_EXPORTER"] == "none" and stopped["PORT"] == "8080"
    restored = released_environment(base, ReleaseAction(component="quote", version="3.1.2"))
    assert "OTEL_LOGS_EXPORTER" not in restored


def test_compose_releases_recreate_one_service_from_a_separate_live_file(
    tmp_path: Path, flag_file: FlagFile
) -> None:
    compose = tmp_path / "demo.json"
    services = {
        name: {"image": name, "environment": {"OTEL_RESOURCE_ATTRIBUTES": "service.version=3.1.0"}}
        for name in ["payment", "quote"]
    }
    compose.write_text(json.dumps({"services": services}))
    commands: list[list[str]] = []

    def run(args: list[str], stdin: str | None) -> str:
        commands.append(args)
        return ""

    backend = ComposeBackend(flag_file, compose, "bench-demo", run=run)
    backend.apply(ReleaseAction(component="payment", version="3.2.0"))
    backend.apply(ReleaseAction(component="quote", version="3.1.1"))
    live = json.loads((tmp_path / "demo-live.json").read_text())["services"]
    assert live["payment"]["environment"]["OTEL_RESOURCE_ATTRIBUTES"] == "service.version=3.2.0"
    assert live["quote"]["environment"]["OTEL_RESOURCE_ATTRIBUTES"] == "service.version=3.1.1"
    assert json.loads(compose.read_text())["services"] == services
    assert commands[-1][-1] == "quote" and "--no-deps" in commands[-1]


EXPIRED = CheckoutAction(
    label="expired-1",
    expect="declined",
    currency="EUR",
    card=Card(number="4111-1111-1111-1111", expiration_month=3, expiration_year=2024, cvv=123),
)


def test_checkouts_run_the_driver_as_the_load_generator_and_check_the_outcome(
    tmp_path: Path, flag_file: FlagFile
) -> None:
    compose = tmp_path / "demo.json"
    compose.write_text(json.dumps({"services": {}}))
    driver = tmp_path / "driver.py"
    driver.write_text("print('driver')")
    sent: list[tuple[list[str], str | None]] = []
    declined = {"status": 422, "error_code": "PAYMENT_FAILED", "user_id": "u1", "trace_id": "t1"}

    def run(args: list[str], stdin: str | None) -> str:
        sent.append((args, stdin))
        return "Locust noise\n" + json.dumps(declined) + "\n"

    backend = ComposeBackend(flag_file, compose, "bench-demo", run=run, driver=driver)
    assert backend.apply(EXPIRED) == {"label": "expired-1", **declined}
    args, stdin = sent[0]
    assert args[args.index("exec") :][-4:-1] == ["load-generator", "python", "-"]
    assert json.loads(args[-1])["card"]["expiration_year"] == 2024 and stdin == "print('driver')"
    with pytest.raises(RuntimeError, match="expired-1 declined, expected placed"):
        backend.apply(EXPIRED.model_copy(update={"expect": "placed"}))


def test_kubernetes_backend_switches_flags_in_the_pod_and_renders_releases(
    tmp_path: Path,
) -> None:
    flagd = {"text": json.dumps(FLAGS)}
    sent: list[list[str]] = []
    rendered_values: list[dict[str, Any]] = []

    def run(args: list[str], stdin: str | None) -> str:
        sent.append(args)
        if args[-2:] == ["cat", "/app/data/demo.flagd.json"]:
            return flagd["text"]
        if args[-1].startswith("cat >"):
            flagd["text"] = stdin or ""
        if args[:1] == ["render"]:
            rendered_values.append(json.loads(Path(args[-1]).read_text()))
        if stdin == SERVED:
            return served_variant(flagd["text"], args[-2], args[-1])
        if "load-generator" in args:
            return json.dumps({"status": 200, "order_id": "o-1"})
        return ""

    base = {"components": {"quote": {"envOverrides": [{"name": "PORT", "value": "8090"}]}}}
    chart = {
        "components": {
            "quote": {"env": [{"name": "OTEL_RESOURCE_ATTRIBUTES_EXTRA", "value": "a=b"}]}
        }
    }
    kubectl = ["kubectl", "-n", "demo"]
    backend = KubernetesBackend(
        *(kubectl, ["render"], tmp_path / "demo.yaml", base, chart),
        run=run,
        driver=tmp_path / "d.py",
        sleep=lambda _: None,
    )
    (tmp_path / "d.py").write_text("driver")

    backend.apply(FlagAction(flag="paymentFailure", variant="50%"))
    assert json.loads(flagd["text"])["flags"]["paymentFailure"]["defaultVariant"] == "50%"
    assert sent[-2][:7] == [*kubectl, "exec", "-i", "deploy/flagd", "-c"]
    assert sent[-1][-2:] == ["paymentFailure", '{"context": {}}']

    backend.apply(
        ReleaseAction(component="quote", version="3.1.1", env={"OTEL_LOGS_EXPORTER": "none"})
    )
    overrides = rendered_values[0]["components"]["quote"]["envOverrides"]
    assert {"name": "OTEL_RESOURCE_ATTRIBUTES", "value": "service.version=3.1.1,a=b"} in overrides
    assert {"name": "PORT", "value": "8090"} in overrides
    assert sent[-2] == [*kubectl, "apply", "-f", str(tmp_path / "demo.yaml")]
    assert sent[-1][-2:] == ["deployment/quote", "--timeout=600s"]

    assert backend.apply(CheckoutAction(label="order")) == {
        "label": "order",
        "status": 200,
        "order_id": "o-1",
    }
    assert sent[-1][sent[-1].index("--") + 1 : -1] == ["python", "-"]


def test_a_run_starts_from_the_base_versions_and_waits_only_for_what_changed(
    tmp_path: Path,
) -> None:
    sent: list[list[str]] = []
    rendered_values: list[dict[str, Any]] = []

    def run(args: list[str], stdin: str | None) -> str:
        sent.append(args)
        if args[:1] == ["render"]:
            rendered_values.append(json.loads(Path(args[-1]).read_text()))
        if "apply" in args:
            return "deployment.apps/cart unchanged\ndeployment.apps/quote configured\n"
        return ""

    chart: dict[str, Any] = {"components": {"quote": {}}}
    backend = KubernetesBackend(
        *(["kubectl"], ["render"], tmp_path / "demo.yaml", {}, chart), run=run, sleep=lambda _: None
    )
    backend.apply(ReleaseAction(component="quote", version="3.1.2"))
    sent.clear()
    assert backend.restore_base() == ["quote"]
    # The last run's release is dropped, and only the deployment it changed is waited for.
    assert rendered_values[-1] == {"components": {}}
    assert [args for args in sent if "rollout" in args] == [
        ["kubectl", "rollout", "status", "deployment.apps/quote", "--timeout=600s"]
    ]


def test_a_flag_write_flagd_missed_is_repeated_until_flagd_serves_it(tmp_path: Path) -> None:
    file = {"text": json.dumps(FLAGS)}
    loaded = dict(file)  # what flagd serves; a missed write leaves it as it was
    missed = {"writes": 1}
    writes = 0

    def run(args: list[str], stdin: str | None) -> str:
        nonlocal writes
        if args[-2:] == ["cat", "/app/data/demo.flagd.json"]:
            return file["text"]
        if args[-1].startswith("cat >"):
            writes += 1
            file["text"] = stdin or ""
            if missed["writes"]:
                missed["writes"] -= 1
            else:
                loaded["text"] = file["text"]
            return ""
        assert stdin == SERVED
        return served_variant(loaded["text"], args[-2], args[-1])

    backend = KubernetesBackend(
        *(["kubectl"], ["render"], tmp_path / "demo.yaml", {}, {}), run=run, sleep=lambda _: None
    )
    backend.apply(FlagAction(flag="paymentFailure", variant="50%"))
    assert writes == 2
    missed["writes"] = 10
    with pytest.raises(RuntimeError, match="serves '50%', not 'off', after 4 writes"):
        backend.apply(FlagAction(flag="paymentFailure", variant="off"))


class FakeBackend:
    def __init__(
        self, failing: str | None = None, reset_fails: bool = False, clock: "Clock | None" = None
    ) -> None:
        self.failing = failing
        self.reset_fails = reset_fails
        self.clock = clock
        self.applied: list[Action] = []
        self.resets: list[list[str]] = []

    def apply(self, action: Action) -> dict[str, Any] | None:
        if isinstance(action, FlagAction) and action.flag == self.failing:
            raise RuntimeError("flagd unreachable")
        self.applied.append(action)
        if isinstance(action, CheckoutAction):
            if self.clock:
                self.clock.now += 5  # a checkout takes a few seconds
            return {"label": action.label, "user_id": "u1"}
        return None

    def reset(self, flags: Any) -> None:
        self.resets.append(sorted(flag.flag for flag in flags))
        if self.reset_fails:
            raise RuntimeError("flagd unreachable")


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now
        self.waits: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def two_incidents() -> Any:
    def incident(id: str, service: str) -> dict[str, Any]:
        flag = {"kind": "flag", "flag": f"{id}Flag"}
        checkout = {"kind": "checkout", "label": f"{id}-order"}
        return {
            "id": id,
            "services": [service],
            "recovery_seconds": 60,
            "steps": [
                {
                    "anchors": ["start"],
                    "offset_seconds": 0,
                    "actions": [{**flag, "variant": "on"}, checkout],
                },
                {
                    "anchors": ["end"],
                    "offset_seconds": 300,
                    "actions": [{**flag, "variant": "off"}],
                },
            ],
        }

    timeline = Timeline(
        lead_seconds=60,
        baseline_seconds=60,
        gap_seconds=0,
        jitter_seconds=0,
        max_concurrent=1,
        horizon_seconds=3600,
        settle_seconds=0,
        watchdog_grace_seconds=60,
    )
    catalog = Catalog.model_validate({"incidents": [incident("a", "x"), incident("b", "y")]})
    return build_schedule(catalog, timeline, seed=3, started_at=datetime(2026, 11, 2, tzinfo=UTC))


def test_transitions_apply_on_time_and_every_flag_ends_off(tmp_path: Path) -> None:
    schedule = two_incidents()
    clock = Clock(schedule.started_at.timestamp())
    backend = FakeBackend(clock=clock)
    failed = run_schedule(schedule, backend, tmp_path / "log.jsonl", clock=clock, sleep=clock.sleep)
    assert failed == set()
    assert len(backend.applied) == 6
    assert clock.now == schedule.transitions[-1].at.timestamp()
    assert backend.resets == [["aFlag", "bFlag"]]
    entries = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert [e.get("ok") for e in entries[:4]] == [True] * 4 and entries[-1]["failed"] == []
    # Anchors take the time a transition began, not when its checkout ended 5 s later.
    assert entries[0]["applied_at"] > entries[0]["started_at"]
    assert applied_anchors(schedule, tmp_path / "log.jsonl") == schedule.anchors
    # Questions render the driver's IDs from the log.
    assert scripted_values(tmp_path / "log.jsonl") == {
        "a.a-order.user_id": "u1",
        "b.b-order.user_id": "u1",
    }


def test_a_failed_injection_is_contained_and_its_incident_skipped(tmp_path: Path) -> None:
    schedule = two_incidents()
    clock = Clock(schedule.started_at.timestamp())
    backend = FakeBackend(failing="aFlag", reset_fails=True)
    failed = run_schedule(schedule, backend, tmp_path / "log.jsonl", clock=clock, sleep=clock.sleep)
    assert failed == {"a"}
    applied = [action.model_dump() for action in backend.applied]
    assert all(str(a.get("flag") or a.get("label")).startswith("b") for a in applied)
    assert backend.resets[0] == ["aFlag"]  # switched off at once, before b ran
    assert clock.waits.count(5) == 2  # two retries
    # A reset that fails is logged, and neither stops b nor the final reset.
    entries = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert sum("reset_failed_at" in entry for entry in entries) == 2
    assert len(backend.resets) == 2 and entries[-1]["failed"] == ["a"]
    assert failed_incidents(tmp_path / "log.jsonl") == {"a"}  # its questions are excluded


def test_an_interrupted_run_still_switches_every_flag_off(tmp_path: Path) -> None:
    schedule = two_incidents()
    clock = Clock(schedule.started_at.timestamp())
    backend = FakeBackend()

    def interrupted(seconds: float) -> None:
        if backend.applied:
            raise KeyboardInterrupt
        clock.sleep(seconds)

    with pytest.raises(KeyboardInterrupt):
        run_schedule(schedule, backend, tmp_path / "log.jsonl", clock=clock, sleep=interrupted)
    assert backend.resets == [["aFlag", "bFlag"]]


def test_questions_follow_the_faults_as_applied_not_as_planned(tmp_path: Path) -> None:
    schedule = two_incidents()
    start, end = schedule.transitions[0], schedule.transitions[1]
    late = start.at + timedelta(minutes=4)
    log = tmp_path / "log.jsonl"
    done = (late + timedelta(seconds=30)).isoformat()
    log.write_text(
        json.dumps(
            {
                "anchors": start.anchors,
                "ok": True,
                "started_at": late.isoformat(),
                "applied_at": done,
            }
        )
        + "\n"
        + json.dumps({"anchors": end.anchors, "ok": False, "applied_at": late.isoformat()})
        + "\n"
    )
    anchors = applied_anchors(schedule, log)
    assert anchors[start.anchors[0]] == late  # when it began, not when it finished
    assert anchors[end.anchors[0]] == end.at  # a failed transition keeps its plan
