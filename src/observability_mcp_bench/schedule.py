"""Private fault schedule: places incidents on a run's timeline and names question anchors."""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import Field, StrictInt, StringConstraints, model_validator

from .contracts import Contract, Identifier, NonEmpty, UTCDateTime, utc_datetime

Seconds = Annotated[StrictInt, Field(ge=0)]
OFF = "off"


class FlagAction(Contract):
    kind: Literal["flag"] = "flag"
    flag: NonEmpty
    variant: NonEmpty
    # Some flags switch through a targeting rule (one product's lookups), not the default.
    target: Literal["default", "targeting"] = "default"


class ReleaseAction(Contract):
    """A rollout with a new service.version and, optionally, extra environment variables."""

    kind: Literal["release"] = "release"
    component: NonEmpty
    version: NonEmpty
    env: dict[NonEmpty, str] = Field(default_factory=dict)


class Card(Contract):
    number: NonEmpty
    expiration_month: Annotated[StrictInt, Field(ge=1, le=12)]
    expiration_year: StrictInt
    cvv: StrictInt


class Address(Contract):
    street_address: NonEmpty
    zip_code: NonEmpty
    city: NonEmpty
    state: NonEmpty
    country: NonEmpty


class CheckoutAction(Contract):
    """A scripted checkout sent as a new load-generator user; unset fields are Locust's picks."""

    kind: Literal["checkout"] = "checkout"
    label: Identifier  # names its user, order and trace IDs in the actuator log
    expect: Literal["placed", "declined"] = "placed"
    product: NonEmpty | None = None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    address: Address | None = None
    card: Card | None = None


Action = Annotated[FlagAction | ReleaseAction | CheckoutAction, Field(discriminator="kind")]
# At one instant the quick actions go first: a release blocks while it rolls out, and a checkout
# for a few seconds, and neither may delay another incident's flag.
DURATION_RANK = {"flag": 0, "checkout": 1, "release": 2}


class Step(Contract):
    anchors: list[Identifier] = Field(min_length=1)
    offset_seconds: Seconds
    actions: list[Action] = Field(min_length=1)


class Incident(Contract):
    id: Identifier
    # Services whose telemetry the incident changes; incidents sharing one never overlap.
    services: list[NonEmpty] = Field(min_length=1)
    steps: list[Step] = Field(min_length=1)
    # How long the effect lingers after the last step, before another incident may reuse a service.
    recovery_seconds: Seconds

    @model_validator(mode="after")
    def coherent(self) -> Self:
        offsets = [step.offset_seconds for step in self.steps]
        if offsets[0] != 0 or offsets != sorted(offsets):
            raise ValueError(f"{self.id}: steps start at offset 0 and run in order")
        anchors = [anchor for step in self.steps for anchor in step.anchors]
        if len(anchors) != len(set(anchors)) or "start" not in anchors:
            raise ValueError(f"{self.id}: anchors must be unique and include start")
        if "end" not in self.steps[-1].anchors:
            raise ValueError(f"{self.id}: the last step is the end anchor")
        flags: dict[str, str] = {}
        envs: dict[str, dict[str, str]] = {}
        labels: list[str] = []
        for step in self.steps:
            for action in step.actions:
                if isinstance(action, FlagAction):
                    flags[action.flag] = action.variant
                elif isinstance(action, ReleaseAction):
                    envs[action.component] = action.env
                else:
                    labels.append(action.label)
        if len(labels) != len(set(labels)):
            raise ValueError(f"{self.id}: checkout labels must be unique")
        # The watchdog re-applies the last step, so it must leave nothing switched on.
        if any(variant != OFF for variant in flags.values()) or any(envs.values()):
            raise ValueError(f"{self.id}: the last step must turn every flag off and clear env")
        return self

    @property
    def span_seconds(self) -> int:
        return self.steps[-1].offset_seconds + self.recovery_seconds


class Catalog(Contract):
    incidents: list[Incident] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self) -> Self:
        ids = [incident.id for incident in self.incidents]
        if len(ids) != len(set(ids)) or "baseline" in ids:
            raise ValueError("incident IDs must be unique and not 'baseline'")
        return self


