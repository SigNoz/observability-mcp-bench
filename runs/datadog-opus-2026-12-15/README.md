# Datadog with Claude Opus 5.5

December 15–16, 2026 UTC · [HTML report](report.html) · [Markdown report](report.md) ·
[Comparison](../../comparison.html)

Datadog passed **174 of 192 eligible attempts** on 64 questions, or **90.6%**
(95% interval 83.0% to 95.8%). There were 153 clean passes, 21 passes after
a tool error and 18 eligible failures. Counting the three client refusals
as unsuccessful gives **174 of 195** on 65 questions, or **89.2%**.

Of 1,439 Datadog tool calls, 21 failed. The median session took 50.7 seconds.
The client reported $89.03 in API-equivalent usage for the 195 attempts,
excluding smoke.

## Setup and workload selection

The [configuration](config.yaml) used Datadog's hosted US1 MCP server with
[54 read-only tools](expected-tools.txt). Since [November](../datadog-2026-11-22/README.md),
the catalog added `get_datadog_entity_schema` and `get_datadog_error_tracking_analytics`.
The [ad container metric](sessions/opus/i3-memory-growth-1.json) shows a 300 MiB
limit during the second workload. Grafana used 512 MiB and SigNoz used 300 MiB
initially and 512 MiB in recovery.

The comparison identified 115 of 192 first queries and counted 114 as accepted.
Looking up the [entity schema](sessions/opus/map-checkout-dependencies-1.json)
is discovery, so the following span aggregation is the first query. A
[RUM search](sessions/opus/s1-user-checkout-failed-2.json) counted as a rejected
query because that feature was unavailable. The [same rule](../../docs/reporting.md)
applies to the November run.

A client subscription limit interrupted the first workload. The [source map](keys-provenance.json)
identifies which workload supplied the [keys](keys.json) and [attempts](sessions/opus/)
for each question. Both used seed 2090821976 in the same organization.

| Workload | Questions | Attempts | Settled telemetry checked per signal |
|---|---|---:|---:|
| First | `i1-release-check`, `i1-fix-release-check`, `i7-release-check`, `i11-release-check` | 12 | [93 minutes](first/parity.json) |
| Second | `i8-release-check` and all 60 post-incident questions | 183 | [326 minutes](second/parity.json) |

The second workload increased release patch numbers by four.

## Pauses and cleanup

Collection paused after [attempt 162](sessions/sessions.jsonl) at the initial
budget limit. Cleanup deleted five monitors and a span retention filter, revoked
an application key and disabled the reader account. Before attempt 163, the
account was re-enabled and the monitors were restored with their original IDs
and definitions. Attempt 163 ran before a subscription pause. The remaining
32 attempts ran after that pause. All 33 completed the third pass using the
original windows and keys.

Three answers mention these events. The [first answer after cleanup](sessions/opus/i14-diagnose-traffic-jump-3.json)
failed on a question that both earlier attempts passed. Its [grade](sessions/opus/i14-diagnose-traffic-jump-3.grade.json)
records a missed critical check on latency and a missed major check on the
source of the traffic. The [product error diagnosis](sessions/opus/i4-diagnose-product-errors-3.json)
and [fix verification](sessions/opus/i8-verify-fix-3.json) both passed.
The records cannot establish whether the cleanup affected any answer.

## Client refusals

Claude Code returned HTTP 429 with `usage_limit_reached` on all three
`i11-release-check` attempts. The MCP server connected, but the client exited
before any model turn or tool call. The [first](sessions/opus/i11-release-check-1.json),
[second](sessions/opus/i11-release-check-2.json) and [third](sessions/opus/i11-release-check-3.json)
records keep their failure grades. The [reporting rules](../../docs/reporting.md)
classify them as infrastructure failures. They were not Datadog rate limits.
The second workload was limited to the 183 attempts that had yet to start.
The first 12 launches, including the three refusals, had already counted
toward the three attempts per question. None was repeated.

## Deployment history

All six answers on [payment](sessions/opus/i1-what-changed-1.json) and
[cart](sessions/opus/i11-what-changed-1.json) named the new version correctly
and cited a previous version from a deployment event. Those events carried
versions from the first workload. The [window check](deployment-history.json)
found only the baseline version before the first new span in each scored window.

| Service | Earlier version in deployment event | Baseline in spans | New version | Baseline spans | New spans |
|---|---|---|---|---:|---:|
| Payment | 3.2.1 | 3.1.0 | 3.2.4 | 222 | 101 |
| Cart | 3.1.1 | 3.1.0 | 3.1.5 | 2,041 | 1,355 |

Two cart answers mentioned both versions. All six failed the rollout check.
The [November exception](../datadog-2026-11-22/README.md#corrections-after-the-sessions-were-recorded)
explicitly applied to that run alone. The December keys retain the common
requirement to identify the version running in the scored window. We preserved
the recorded grades without extending that exception after seeing the answers.

**Upper bound.** If the rollout check also accepted the event predecessors and
every other verdict stayed the same, all six attempts would pass. The one
remaining major miss on the [third cart attempt](sessions/opus/i11-what-changed-3.grade.json)
would not by itself fail that answer. This would give **180 of 192 (93.75%)**,
reducing the gap to SigNoz from 4.17 to 1.04 percentage points on the 64 shared
questions. This scenario does not predict a new judge's decisions.

Telemetry parity covers traces, logs and sample metrics. It cannot establish
that deployment history starts at the workload boundary.

Separately, one [fix verification grade](sessions/opus/i8-verify-fix-1.grade.json)
has an unverified quote for a noncritical check. The check remains unresolved.
The critical check passed and the session remains a recovered pass.

## Reproduce

[Verify the streams and grades offline](../README.md#verify-the-opus-runs).
The [publication notes](../TRANSCRIPTS.md) explain the three masked diagnostic
quotes and [separately saved results](large-results/). The records include
rendered prompts and windows. The source map contains hashes for the original
schedules and actuator logs. Those files and the smoke stream are unavailable
in this archive, so the live anchors cannot be regenerated from it.

For a new authorized run, start with a fresh organization to isolate deployment
history. Follow the [Datadog setup](../../environment/README.md#datadog) and
[November procedure](../datadog-2026-11-22/README.md#reproduce) with this run's
configuration and tool list. Use `--seed 2090821976` with `schedule` and
`--variants opus --passes 3` with `run-questions`.
Generate new keys from the new telemetry and check parity for the scored windows.
