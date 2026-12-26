"""One comparison report, computed from each dataset's current grades and answer keys."""

from __future__ import annotations

import html
import json
import os
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import PositiveInt

from . import html_report
from .answer_keys import RunAnswerKeys
from .contracts import CallClassification, Contract, Question, SessionRecord, SessionResult, Trial
from .grading import first_unexpected_failure
from .judge import GradedSession
from .questions import load_question
from .report import Attempt, load_attempts, report
from .statistics import (
    BootstrapDifference,
    incident_bootstrap,
    mean_score,
    paired_incident_bootstrap,
    pass_rate,
)
from .tool_roles import first_query
from .vendors.cx_cli import TOOL as CX_LAUNCHER
from .vendors.cx_cli import command_counts, is_cli_session

TEMPLATE = Path(__file__).with_name("comparison.template.html")
# Outcomes of a session's first telemetry query (`tool_roles.first_query`), by trial column code.
FIRST_QUERY = ["accepted", "rejected", "server error", "protective", "infrastructure", "unknown"]
_FIRST_QUERY_CODE = {
    CallClassification.ACCEPTED_WITH_DATA: 0,
    CallClassification.ACCEPTED_EMPTY: 0,
    CallClassification.REJECTED: 1,
    CallClassification.SERVER_ERROR: 2,
    CallClassification.PROTECTIVE_REJECTION: 3,
    CallClassification.INFRASTRUCTURE: 4,
}


# The classifications the tool-call error rate counts as failed: mostly the server's refusals and
# errors, and also the client's own refusal of an `mcp__` name the server does not offer. The rate
# counts calls to the vendor's tools only, and infrastructure-classified calls in neither part.
FAILED_CALLS = frozenset(
    {
        CallClassification.REJECTED,
        CallClassification.SERVER_ERROR,
        CallClassification.PROTECTIVE_REJECTION,
    }
)
# Incident-cluster bootstraps of quality estimates and paired pass-rate differences.
UNCERTAINTY = {"confidence": 0.95, "resamples": 20000, "seed": 20261110}


def call_counts(record: SessionRecord) -> tuple[int, int, int]:
    """The session's failed, infrastructure-classified and total calls to the vendor's tools.

    A vendor tool is one whose name starts with `mcp__`; the client's own tools (tool search, file
    reads, MCP resource listing, shell) say nothing about the server. A call to an `mcp__` name the
    server does not offer, which the client refuses itself, counts by its classification: a
    rejected, so failed, call.
    """
    # The local CLI launcher uses MCP only for transport. Count its exits separately.
    classes = [
        call.classification
        for call in record.tool_calls
        if call.name.startswith("mcp__") and call.name != CX_LAUNCHER
    ]
    failed = sum(c in FAILED_CALLS for c in classes)
    infrastructure = sum(c == CallClassification.INFRASTRUCTURE for c in classes)
    return failed, infrastructure, len(classes)


def call_error_rate(records: list[SessionRecord]) -> float | None:
    """Failed calls to the vendor's tools over its calls except infrastructure-classified ones,
    pooled across sessions."""
    counts = [call_counts(r) for r in records]
    judged = sum(calls - infrastructure for _, infrastructure, calls in counts)
    return sum(failed for failed, _, _ in counts) / judged if judged else None


def first_query_code(record: SessionRecord) -> int | None:
    """The `FIRST_QUERY` index of the session's first telemetry query, None without one."""
    if is_cli_session(record):
        return None
    found = first_query(record.tool_calls)
    if found is None:
        return None
    return (
        FIRST_QUERY.index("unknown")
        if found == "unknown"
        else _FIRST_QUERY_CODE[found.classification]
    )


def calls_after_unexpected_failure(record: SessionRecord, question: Question) -> int | None:
    """Calls the session made after its first unexpected rejected or server-error call."""
    if is_cli_session(record):
        return None
    position = first_unexpected_failure(record.tool_calls, question.expected_errors)
    return None if position is None else len(record.tool_calls) - position - 1


def correct_rate(trials: list[Trial]) -> float | None:
    """Question-balanced share of attempts that passed, infrastructure failures included."""
    by_question: dict[str, list[bool]] = {}
    for t in trials:
        by_question.setdefault(t.question_id, []).append(t.passed)
    rates = [sum(passes) / len(passes) for passes in by_question.values()]
    return sum(rates) / len(rates) if rates else None


