# Runs

Each folder holds one run of the benchmark against one vendor: its configuration, fault
schedule, answer keys, each graded session's record, transcript and grade, and its report. The
[comparison report](../comparison.html) is built from these eight; rebuild it from the
repository root with `uv run observability-mcp-bench comparison`. The
[reporting guide](../docs/reporting.md) defines its metrics and its eligibility rules.

All eight ran the full incident schedule and asked the same 65 questions on Claude Haiku 5.5
and on Claude Sonnet 5.5, three times each apart from the exclusions in each run's card, with
Claude Code 2.1.330, graded by `gpt-6.2-sol` with a `gpt-6.2-astra` veto.

Sentry has two runs, one for each of two MCP server setups, in one row: the comparison shows
the hosted-server run by default. SigNoz has another run, on an older release, which the
comparison holds outside its default view.

| Vendor | Product and MCP server | Run card | Report |
|---|---|---|---|
| ClickStack | ClickStack 2.46.0, self-hosted, with its built-in MCP server | [clickstack-2026-11-22](clickstack-2026-11-22/README.md) | [HTML](clickstack-2026-11-22/report.html) · [Markdown](clickstack-2026-11-22/report.md) |
| Dash0 | Dash0, hosted, with its hosted MCP server | [dash0-2026-11-21](dash0-2026-11-21/README.md) | [HTML](dash0-2026-11-21/report.html) · [Markdown](dash0-2026-11-21/report.md) |
| Datadog | Datadog, hosted, with its hosted MCP server | [datadog-2026-11-22](datadog-2026-11-22/README.md) | [HTML](datadog-2026-11-22/report.html) · [Markdown](datadog-2026-11-22/report.md) |
| Grafana | Grafana 13.3.1 with Tempo, Loki and Mimir, self-hosted, with mcp-grafana 2.3.0 | [grafana-2026-11-21](grafana-2026-11-21/README.md) | [HTML](grafana-2026-11-21/report.html) · [Markdown](grafana-2026-11-21/report.md) |
| Sentry | Sentry, hosted, with Sentry's hosted MCP server (the comparison's entry)<br>Sentry, hosted, with `@sentry/mcp-server` 0.50.0 run locally | [sentry-hosted-2026-11-24](sentry-hosted-2026-11-24/README.md)<br>[sentry-2026-11-22](sentry-2026-11-22/README.md) | [HTML](sentry-hosted-2026-11-24/report.html) · [Markdown](sentry-hosted-2026-11-24/report.md)<br>[HTML](sentry-2026-11-22/report.html) · [Markdown](sentry-2026-11-22/report.md) |
| SigNoz | SigNoz v0.151.0, self-hosted, with its MCP server v1.0.0 | [signoz-2026-11-23](signoz-2026-11-23/README.md) | [HTML](signoz-2026-11-23/report.html) · [Markdown](signoz-2026-11-23/report.md) |
| SigNoz, older release | SigNoz v0.117.0, self-hosted, with MCP server v0.1.0 | [signoz-v0.117-2026-11-24](signoz-v0.117-2026-11-24/README.md) | [HTML](signoz-v0.117-2026-11-24/report.html) · [Markdown](signoz-v0.117-2026-11-24/report.md) |

`incidents.yaml` is the incident catalog and timeline each run's schedule was built from; the
Datadog folder and the two Sentry folders hold their own copy, with other release versions.
Session records, transcripts and grades are published as recorded apart from the changes
[TRANSCRIPTS.md](TRANSCRIPTS.md) lists.

Current grades live beside their session records, one per session. `.gitignore` here is an
allowlist; add a run's folder to it when saving a new run. Credentials, process IDs and
session work folders stay untracked.
