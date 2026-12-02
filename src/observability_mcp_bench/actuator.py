"""Applies a fault schedule's transitions on time, logs them privately, and leaves faults off."""

from __future__ import annotations

import copy
import json
import re
import shlex
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from .releases import release_values
from .schedule import OFF, Action, CheckoutAction, FlagAction, ReleaseAction, Schedule

# Runs inside the load generator's container; see its docstring.
DRIVER = Path(__file__).resolve().parents[2] / "environment" / "driver.py"


class Backend(Protocol):
    def apply(self, action: Action) -> dict[str, Any] | None: ...

    def reset(self, flags: Iterable[FlagAction]) -> None: ...


def switched(text: str, action: FlagAction) -> str:
    """The flagd file's JSON with one flag switched."""
    data = json.loads(text)
    flag = data["flags"][action.flag]
    if action.variant not in flag["variants"]:
        raise ValueError(f"{action.flag} has no variant {action.variant}")
    if action.target == "default":
        flag["defaultVariant"] = action.variant
    else:
        # A targeting rule's first branch is the variant for matching evaluations.
        flag["targeting"]["if"][1] = action.variant
    return json.dumps(data, indent=2) + "\n"


# Run as `python - <flag> <request>` in the load generator, which reaches flagd by name in both
# profiles; prints the variant flagd serves for the request's evaluation context.
SERVED = """import json, sys, urllib.request
request = urllib.request.Request(
    "http://flagd:8016/ofrep/v1/evaluate/flags/" + sys.argv[1], data=sys.argv[2].encode(),
    headers={"Content-Type": "application/json"}, method="POST")
print(json.load(urllib.request.urlopen(request, timeout=5)).get("variant"))
"""


def served_request(text: str, action: FlagAction) -> str:
    """The OFREP request under which flagd serves the action's variant: no context for a
    default, the targeting rule's own condition for a targeted switch."""
    context = {}
    if action.target == "targeting":
        variable, value = json.loads(text)["flags"][action.flag]["targeting"]["if"][0]["=="]
        context = {variable["var"]: value}
    return json.dumps({"context": context})


def write_until_served(
    write: Callable[[], object],
    served: Callable[[], str],
    variant: str,
    sleep: Callable[[float], None],
    attempts: int = 4,
    settle_seconds: float = 2,
) -> None:
    """Write a flag change until flagd serves it. flagd reloads on every write event of an
    in-place write and can read the file empty or cut short; it then keeps the old flags."""
    for _ in range(attempts):
        write()
        sleep(settle_seconds)
        if (now := served()) == variant:
            return
    raise RuntimeError(f"flagd serves {now!r}, not {variant!r}, after {attempts} writes")


class FlagFile:
    """A flagd JSON file; flagd watches it, so a rewritten file takes effect within seconds."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def apply(self, action: FlagAction) -> None:
        # Rewritten in place: replacing the file by rename makes flagd, through a Docker bind
        # mount, see it missing and stop watching it.
        self.path.write_text(switched(self.path.read_text(), action))


def released_environment(base: dict[str, str], release: ReleaseAction) -> dict[str, str]:
    """The base environment with a new service.version and the release's extra variables."""
    attributes = [
        item
        for item in base.get("OTEL_RESOURCE_ATTRIBUTES", "").split(",")
        if item and not item.startswith("service.version=")
    ]
    return {
        **base,
        "OTEL_RESOURCE_ATTRIBUTES": ",".join([f"service.version={release.version}", *attributes]),
        **release.env,
    }


def checked(action: CheckoutAction, result: dict[str, Any]) -> dict[str, Any]:
    """The driver's result, labeled; raises when the checkout didn't end as the action expects."""
    if result.get("status") == 200 and result.get("order_id"):
        outcome = "placed"
    elif result.get("status") == 422 and result.get("error_code") == "PAYMENT_FAILED":
        outcome = "declined"
    else:
        outcome = "failed"
    if outcome != action.expect:
        raise RuntimeError(f"checkout {action.label} {outcome}, expected {action.expect}: {result}")
    return {"label": action.label, **result}


