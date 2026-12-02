"""Dash0 as a benchmark vendor: its hosted MCP server, check rules for the benchmark's alert
rules, and the per-minute counts the parity check compares with our copy.

Counts come through two read paths: the MCP server's `sql` tool (D0QL, a ClickHouse subset over
`spans` and `logs`; at most 20 rows a query, so parity reads 20-minute chunks) for spans and
logs, and the Prometheus API for one gauge's samples."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import JsonValue

from ..alerts import AlertRule, AlertRules, Evaluation, MetricRule
from ..parity import Queries

# Agent0 hands the question to Dash0's own model; the benchmark grades the agent under test.
AGENT0_TOOLS = (
    "runTask",
    "waitForTask",
    "listAgent0Threads",
    "getAgent0ThreadStatus",
    "getAgent0ThreadContent",
)
# D0QL returns at most 20 rows a query.
PARITY_CHUNK = timedelta(minutes=20)
ORIGIN = "omb-"

Request = Callable[[str, str, Any], Any]
Runner = Callable[[str], list[dict[str, JsonValue]]]


def api_base(region: str) -> str:
    return f"https://api.{region}.aws.dash0.com"


def mcp_url(region: str) -> str:
    return f"{api_base(region)}/mcp"


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def http_request(base: str, token: str, dataset: str) -> Request:
    """Calls to Dash0's REST API, every one scoped to `dataset`."""

    def request(method: str, path: str, body: Any) -> Any:
        url = f"{base}{path}{'&' if '?' in path else '?'}dataset={urllib.parse.quote(dataset)}"
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        call = urllib.request.Request(url, data=data, method=method, headers=headers)
        with urllib.request.urlopen(call, timeout=60) as response:
            text = response.read().decode()
        return json.loads(text) if text else None

    return request


def _markdown_rows(text: str) -> list[dict[str, JsonValue]]:
    """The rows of the Markdown table D0QL results come back as."""
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    if len(lines) < 2:
        return []
    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    header, body = cells[0], [row for row in cells[2:] if len(row) == len(cells[0])]
    return [dict(zip(header, row, strict=True)) for row in body]


def _mcp_call(url: str, token: str, tool: str, arguments: dict[str, Any]) -> str:
    body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        }
    ).encode()
    call = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    # Dash0's MCP server sometimes stalls on one call; parity makes dozens, so retry a few times.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(call, timeout=90) as response:
                raw = response.read().decode()
            break
        except (TimeoutError, urllib.error.URLError):
            if attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))
    if raw.lstrip().startswith(("event:", "data:")):
        raw = "".join(line[5:].strip() for line in raw.splitlines() if line.startswith("data:"))
    reply = json.loads(raw)
    if "error" in reply:
        raise RuntimeError(f"Dash0 MCP {tool}: {reply['error']}")
    result = reply["result"]
    text = " ".join(part.get("text", "") for part in result.get("content", []))
    if result.get("isError"):
        raise RuntimeError(f"Dash0 MCP {tool}: {text[:500]}")
    return text


