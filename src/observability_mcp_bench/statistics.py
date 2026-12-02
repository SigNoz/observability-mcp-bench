from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Sequence
from math import comb
from statistics import fmean
from typing import Literal

from .contracts import Contract, SessionResult, Trial


def _mean(values: Sequence[float]) -> float | None:
    return fmean(values) if values else None


def _groups(
    trials: Sequence[Trial], *, include_not_applicable: bool = False
) -> dict[str, list[Trial]]:
    combinations = {(trial.vendor, trial.variant_id, trial.model) for trial in trials}
    if len(combinations) > 1:
        raise ValueError(
            "filter to one vendor, variant, and model before computing quality metrics"
        )
    grouped: dict[str, list[Trial]] = defaultdict(list)
    for trial in trials:
        if trial.quality_eligible or (include_not_applicable and not trial.applicable):
            grouped[trial.question_id].append(trial)
    return dict(grouped)


def pass_rate(trials: Sequence[Trial], *, include_not_applicable: bool = False) -> float | None:
    groups = _groups(trials, include_not_applicable=include_not_applicable)
    return _mean(
        [
            fmean(float(trial.applicable and trial.passed) for trial in group)
            for group in groups.values()
        ]
    )


def pass_at_k(n: int, c: int, k: int) -> float:
    _validate_counts(n, c, k)
    return 1 - (comb(n - c, k) / comb(n, k) if n - c >= k else 0)


def pass_power_k(n: int, c: int, k: int) -> float:
    _validate_counts(n, c, k)
    return comb(c, k) / comb(n, k) if c >= k else 0


def _validate_counts(n: int, c: int, k: int) -> None:
    if any(isinstance(value, bool) or not isinstance(value, int) for value in (n, c, k)):
        raise ValueError("n, c and k must be integers")
    if not 0 <= c <= n or not 1 <= k <= n:
        raise ValueError("require 0 <= c <= n and 1 <= k <= n")


def aggregate_pass_k(
    trials: Sequence[Trial], k: int, *, all_must_pass: bool = False
) -> float | None:
    metric = pass_power_k if all_must_pass else pass_at_k
    return _mean(
        [
            metric(len(group), sum(trial.passed for trial in group), k)
            for group in _groups(trials).values()
        ]
    )


def mean_score(trials: Sequence[Trial]) -> float | None:
    scores = []
    for group in _groups(trials).values():
        score = _mean([trial.score for trial in group if trial.score is not None])
        if score is not None:
            scores.append(score)
    return _mean(scores)


def critical_failure_rate(trials: Sequence[Trial]) -> float | None:
    return _mean(
        [
            fmean(float(trial.critical_failure) for trial in group)
            for group in _groups(trials).values()
        ]
    )


def reliability_by_vendor(trials: Sequence[Trial]) -> dict[str, float]:
    grouped: dict[str, list[Trial]] = defaultdict(list)
    for trial in trials:
        if trial.applicable:
            grouped[trial.vendor].append(trial)
    return {
        vendor: fmean(
            float(trial.result not in {None, SessionResult.INFRASTRUCTURE}) for trial in group
        )
        for vendor, group in grouped.items()
    }


class BootstrapEstimate(Contract):
    estimate: float
    lower: float
    upper: float
    confidence: float
    incidents: int
    questions: int
    resamples: int
    seed: int


class BootstrapDifference(BootstrapEstimate):
    """A paired difference with the same interval metadata as a single estimate."""


def _quantile_sorted(ordered: list[float], probability: float) -> float:
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def incident_bootstrap(
    trials: Sequence[Trial],
    *,
    seed: int,
    resamples: int = 2000,
    confidence: float = 0.95,
    metric: Literal["pass_rate", "score"] = "pass_rate",
) -> BootstrapEstimate | None:
    """Question-balanced quality, resampling whole incidents; unknown below two incidents."""
    if resamples < 1 or not 0 < confidence < 1:
        raise ValueError("need positive resamples and confidence between zero and one")
    clustered: dict[str, list[float]] = defaultdict(list)
    for question_id, group in sorted(_groups(trials).items()):
        incidents = {trial.incident for trial in group}
        if len(incidents) != 1:
            raise ValueError(f"question {question_id} must belong to exactly one incident")
        value = (
            _mean([t.score for t in group if t.score is not None])
            if metric == "score"
            else fmean(float(t.passed) for t in group)
        )
        if value is not None:
            clustered[next(iter(incidents))].append(value)
    if len(clustered) < 2:
        return None
    # Retain every question in a sampled incident, preserving equal question weights even
    # when incidents contain different numbers of questions. Attempts are not independent units.
    clusters = [(sum(clustered[name]), len(clustered[name])) for name in sorted(clustered)]
    rng = random.Random(seed)
    samples = []
    for _ in range(resamples):
        draw = rng.choices(clusters, k=len(clusters))
        samples.append(sum(total for total, _ in draw) / sum(count for _, count in draw))
    samples.sort()
    tail = (1 - confidence) / 2
    return BootstrapEstimate(
        estimate=fmean(value for values in clustered.values() for value in values),
        lower=_quantile_sorted(samples, tail),
        upper=_quantile_sorted(samples, 1 - tail),
        confidence=confidence,
        incidents=len(clusters),
        questions=sum(count for _, count in clusters),
        resamples=resamples,
        seed=seed,
    )