class Source(Contract):
    records: Path
    keys: Path


class Rerun(Source):
    passes: PositiveInt


class Dataset(Source):
    id: str
    name: str
    rerun: Rerun | None = None
    rebuild_reports: bool = False
    configuration_note: str | None = None
    comparison_note: str | None = None
    exclude_metrics: bool = False
    short_name: str | None = None
    family: str | None = None
    historical: bool = False
    interface: Literal["mcp", "cli"] = "mcp"
    # The graders this dataset's saved grades were made with, when not the comparison's.
    grading: dict[str, Grader] | None = None


class Grader(Contract):
    model: str
    effort: str


class Comparison(Contract):
    questions: Path
    # The graders of every dataset that names none: the current pins.
    grading: dict[str, Grader]
    datasets: list[Dataset]
    # The dataset the page compares the others with when it opens. Any dataset can be chosen as
    # the reference there; without this, the first dataset shown is.
    reference: str | None = None


def pass_rate_difference(
    candidate: list[Trial], reference: list[Trial]
) -> BootstrapDifference | None:
    """Candidate minus reference pass rate on the questions eligible in both, None without any."""
    if not candidate or {t.model for t in candidate} != {t.model for t in reference}:
        return None
    shared = {t.question_id for t in candidate} & {t.question_id for t in reference}
    if not shared:
        return None
    return paired_incident_bootstrap(
        [t for t in candidate if t.question_id in shared],
        [t for t in reference if t.question_id in shared],
        seed=int(UNCERTAINTY["seed"]),
        resamples=int(UNCERTAINTY["resamples"]),
        confidence=UNCERTAINTY["confidence"],
    )


def quality_intervals(trials: list[Trial]) -> dict[str, Any]:
    """Intervals for the report's two headline quality metrics on exactly these trials."""
    result = {}
    metrics: dict[str, Literal["pass_rate", "score"]] = {
        "pass_rate": "pass_rate",
        "mean_score": "score",
    }
    for field, metric in metrics.items():
        found = incident_bootstrap(
            trials,
            seed=int(UNCERTAINTY["seed"]),
            resamples=int(UNCERTAINTY["resamples"]),
            confidence=UNCERTAINTY["confidence"],
            metric=metric,
        )
        result[field] = found and found.model_dump(
            include={"estimate", "lower", "upper", "questions", "incidents"}
        )
    return result


def check_graders(
    dataset: Dataset, graders: dict[str, Grader], grades: list[GradedSession]
) -> None:
    """Refuse a dataset whose grades name another grader than the page would show for it."""
    for role, recorded in (
        ("primary", {grade.judge_model for grade in grades}),
        # Grades made before the veto model was recorded carry none.
        ("veto", {grade.veto_model for grade in grades if grade.veto_model}),
    ):
        if role in graders and recorded - {graders[role].model}:
            raise ValueError(
                f"{dataset.id}: grades name the {role} grader {', '.join(sorted(recorded))}, "
                f"not {graders[role].model}; give the dataset its own `grading`"
            )


def read_source(
    dataset: Dataset,
    source: Source,
    root: Path,
    questions: dict[str, Question],
    graders: dict[str, Grader],
) -> tuple[list[Attempt], RunAnswerKeys]:
    records = root / source.records
    saved = {p for p in records.glob("*/*.json") if not p.name.endswith(".grade.json")}
    graded = {
        p.with_name(p.name.removesuffix(".grade.json") + ".json")
        for p in records.glob("*/*.grade.json")
    }
    if not saved or saved != graded:
        raise ValueError(f"{dataset.id}: every saved session needs exactly one current grade")
    keys = RunAnswerKeys.model_validate_json((root / source.keys).read_text())
    loaded = list(load_attempts(records, questions, keys))
    check_graders(dataset, graders, [a.grade for a in loaded])
    if any(is_cli_session(a.record) != (dataset.interface == "cli") for a in loaded):
        raise ValueError(f"{dataset.id}: interface differs from the recorded tool catalog")
    if len(loaded) != len(saved):
        raise ValueError(f"{dataset.id}: a saved session's question is missing from the catalog")
    return loaded, keys


