"""Vendor-neutral alert rules (environment/alerts.yaml), created in every vendor before warm-up."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, StrictInt, model_validator

from .contracts import Contract, Identifier, NonEmpty

Positive = Annotated[StrictInt, Field(gt=0)]


class Evaluation(Contract):
    every_seconds: Positive
    window_seconds: Positive
    no_data: Literal["ok"]
    notifications: Literal["none"]


class AlertRule(Contract):
    id: Identifier
    # Questions name rules by this; adapters also find their rules by it at teardown.
    name: NonEmpty
    service: NonEmpty
    span_kind: Literal["server"]
    measure: Literal["error_count", "p95_duration_ms"]
    above: Annotated[float, Field(gt=0)] | None
    expected_to_fire: list[Identifier]


class MetricRule(Contract):
    """A rule on a gauge rather than on spans: the highest sample in the window, across the
    series these attributes pick."""

    id: Identifier
    name: NonEmpty
    metric: NonEmpty
    attributes: dict[str, str] = Field(min_length=1)
    measure: Literal["max_value"]
    above: Annotated[float, Field(gt=0)] | None
    expected_to_fire: list[Identifier]


class AlertRules(Contract):
    evaluation: Evaluation
    rules: list[AlertRule | MetricRule] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self) -> Self:
        for field in ("id", "name"):
            values = [getattr(rule, field) for rule in self.rules]
            if len(values) != len(set(values)):
                raise ValueError(f"alert rule {field}s must be unique")
        return self


def load_alert_rules(path: Path, thresholds: Mapping[str, float] | None = None) -> AlertRules:
    """The rules with every threshold set, from the file or `thresholds` (which wins)."""
    rules = AlertRules.model_validate(yaml.safe_load(path.read_text()))
    thresholds = dict(thresholds or {})
    unknown = set(thresholds) - {rule.id for rule in rules.rules}
    if unknown:
        raise ValueError(f"thresholds for unknown rules: {', '.join(sorted(unknown))}")
    resolved = [
        rule.model_copy(update={"above": thresholds.get(rule.id, rule.above)})
        for rule in rules.rules
    ]
    missing = [rule.id for rule in resolved if rule.above is None]
    if missing:
        raise ValueError(f"rules without a threshold: {', '.join(missing)}; pass one for each")
    return rules.model_copy(update={"rules": resolved})