def paired_incident_bootstrap(
    left: Sequence[Trial],
    right: Sequence[Trial],
    *,
    seed: int,
    resamples: int = 2000,
    confidence: float = 0.95,
    metric: Literal["pass_rate", "score"] = "pass_rate",
) -> BootstrapDifference:
    if resamples < 1 or not 0 < confidence < 1:
        raise ValueError("need positive resamples and confidence between zero and one")
    if {trial.model for trial in left} != {trial.model for trial in right}:
        raise ValueError("paired sides must use the same fixed model")
    left_groups, right_groups = _groups(left), _groups(right)
    if not left_groups or left_groups.keys() != right_groups.keys():
        raise ValueError("paired sides must have the same nonempty eligible question set")
    clustered: dict[str, list[float]] = defaultdict(list)
    for question_id, group in left_groups.items():
        other = right_groups[question_id]
        incidents = {trial.incident for trial in [*group, *other]}
        if len(incidents) != 1:
            raise ValueError(f"question {question_id} must belong to exactly one shared incident")
        if metric == "score":
            if any(trial.score is None for trial in [*group, *other]):
                raise ValueError("score bootstrap needs decided scores on both sides")
            a = fmean(trial.score for trial in group if trial.score is not None)
            b = fmean(trial.score for trial in other if trial.score is not None)
        else:
            a, b = fmean(float(t.passed) for t in group), fmean(float(t.passed) for t in other)
        clustered[next(iter(incidents))].append(a - b)
    clusters = [clustered[name] for name in sorted(clustered)]
    rng = random.Random(seed)
    # Repeat whole incidents, retaining every question and both sides inside each draw.
    samples = sorted(
        fmean(value for cluster in rng.choices(clusters, k=len(clusters)) for value in cluster)
        for _ in range(resamples)
    )
    tail = (1 - confidence) / 2
    return BootstrapDifference(
        estimate=fmean(value for cluster in clusters for value in cluster),
        lower=_quantile_sorted(samples, tail),
        upper=_quantile_sorted(samples, 1 - tail),
        confidence=confidence,
        incidents=len(clusters),
        questions=len(left_groups),
        resamples=resamples,
        seed=seed,
    )


class Efficiency(Contract):
    tokens_per_correct_session: float | None
    seconds_per_correct_session: float | None
    calls_per_correct_session: float | None
    turns_per_correct_session: float | None
    cost_per_correct_session: float | None
    all_session_tokens: int
    cost_per_correct_answer: float | None


class EfficiencyComparison(Contract):
    shared_correct_questions: list[str]
    left: Efficiency
    right: Efficiency


def _efficiency(trials: Sequence[Trial], shared: set[str]) -> Efficiency:
    groups = _groups(trials)
    correct = [[trial for trial in groups[q] if trial.passed] for q in sorted(shared)]
    passes = sum(trial.quality_eligible and trial.passed for trial in trials)
    return Efficiency(
        tokens_per_correct_session=_mean(
            [fmean(t.tokens.total for t in group) for group in correct]
        ),
        seconds_per_correct_session=_mean(
            [fmean(t.session_time_seconds for t in group) for group in correct]
        ),
        calls_per_correct_session=_mean([fmean(t.tool_calls for t in group) for group in correct]),
        turns_per_correct_session=_mean([fmean(t.model_turns for t in group) for group in correct]),
        cost_per_correct_session=_mean([fmean(t.cost_usd for t in group) for group in correct]),
        all_session_tokens=sum(trial.tokens.total for trial in trials),
        cost_per_correct_answer=sum(trial.cost_usd for trial in trials) / passes
        if passes
        else None,
    )


def compare_efficiency(left: Sequence[Trial], right: Sequence[Trial]) -> EfficiencyComparison:
    if {trial.model for trial in left} != {trial.model for trial in right}:
        raise ValueError("efficiency sides must use the same fixed model")
    a, b = _groups(left), _groups(right)
    shared = {q for q, group in a.items() if any(t.passed for t in group)} & {
        q for q, group in b.items() if any(t.passed for t in group)
    }
    return EfficiencyComparison(
        shared_correct_questions=sorted(shared),
        left=_efficiency(left, shared),
        right=_efficiency(right, shared),
    )


class TagMetrics(Contract):
    pass_rate: float
    mean_score: float


def tag_metrics(trials: Sequence[Trial]) -> dict[str, TagMetrics]:
    tags: dict[str, list[Trial]] = defaultdict(list)
    _groups(trials)
    for trial in trials:
        if trial.quality_eligible:
            for tag in trial.tags | {f"set:{trial.set}"}:
                tags[tag].append(trial)
    result = {}
    for tag, group in tags.items():
        rate, score = pass_rate(group), mean_score(group)
        if rate is None or score is None:
            raise ValueError(f"tag {tag} has no decided scores")
        result[tag] = TagMetrics(pass_rate=rate, mean_score=score)
    return result