def run_command(args: list[str], stdin: str | None = None) -> str:
    done = subprocess.run(args, input=stdin, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{' '.join(args[:3])} exited {done.returncode}: {done.stderr[-800:]}")
    return done.stdout


def reset_flags(apply: Callable[[FlagAction], object], flags: Iterable[FlagAction]) -> None:
    """Switch every flag off, trying all of them before raising for any that failed."""
    errors = []
    for flag in flags:
        try:
            apply(flag.model_copy(update={"variant": OFF}))
        except Exception as exc:  # the rest must still be switched off
            errors.append(f"{flag.flag}: {exc}")
    if errors:
        raise RuntimeError("; ".join(errors))


class ComposeBackend:
    """Flags through a flagd file; releases recreate one Compose service with new environment;
    checkouts run the driver in the load generator's container."""

    def __init__(
        self,
        flags: FlagFile,
        compose_file: Path,
        project: str,
        env_file: Path | None = None,
        run: Callable[[list[str], str | None], str] = run_command,
        driver: Path = DRIVER,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.flags = flags
        self.compose_file = compose_file
        self.base: dict[str, Any] = json.loads(compose_file.read_text())
        # Releases are written to a separate file so the profile's own definition stays as built.
        self.live = compose_file.with_name(f"{compose_file.stem}-live.json")
        self.project = project
        self.env_file = env_file
        self.run = run
        self.driver = driver
        self.sleep = sleep
        self.releases: dict[str, ReleaseAction] = {}

    def compose(self, file: Path) -> list[str]:
        command = ["docker", "compose", "-p", self.project]
        if self.env_file:
            command += ["--env-file", str(self.env_file)]
        return [*command, "-f", str(file)]

    def apply(self, action: Action) -> dict[str, Any] | None:
        if isinstance(action, FlagAction):
            request = served_request(self.flags.path.read_text(), action)
            served = [*self.compose(self.compose_file), "exec", "-T", "load-generator", "python"]
            write_until_served(
                lambda: self.flags.apply(action),
                lambda: self.run([*served, "-", action.flag, request], SERVED).split()[-1],
                action.variant,
                self.sleep,
            )
            return None
        if isinstance(action, CheckoutAction):
            command = [
                *self.compose(self.compose_file),
                *("exec", "-T", "-w", "/usr/src/app", "load-generator", "python", "-"),
                action.model_dump_json(exclude_none=True),
            ]
            output = self.run(command, self.driver.read_text())
            return checked(action, json.loads(output.strip().splitlines()[-1]))
        self.releases[action.component] = action
        config = copy.deepcopy(self.base)
        for name, release in self.releases.items():
            service = config["services"][name]
            service["environment"] = released_environment(service.get("environment", {}), release)
        self.live.write_text(json.dumps(config, indent=2) + "\n")
        up = ["up", "-d", "--no-deps", "--no-build", "--wait", action.component]
        self.run([*self.compose(self.live), *up], None)
        return None

    def reset(self, flags: Iterable[FlagAction]) -> None:
        reset_flags(self.apply, flags)


class KubernetesBackend:
    """Flags through flagd's file in its pod; releases re-render the demo chart with
    `release_values` and apply it; checkouts run the driver in the load generator's pod."""

    def __init__(
        self,
        kubectl: list[str],
        render: list[str],
        rendered: Path,
        base_values: dict[str, Any],
        chart_values: dict[str, Any],
        run: Callable[[list[str], str | None], str] = run_command,
        driver: Path = DRIVER,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.kubectl = kubectl  # e.g. kubectl --context docker-desktop -n demo
        self.render = render  # a command that renders the demo chart from a values file
        self.rendered = rendered
        self.base_values = base_values
        self.chart_values = chart_values
        self.run = run
        self.driver = driver
        self.sleep = sleep
        self.releases: dict[str, ReleaseAction] = {}

    # flagd's UI sidecar mounts the same volume and has a shell; flagd's own image has none.
    FLAGS = ("exec", "-i", "deploy/flagd", "-c", "flagd-ui", "--")
    FLAG_FILE = "/app/data/demo.flagd.json"
    LOAD_GENERATOR = ("exec", "-i", "deploy/load-generator", "-c", "load-generator", "--")

    def apply(self, action: Action) -> dict[str, Any] | None:
        if isinstance(action, FlagAction):
            current = self.run([*self.kubectl, *self.FLAGS, "cat", self.FLAG_FILE], None)
            text = switched(current, action)
            # Written in place, like the Compose file, so flagd's watch keeps the same inode.
            write = [*self.kubectl, *self.FLAGS, "sh", "-c", f"cat > {shlex.quote(self.FLAG_FILE)}"]
            served = [*self.kubectl, *self.LOAD_GENERATOR, "python", "-", action.flag]
            request = served_request(text, action)
            write_until_served(
                lambda: self.run(write, text),
                lambda: self.run([*served, request], SERVED).split()[-1],
                action.variant,
                self.sleep,
            )
            return None
        if isinstance(action, CheckoutAction):
            command = [
                *self.kubectl,
                *self.LOAD_GENERATOR,
                *("python", "-", action.model_dump_json(exclude_none=True)),
            ]
            output = self.run(command, self.driver.read_text())
            return checked(action, json.loads(output.strip().splitlines()[-1]))
        self.releases[action.component] = action
        self.render_and_apply()
        rollout = ["rollout", "status", f"deployment/{action.component}", "--timeout=600s"]
        self.run([*self.kubectl, *rollout], None)
        return None

    def render_and_apply(self) -> str:
        values = release_values(self.releases.values(), self.base_values, self.chart_values)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as file:
            json.dump(values, file)
        try:
            self.run([*self.render, file.name], None)
        finally:
            Path(file.name).unlink()
        return self.run([*self.kubectl, "apply", "-f", str(self.rendered)], None)

    def restore_base(self) -> list[str]:
        """Apply the demo with no release, and wait for the deployments that changed.

        A release's last step installs a fixed version rather than the base, so without this a
        cluster that has already run a schedule would start the next one on the versions it
        ended on. Deployments already at the base don't restart.
        """
        self.releases.clear()
        applied = self.render_and_apply()
        changed = re.findall(r"^(deployment\.apps/\S+) configured$", applied, re.M)
        for deployment in changed:
            self.run([*self.kubectl, "rollout", "status", deployment, "--timeout=600s"], None)
        return [name.split("/", 1)[1] for name in changed]

    def reset(self, flags: Iterable[FlagAction]) -> None:
        reset_flags(self.apply, flags)


def schedule_flags(schedule: Schedule, incident: str | None = None) -> list[FlagAction]:
    """One action per flag and target the schedule (or one incident) touches."""
    seen = {
        (action.flag, action.target): action
        for transition in schedule.transitions
        if incident in (None, transition.incident)
        for action in transition.actions
        if isinstance(action, FlagAction)
    }
    return list(seen.values())


def run_schedule(
    schedule: Schedule,
    backend: Backend,
    log: Path,
    *,
    clock: Callable[[], float] = time.time,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = 3,
    retry_seconds: float = 5,
) -> set[str]:
    """Apply every transition at its time; return incidents whose injection failed.

    A failed incident has its flags switched off at once; its questions are excluded rather
    than scored. Every flag is switched off when the run ends, however it ends.
    """
    failed: set[str] = set()
    # The log holds fault times and flag names; keep it private.
    log.touch(mode=0o600)

    def record(entry: dict[str, Any]) -> None:
        with log.open("a") as stream:
            stream.write(json.dumps(entry, default=str) + "\n")

    def reset(flags: list[FlagAction]) -> None:
        try:
            backend.reset(flags)
        except Exception as exc:  # a flag left on is logged; the run goes on
            record({"reset_failed_at": datetime.fromtimestamp(clock(), UTC), "error": str(exc)})

    try:
        for transition in schedule.transitions:
            if transition.incident in failed:
                continue
            # Short sleeps against the wall clock: macOS lets a background process's long timer
            # fire minutes late (a 76-minute wait woke 3m47s late).
            while (wait := transition.at.timestamp() - clock()) > 0:
                sleep(min(wait, 15))
            error = None
            results: list[dict[str, Any]] = []
            for attempt in range(attempts):
                started = clock()
                try:
                    results = [
                        result
                        for action in transition.actions
                        if (result := backend.apply(action)) is not None
                    ]
                    error = None
                    break
                except Exception as exc:  # every failure is logged, retried, then contained
                    error = f"{type(exc).__name__}: {exc}"
                    if attempt + 1 < attempts:
                        sleep(retry_seconds)
            record(
                {
                    "planned_at": transition.at.isoformat(),
                    # When the applied attempt began: a checkout or rollout is over by applied_at.
                    "started_at": datetime.fromtimestamp(started, UTC).isoformat(),
                    "applied_at": datetime.fromtimestamp(clock(), UTC).isoformat(),
                    "incident": transition.incident,
                    "anchors": transition.anchors,
                    "ok": error is None,
                    "error": error,
                    **({"results": results} if results else {}),
                }
            )
            if error:
                failed.add(transition.incident)
                reset(schedule_flags(schedule, transition.incident))
    finally:
        reset(schedule_flags(schedule))
        record(
            {"reset_at": datetime.fromtimestamp(clock(), UTC).isoformat(), "failed": sorted(failed)}
        )
    return failed


def scripted_values(log: Path) -> dict[str, str]:
    """`<incident>.<label>.<field>` for each scripted checkout that ended as expected, for
    questions to render."""
    values = {}
    for line in log.read_text().splitlines():
        entry = json.loads(line)
        for result in entry.get("results", []) if entry.get("ok") else []:
            for field, value in result.items():
                if field != "label" and isinstance(value, str | int | float):
                    values[f"{entry['incident']}.{result['label']}.{field}"] = str(value)
    return values


def applied_anchors(schedule: Schedule, log: Path) -> dict[str, datetime]:
    """The schedule's anchors at the times the actuator began applying them, so questions and
    answer keys follow the faults as they happened; unapplied anchors keep their plan. Logs
    from before `started_at` was recorded fall back to `applied_at`."""
    anchors = dict(schedule.anchors)
    for line in log.read_text().splitlines():
        entry = json.loads(line)
        if entry.get("ok") and entry.get("anchors"):
            for name in entry["anchors"]:
                anchors[name] = datetime.fromisoformat(entry.get("started_at", entry["applied_at"]))
    return anchors


def failed_incidents(log: Path) -> set[str]:
    """Incidents with a transition that failed to apply; their questions are excluded."""
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    return {entry["incident"] for entry in entries if entry.get("ok") is False}
