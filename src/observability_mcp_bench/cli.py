import argparse
import contextlib
import json
import os
import secrets
import shlex
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import get_args

import yaml

from . import comparison, html_report, live, parity, review
from .actuator import (
    ComposeBackend,
    FlagFile,
    KubernetesBackend,
    applied_anchors,
    failed_incidents,
    run_schedule,
    schedule_flags,
    scripted_values,
)
from .alerts import AlertRules, load_alert_rules
from .answer_keys import (
    RunAnswerKeys,
    Runner,
    VendorRequired,
    build_answer_keys,
    clickhouse_command,
    clickhouse_http,
    judge_input,
)
from .config import BenchmarkConfig, CxConnection
from .contracts import (
    AbsoluteWindow,
    Contract,
    JudgeInput,
    JudgeOutput,
    Question,
    RenderedQuestion,
    SessionRecord,
    Vendor,
)
from .grading import answer_identifiers, missing_grounding
from .harness import TranscriptError, claude_code, parse_stream, reclassified, run_session
from .harness.classification import VendorHook
from .judge import MODEL as JUDGE_MODEL
from .judge import VETO_MODEL, codex_judge, codex_veto, grade, mask, needs_veto
from .questions import load_question, render_question
from .report import load_trials, report
from .schedule import Catalog, Schedule, Timeline, build_schedule
from .vendors import clickstack, coralogix, dash0, datadog, grafana, sentry
from .vendors.cx_cli import is_cli_session, post_run_gap
from .vendors.signoz import PARITY as SIGNOZ_PARITY
from .vendors.signoz import SigNozAlerts, http_request

# Vendor-specific call classification, applied after the generic rules (docs/harness.md).
HOOKS: dict[str, VendorHook] = {
    "coralogix": coralogix.classify,
    "datadog": datadog.classify,
    "sentry": sentry.classify,
}

SCHEMAS: dict[str, type[Contract]] = {
    "config": BenchmarkConfig,
    "question": Question,
    "session": SessionRecord,
    "judge-input": JudgeInput,
    "judge-output": JudgeOutput,
}


def render_for_run(
    question: Question, schedule: Schedule, log: Path, values: dict[str, str]
) -> RenderedQuestion:
    """The question as this run asks it; ValueError when its incident failed to inject."""
    if question.tags.incident in failed_incidents(log):
        raise ValueError(f"incident {question.tags.incident} failed to inject")
    return render_question(question, applied_anchors(schedule, log), values)


def copy_runner(url: str | None, command: str | None) -> Runner:
    """Our copy over its HTTP interface (CLICKHOUSE_USER and CLICKHOUSE_PASSWORD if set), or
    through a clickhouse-client command line."""
    if url:
        return clickhouse_http(
            url,
            os.environ.get("CLICKHOUSE_USER", "default"),
            os.environ.get("CLICKHOUSE_PASSWORD", ""),
        )
    return clickhouse_command(shlex.split(command or ""))


def write_private(path: Path, text: str) -> None:
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text(text)


def publish_private(path: Path, text: str, *, replace: bool) -> None:
    """Puts a private file in place whole or not at all, so a stopped command never leaves part
    of one. Without `replace` a file already there is left as it is, and FileExistsError says so."""
    handle, part = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".part")
    try:
        with os.fdopen(handle, "w") as out:
            out.write(text)
        if replace:
            os.replace(part, path)
        else:
            os.link(part, path)
    finally:
        Path(part).unlink(missing_ok=True)


def vendor_parity(
    args: argparse.Namespace, copy: Runner, start: datetime, end: datetime
) -> parity.ParityReport:
    """Compare the copy with SigNoz's ClickHouse, with Dash0 when `--dash0-dataset` is set (its
    read token in DASH0_API_TOKEN), with ClickStack's ClickHouse, with Grafana's Tempo, Loki
    and Mimir on this machine when `--grafana` is set, or with Datadog when `--datadog-site` is
    set (DATADOG_API_KEY and DATADOG_APP_KEY)."""
    metric = args.parity_metric or None
    if args.coralogix:
        if not (token := os.environ.get(coralogix.READ)):
            raise SystemExit(f"set {coralogix.READ}")
        return parity.check(
            copy,
            coralogix.parity_runner(coralogix.http_request(token, region=args.coralogix)),
            "Coralogix",
            coralogix.PARITY,
            start,
            end,
            metric=metric,
        )
    if args.datadog_site:
        vendor = datadog.parity_runner(datadog_request(args.datadog_site))
        return parity.check(
            copy,
            vendor,
            "Datadog",
            datadog.PARITY,
            start,
            end,
            metric=metric,
            copy_queries=parity.COPY_SPAN_ENDS,
        )
    if args.sentry_org:
        vendor = sentry.parity_runner(sentry_request(args), args.sentry_org, args.sentry_project)
        # Sentry takes no metrics, so only spans and logs are compared.
        return parity.check(copy, vendor, "Sentry", sentry.PARITY, start, end, metric=None)
    if args.grafana:
        return parity.check(
            copy,
            grafana.parity_runner(),
            "Grafana",
            grafana.queries(args.grafana_metric),
            start,
            end,
            metric=metric,
            chunk=grafana.PARITY_CHUNK,
        )
    if args.clickstack_clickhouse_command:
        vendor = clickhouse_command(shlex.split(args.clickstack_clickhouse_command))
        return parity.check(
            copy, vendor, "ClickStack", clickstack.PARITY, start, end, metric=metric
        )
    if args.dash0_dataset:
        token = os.environ.get("DASH0_API_TOKEN")
        if not token:
            raise SystemExit("set DASH0_API_TOKEN to a Dash0 token that can read the dataset")
        vendor = dash0.parity_runner(args.dash0_region, token, args.dash0_dataset)
        return parity.check(
            copy, vendor, "Dash0", dash0.PARITY, start, end, metric=metric, chunk=dash0.PARITY_CHUNK
        )
    vendor = clickhouse_command(shlex.split(args.signoz_clickhouse_command))
    return parity.check(copy, vendor, "SigNoz", SIGNOZ_PARITY, start, end, metric=metric)


