# Grafana with Claude Opus 5.5

December 16–17, 2026 UTC · [HTML report](report.html) · [Markdown report](report.md) ·
[Comparison](../../comparison.html)

Grafana passed **184 of 195 attempts** on 65 questions, or **94.4%** (95% interval
89.8% to 98.7%). There were 137 clean passes, 47 passes after a tool error,
ten failures and one unresolved answer. All attempts were eligible. Of 2,264
Grafana tool calls, 57 failed. The median session took 40.9 seconds. The client
reported $68.11 in API-equivalent usage for graded attempts, excluding smoke.

## Setup

Grafana OSS 13.3.1 queried Tempo 3.1.1, Loki 3.7.10 and Mimir 3.2.6. The
[self-hosted configuration](config.yaml) used mcp-grafana 2.3.0 with
[46 read-only tools](expected-tools.txt) and [five resources](mcp-tools.json).
The [smoke session](smoke/opus/) and [five alert rules](alerts-created.json)
preceded the scored questions.

Both workloads used a [512 MiB limit](ad-memory.patch) for the ad container
after restarts in the [SigNoz run](../signoz-opus-2026-12-15/README.md#missing-keys).
The JVM heap stayed at 200 MiB and CPU at one core. The [first](ad-check.json)
and [second](recovery/ad-check.json) windows contained 51 and 73 completed full
garbage collections respectively.

## Missing key

The [first workload](schedule.json) supplied [keys](keys.json) and
[192 attempts](sessions/opus/) for 64 questions. The key for
`i3-memory-growth` requires the largest increase to be at least 1.5 times
the next largest. [Email grew by 34.24 MiB and ad by 26.12 MiB](growth-check.json),
a ratio of 1.31. No scored attempt came from this window.

The [second workload](recovery/schedule.json) used fresh storage and the same
seed, 2090821976. [Email grew by 45.75 MiB and ad by 24.51 MiB](recovery/growth-check.json),
a ratio of 1.87. Only [this question](recovery/scope.json) used the
[second key set](recovery/keys.json). All [three attempts](recovery/sessions/opus/)
picked ad and failed. The reference measures growth from the start of the window
to its peak, including email's growth before it restarted.

The [first](actuator.jsonl) and [second](recovery/actuator.jsonl) executions
completed all 42 transitions. Both [first](parity.json) and
[second](recovery/parity.json) parity checks covered 326 minutes per signal.
The [attempt journal](attempts.jsonl) includes all 196 starts and finishes
across both workloads, including the smoke check.

## Quote verification

The [second consumer lag answer](sessions/opus/consumer-lag-alerts-2.json)
named both groups in a table. The [judge's quotes](sessions/opus/consumer-lag-alerts-2.grade.json)
joined text across cells and failed exact verification. That attempt remains
unresolved and counts as a non-pass. A [cart answer](sessions/opus/i11-what-changed-2.grade.json)
passed despite an unverified quote on a noncritical check. Both grades stand.

In November, [similar quote mismatches led to a new grade](../signoz-v0.117-2026-11-24/regrade-2026-11-25/README.md).
For the December runs, we kept the saved decisions and measured the effect of
the unresolved answer, following the [Coralogix CLI approach](../coralogix-cli-2026-12-14/README.md).
If both critical checks were met, Grafana would tie SigNoz at **185 of 195
(94.9%)** overall and **182 of 192** on the shared questions. This is the upper
bound from that one answer. No new judge assessed it.

A separate discrepancy affected all three [checkout latency answers](sessions/opus/checkout-slowest-call-1.json).
They identified `GetProduct`, but Tempo returned 62.1 ms for the quantile.
The [reference](keys.json) was 50.3 ms, putting the estimate outside the 15% tolerance.

## Reproduce

[Verify the streams and grades offline](../README.md#verify-the-opus-runs).
The [publication notes](../TRANSCRIPTS.md) explain path substitutions and the
[separately saved results](large-results/).

For a new authorized run, apply the [memory patch](ad-memory.patch) before the
[November setup](../grafana-2026-11-21/README.md#reproduce). Use this run's
configuration, `--seed 2090821976` with `schedule` and
`--variants opus --passes 3` with `run-questions`. Generate
fresh keys and follow the [eligibility rules](../../docs/reporting.md).
