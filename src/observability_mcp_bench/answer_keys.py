"""Answer keys for one run: each question's reference queries, run over our ClickHouse copy."""

from __future__ import annotations

import json
import math
import subprocess
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from string import Formatter
from typing import get_args

from pydantic import JsonValue

from .contracts import (
    Contract,
    Identifier,
    JudgeInput,
    NumericAnswerKey,
    Question,
    RenderedQuestion,
    RubricCheck,
    Vendor,
)

Runner = Callable[[str], list[dict[str, JsonValue]]]


class Unanswerable(ValueError):
    """The run's data can't key this question: the incident's effect isn't in the copy."""


class VendorRequired(Exception):
    """A path is limited to some vendors and the run's vendor isn't known; not an exclusion."""


class PathResult(Contract):
    path_id: Identifier
    rows: int
    # The keyed row, kept so a reviewer can see what each answer key came from.
    row: dict[str, JsonValue] | None = None


class AnswerKeys(Contract):
    question_id: Identifier
    paths: list[PathResult]
    numeric: list[NumericAnswerKey]
    # The question's checks with each data path's facts filled in.
    checks: list[RubricCheck]


class RunAnswerKeys(Contract):
    """Every question's keys for one run; excluded questions are findings, not agent failures."""

    keys: list[AnswerKeys]
    excluded: dict[Identifier, str]


def _number(value: JsonValue, where: str) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise Unanswerable(f"{where} is {value!r}, not a number") from None
    if not math.isfinite(number):
        raise Unanswerable(f"{where} is {value!r}, not a finite number")
    return number


def _fact(value: JsonValue, where: str) -> str:
    if value is None:
        raise Unanswerable(f"{where} is null")
    if isinstance(value, list):
        return ", ".join(_fact(item, where) for item in value) or "none"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    # An empty answer, such as no alert rule firing, is still an answer.
    return str(value) or "none"


def _fill(text: str, facts: dict[str, str]) -> str:
    return "".join(
        literal + (facts[field] if field is not None else "")
        for literal, field, _, _ in Formatter().parse(text)
    )


def build_answer_keys(
    question: Question, rendered: RenderedQuestion, run: Runner, vendor: str | None = None
) -> AnswerKeys:
    """Run every data path the run's vendor holds; raise `Unanswerable` when one finds no
    evidence or keys, and `VendorRequired` when a path is limited and `vendor` is unknown."""
    paths, facts = [], {}
    numeric: list[NumericAnswerKey] = []
    for query in question.reference_queries:
        if query.vendors is not None:
            if vendor is None:
                raise VendorRequired(
                    f"{question.id}/{query.id} is keyed only for {', '.join(query.vendors)}; "
                    "give the run's vendor"
                )
            if vendor.lower() not in get_args(Vendor):
                raise VendorRequired(
                    f"{vendor!r} isn't a vendor the bench knows: {get_args(Vendor)}"
                )
            if vendor.lower() not in query.vendors:
                continue
        rows = run(rendered.reference_queries[query.id])
        where = f"{question.id}/{query.id}"
        if not rows:
            raise Unanswerable(f"{where} returned no rows")
        if not query.answer_keys and not query.facts:
            # An evidence-only path: it must find the effect, and has nothing to key.
            paths.append(PathResult(path_id=query.id, rows=len(rows)))
            continue
        if len(rows) != 1:
            raise Unanswerable(f"{where} returned {len(rows)} rows; keyed paths return one")
        row = rows[0]
        for check_id, spec in query.answer_keys.items():
            value = row.get(spec.column)
            # A list keys each near-tied answer, such as two calls too close to rank.
            values = value if isinstance(value, list) else [value]
            if not values:
                raise Unanswerable(f"{where}.{spec.column} is an empty list")
            numeric.extend(
                NumericAnswerKey(
                    path_id=query.id,
                    check_id=check_id,
                    value=_number(item, f"{where}.{spec.column}"),
                    tolerance=spec.tolerance,
                )
                for item in values
            )
        facts[query.id] = {
            name: _fact(row.get(spec.column), f"{where}.{spec.column}")
            for name, spec in query.facts.items()
        }
        paths.append(PathResult(path_id=query.id, rows=1, row=row))
    checks = []
    for check in question.checks:
        texts = list(dict.fromkeys(_fill(check.text, path_facts) for path_facts in facts.values()))
        if not texts:
            texts = [_fill(check.text, {})]
        # Paths that disagree each give a valid answer, as numeric keys do.
        text = " Equally valid from another data path: ".join(texts)
        checks.append(check.model_copy(update={"text": text}))
    return AnswerKeys(question_id=question.id, paths=paths, numeric=numeric, checks=checks)


def judge_input(
    question: Question,
    rendered: RenderedQuestion,
    keys: AnswerKeys,
    final_answer: str,
    masked_evidence: Sequence[str] = (),
) -> JudgeInput:
    return JudgeInput(
        question=rendered,
        final_answer=final_answer,
        checks=keys.checks,
        forbidden_claims=question.forbidden_claims,
        numeric_answer_keys=keys.numeric,
        rules=question.rules,
        masked_evidence=list(masked_evidence),
    )


def _rows(output: str) -> list[dict[str, JsonValue]]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def clickhouse_http(url: str, user: str = "default", password: str = "") -> Runner:
    """Our copy over ClickHouse's HTTP interface."""

    def run(sql: str) -> list[dict[str, JsonValue]]:
        params = {"default_format": "JSONEachRow", "output_format_json_quote_64bit_integers": "0"}
        request = urllib.request.Request(
            f"{url.rstrip('/')}/?{urllib.parse.urlencode(params)}",
            data=sql.encode(),
            headers={"X-ClickHouse-User": user, "X-ClickHouse-Key": password},
        )
        with urllib.request.urlopen(request, timeout=300) as response:
            return _rows(response.read().decode())

    return run


def clickhouse_command(command: Sequence[str]) -> Runner:
    """Our copy through clickhouse-client, run by `command` (for example `docker compose exec`)."""

    def run(sql: str) -> list[dict[str, JsonValue]]:
        settings = ["--format", "JSONEachRow", "--output_format_json_quote_64bit_integers", "0"]
        args = [*command, *settings, "--query", sql]
        done = subprocess.run(args, capture_output=True, text=True, timeout=300)
        if done.returncode:
            raise RuntimeError(f"clickhouse-client exited {done.returncode}: {done.stderr[-800:]}")
        return _rows(done.stdout)

    return run