def _rerun_pins(a: Attempt) -> tuple[str, str, str, str, tuple[str, ...]]:
    """Compare the recorded invocation, ignoring the binary path and session-local values."""
    record = a.record
    local = {"--mcp-config", "--settings", "--session-id", "--add-dir"}
    options = tuple(v for flag, v in pairwise(record.command_line) if flag not in local)
    return record.variant_id, record.served_model, record.client_version, a.trial.vendor, options


def integrate_rerun(
    original: list[Attempt],
    original_keys: RunAnswerKeys,
    rerun: list[Attempt],
    keys: RunAnswerKeys,
    passes: int,
) -> tuple[list[Attempt], set[str]]:
    """Choose a whole batch per model and question, without consulting answer correctness."""

    def batches(attempts: list[Attempt]) -> dict[tuple[str, str], list[Attempt]]:
        groups: dict[tuple[str, str], list[Attempt]] = defaultdict(list)
        for a in attempts:
            groups[a.record.variant_id, a.question.id].append(a)
        return groups

    scored = {k.question_id for k in original_keys.keys} - set(original_keys.excluded)
    selected = batches(original)
    pins = {_rerun_pins(a) for a in original}
    ids = {a.record.id for a in original}
    for a in rerun:
        record = a.record
        if not (record.model_verified and record.result_recorded and record.usage_complete):
            raise ValueError(f"{record.id}: unverified model or incomplete rerun result or usage")
        if _rerun_pins(a) not in pins:
            raise ValueError(
                f"{record.id}: rerun differs from the original model, client settings or vendor"
            )
        if record.id in ids or a.grade.question_id != record.question_id:
            raise ValueError(f"{record.id}: duplicate session or mismatched rerun grade")
        ids.add(record.id)
    replacements = batches(rerun)
    restored: set[str] = set()
    variants = {variant for variant, _ in selected}
    for pair, batch in replacements.items():
        variant, qid = pair
        if len(batch) != passes or {a.number for a in batch} != set(range(1, passes + 1)):
            raise ValueError(f"{variant}/{qid}: incomplete rerun batch")
        first = batch[0].record
        if any(
            a.record.run_id != first.run_id or a.record.rendered_question != first.rendered_question
            for a in batch[1:]
        ):
            raise ValueError(f"{variant}/{qid}: mixed workloads or prompts in rerun batch")
        prior = selected.get(pair, [])
        if not prior and qid not in original_keys.excluded:
            raise ValueError(f"{variant}/{qid}: no original batch or exclusion")
        if prior and len(prior) != passes:
            raise ValueError(f"{variant}/{qid}: rerun attempt count differs from original")
        if qid in keys.excluded or batch[0].key is None:
            continue
        if qid in scored:
            # Infrastructure affects individual models. Never replace a usable attempt.
            if not any(a.trial.quality_eligible for a in prior) and any(
                a.trial.quality_eligible for a in batch
            ):
                selected[pair] = batch
        else:
            # Telemetry and missing keys affect the whole question. A restored workload
            # must account for every model, even when all its attempts hit infrastructure.
            if not all((model, qid) in replacements for model in variants):
                raise ValueError(f"{qid}: incomplete model coverage for restored question")
            selected[pair] = batch
            restored.add(qid)

    return [a for pair in sorted(selected) for a in selected[pair]], restored


