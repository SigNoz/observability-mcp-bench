# Observability MCP Open Benchmark

How well can an AI agent investigate incidents through an observability MCP
server? We tested seven servers on 65 questions about traces, logs, metrics
and alerts from the [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo).
Each attempt gave Claude Code read-only access to one interface.

**[Explore the interactive benchmark](https://signoz.io/observability-mcp-benchmark/)** ·
[Opus 5.5 runs](runs/README.md#claude-opus-55) ·
[Questions and rubrics](questions/public/)

## Results

Each cell shows a Claude model’s pass rate and 95% interval. A dash means we
didn’t test that combination. Follow an interface link for the Haiku and Sonnet
evidence, or an Opus score for that run’s evidence.

| Interface | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 |
|---|---:|---:|---:|
| [ClickStack](runs/clickstack-2026-11-22/README.md) | 75.9% (61.3–84.7) | 76.4% (66.7–82.5) | — |
| [Coralogix hosted MCP](runs/coralogix-archive-2026-12-13/README.md)<br>[Coralogix CLI](runs/coralogix-cli-2026-12-14/README.md) | 70.1% (57.2–80.2)<br>66.7% (50.4–78.8) | 71.3% (62.1–79.5)<br>67.2% (51.3–77.4) | —<br>— |
| [Dash0](runs/dash0-2026-11-21/README.md) | 72.3% (58.5–81.0) | 73.8% (59.1–82.2) | — |
| [Datadog](runs/datadog-2026-11-22/README.md) | 70.8% (57.2–78.8) | 70.6% (58.9–77.6) | [90.6% (83.0–95.8)](runs/datadog-opus-2026-12-15/README.md) |
| [Grafana](runs/grafana-2026-11-21/README.md) | 62.6% (50.9–70.3) | 73.8% (62.9–81.2) | [94.4% (89.8–98.7)](runs/grafana-opus-2026-12-16/README.md) |
| [Sentry hosted](runs/sentry-hosted-2026-11-24/README.md)<br>[Sentry local](runs/sentry-2026-11-22/README.md) | 33.9% (26.0–39.3)<br>30.2% (21.7–40.8) | 36.8% (27.2–46.8)<br>30.2% (21.1–39.3) | —<br>— |
| [SigNoz MCP v1](runs/signoz-2026-11-23/README.md)<br>[SigNoz MCP v0.1](runs/signoz-v0.117-2026-11-24/README.md) | 76.9% (61.9–86.9)<br>62.1% (50.0–69.6) | 78.5% (63.7–87.4)<br>66.2% (53.1–75.0) | [94.9% (86.8–99.5)](runs/signoz-opus-2026-12-15/README.md)<br>— |

Each eligible question carries equal weight. Infrastructure failures are excluded
from pass rate. Open [comparison.html](comparison.html) locally and select
**Shared eligible questions** to compare the same questions across runs.
The report also shows tool errors, latency and client-reported costs.

### What the Opus results mean

On the 64 questions all three runs share, SigNoz passed 182 of 192 attempts,
Grafana 181 and Datadog 174. All three paired 95% intervals include zero.

- One [Grafana answer](runs/grafana-opus-2026-12-16/README.md#quote-verification)
  remains unresolved because the judge’s quotes could not be verified. Counting
  it as a pass would tie SigNoz at 185 of 195 overall.
- Claude Code [refused three Datadog attempts](runs/datadog-opus-2026-12-15/README.md#client-refusals)
  before the first model turn. Six other answers cited [versions carried over
  from an earlier workload](runs/datadog-opus-2026-12-15/README.md#deployment-history).
  Counting those six as passes would give 180 of 192 (93.75%).

## Method

We triggered [15 incidents](questions/scenarios.md) and scripted checkouts,
then sent each workload’s telemetry to the vendor and a reference ClickHouse
instance. Reference queries produced the answer keys. Each question had up to
three attempts per model, each in a [fresh Claude Code session](docs/harness.md).

The [grading rules](docs/offline-core.md) combine numeric checks with a judge’s
assessment of the answer and supporting evidence. The [reporting guide](docs/reporting.md)
explains exclusions, question weighting and how we estimate uncertainty.

## Limitations

Vendors ran on separate workloads, and Opus used different telemetry from
Haiku and Sonnet. Both can affect scores. Coverage also varies. For example,
58 questions passed telemetry checks for Coralogix MCP, and Sentry received
no metrics. The [13 run cards](runs/README.md) document configurations,
exclusions and corrections. See [what we redacted](runs/TRANSCRIPTS.md)
before using the transcripts.

## Reproduce

With Python 3.12+, [uv](https://docs.astral.sh/uv/) and Make, run these commands
from the repository root. Neither command calls a model or queries a vendor.

```sh
make check                                    # Run tests and verify the saved reports
uv run observability-mcp-bench comparison     # Rebuild comparison.html
```

For a live run, follow the [environment setup](environment/README.md) and the
reproduction steps in the vendor’s run card. You’ll need a deployment or vendor
account and access to the agent and grader models.

## Report a misconfiguration

[Open an issue](https://github.com/SigNoz/observability-mcp-bench/issues/new)
with the run, affected session, proposed correction and supporting evidence.

[Repository layout](docs/repository.md) · [Add an evaluation](docs/adding-evals.md) ·
[Contribute](CONTRIBUTING.md)
