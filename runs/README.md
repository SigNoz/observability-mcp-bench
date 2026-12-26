# Runs

Each folder holds one run's configuration, answer keys, records, transcripts, grades
and reports. The [comparison report](../comparison.html) uses all 13 runs. Rebuild it from the
repository root with `uv run observability-mcp-bench comparison`. The
[reporting guide](../docs/reporting.md) defines its metrics and its eligibility rules.

All runs use Claude Code 2.1.330, the same 65 questions and three attempts per
question and model, subject to the exclusions in each run card. The requested
graders are `gpt-6.2-sol` and `gpt-6.2-astra` for conditional veto review.

## Claude Opus 5.5

Select **Across vendors** and **Opus 5.5**. The three runs share 64 eligible
questions. Each used its own telemetry. The run cards show which workload
supplied each question and how to verify the evidence offline.

| Vendor | Product and interface | Run card | Report |
|---|---|---|---|
| Datadog | US1 hosted MCP server, 54 tools | [datadog-opus-2026-12-15](datadog-opus-2026-12-15/README.md) | [HTML](datadog-opus-2026-12-15/report.html) · [Markdown](datadog-opus-2026-12-15/report.md) |
| Grafana | Grafana 13.3.1 with Tempo, Loki and Mimir, mcp-grafana 2.3.0 | [grafana-opus-2026-12-16](grafana-opus-2026-12-16/README.md) | [HTML](grafana-opus-2026-12-16/report.html) · [Markdown](grafana-opus-2026-12-16/report.md) |
| SigNoz | SigNoz v0.151.0 with MCP server v1.0.0 | [signoz-opus-2026-12-15](signoz-opus-2026-12-15/README.md) | [HTML](signoz-opus-2026-12-15/report.html) · [Markdown](signoz-opus-2026-12-15/report.md) |

### Verify the Opus runs

All three use `claude-opus-5-5` at medium effort with a fresh workspace and one
read-only server per attempt. Tool discovery and server instructions were enabled.
The limits were 900 seconds and $1.50 in client-reported API-equivalent usage per
session. The amounts in the run cards are usage estimates, separate from billing.
Each run scheduled three attempts at each selected live question's anchor and
three passes over the selected post-incident questions. Grading requested
`xhigh` effort for both judges. The client does not confirm the served grader or effort.

From the repository root, after `uv sync --locked`, run the offline checks.

```sh
uv run --locked --offline pytest tests/test_opus_runs.py
uv run --locked --offline observability-mcp-bench comparison --check
```

The [test](../tests/test_opus_runs.py) reconstructs all 585 graded records from
the streams and saved outputs. It replays the saved judge decisions against the
published keys, without calling a judge. It also reconstructs two smoke sessions
and three ungraded SigNoz sessions. The [SigNoz](signoz-opus-2026-12-15/attempts.jsonl)
and [Grafana](grafana-opus-2026-12-16/attempts.jsonl) journals cover both workloads.
The [Datadog index](datadog-opus-2026-12-15/sessions/sessions.jsonl) lists one row
per graded attempt. The comparison check verifies the generated
reports. To rebuild them, omit `--check`. Each run card links to setup instructions
for a fresh execution, which requires an authorized model budget and new telemetry.

## Claude Haiku 5.5 and Claude Sonnet 5.5

Coralogix and Sentry each have two runs in one row. The comparison opens on the hosted
MCP server for each. Select Coralogix to compare MCP with the CLI, Sentry to compare
hosted and local servers, or SigNoz to compare releases.

| Vendor | Product and interface | Run card | Report |
|---|---|---|---|
| ClickStack | ClickStack 2.46.0, self-hosted, with its built-in MCP server | [clickstack-2026-11-22](clickstack-2026-11-22/README.md) | [HTML](clickstack-2026-11-22/report.html) · [Markdown](clickstack-2026-11-22/report.md) |
| Coralogix | Coralogix EU2 with hosted ws-ai-mcp 2.0.0<br>Coralogix EU2 with cx CLI 0.1.38 | [coralogix-archive-2026-12-13](coralogix-archive-2026-12-13/README.md)<br>[coralogix-cli-2026-12-14](coralogix-cli-2026-12-14/README.md) | [HTML](coralogix-archive-2026-12-13/report.html) · [Markdown](coralogix-archive-2026-12-13/report.md)<br>[HTML](coralogix-cli-2026-12-14/report.html) · [Markdown](coralogix-cli-2026-12-14/report.md) |
| Dash0 | Dash0, hosted, with its hosted MCP server | [dash0-2026-11-21](dash0-2026-11-21/README.md) | [HTML](dash0-2026-11-21/report.html) · [Markdown](dash0-2026-11-21/report.md) |
| Datadog | Datadog, hosted, with its hosted MCP server | [datadog-2026-11-22](datadog-2026-11-22/README.md) | [HTML](datadog-2026-11-22/report.html) · [Markdown](datadog-2026-11-22/report.md) |
| Grafana | Grafana 13.3.1 with Tempo, Loki and Mimir, self-hosted, with mcp-grafana 2.3.0 | [grafana-2026-11-21](grafana-2026-11-21/README.md) | [HTML](grafana-2026-11-21/report.html) · [Markdown](grafana-2026-11-21/report.md) |
| Sentry | Sentry, hosted, with Sentry's hosted MCP server (the comparison's entry)<br>Sentry, hosted, with `@sentry/mcp-server` 0.50.0 run locally | [sentry-hosted-2026-11-24](sentry-hosted-2026-11-24/README.md)<br>[sentry-2026-11-22](sentry-2026-11-22/README.md) | [HTML](sentry-hosted-2026-11-24/report.html) · [Markdown](sentry-hosted-2026-11-24/report.md)<br>[HTML](sentry-2026-11-22/report.html) · [Markdown](sentry-2026-11-22/report.md) |
| SigNoz | SigNoz v0.151.0, self-hosted, with its MCP server v1.0.0 | [signoz-2026-11-23](signoz-2026-11-23/README.md) | [HTML](signoz-2026-11-23/report.html) · [Markdown](signoz-2026-11-23/report.md) |
| SigNoz, older release | SigNoz v0.117.0, self-hosted, with MCP server v0.1.0 | [signoz-v0.117-2026-11-24](signoz-v0.117-2026-11-24/README.md) | [HTML](signoz-v0.117-2026-11-24/report.html) · [Markdown](signoz-v0.117-2026-11-24/report.md) |

## Evidence

[`incidents.yaml`](incidents.yaml) is the common incident catalog. The November
Datadog run and both Sentry runs include copies with different release versions.
Datadog Opus includes the [mapping from questions to workloads](datadog-opus-2026-12-15/keys-provenance.json)
and the rendered windows in its records. Its schedule and actuator logs are unavailable here.
Session records, transcripts and grades are published as recorded apart from the changes
[TRANSCRIPTS.md](TRANSCRIPTS.md) lists.

Current grades live beside their session records, one per session. `.gitignore` here is an
allowlist; add a run's folder to it when saving a new run. Credentials, process IDs and
session work folders stay untracked.