class Timeline(Contract):
    lead_seconds: Seconds  # traffic ramp-up before the quiet baseline window
    baseline_seconds: Seconds  # quiet window anchored as baseline.start and baseline.end
    gap_seconds: Seconds  # between incidents that share a service, after recovery
    jitter_seconds: Seconds  # random delay before each incident's earliest start
    max_concurrent: Annotated[StrictInt, Field(ge=1)]
    horizon_seconds: Seconds  # every incident must have recovered by then
    settle_seconds: Seconds  # ingestion settle after the last recovery: the end of the run
    # After the run ends, before keys and parity: windows end at run.end, and a backend can still
    # be taking in that last minute.
    keys_after_seconds: Seconds = 180
    watchdog_grace_seconds: Seconds  # after an incident's end, before the watchdog acts


class Transition(Contract):
    at: UTCDateTime
    incident: Identifier
    anchors: list[str]
    actions: list[Action]


class Schedule(Contract):
    seed: int
    started_at: UTCDateTime
    ready_at: UTCDateTime  # keys and sessions start once the run's last minute has settled
    anchors: dict[str, UTCDateTime]
    transitions: list[Transition]
    # By each deadline the watchdog re-applies the incident's last transition if it failed.
    deadlines: dict[str, UTCDateTime]


def build_schedule(
    catalog: Catalog, timeline: Timeline, *, seed: int, started_at: datetime
) -> Schedule:
    """Seeded placement: shuffled order, each incident at its earliest conflict-free time."""
    started_at = utc_datetime(started_at)
    rng = random.Random(seed)
    order = sorted(catalog.incidents, key=lambda incident: incident.id)
    rng.shuffle(order)
    first = timeline.lead_seconds + timeline.baseline_seconds
    placed: list[tuple[Incident, int, int]] = []
    for incident in order:
        start = first + rng.randint(0, timeline.jitter_seconds)
        while True:
            end = start + incident.span_seconds
            overlapping = [
                (other, s, e)
                for other, s, e in placed
                if s < end + timeline.gap_seconds and start < e + timeline.gap_seconds
            ]
            shared = [
                (other, s, e)
                for other, s, e in overlapping
                if set(other.services) & set(incident.services)
            ]
            busy = [(o, s, e) for o, s, e in overlapping if s < end and start < e]
            clash = shared or (busy if len(busy) >= timeline.max_concurrent else [])
            if not clash:
                break
            start = min(e for _, _, e in clash) + timeline.gap_seconds
        placed.append((incident, start, end))
    latest = max(end for _, _, end in placed)
    if latest > timeline.horizon_seconds:
        raise ValueError(
            f"incidents need {latest}s but the horizon is {timeline.horizon_seconds}s; "
            "lengthen the run, allow more concurrency or drop an incident"
        )

    def at(seconds: int) -> datetime:
        return started_at + timedelta(seconds=seconds)

    anchors = {
        "baseline.start": at(timeline.lead_seconds),
        "baseline.end": at(timeline.lead_seconds + timeline.baseline_seconds),
        # Every incident has recovered and its data settled: the end of "the whole run".
        "run.end": at(latest + timeline.settle_seconds),
    }
    transitions: list[Transition] = []
    deadlines: dict[str, datetime] = {}
    for incident, start, _ in placed:
        for step in incident.steps:
            when = at(start + step.offset_seconds)
            names = [f"{incident.id}.{anchor}" for anchor in step.anchors]
            anchors.update(dict.fromkeys(names, when))
            transitions.append(
                Transition(at=when, incident=incident.id, anchors=names, actions=step.actions)
            )
        end = start + incident.steps[-1].offset_seconds
        deadlines[incident.id] = at(end + timeline.watchdog_grace_seconds)
    transitions.sort(
        key=lambda t: (t.at, max(DURATION_RANK[a.kind] for a in t.actions), t.incident)
    )
    return Schedule(
        seed=seed,
        started_at=started_at,
        ready_at=at(latest + timeline.settle_seconds + timeline.keys_after_seconds),
        anchors=dict(sorted(anchors.items(), key=lambda item: (item[1], item[0]))),
        transitions=transitions,
        deadlines=deadlines,
    )