def parity_runner(region: str, token: str, dataset: str) -> Runner:
    """Runs the queries `PARITY` builds: D0QL through the MCP `sql` tool, or PromQL through the
    Prometheus API, each returning rows of `minute` (Unix seconds) and `rows`."""
    request = http_request(api_base(region), token, dataset)

    def run(query: str) -> list[dict[str, JsonValue]]:
        spec = json.loads(query)
        if "sql" in spec:
            text = _mcp_call(
                mcp_url(region),
                token,
                "sql",
                {
                    "query": spec["sql"],
                    "timeRange": {"from": spec["from"], "to": spec["to"]},
                    "dataset": dataset,
                },
            )
            found = _markdown_rows(text)
            for row in found:
                stamp = datetime.strptime(str(row["minute"]), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
                row["minute"] = int(stamp.timestamp())
            return found
        params = urllib.parse.urlencode(
            {
                "query": spec["promql"],
                "start": spec["start"],
                "end": spec["end"],
                "step": spec["step"],
            }
        )
        reply = request("GET", f"/api/prometheus/api/v1/query_range?{params}", None)
        rows: dict[int, int] = {}
        for series in reply["data"]["result"]:
            for at, value in series["values"]:
                # Each point counts the samples in the minute that ends just after it.
                minute = int(float(at) + 1) - 60
                rows[minute] = rows.get(minute, 0) + round(float(value))
        return [{"minute": minute, "rows": count} for minute, count in sorted(rows.items())]

    return run


def _d0ql(table: str, distinct: bool) -> Callable[[datetime, datetime], str]:
    def query(start: datetime, end: datetime) -> str:
        # D0QL has no toStartOfMinute or INTERVAL, and its time_bucket picks its own step; the
        # timestamp's text cut to the minute is an exact UTC minute key.
        unique = ", uniqExact(concat(trace_id, span_id)) AS distinct_rows" if distinct else ""
        # Nor parseDateTime64BestEffort; plain UTC date-time strings cast implicitly.
        first, last = start.astimezone(UTC), end.astimezone(UTC)
        bounds = (
            f"timestamp >= '{first:%Y-%m-%d %H:%M:%S}' AND timestamp < '{last:%Y-%m-%d %H:%M:%S}'"
        )
        sql = (
            "SELECT substring(toString(timestamp), 1, 16) AS minute, "
            f"count() AS rows{unique} FROM {table} WHERE {bounds} GROUP BY minute ORDER BY minute"
        )
        return json.dumps({"sql": sql, "from": _iso(start), "to": _iso(end)})

    return query


def _gauge_samples(name: str, start: datetime, end: datetime) -> str:
    # A range selector is (t - 1m, t]; evaluating a millisecond before each minute ends makes it
    # [minute, minute + 1m) for millisecond timestamps, the copy's buckets.
    first = start.timestamp() + 60 - 0.001
    return json.dumps(
        {
            "promql": f'sum(count_over_time({{otel_metric_name="{name}"}}[1m]))',
            "start": f"{first:.3f}",
            "end": f"{end.timestamp() - 0.001:.3f}",
            "step": "60",
        }
    )


PARITY = Queries(spans=_d0ql("spans", True), logs=_d0ql("logs", False), metric=_gauge_samples)


def rule_expression(rule: AlertRule | MetricRule, evaluation: Evaluation) -> str:
    window = f"{evaluation.window_seconds}s"
    if isinstance(rule, MetricRule):
        # Attribute keys are labels with their dots as underscores.
        labels = "".join(
            f', {key.replace(".", "_")}="{value}"' for key, value in rule.attributes.items()
        )
        series = f'{{otel_metric_name="{rule.metric}"{labels}}}'
        return f"max(max_over_time({series}[{window}])) > $__threshold"
    selector = f'service_name="{rule.service}", otel_span_kind="{rule.span_kind.upper()}"'
    if rule.measure == "error_count":
        spans = f'{{otel_metric_name="dash0.spans", {selector}, otel_span_status_code="ERROR"}}'
        return f"sum(increase({spans}[{window}])) > $__threshold"
    durations = f'{{otel_metric_name="dash0.spans.duration", {selector}}}'
    return (
        f"histogram_quantile(0.95, sum by (le) (rate({durations}[{window}]))) * 1000 > $__threshold"
    )


def rule_payload(rule: AlertRule | MetricRule, evaluation: Evaluation) -> dict[str, Any]:
    """A Dash0 check rule for one benchmark rule: no notification channel, so nothing is sent."""
    return {
        "id": f"{ORIGIN}{rule.id}",
        "name": rule.name,
        "expression": rule_expression(rule, evaluation),
        "interval": f"{evaluation.every_seconds}s",
        "for": "0s",
        "thresholds": {"failed": rule.above},
        "annotations": {"summary": rule.name},
        "enabled": True,
    }


class Dash0Alerts:
    def __init__(self, request: Request) -> None:
        self.request = request

    def existing(self) -> list[dict[str, Any]]:
        reply = self.request("GET", "/api/alerting/check-rules", None)
        return list(reply if isinstance(reply, list) else reply.get("items", reply.get("data", [])))

    def create(self, rules: AlertRules) -> dict[str, str]:
        """Create every rule; refuses when one of the same name exists. Returns Dash0 IDs."""
        names = {rule.name for rule in rules.rules}
        clash = sorted(names & {existing.get("name") for existing in self.existing()})
        if clash:
            raise RuntimeError(f"rules already exist: {', '.join(clash)}; delete them first")
        created = {}
        for rule in rules.rules:
            reply = self.request(
                "POST", "/api/alerting/check-rules", rule_payload(rule, rules.evaluation)
            )
            created[rule.id] = str((reply or {}).get("id") or f"{ORIGIN}{rule.id}")
        return created

    def delete(self, rules: AlertRules) -> list[str]:
        """Delete every rule named like one of ours and confirm none is left."""
        names = {rule.name for rule in rules.rules}
        ours = [rule for rule in self.existing() if rule.get("name") in names]
        for rule in ours:
            key = rule.get("origin") or rule["id"]
            self.request(
                "DELETE", f"/api/alerting/check-rules/{urllib.parse.quote(str(key))}", None
            )
        left = sorted(rule["name"] for rule in self.existing() if rule.get("name") in names)
        if left:
            raise RuntimeError(f"rules still present after delete: {', '.join(left)}")
        return sorted(str(rule.get("origin") or rule["id"]) for rule in ours)


_DATASET = re.compile(r"^[a-zA-Z0-9_-]{3,26}$")


def valid_dataset(name: str) -> str:
    if not _DATASET.fullmatch(name):
        raise ValueError(f"{name!r} is not a Dash0 dataset name")
    return name