def datadog_request(site: str) -> datadog.Request:
    """Datadog's API with the setup keys; sessions get their own read-only application key."""
    api_key, app_key = os.environ.get("DATADOG_API_KEY"), os.environ.get("DATADOG_APP_KEY")
    if not api_key or not app_key:
        raise SystemExit("set DATADOG_API_KEY and DATADOG_APP_KEY")
    return datadog.http_request(site, api_key, app_key)


def sentry_request(args: argparse.Namespace) -> sentry.Request:
    token = os.environ.get("SENTRY_API_TOKEN")
    if not token or not args.sentry_project:
        raise SystemExit("set SENTRY_API_TOKEN and --sentry-project with --sentry-org")
    return sentry.http_request(args.sentry_api.rstrip("/"), token)


def print_parity(checked: parity.ParityReport) -> None:
    compared = ", ".join(f"{n} {signal}" for signal, n in checked.compared.items() if n)
    print(
        f"{checked.vendor} parity {checked.start:%Y-%m-%d %H:%M}–{checked.end:%H:%M} UTC "
        f"(minutes compared: {compared}): {len(checked.minutes)} damaged minute-signals"
    )
    for period in checked.periods:
        print(f"  {period.reason}")


def question_vendor(records: Path, record: SessionRecord) -> str:
    """The vendor whose name is masked in evidence: the server name in the session's tools."""
    if is_cli_session(record):
        return "coralogix"
    names = [name.split("__")[1] for name in record.tool_list if name.startswith("mcp__")]
    return names[0] if names else "signoz"