def dataset_results(
    dataset: Dataset,
    root: Path,
    questions: dict[str, Question],
    output: Path,
    graders: dict[str, Grader],
    reports: dict[Path, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, list[Trial]]]:
    records = root / dataset.records
    loaded, keys = read_source(dataset, dataset, root, questions, graders)
    original_ids = sorted({a.record.run_id for a in loaded})
    scored = {key.question_id for key in keys.keys} - set(keys.excluded)
    excluded = dict(keys.excluded)
    if dataset.rerun:
        extra, new_keys = read_source(dataset, dataset.rerun, root, questions, graders)
        loaded, restored = integrate_rerun(loaded, keys, extra, new_keys, dataset.rerun.passes)
        scored.update(restored)
        excluded = {q: reason for q, reason in excluded.items() if q not in scored}
    sessions = [(a.trial, a.record, a.question) for a in loaded]
    trials = [t for t, _, _ in sessions]
    if dataset.exclude_metrics:
        metric_questions = {
            q.id
            for q in questions.values()
            if any("otel.metrics_" in query.sql for query in q.reference_queries)
        }
        scored -= metric_questions
        excluded.update(
            dict.fromkeys(
                sorted(metric_questions), "Metric reference queries are not scored in this run."
            )
        )
    for question_id in sorted({t.question_id for t in trials} - scored):
        excluded.setdefault(question_id, "No answer key is available for this question.")
    if reports is not None and (dataset.rerun or dataset.rebuild_reports):
        data = html_report.from_attempts(loaded, excluded)
        # The original report used these IDs to locate reviewers' browser notes.
        data["run"]["original_ids"] = original_ids
        data["run"]["ids"] = [dataset.id]
        data["run"]["last_session"] = max(a.record.ended_at for a in loaded).isoformat()
        del data["run"]["generated_at"]
        intro = f"# {dataset.name}\n\n"
        if dataset.configuration_note:
            data["run"]["configuration_note"] = dataset.configuration_note
            intro += f"> **Configuration.** {dataset.configuration_note}\n\n"
        reports[records.parent / "report.html"] = html_report.render(data, title=dataset.name)
        flagged = {
            (a.record.variant_id, a.question.id)
            for a in loaded
            if a.grade.ungrounded and a.question.id in scored
        }
        reports[records.parent / "report.md"] = intro + report(
            [t for t in trials if t.question_id in scored], flagged
        )
    result_codes = {
        SessionResult.CLEAN_PASS: 0,
        SessionResult.RECOVERED_PASS: 1,
        SessionResult.FAIL: 2,
        SessionResult.UNRESOLVED: 3,
        SessionResult.INFRASTRUCTURE: 4,
    }
    variants: dict[str, list[list[Any]]] = {}
    commands: dict[str, dict[str, tuple[int, int]]] = {}
    eligible_by_variant: dict[str, list[Trial]] = {}
    rows = []
    for variant in sorted({t.variant_id for t in trials}):
        mine = [t for t in trials if t.variant_id == variant]
        eligible = [t for t in mine if t.question_id in scored and t.quality_eligible]
        attempted = [t for t in mine if t.question_id in scored and t.result is not None]
        eligible_by_variant[variant] = eligible
        if dataset.interface == "cli":
            commands[variant] = command_counts(
                record
                for t, record, _ in sessions
                if t.variant_id == variant and t.question_id in scored
            )
        variants[variant] = [
            [
                t.question_id,
                t.question_id in scored,
                result_codes[t.result],
                t.score,
                t.critical_failure,
                t.session_time_seconds,
                t.tool_calls,
                t.model_turns,
                t.tokens.total,
                t.cost_usd,
                first_query_code(record),
                calls_after_unexpected_failure(record, question),
                *call_counts(record),
            ]
            for t, record, question in sessions
            if t.variant_id == variant and t.result is not None
        ]
        rows.append(
            {
                "dataset": dataset.id,
                "name": dataset.name,
                "variant": variant,
                "models": sorted({t.model for t in mine}),
                "graded": len(mine),
                "eligible": len(eligible),
                "ineligible": len(mine) - len(eligible),
                "questions": len({t.question_id for t in eligible}),
                "passed": sum(t.passed for t in eligible),
                "pass_rate": pass_rate(eligible),
                "correct_rate": correct_rate(attempted),
                "attempted_questions": len({t.question_id for t in attempted}),
                "mean_score": mean_score(eligible),
                "call_error_rate": call_error_rate(
                    [
                        record
                        for t, record, _ in sessions
                        if t.variant_id == variant
                        and t.question_id in scored
                        and t.result is not None
                    ]
                ),
                "results": dict(Counter(t.result.value for t in eligible if t.result)),
                "report": os.path.relpath(records.parent / "report.html", output.parent),
            }
        )
    return (
        rows,
        {
            "id": dataset.id,
            "name": dataset.name,
            "short_name": dataset.short_name or dataset.name,
            "interface": dataset.interface,
            **({"comparison_note": dataset.comparison_note} if dataset.comparison_note else {}),
            "html": os.path.relpath(records.parent / "report.html", output.parent),
            "markdown": os.path.relpath(records.parent / "report.md", output.parent),
            "excluded": excluded,
            "variants": variants,
            **({"commands": commands} if commands else {}),
        },
        eligible_by_variant,
    )


