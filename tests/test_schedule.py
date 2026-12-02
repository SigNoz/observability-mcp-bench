from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from observability_mcp_bench.contracts import Question
from observability_mcp_bench.questions import render_question
from observability_mcp_bench.releases import VERSION_ANNOTATION, release_values
from observability_mcp_bench.schedule import (
    Catalog,
    Incident,
    ReleaseAction,
    Timeline,
    build_schedule,
)

START = datetime(2026, 10, 27, 9, 0, tzinfo=UTC)
TIMELINE = Timeline(
    lead_seconds=900,
    baseline_seconds=3600,
    gap_seconds=600,
    jitter_seconds=300,
    max_concurrent=2,
    horizon_seconds=6 * 3600,
    settle_seconds=900,
    watchdog_grace_seconds=120,
)


def incident(id: str, services: list[str], minutes: int = 20) -> dict[str, Any]:
    flag = {"kind": "flag", "flag": f"{id}-flag"}
    return {
        "id": id,
        "services": services,
        "recovery_seconds": 300,
        "steps": [
            {
                "anchors": ["deploy"],
                "offset_seconds": 0,
                "actions": [{"kind": "release", "component": services[0], "version": "2.0.0"}],
            },
            {"anchors": ["start"], "offset_seconds": 120, "actions": [{**flag, "variant": "on"}]},
            {
                "anchors": ["fix", "end"],
                "offset_seconds": 120 + minutes * 60,
                "actions": [
                    {**flag, "variant": "off"},
                    {"kind": "release", "component": services[0], "version": "2.0.1"},
                ],
            },
        ],
    }


CATALOG = Catalog.model_validate(
    {
        "incidents": [
            incident("payment-release", ["payment", "checkout"]),
            incident("unreachable", ["checkout"]),
            incident("lock", ["product-catalog"]),
            incident("leak", ["email"]),
            incident("logs-stop", ["quote"]),
        ]
    }
)


def test_incidents_sharing_a_service_never_overlap_and_concurrency_is_capped() -> None:
    schedule = build_schedule(CATALOG, TIMELINE, seed=7, started_at=START)
    spans = {
        i.id: (
            schedule.anchors[f"{i.id}.deploy"],
            schedule.anchors[f"{i.id}.end"] + timedelta(seconds=i.recovery_seconds),
        )
        for i in CATALOG.incidents
    }
    a, b = spans["payment-release"], spans["unreachable"]
    assert a[1] + timedelta(seconds=TIMELINE.gap_seconds) <= b[0] or (
        b[1] + timedelta(seconds=TIMELINE.gap_seconds) <= a[0]
    )
    for moment in {start for start, _ in spans.values()}:
        active = sum(start <= moment < end for start, end in spans.values())
        assert active <= TIMELINE.max_concurrent
    baseline_end = schedule.anchors["baseline.end"]
    assert all(start >= baseline_end for start, _ in spans.values())
    assert schedule.anchors["run.end"] == max(end for _, end in spans.values()) + timedelta(
        seconds=900
    )


def test_placement_is_reproducible_per_seed_and_private_to_it() -> None:
    first = build_schedule(CATALOG, TIMELINE, seed=7, started_at=START)
    assert build_schedule(CATALOG, TIMELINE, seed=7, started_at=START) == first
    assert build_schedule(CATALOG, TIMELINE, seed=8, started_at=START).anchors != first.anchors


def test_watchdog_deadlines_follow_each_end_and_transitions_run_in_time_order() -> None:
    schedule = build_schedule(CATALOG, TIMELINE, seed=7, started_at=START)
    for i in CATALOG.incidents:
        end = schedule.anchors[f"{i.id}.end"]
        assert schedule.deadlines[i.id] == end + timedelta(seconds=120)
    times = [transition.at for transition in schedule.transitions]
    assert times == sorted(times)
    assert schedule.transitions[0].anchors[0].endswith(".deploy")


def test_runs_that_cannot_fit_the_horizon_are_refused() -> None:
    short = TIMELINE.model_copy(update={"horizon_seconds": 2 * 3600})
    with pytest.raises(ValueError, match="horizon"):
        build_schedule(CATALOG, short, seed=7, started_at=START)


