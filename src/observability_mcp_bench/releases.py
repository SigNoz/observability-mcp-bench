"""Helm values for scripted releases of the OpenTelemetry demo chart."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .schedule import ReleaseAction

RESOURCE_ATTRIBUTES = "OTEL_RESOURCE_ATTRIBUTES"
# The chart appends this to its default resource attributes, but a component-level override of
# RESOURCE_ATTRIBUTES replaces both, so a release restates it (e.g. service.criticality).
EXTRA = "OTEL_RESOURCE_ATTRIBUTES_EXTRA"
# k8sattributes copies resource.opentelemetry.io/* annotations onto kubelet metrics and pod logs.
VERSION_ANNOTATION = "resource.opentelemetry.io/service.version"


def release_values(
    releases: Iterable[ReleaseAction], base: Mapping[str, Any], chart: Mapping[str, Any]
) -> dict[str, Any]:
    """Values passed after `base`: each component's latest release so far wins.

    `envOverrides` is a list, so it replaces the base file's list; the base entries are kept.
    """
    latest = {release.component: release for release in releases}
    components: dict[str, Any] = {}
    for name, release in sorted(latest.items()):
        chart_env = chart["components"][name].get("env", [])
        extra = [entry["value"] for entry in chart_env if entry["name"] == EXTRA]
        attributes = ",".join([f"service.version={release.version}", *extra])
        replaced = {RESOURCE_ATTRIBUTES, *release.env}
        kept = [
            entry
            for entry in base.get("components", {}).get(name, {}).get("envOverrides", [])
            if entry["name"] not in replaced
        ]
        components[name] = {
            "envOverrides": [
                *kept,
                {"name": RESOURCE_ATTRIBUTES, "value": attributes},
                *({"name": key, "value": value} for key, value in sorted(release.env.items())),
            ],
            "podAnnotations": {VERSION_ANNOTATION: release.version},
        }
    return {"components": components}