def comparison_views(
    datasets: list[Dataset], variants: dict[str, set[str]] | None = None
) -> list[dict[str, Any]]:
    views = [
        {
            "id": "vendors",
            "name": "Across vendors",
            "datasets": [d.id for d in datasets if not d.historical and d.interface == "mcp"],
        }
    ]
    for family in sorted({d.family for d in datasets if d.family is not None}):
        members = [d for d in datasets if d.family == family]
        # A family with disjoint models can never show a side-by-side comparison.
        if variants is not None:
            coverage = Counter(v for d in members for v in variants[d.id])
            if not any(count >= 2 for count in coverage.values()):
                continue
        if len(members) > 1:
            label = "versions" if any(d.historical for d in members) else "runs"
            if any(d.interface == "cli" for d in members):
                label = "MCP and CLI"
            views.append(
                {
                    "id": f"family:{family}",
                    "name": f"{family} {label}",
                    "datasets": [d.id for d in members],
                }
            )
    views.append(
        {
            "id": "all",
            "name": "All current datasets",
            "datasets": [d.id for d in datasets],
        }
    )
    return [v for v in views if v["datasets"]]


def render_report(
    config_path: Path, output: Path, *, reports: dict[Path, str] | None = None
) -> str:
    config = Comparison.model_validate(yaml.safe_load(config_path.read_text()))
    if not config.datasets or len({d.id for d in config.datasets}) != len(config.datasets):
        raise ValueError("comparison needs a nonempty dataset list with unique IDs")
    root = config_path.resolve().parent
    catalog = [load_question(p) for p in sorted((root / config.questions).glob("*.yaml"))]
    questions = {q.id: q for q in catalog}
    if not questions or len(questions) != len(catalog):
        raise ValueError("comparison needs a nonempty question catalog with unique IDs")
    if config.reference is not None and config.reference not in {d.id for d in config.datasets}:
        raise ValueError(f"comparison reference {config.reference!r} is not a configured dataset")
    results = [
        dataset_results(d, root, questions, output, d.grading or config.grading, reports)
        for d in config.datasets
    ]
    rows = [row for dataset_rows, _, _ in results for row in dataset_rows]
    views = comparison_views(config.datasets, {d["id"]: set(d["variants"]) for _, d, _ in results})
    interval_cache: dict[tuple[str, str, tuple[str, ...]], dict[str, Any]] = {}

    def intervals(dataset_id: str, variant: str, trials: list[Trial]) -> dict[str, Any]:
        key = (dataset_id, variant, tuple(sorted({t.question_id for t in trials})))
        if key not in interval_cache:
            interval_cache[key] = quality_intervals(trials)
        return interval_cache[key]

    eligible_by_dataset = {d["id"]: eligible for _, d, eligible in results}
    for dataset_rows, dataset, eligible in results:
        # Any dataset can be the reference, so each holds its paired difference from every other.
        dataset["differences"] = {}
        dataset["intervals"] = {"native": {}, "shared": {}}
        for row in dataset_rows:
            row["intervals"] = intervals(dataset["id"], row["variant"], eligible[row["variant"]])
            dataset["intervals"]["native"][row["variant"]] = row["intervals"]
            for other, reference in eligible_by_dataset.items():
                if other == dataset["id"]:
                    continue
                found = pass_rate_difference(
                    eligible[row["variant"]], reference.get(row["variant"], [])
                )
                if found:
                    dataset["differences"].setdefault(other, {})[row["variant"]] = found.model_dump(
                        include={"estimate", "lower", "upper", "questions", "incidents"}
                    )
    for view in views:
        members = [(d, eligible) for _, d, eligible in results if d["id"] in view["datasets"]]
        for variant in sorted({v for d, _ in members for v in d["variants"]}):
            present = [(d, eligible[variant]) for d, eligible in members if variant in eligible]
            shared = set.intersection(*({t.question_id for t in ts} for _, ts in present))
            for dataset, trials in present:
                by_model = dataset["intervals"]["shared"].setdefault(view["id"], {})
                by_model[variant] = intervals(
                    dataset["id"], variant, [t for t in trials if t.question_id in shared]
                )
    labels = {
        "claude-haiku-5-5": "Haiku 5.5",
        "claude-sonnet-5-5": "Sonnet 5.5",
        "claude-opus-5-5": "Opus 5.5",
        "claude-sonnet-4-6": "Sonnet 4.6",
    }
    model_labels = {}
    for variant in sorted({r["variant"] for r in rows}):
        models = sorted({model for r in rows if r["variant"] == variant for model in r["models"]})
        model_labels[variant] = f"{variant} · " + ", ".join(labels.get(m, m) for m in models)
    data = {
        "grading": {
            configured.id: {
                name: grader.model_dump()
                for name, grader in (configured.grading or config.grading).items()
            }
            for configured in config.datasets
        },
        "datasets": len(config.datasets),
        "graded": sum(r["graded"] for r in rows),
        "eligible": sum(r["eligible"] for r in rows),
        "rows": rows,
        "interactive": {
            "datasets": [dataset for _, dataset, _ in results],
            "reference": config.reference,
            "uncertainty": UNCERTAINTY,
            "models": model_labels,
            "views": views,
            "questions": {
                q.id: {
                    "id": q.id,
                    "incident": q.tags.incident,
                    "text": q.text,
                    "task": q.tags.task_type,
                    "capabilities": q.tags.capability,
                }
                for q in questions.values()
            },
            "trial_columns": [
                "question",
                "scored",
                "result",
                "score",
                "critical_failure",
                "seconds",
                "calls",
                "turns",
                "tokens",
                "cost",
                "first_query",
                "calls_after_unexpected_failure",
                "failed_calls",
                "infrastructure_calls",
                "vendor_calls",
            ],
            "first_query": FIRST_QUERY,
        },
    }
    table = []
    for row in rows:
        link = html.escape(row["report"], quote=True)
        cells = f'<td><a href="{link}">{html.escape(row["name"])}</a></td>'
        values = [
            row["variant"],
            ", ".join(row["models"]),
            row["graded"],
            row["eligible"],
            row["questions"],
            row["passed"],
        ]
        cells += "".join(f"<td>{html.escape(str(v))}</td>" for v in values)
        for field in ["pass_rate", "correct_rate", "mean_score"]:
            value = row[field]
            label = "—" if value is None else f"{100 * value:.2f}%"
            rate = 0 if value is None else 100 * value
            if field in row["intervals"]:
                found = row["intervals"][field]
                label += (
                    f"<br><small>95% interval [{100 * found['lower']:.2f}%, "
                    f"{100 * found['upper']:.2f}%] · {found['incidents']} groups</small>"
                    if found
                    else "<br><small>95% interval unavailable: fewer than 2 groups</small>"
                )
            cells += f'<td><span class="bar" style="--rate:{rate:.8f}%">{label}</span></td>'
        error_rate = row["call_error_rate"]
        cells += "<td>" + ("—" if error_rate is None else f"{100 * error_rate:.2f}%") + "</td>"
        table.append(f"<tr>{cells}</tr>")
    # One entry for each set of graders in use, naming its datasets when there is more than one.
    by_pins: dict[str, list[str]] = {}
    for configured in config.datasets:
        graders = configured.grading or config.grading
        label = "; ".join(f"{name}: {g.model} at {g.effort}" for name, g in graders.items())
        by_pins.setdefault(label, []).append(configured.short_name or configured.name)
    pins = (
        next(iter(by_pins))
        if len(by_pins) == 1
        else ". ".join(f"{', '.join(names)}: {label}" for label, names in by_pins.items())
    )
    replacements = {
        "__SUMMARY__": f"{data['datasets']} datasets · {len(rows)} run/model variants · "
        f"{data['graded']:,} graded answers · {data['eligible']:,} eligible trials",
        "__PINS__": html.escape(pins),
        "__ROWS__": "\n".join(table),
        "__REPORT_LINKS__": "\n".join(
            "<li><strong>"
            + html.escape(d["name"])
            + '</strong><span><a href="'
            + html.escape(d["html"], quote=True)
            + '">HTML report</a> · <a href="'
            + html.escape(d["markdown"], quote=True)
            + '">Markdown report</a></span></li>'
            for _, d, _ in results
        ),
        "__DATA__": json.dumps(
            data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).replace("<", "\\u003c"),
    }
    page = TEMPLATE.read_text()
    for marker, value in replacements.items():
        page = page.replace(marker, value)
    return page