@pytest.mark.parametrize(
    "change",
    [
        lambda raw: raw["steps"][2]["actions"].pop(0),  # flag left on
        lambda raw: raw["steps"][2]["actions"][1].update(env={"OTEL_LOGS_EXPORTER": "none"}),
        lambda raw: raw["steps"][1].update(anchors=["begin"]),  # no start anchor
        lambda raw: raw["steps"][1].update(offset_seconds=99_999),  # out of order
        lambda raw: [  # two checkouts would log their IDs under one label
            step["actions"].append({"kind": "checkout", "label": "order"})
            for step in raw["steps"][:2]
        ],
    ],
)
def test_incidents_must_end_with_everything_switched_off(change: Any) -> None:
    raw = incident("bad", ["payment"])
    change(raw)
    with pytest.raises(ValidationError):
        Incident.model_validate(raw)


def test_the_run_ends_when_every_incident_has_recovered_and_settled() -> None:
    schedule = build_schedule(CATALOG, TIMELINE, seed=1, started_at=START)
    # Keys wait past the run's end, so a window ending there has reached every backend.
    assert schedule.ready_at == schedule.anchors["run.end"] + timedelta(seconds=180)
    assert all(at < schedule.ready_at for at in schedule.anchors.values())


def test_schedule_anchors_render_question_windows(question: Question) -> None:
    catalog = Catalog.model_validate({"incidents": [incident("checkout-fault", ["checkout"])]})
    schedule = build_schedule(catalog, TIMELINE, seed=1, started_at=START)
    rendered = render_question(question, schedule.anchors)
    start = schedule.anchors["checkout-fault.start"]
    assert rendered.windows["fault"].start == start


def test_releases_change_the_version_without_dropping_chart_or_base_settings() -> None:
    chart = {
        "components": {
            "payment": {
                "env": [
                    {"name": "PAYMENT_PORT", "value": "8080"},
                    {
                        "name": "OTEL_RESOURCE_ATTRIBUTES_EXTRA",
                        "value": "service.criticality=critical",
                    },
                ]
            },
            "quote": {"env": []},
        }
    }
    base = {"components": {"payment": {"envOverrides": [{"name": "LOG_LEVEL", "value": "info"}]}}}
    releases = [
        ReleaseAction(component="payment", version="2.0.0"),
        ReleaseAction(component="quote", version="1.1.0", env={"OTEL_LOGS_EXPORTER": "none"}),
        ReleaseAction(component="payment", version="2.0.1"),
    ]
    values = release_values(releases, base, chart)["components"]
    assert values["payment"]["envOverrides"] == [
        {"name": "LOG_LEVEL", "value": "info"},
        {
            "name": "OTEL_RESOURCE_ATTRIBUTES",
            "value": "service.version=2.0.1,service.criticality=critical",
        },
    ]
    assert values["payment"]["podAnnotations"] == {VERSION_ANNOTATION: "2.0.1"}
    assert {"name": "OTEL_LOGS_EXPORTER", "value": "none"} in values["quote"]["envOverrides"]

    restored = release_values(
        [*releases, ReleaseAction(component="quote", version="1.1.1")], base, chart
    )["components"]["quote"]["envOverrides"]
    assert restored == [{"name": "OTEL_RESOURCE_ATTRIBUTES", "value": "service.version=1.1.1"}]


def test_flags_then_checkouts_then_releases_at_the_same_instant() -> None:
    # A release blocks while it rolls out, a checkout for seconds; neither may delay a flag.
    flag = {"kind": "flag", "flag": "f"}
    release = {"kind": "release", "component": "quote", "version": "2"}
    releasing = {
        "id": "a",
        "services": ["quote"],
        "recovery_seconds": 0,
        "steps": [
            {
                "anchors": ["start"],
                "offset_seconds": 0,
                "actions": [{**release, "env": {"X": "1"}}],
            },
            {"anchors": ["end"], "offset_seconds": 60, "actions": [release]},
        ],
    }
    flagging = {
        "id": "b",
        "services": ["email"],
        "recovery_seconds": 0,
        "steps": [
            {"anchors": ["start"], "offset_seconds": 0, "actions": [{**flag, "variant": "on"}]},
            {"anchors": ["end"], "offset_seconds": 60, "actions": [{**flag, "variant": "off"}]},
        ],
    }
    ordering = {
        "id": "c",
        "services": ["checkout"],
        "recovery_seconds": 0,
        "steps": [
            {
                "anchors": ["start", "end"],
                "offset_seconds": 0,
                "actions": [{"kind": "checkout", "label": "order"}],
            }
        ],
    }
    catalog = Catalog.model_validate({"incidents": [releasing, ordering, flagging]})
    plain = TIMELINE.model_copy(update={"jitter_seconds": 0, "max_concurrent": 3})
    first = build_schedule(catalog, plain, seed=1, started_at=START).transitions[:3]
    assert len({transition.at for transition in first}) == 1
    assert [transition.incident for transition in first] == ["b", "c", "a"]