WORK_ROOT_HELP = (
    "ignored, and kept so existing command lines still run: every session runs in a random "
    "directory under the system temporary directory, so no name of the caller's reaches the model"
)


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a whole number of at least 1")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description="O11y MCP Bench utilities")
    subparsers = parser.add_subparsers(dest="command", required=True)
    schema = subparsers.add_parser("schema", help="export a contract's JSON Schema to stdout")
    schema.add_argument("contract", choices=SCHEMAS)
    lint = subparsers.add_parser("lint", help="validate and lint question YAML files")
    lint.add_argument("files", type=Path, nargs="+")
    run = subparsers.add_parser("run-session", help="run one pinned Claude Code session")
    run.add_argument("--config", type=Path, required=True)
    run.add_argument("--variant", required=True)
    run.add_argument("--rendered-question", type=Path, required=True)
    run.add_argument("--run-id", required=True)
    run.add_argument("--work-root", type=Path, help=WORK_ROOT_HELP)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--transcript", type=Path)
    batch = subparsers.add_parser(
        "run-questions", help="render questions from a run and run each variant's sessions"
    )
    batch.add_argument("questions", type=Path, nargs="+", help="question YAML files")
    batch.add_argument("--config", type=Path, required=True)
    batch.add_argument("--variants", nargs="+", required=True)
    batch.add_argument("--passes", type=int, default=1)
    batch.add_argument("--schedule", type=Path, required=True, help="the run's private schedule")
    batch.add_argument("--log", type=Path, required=True, help="the actuator's private log")
    batch.add_argument("--run-id", required=True)
    batch.add_argument("--work-root", type=Path, help=WORK_ROOT_HELP)
    batch.add_argument("--output-dir", type=Path, required=True, help="private records")
    batch.add_argument(
        "--live",
        action="store_true",
        help="ask only the live questions, each at its time; start it beside the actuator",
    )
    batch.add_argument(
        "--resume",
        action="store_true",
        help="skip sessions whose record is already in --output-dir, to continue a stopped run",
    )
    batch.add_argument(
        "--max-concurrent",
        type=positive_int,
        help="at most this many sessions at once, live ones included (default: no limit); a live "
        "question's attempts then go pass by pass, and one that would start more than "
        f"{int(live.LATE.total_seconds())}s after its time is not asked",
    )
    batch.add_argument(
        "--only",
        nargs="+",
        metavar="VARIANT/QUESTION-N",
        help="ask only these attempts (not with --live), e.g. to ask exactly the ones moved aside",
    )
    marks = subparsers.add_parser("grade-sessions", help="grade a run's sessions with the judge")
    marks.add_argument("questions", type=Path, nargs="+", help="question YAML files")
    marks.add_argument("--keys", type=Path, required=True, help="the run's answer keys")
    marks.add_argument("--records", type=Path, required=True, help="run-questions output dir")
    marks.add_argument("--judge-model", default=JUDGE_MODEL)
    marks.add_argument(
        "--veto-model", default=VETO_MODEL, help="the model that confirms a veto before it counts"
    )
    relabel = subparsers.add_parser(
        "relabel-sessions",
        help="classify a run's saved tool calls again, after a classification rule was corrected",
    )
    relabel.add_argument("--records", type=Path, required=True, help="run-questions output dir")
    relabel.add_argument(
        "--write",
        type=Path,
        metavar="BEFORE_DIR",
        help="rewrite the records that change, first copying each as it was under this directory;"
        " without it the changes are only listed",
    )
    summary = subparsers.add_parser(
        "report", help="a Markdown report of a run's graded sessions, or an HTML page with --html"
    )
    summary.add_argument("questions", type=Path, nargs="+", help="question YAML files")
    summary.add_argument("--records", type=Path, required=True, help="run-questions output dir")
    summary.add_argument("--html", type=Path, help="write a self-contained HTML report here")
    summary.add_argument("--keys", type=Path, help="the run's answer keys, for the HTML report")
    summary.add_argument(
        "--title", help="name the report: a heading in Markdown, the page title in HTML"
    )
    summary.add_argument(
        "--configuration-note", help="a configuration caveat to show above the results"
    )
    summary.add_argument(
        "--max-output-chars", type=int, default=4000, help="tool output kept per call in HTML"
    )
    reviewing = subparsers.add_parser(
        "review", help="serve an HTML report on this machine and save the notes you write in it"
    )
    reviewing.add_argument("report", type=Path, help="a page from report --html")
    reviewing.add_argument(
        "--notes", type=Path, help="private JSON of the notes; defaults to <report>.review.json"
    )
    reviewing.add_argument("--port", type=int, default=8642, help="0 picks a free port")
    plan = subparsers.add_parser("schedule", help="place a private incident catalog on a run")
    plan.add_argument("--spec", type=Path, required=True, help="YAML with timeline and incidents")
    plan.add_argument("--start", type=datetime.fromisoformat, required=True)
    plan.add_argument("--seed", type=int, help="defaults to a random seed, kept in the output")
    plan.add_argument("--output", type=Path, required=True)
    act = subparsers.add_parser("actuate", help="apply a schedule to the demo")
    act.add_argument("--schedule", type=Path, required=True)
    act.add_argument("--log", type=Path, required=True, help="private JSONL of applied transitions")
    act.add_argument(
        "--kubernetes", action="store_true", help="the demo from environment/k8s_profile.py"
    )
    act.add_argument("--context", default="docker-desktop", help="--kubernetes: kubectl context")
    act.add_argument("--namespace", default="demo", help="--kubernetes: the demo's namespace")
    act.add_argument("--flag-file", type=Path, help="Compose: the flagd JSON file flagd watches")
    act.add_argument("--compose-file", type=Path, help="Compose: the demo's Compose JSON")
    act.add_argument("--project", help="Compose: the demo's project name")
    act.add_argument("--env-file", type=Path)
    act.add_argument("--reset", action="store_true", help="only switch every scheduled flag off")
    subparsers.add_parser(
        "install-claude-code", help=f"install the pinned Claude Code {claude_code.VERSION}"
    )
    subparsers.add_parser(
        "install-sentry-mcp", help=f"install the pinned {sentry.PACKAGE} {sentry.VERSION} with npm"
    )
    ready = subparsers.add_parser(
        "datadog-ready",
        help="check a Datadog org keeps every span and log searchable and has the run's monitors",
    )
    ready.add_argument("--datadog-site", type=datadog.valid_site, required=True)
    ready.add_argument("--rules", type=Path, required=True, help="environment/alerts.yaml")
    ready.add_argument(
        "--keep-every-span",
        action="store_true",
        help="first add a retention filter indexing 100%% of spans unless one exists",
    )
    keys = subparsers.add_parser("answer-keys", help="compute a run's answer keys from our copy")
    keys.add_argument("questions", type=Path, nargs="+", help="question YAML files")
    keys.add_argument("--schedule", type=Path, required=True, help="the run's private schedule")
    keys.add_argument("--log", type=Path, required=True, help="the actuator's private log")
    keys.add_argument("--output", type=Path, required=True, help="private JSON of the keys")
    vendor = keys.add_mutually_exclusive_group(required=True)
    vendor.add_argument(
        "--signoz-clickhouse-command",
        help="a clickhouse-client command line for SigNoz's ClickHouse: questions whose windows "
        "touch a minute where SigNoz's data differs from the copy are excluded",
    )
    vendor.add_argument(
        "--no-parity", action="store_true", help="skip the SigNoz parity check (not for scoring)"
    )
    vendor.add_argument(
        "--dash0-dataset",
        type=dash0.valid_dataset,
        help="compare the copy with this Dash0 dataset instead; its read token is DASH0_API_TOKEN",
    )
    vendor.add_argument(
        "--clickstack-clickhouse-command",
        help="compare the copy with ClickStack's ClickHouse instead, through this "
        "clickhouse-client "
        f"command line, such as {clickstack.CLICKHOUSE_COMMAND!r}",
    )
    vendor.add_argument(
        "--sentry-org",
        type=sentry.valid_slug,
        help="compare the copy with this Sentry organization's --sentry-project instead; "
        "token in SENTRY_API_TOKEN",
    )
    vendor.add_argument(
        "--grafana",
        action="store_true",
        help="compare the copy with Grafana's Tempo, Loki and Mimir on this machine instead",
    )
    vendor.add_argument(
        "--datadog-site",
        type=datadog.valid_site,
        help="compare the copy with this Datadog site's org instead; keys in DATADOG_API_KEY "
        "and DATADOG_APP_KEY",
    )
    vendor.add_argument(
        "--parity-report",
        type=Path,
        help="exclude questions by a parity report saved earlier with --parity-output, such as "
        "to grade saved sessions after a rubric change while SigNoz is stopped",
    )
    keys.add_argument("--parity-output", type=Path, help="private JSON of the parity report")
    keys.add_argument(
        "--vendor",
        help="the run's vendor, for paths only some vendors key; inferred from the parity option",
    )
    parity_check = subparsers.add_parser(
        "parity", help="compare SigNoz's stored telemetry with our copy, minute by minute"
    )
    parity_check.add_argument("--start", type=datetime.fromisoformat, required=True)
    parity_check.add_argument("--end", type=datetime.fromisoformat, required=True)
    against = parity_check.add_mutually_exclusive_group(required=True)
    against.add_argument("--signoz-clickhouse-command")
    against.add_argument(
        "--dash0-dataset", type=dash0.valid_dataset, help="its read token is DASH0_API_TOKEN"
    )
    against.add_argument("--clickstack-clickhouse-command")
    against.add_argument("--sentry-org", type=sentry.valid_slug, help="token in SENTRY_API_TOKEN")
    against.add_argument("--grafana", action="store_true", help="Tempo, Loki and Mimir")
    against.add_argument(
        "--datadog-site", type=datadog.valid_site, help="keys in DATADOG_API_KEY, DATADOG_APP_KEY"
    )
    parity_check.add_argument("--output", type=Path, help="private JSON of the parity report")
    for target_store in (vendor, against):
        target_store.add_argument(
            "--coralogix",
            choices=coralogix.REGIONS,
            help="Coralogix archive and metrics region, using CORALOGIX_READ_KEY",
        )
    for command in (keys, parity_check):
        command.add_argument("--dash0-region", default="eu-west-1", help="Dash0's AWS region")
        command.add_argument(
            "--sentry-project", help="the Sentry project ID the collector sends to"
        )
        command.add_argument("--sentry-api", default=sentry.API_URL, help="Sentry's API")
        copy = command.add_mutually_exclusive_group(required=True)
        copy.add_argument(
            "--clickhouse-url",
            help="the copy's HTTP interface; CLICKHOUSE_USER and CLICKHOUSE_PASSWORD if set",
        )
        copy.add_argument(
            "--clickhouse-command",
            help="a clickhouse-client command line for the copy, such as docker compose exec",
        )
        command.add_argument(
            "--parity-metric",
            default=parity.METRIC,
            help="a gauge both stores keep, compared sample by sample; empty to skip",
        )
        command.add_argument(
            "--grafana-metric",
            type=grafana.valid_metric,
            default=grafana.GAUGE,
            help="--grafana: Mimir's name for the --parity-metric gauge",
        )
    alerts = subparsers.add_parser(
        "alerts", help="create or delete the benchmark's alert rules in a vendor"
    )
    alerts.add_argument("action", choices=["create", "delete"])
    alerts.add_argument("--rules", type=Path, required=True, help="environment/alerts.yaml")
    target = alerts.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--coralogix", choices=coralogix.REGIONS, help="region using CORALOGIX_SETUP_KEY"
    )
    alerts.add_argument("--coralogix-ids", type=Path, help="private journal of created alert IDs")
    target.add_argument("--url", help="SigNoz base URL; the key is SIGNOZ_API_KEY")
    target.add_argument(
        "--dash0-dataset",
        type=dash0.valid_dataset,
        help="Dash0 dataset; DASH0_API_TOKEN needs All permissions to manage check rules",
    )
    alerts.add_argument("--dash0-region", default="eu-west-1", help="Dash0's AWS region")
    target.add_argument(
        "--clickstack-api",
        help=f"ClickStack's API, such as {clickstack.API_URL}; "
        "the personal key is CLICKSTACK_API_KEY",
    )
    target.add_argument(
        "--sentry-org",
        type=sentry.valid_slug,
        help="Sentry organization; SENTRY_API_TOKEN needs alerts:write, org:read, project:read",
    )
    target.add_argument(
        "--grafana-url",
        help=f"Grafana's URL, such as {grafana.GRAFANA_URL}; "
        f"the {grafana.ADMIN!r} user's password is GRAFANA_ADMIN_PASSWORD",
    )
    target.add_argument(
        "--datadog-site",
        type=datadog.valid_site,
        help="Datadog site; DATADOG_API_KEY and an application key with monitor write access in "
        "DATADOG_APP_KEY",
    )
    alerts.add_argument("--sentry-project", help="the Sentry project ID for the monitors")
    alerts.add_argument("--sentry-api", default=sentry.API_URL, help="Sentry's API")
    alerts.add_argument(
        "--threshold",
        action="append",
        default=[],
        metavar="RULE=VALUE",
        help="set a rule's threshold, for one the file leaves unset",
    )
    compare = subparsers.add_parser("comparison", help="update the canonical comparison report")
    compare.add_argument("--config", type=Path, default=Path("comparison.yaml"))
    compare.add_argument("--output", type=Path, default=Path("comparison.html"))
    compare.add_argument("--check", action="store_true", help="fail if the report needs updating")
    args = parser.parse_args()
    if args.command == "schema":
        print(json.dumps(SCHEMAS[args.contract].model_json_schema(), indent=2))
    elif args.command == "schedule":
        try:
            spec = yaml.safe_load(args.spec.read_text())
            schedule = build_schedule(
                Catalog.model_validate({"incidents": spec["incidents"]}),
                Timeline.model_validate(spec["timeline"]),
                seed=secrets.randbits(32) if args.seed is None else args.seed,
                started_at=args.start,
            )
        except (ValueError, OSError, KeyError) as exc:
            parser.exit(1, f"{exc}\n")
        # The schedule reveals fault times and flag names; keep it private.
        args.output.touch(mode=0o600)
        args.output.chmod(0o600)
        args.output.write_text(schedule.model_dump_json(indent=2) + "\n")
        print(f"{len(schedule.transitions)} transitions; sessions can start at {schedule.ready_at}")
    elif args.command == "actuate":
        schedule = Schedule.model_validate_json(args.schedule.read_text())
        backend: ComposeBackend | KubernetesBackend
        if args.kubernetes:
            environment = Path(__file__).resolve().parents[2] / "environment"
            chart = environment / ".local/k8s/charts/opentelemetry-demo/values.yaml"
            backend = KubernetesBackend(
                ["kubectl", "--context", args.context, "-n", args.namespace],
                [sys.executable, str(environment / "k8s_profile.py"), "render"],
                environment / ".local/k8s/demo.yaml",
                yaml.safe_load((environment / "helm/demo.values.yaml").read_text()),
                yaml.safe_load(chart.read_text()),
            )
        elif args.flag_file and args.compose_file and args.project:
            backend = ComposeBackend(
                FlagFile(args.flag_file), args.compose_file, args.project, args.env_file
            )
        else:
            parser.exit(1, "give --kubernetes, or --flag-file, --compose-file and --project\n")
        if args.reset:
            backend.reset(schedule_flags(schedule))
            return
        if isinstance(backend, KubernetesBackend):
            restored = backend.restore_base()
            print(
                f"base versions restored: {', '.join(restored) or 'all already at base'}",
                flush=True,
            )
        failed = run_schedule(schedule, backend, args.log)
        print(
            f"{len(schedule.transitions)} transitions applied; failed incidents: {sorted(failed)}"
        )
    elif args.command == "answer-keys":
        schedule = Schedule.model_validate_json(args.schedule.read_text())
        values = scripted_values(args.log)
        runner = copy_runner(args.clickhouse_url, args.clickhouse_command)
        implied = (
            "coralogix"
            if args.coralogix
            else "datadog"
            if args.datadog_site
            else "grafana"
            if args.grafana
            else "sentry"
            if args.sentry_org
            else "dash0"
            if args.dash0_dataset
            else "clickstack"
            if args.clickstack_clickhouse_command
            else "signoz"
            if args.signoz_clickhouse_command
            else parity.ParityReport.model_validate_json(args.parity_report.read_text()).vendor
            if args.parity_report
            else None
        )
        if args.vendor and implied and args.vendor.lower() != implied.lower():
            parser.error(f"--vendor {args.vendor} contradicts the parity option's {implied}")
        run_vendor = (args.vendor or implied or "").lower() or None
        if run_vendor is not None and run_vendor not in get_args(Vendor):
            parser.error(
                f"{run_vendor} isn't a vendor the bench knows: {', '.join(get_args(Vendor))}"
            )
        keyed = RunAnswerKeys(keys=[], excluded={})
        windows: dict[str, list[AbsoluteWindow]] = {}
        signals: dict[str, frozenset[parity.Signal]] = {}
        for path in args.questions:
            candidate = load_question(path)
            try:
                rendered = render_for_run(candidate, schedule, args.log, values)
                keyed.keys.append(build_answer_keys(candidate, rendered, runner, run_vendor))
                windows[candidate.id] = list(rendered.windows.values())
                signals[candidate.id] = parity.signals_read(candidate)
            except VendorRequired as exc:
                parser.error(f"{exc}: pass --vendor")
            except ValueError as exc:  # unrenderable, or the run can't key it (Unanswerable)
                keyed.excluded[candidate.id] = str(exc)
        spans = [window for found in windows.values() for window in found]
        if args.parity_report and spans:
            checked = parity.ParityReport.model_validate_json(args.parity_report.read_text())
            first, last = min(w.start for w in spans), max(w.end for w in spans)
            if first < checked.start or last > checked.end:
                parser.error(
                    f"{args.parity_report} compares {checked.start:%Y-%m-%d %H:%M}–"
                    f"{checked.end:%H:%M} UTC, not all of the windows' {first:%Y-%m-%d %H:%M}–"
                    f"{last:%H:%M} UTC"
                )
            keyed = parity.exclude_damaged(keyed, windows, signals, checked)
        elif (
            args.signoz_clickhouse_command
            or args.dash0_dataset
            or args.clickstack_clickhouse_command
            or args.sentry_org
            or args.grafana
            or args.datadog_site
            or args.coralogix
        ) and spans:
            checked = vendor_parity(
                args,
                runner,
                min(window.start for window in spans),
                max(window.end for window in spans),
            )
            print_parity(checked)
            if args.parity_output:
                write_private(args.parity_output, checked.model_dump_json(indent=2) + "\n")
            keyed = parity.exclude_damaged(keyed, windows, signals, checked)
        # Keys reveal each run's answers; keep them private until the run is published.
        write_private(args.output, keyed.model_dump_json(indent=2) + "\n")
        print(f"{len(keyed.keys)} questions keyed; excluded: {sorted(keyed.excluded)}")
    elif args.command == "parity":
        checked = vendor_parity(
            args, copy_runner(args.clickhouse_url, args.clickhouse_command), args.start, args.end
        )
        print_parity(checked)
        if args.output:
            # The report's minutes show when each fault ran; keep it private like the schedule.
            write_private(args.output, checked.model_dump_json(indent=2) + "\n")
    elif args.command == "datadog-ready":
        request = datadog_request(args.datadog_site)
        if args.keep_every_span:
            print(f"span retention filter: {datadog.keep_every_span(request)}")
        rules = AlertRules.model_validate(yaml.safe_load(args.rules.read_text()))
        problems = datadog.readiness(request, rules)
        for problem in problems:
            print(f"not ready: {problem}")
        if problems:
            raise SystemExit(1)
        print("ready: every span and log is kept searchable and the monitors exist")
    elif args.command == "install-claude-code":
        print(claude_code.install())
    elif args.command == "install-sentry-mcp":
        print(sentry.install())
    elif args.command == "alerts":
        try:
            thresholds = {
                rule: float(value)
                for rule, _, value in (item.partition("=") for item in args.threshold)
            }
            # Teardown finds rules by name, so it needs no thresholds.
            rules = (
                load_alert_rules(args.rules, thresholds)
                if args.action == "create"
                else AlertRules.model_validate(yaml.safe_load(args.rules.read_text()))
            )
        except (ValueError, OSError) as exc:
            parser.exit(1, f"{exc}\n")
        client: (
            SigNozAlerts
            | dash0.Dash0Alerts
            | clickstack.ClickStackAlerts
            | grafana.GrafanaAlerts
            | sentry.SentryAlerts
            | datadog.DatadogAlerts
            | coralogix.CoralogixAlerts
        )
        if args.coralogix:
            if not args.coralogix_ids or not (setup_key := os.environ.get(coralogix.SETUP)):
                parser.error("supply --coralogix-ids and CORALOGIX_SETUP_KEY")
            client = coralogix.CoralogixAlerts(
                coralogix.http_request(setup_key, setup=True, region=args.coralogix),
                args.coralogix_ids,
            )
        elif args.datadog_site:
            client = datadog.DatadogAlerts(datadog_request(args.datadog_site))
        elif args.sentry_org:
            client = sentry.SentryAlerts(sentry_request(args), args.sentry_org, args.sentry_project)
        elif args.grafana_url:
            if "GRAFANA_ADMIN_PASSWORD" not in os.environ:
                parser.exit(1, "set GRAFANA_ADMIN_PASSWORD\n")
            client = grafana.GrafanaAlerts(
                grafana.http_request(
                    args.grafana_url.rstrip("/"),
                    grafana.ADMIN,
                    os.environ["GRAFANA_ADMIN_PASSWORD"],
                )
            )
        elif args.clickstack_api:
            if "CLICKSTACK_API_KEY" not in os.environ:
                parser.exit(1, "set CLICKSTACK_API_KEY\n")
            client = clickstack.ClickStackAlerts(
                clickstack.http_request(
                    args.clickstack_api.rstrip("/"), os.environ["CLICKSTACK_API_KEY"]
                )
            )
        elif args.dash0_dataset:
            if "DASH0_API_TOKEN" not in os.environ:
                parser.exit(1, "set DASH0_API_TOKEN\n")
            base = dash0.api_base(args.dash0_region)
            token = os.environ["DASH0_API_TOKEN"]
            client = dash0.Dash0Alerts(dash0.http_request(base, token, args.dash0_dataset))
        else:
            if "SIGNOZ_API_KEY" not in os.environ:
                parser.exit(1, "set SIGNOZ_API_KEY\n")
            client = SigNozAlerts(http_request(args.url.rstrip("/"), os.environ["SIGNOZ_API_KEY"]))
        if args.action == "create":
            print(json.dumps(client.create(rules)))
        else:
            print(f"deleted {len(client.delete(rules))} rules; none left")
    elif args.command == "run-questions":
        config = BenchmarkConfig.model_validate(yaml.safe_load(args.config.read_text()))
        schedule = Schedule.model_validate_json(args.schedule.read_text())
        # Records hold each run's answers and IDs; keep them private until it's published.
        args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        summary = args.output_dir / "sessions.jsonl"
        written = threading.Lock()
        if args.only and args.live:
            parser.error("--only asks chosen attempts of questions that aren't live")
        only = set(args.only or ())
        # A hosted server that limits requests per user (Sentry's: 60 a minute, every session
        # sharing it) serves a few sessions at a time; a live question's passes then take turns.
        slots = threading.BoundedSemaphore(args.max_concurrent) if args.max_concurrent else None

        def ask(
            candidate: Question,
            rendered: RenderedQuestion,
            variant_id: str,
            n: int,
            timed: bool = False,
        ) -> float:
            name = f"{variant_id}/{candidate.id}-{n}"
            line: dict[str, object] = {"question": candidate.id, "variant": variant_id}
            session = None
            try:
                variant = config.resolve(variant_id)
                with slots or contextlib.nullcontext():
                    # A live attempt is timed from when it starts, its turn come: started later
                    # than LATE after its time, "about 10 minutes ago" would no longer be true.
                    lag = None
                    if timed:
                        assert rendered.asked_at is not None
                        lag = (live.clock() - rendered.asked_at).total_seconds()
                        line.update({"pass": n, "start_lag_seconds": round(lag, 1)})

                    def launch_check(started: datetime) -> None:
                        # Again at the prompt's own moment, the session set up and the client
                        # checked, just before the client starts.
                        assert rendered.asked_at is not None
                        late = (started - rendered.asked_at).total_seconds()
                        line["start_lag_seconds"] = round(late, 1)
                        if late > live.LATE.total_seconds():
                            raise live.LateStart(
                                f"not asked: late, {round(late)}s after its time at launch"
                            )

                    if lag is not None and lag > live.LATE.total_seconds():
                        line["error"] = f"not asked: late, {round(lag)}s after its time"
                    else:
                        session = run_session(
                            variant,
                            rendered,
                            run_id=args.run_id,
                            work_root=args.work_root,
                            hook=HOOKS.get(variant.vendor),
                            before_launch=launch_check if timed else None,
                        )
            except (ValueError, OSError) as exc:
                line["error"] = str(exc)[:500]
            if session is not None:
                record = session.record
                folder = args.output_dir / variant_id
                folder.mkdir(mode=0o700, exist_ok=True)
                for suffix, text in (
                    (".json", record.model_dump_json(indent=2) + "\n"),
                    (".stream.jsonl", session.stream_json),
                ):
                    write_private(folder / f"{candidate.id}-{n}{suffix}", text)
                line.update(
                    stop=record.stop_reason,
                    turns=record.model_turns,
                    calls=len(record.tool_calls),
                    tokens=record.tokens.input + record.tokens.output,
                    cache_read=record.tokens.cache_read,
                    cost_usd=record.cost_usd,
                    seconds=round((record.ended_at - record.started_at).total_seconds(), 1),
                )
            with written:
                with summary.open("a") as stream:
                    stream.write(json.dumps(line) + "\n")
                shown = {k: v for k, v in line.items() if k not in {"question", "variant"}}
                print(name, json.dumps(shown), flush=True)

            if (
                session is not None
                and variant.harness is not None
                and isinstance(variant.harness.connection, CxConnection)
            ):
                return post_run_gap(session.record)
            return 0.0

        attempts = [(v, n) for v in args.variants for n in range(1, args.passes + 1)]
        candidates = [load_question(path) for path in args.questions]
        if args.live:

            def ask_live(candidate: Question) -> None:
                try:
                    rendered = live.wait_until_asked(candidate, schedule, args.log)
                except ValueError as exc:
                    print(f"{candidate.id}: not asked ({exc})", flush=True)
                    return
                # Every variant and pass at once, so all of them are asked at the same moment.
                with ThreadPoolExecutor(len(attempts)) as sessions:
                    list(sessions.map(lambda job: ask(candidate, rendered, *job), attempts))

            def ask_live_in_turn(candidate: Question) -> None:
                # Pass by pass (each variant's first, then each one's second, ...), at most
                # --max-concurrent at once, each timed from when it starts.
                ordered = [(v, n) for n in range(1, args.passes + 1) for v in args.variants]
                try:
                    rendered = live.wait_until_asked(candidate, schedule, args.log)
                except ValueError as exc:
                    print(f"{candidate.id}: not asked ({exc})", flush=True)
                    if "its time passed" in str(exc):
                        # Late before any attempt started: each attempt is logged as one that
                        # would have started late, so every one is accounted for.
                        with written, summary.open("a") as stream:
                            stream.writelines(
                                json.dumps(
                                    {"question": candidate.id, "variant": v, "pass": n}
                                    | {"error": f"not asked: late, {exc}"}
                                )
                                + "\n"
                                for v, n in ordered
                            )
                    return
                with ThreadPoolExecutor(args.max_concurrent) as sessions:
                    list(
                        sessions.map(
                            lambda job: ask(candidate, rendered, job[0], job[1], timed=True),
                            ordered,
                        )
                    )

            asked_live = [c for c in candidates if c.ask]
            with ThreadPoolExecutor(max(1, len(asked_live))) as pool:
                list(pool.map(ask_live_in_turn if args.max_concurrent else ask_live, asked_live))
        else:
            values = scripted_values(args.log)
            settings = [config.resolve(v).harness for v in args.variants]
            if all(h and isinstance(h.connection, CxConnection) for h in settings):
                # The serial cx workload alternates models within each pass.
                attempts.sort(key=lambda job: job[1])
            next_start = 0.0
            matched: set[str] = set()
            for candidate in candidates:
                if candidate.ask:
                    print(f"{candidate.id}: live; ask it with --live during the run", flush=True)
                    continue
                try:
                    rendered = render_for_run(candidate, schedule, args.log, values)
                except ValueError as exc:
                    print(f"{candidate.id}: excluded ({exc})", flush=True)
                    continue
                for variant_id, n in attempts:
                    if only and f"{variant_id}/{candidate.id}-{n}" not in only:
                        continue
                    matched.add(f"{variant_id}/{candidate.id}-{n}")
                    # Records are written once a session ends, the stream after the record, so a
                    # stream file means the record is whole.
                    done = args.output_dir / variant_id / f"{candidate.id}-{n}.stream.jsonl"
                    if args.resume and done.exists():
                        continue
                    if (delay := next_start - time.monotonic()) > 0:
                        time.sleep(delay)
                    gap = ask(candidate, rendered, variant_id, n)
                    next_start = time.monotonic() + gap
            for slot in sorted(only - matched):
                print(f"{slot}: not asked (not an attempt of this batch)", flush=True)
    elif args.command == "grade-sessions":
        questions = {q.id: q for q in map(load_question, args.questions)}
        run_keys = RunAnswerKeys.model_validate_json(args.keys.read_text())
        by_question = {k.question_id: k for k in run_keys.keys}
        judge, confirm = codex_judge(args.judge_model), codex_veto(args.veto_model)
        for path in sorted(args.records.glob("*/*.json")):
            if path.name.endswith(".grade.json"):
                continue
            record = SessionRecord.model_validate_json(path.read_text())
            asked, key = questions.get(record.question_id), by_question.get(record.question_id)
            if asked is None or key is None:
                print(f"{path.parent.name}/{path.stem}: no key", flush=True)
                continue
            evidence: list[str] = []
            if any(check.evidence_based for check in key.checks):
                outputs = [call.raw_result_text or "" for call in record.tool_calls]
                vendor_name = question_vendor(args.records, record)
                evidence = mask(outputs, vendor_name, answer=record.final_answer)
            graded_input = judge_input(
                asked, record.rendered_question, key, record.final_answer, evidence
            )
            try:
                reply = judge(graded_input)
                veto = confirm(graded_input, reply) if needs_veto(reply) else None
            except (RuntimeError, ValueError) as exc:
                print(f"{path.parent.name}/{path.stem}: judge failed: {exc}", flush=True)
                continue
            graded = grade(
                asked,
                key,
                graded_input,
                reply,
                judge_model=args.judge_model,
                veto=veto,
                veto_model=args.veto_model,
            )
            sources = [record.rendered_question.text.lower()] + [
                (call.raw_result_text or "").lower() for call in record.tool_calls
            ]
            graded.ungrounded = missing_grounding(answer_identifiers(record.final_answer), sources)
            target = path.with_suffix(".grade.json")
            target.touch(mode=0o600)
            target.write_text(graded.model_dump_json(indent=2) + "\n")
            missed = [v.check_id for v in graded.verdicts if v.verdict != "MET"]
            print(
                f"{path.parent.name}/{path.stem}: {graded.outcome.value} score={graded.score}"
                f" not-met={missed} forbidden={[f.claim_id for f in graded.forbidden]}"
                f" veto={'confirmed' if veto and veto.confirmed else 'no'}",
                flush=True,
            )
    elif args.command == "relabel-sessions":
        changed = 0
        for path in sorted(args.records.glob("*/*.json")):
            if path.name.endswith(".grade.json"):
                continue
            name = f"{path.parent.name}/{path.stem}"
            saved = path.read_text()
            record = SessionRecord.model_validate_json(saved)
            # The session's result also rests on the client's final event, which only the
            # transcript holds. A session the harness stopped may end mid-line, as when it ran.
            try:
                events = parse_stream(
                    path.with_suffix(".stream.jsonl").read_text(),
                    interrupted=record.stop_reason == "wall_clock",
                )
            except (OSError, TranscriptError) as exc:
                print(f"{name}: left as it is, its transcript can't be read: {exc}", flush=True)
                continue
            final = next((event for event in events if event["type"] == "result"), None)
            if (final is not None) != record.result_recorded:
                print(
                    f"{name}: left as it is, its transcript and its record disagree on whether "
                    "the client reported a result",
                    flush=True,
                )
                continue
            again = reclassified(record, final, HOOKS.get(question_vendor(args.records, record)))
            if again == record:
                continue
            changed += 1
            calls = [
                f"{now.name} {was.classification.value} -> {now.classification.value}"
                if was.classification != now.classification
                else f"{now.name} {now.classification.value}, another reason or code"
                for was, now in zip(record.tool_calls, again.tool_calls, strict=True)
                if was != now
            ]
            was_result, now_result = (
                value.value if value else "none"
                for value in (record.session_result, again.session_result)
            )
            print(f"{name}: session {was_result} -> {now_result}; {'; '.join(calls)}", flush=True)
            if args.write:
                # The record as it was is in place, whole, before the record is replaced, whole.
                before = args.write / path.parent.name / path.name
                before.parent.mkdir(parents=True, exist_ok=True)
                try:
                    publish_private(before, saved, replace=False)
                except FileExistsError:
                    # A run stopped between the two steps left the copy of this very record.
                    # The record itself, reached through --write, is no copy of it.
                    if before.samefile(path):
                        parser.error(f"--write leads to the records themselves: {before}")
                    if before.read_text() != saved:
                        parser.error(
                            f"{before} holds another version: {name} was relabelled before"
                        )
                publish_private(path, again.model_dump_json(indent=2) + "\n", replace=True)
        print(f"{changed} records {'rewritten' if args.write else 'would change'}", flush=True)
    elif args.command == "comparison":
        try:
            reports: dict[Path, str] = {}
            canonical = args.output.resolve() == args.config.resolve().with_name("comparison.html")
            reports[args.output] = comparison.render_report(
                args.config, args.output.resolve(), reports=reports if canonical else None
            )
            for path, page in reports.items():
                if args.check:
                    if not path.is_file() or path.read_text() != page:
                        parser.exit(1, f"{path} needs updating; run the comparison command\n")
                else:
                    write_private(path, page)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(args.output)
    elif args.command == "report":
        catalog = {q.id: q for q in map(load_question, args.questions)}
        if args.html:
            report_keys = (
                RunAnswerKeys.model_validate_json(args.keys.read_text()) if args.keys else None
            )
            data = html_report.report_data(
                args.records, catalog, report_keys, max_output_chars=args.max_output_chars
            )
            if args.configuration_note:
                data["run"]["configuration_note"] = args.configuration_note
            page = html_report.render(data, title=args.title)
            # The page embeds answers and tool outputs; keep it private like the records.
            args.html.touch(mode=0o600)
            args.html.chmod(0o600)
            args.html.write_text(page)
            print(args.html)
        else:
            flagged: set[tuple[str, str]] = set()
            if args.title:
                print(f"# {args.title}\n")
            if args.configuration_note:
                print(f"> **Configuration.** {args.configuration_note}\n")
            print(report(load_trials(args.records, catalog, flagged), flagged), end="")
    elif args.command == "review":
        if not args.report.is_file():
            parser.error(f"no report at {args.report}")
        notes = args.notes or review.notes_path(args.report)
        try:
            httpd = review.server(args.report, notes, args.port)
        except ValueError as exc:
            parser.error(f"{notes}: {exc}")
        except OSError as exc:
            parser.error(f"can't listen on port {args.port} ({exc.strerror}); try --port 0")
        print(
            f"Review {args.report.name} at http://127.0.0.1:{httpd.server_address[1]}/"
            f" — notes are saved to {notes}. Ctrl-C stops the server.",
            flush=True,
        )
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            httpd.server_close()
    elif args.command == "run-session":
        try:
            config = BenchmarkConfig.model_validate(yaml.safe_load(args.config.read_text()))
            question = RenderedQuestion.model_validate_json(args.rendered_question.read_text())
            variant = config.resolve(args.variant)
            result = run_session(
                variant,
                question,
                run_id=args.run_id,
                work_root=args.work_root,
                hook=HOOKS.get(variant.vendor),
            )
            args.output.write_text(result.record.model_dump_json(indent=2) + "\n")
            if args.transcript:
                args.transcript.write_text(result.stream_json)
        except (ValueError, OSError, KeyError) as exc:
            parser.exit(1, f"{exc}\n")
    else:
        for path in args.files:
            try:
                load_question(path)
            except (ValueError, OSError) as exc:
                parser.exit(1, f"{path}: {exc}\n")
            print(f"{path}: valid")
