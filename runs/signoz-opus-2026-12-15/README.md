# SigNoz MCP v1 with Claude Opus 5.5

December 15–16, 2026 UTC · [HTML report](report.html) · [Markdown report](report.md) ·
[Comparison](../../comparison.html)

SigNoz passed **185 of 195 attempts** on 65 questions, or **94.9%** (95% interval
86.8% to 99.5%). There were 179 clean passes, six passes after a tool error and
ten failures. All attempts were eligible. Six of 1,020 SigNoz tool calls failed.
The median session took 26.8 seconds. The client reported $54.77 in API-equivalent
usage for the graded attempts, excluding smoke and the three ungraded sessions.

## Setup

The self-hosted stack ran SigNoz v0.151.0 with the
[server source](https://github.com/SigNoz/signoz-mcp-server/tree/c2b1f319632756ace57114e606ba675914db4413)
used for the [November run](../signoz-2026-11-23/README.md). The report calls
this MCP v1. The [catalog](mcp-tools.json) listed 48 tools. The
[configuration](config.yaml) excluded 14 write tools and the feedback tool,
leaving [33 read-only tools](expected-tools.txt). The [five alert rules](alerts-created.json)
and [smoke session](smoke/opus/) preceded the scored questions.

The [attempt journal](attempts.jsonl) covers all 199 sessions. The driver
stopped after the smoke check because its validation rejected three built-in
client plugins. They matched the November client. Replaying the same saved
session passed the corrected check. No second smoke session ran. The journal's
three original `sessions/opus/i8-release-check` stems now live in [unkeyed/opus/](unkeyed/opus/).

The driver paused for a subscription reset before the final 15 attempts of
the first workload. Lines 345–346 of the [journal](attempts.jsonl) show a gap of
2 hours 7 minutes between `i8-verify-fix-3` and `i9-ad-cpu-3`. These were
post-incident questions with fixed windows and keys.

## Missing keys

The [first workload](schedule.json) supplied [keys](keys.json) and
[183 attempts](sessions/opus/) for 61 questions. Four questions lacked usable
keys. A [second workload](recovery/schedule.json) ran on separate storage with
the same seed, 2090821976. Only the [four affected questions](recovery/scope.json)
used its [keys](recovery/keys.json) and [12 attempts](recovery/sessions/opus/).
Each question contributes three attempts from a single workload.

| Questions | First workload | Second workload |
|---|---|---|
| `i10-diagnose-ad-stalls` and `i10-gc-passes` | The ad container [restarted four times](ad-check.json) at 300 MiB. No complete full garbage collections appeared in the window. | [Raising the limit](recovery/ad-memory.patch) to 512 MiB kept the JVM heap at 200 MiB and CPU at one core. The [window](recovery/ad-check.json) contained 54 complete full collections. |
| `i3-memory-growth` | [Email grew by 36.72 MiB and ad by 32.54 MiB](growth-check.json). Their ratio of 1.13 fell below the required 1.5. | [Email grew by 46.23 MiB and ad by 22.83 MiB](recovery/growth-check.json). All three answers picked ad and failed. |
| `i8-release-check` | [One of 62 calls failed](release-check.json). The key requires at least three failures. The [three timed originals](unkeyed/opus/) have no grades. | [Four of 48 calls failed](recovery/release-check.json). All three sessions used the new live window. |

Both [original](actuator.jsonl) and [second](recovery/actuator.jsonl) workloads
completed all 42 transitions. The [first](parity.json) and
[second](recovery/parity.json) parity checks covered 326 minutes per signal.
No eligible answer was replaced.

## Reproduce

[Verify the streams and grades offline](../README.md#verify-the-opus-runs).
The [publication notes](../TRANSCRIPTS.md) explain path substitutions and the
[separately saved results](large-results/).

For a new authorized run, use the [November setup](../signoz-2026-11-23/README.md#reproduce)
with this run's configuration. Use `--seed 2090821976` with `schedule` and
`--variants opus --passes 3` with `run-questions`.
Only the second workload used the ad memory patch. Generate fresh keys and use
the [eligibility rules](../../docs/reporting.md) to determine any recovery scope.
