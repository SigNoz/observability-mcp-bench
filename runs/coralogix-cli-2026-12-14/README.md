# Coralogix CLI 0.1.38

[HTML report](report.html) · [Markdown report](report.md) · [Comparison](../../comparison.html) · [Hosted MCP run](../coralogix-archive-2026-12-13/README.md)

Both models scored on 64 of 65 questions. Haiku passed 127 of 184 eligible attempts
and Sonnet passed 129 of 188. Giving each question equal weight yields 66.7% and 67.2%.
Eight Haiku attempts and four Sonnet attempts hit rate limits.

## Comparing the interfaces

The default comparison uses Coralogix hosted MCP. Select **Coralogix MCP and CLI** and
**Shared eligible questions** to compare the same 57 questions on both interfaces.

| Model | Hosted MCP | CLI | CLI minus MCP, percentage points (95% interval) |
|---|---:|---:|---:|
| Haiku 5.5 | 69.59% | 63.16% | −6.43 (−14.74 to 0.00) |
| Sonnet 5.5 | 70.76% | 65.50% | −5.26 (−14.53 to +0.62) |

The Haiku interval ends at zero to the precision shown. The Sonnet interval spans zero.
The original workloads ran separately.
The repeats shared a workload, and concurrency differed between runs. These gaps cannot
isolate the effect of the interface.

**Quote verification affects this comparison.** The launcher returns stdout and stderr
inside JSON. Escaped newlines and quotation marks can prevent a match. Of 30 unverified
quotes across 24 CLI sessions, 23 occur verbatim in the decoded output of the same
session. Finding a quote there does not establish that the answer meets the rubric.

Four eligible Haiku attempts and seven eligible Sonnet attempts on these 57 questions
remained unresolved and count as non-passes. Hosted MCP had none. As an upper bound,
counting all 11 as passes would narrow the CLI gaps to −2.92 points for Haiku and
−1.17 for Sonnet. The table uses the recorded grades.

An executed command can fail on syntax before reaching the service. On the CLI's 64
scored questions, 589 of 4,418 Haiku commands (13.3%) and 329 of 2,320 Sonnet commands
(14.2%) exited with a nonzero status. These counts include discovery commands and exclude
infrastructure responses, launcher denials and client file reads. MCP tool error rate
does not apply. See [metric definitions](../../docs/reporting.md).

## Setup

Claude Code 2.1.330 ran each model at medium effort with a 900-second limit and a $1.50
client-reported cap per session. The [configuration](config.yaml) grants one local
launcher for the signed `cx` binary. Claude supplies arguments and sees stdout, stderr
and exit status. The launcher uses stdio for local transport. All vendor access from
these sessions went through the CLI. See the [harness](../../docs/harness.md#coralogix-cli)
and [transcript policy](../TRANSCRIPTS.md).

The EU2 team used managed archives for logs and traces and the same read permissions as
the hosted MCP run. The [schedule](schedule.json) used seed 1143481769. The
[actuator log](actuator.jsonl) records the actual changes. The collector used its
five-second export timeout. All 307 minutes per signal passed [parity](parity.json).

The six clients for each live question started together. Fourteen of the 30 timed sessions
and two of the 360 serial post-run sessions encountered HTTP 429. For each post-run
question the client alternated Haiku and Sonnet for three passes. It waited at least five
seconds after each session. After a rate limit it waited at least 60 seconds or the
longer reported Retry-After. No delays were
inserted between individual commands.

## Corrections after the sessions were recorded

- All three original Haiku attempts on each of `i1-fix-release-check` and `i7-release-check`
  hit rate limits. Both complete batches were repeated on a fresh EU2 team using the
  [second schedule](corrections-2026-12-14/schedule.json) with seed 4206806487 and a
  30-second export timeout. This was the same team and workload used to repeat the
  affected MCP questions. Three CLI clients started together for I7. At the I1 fix
  offset, three CLI clients and six MCP clients started together. All three CLI I1
  attempts and one I7 attempt were eligible. The other two I7 attempts
  hit rate limits. Both batches now count in the run. Sonnet retained its original
  sessions and keys. See the [selection rule](../../docs/reporting.md).
- The original `i10-diagnose-ad-stalls` traffic ratio was 0.1021, outside the reference
  query’s 0.67–1.5 range. It produced no answer key. The [six attempts](unkeyed/)
  have no grades. The repeat produced a key, but from 19:31 to 19:32 UTC the archive
  returned 3,019 logs against 2,686 locally, 12.4% above the copy. The 10% tolerance
  excludes the six new grades from scoring. The [parity report](corrections-2026-12-14/parity.json)
  covers this interval.

The [original sessions](sessions/) and [keys](keys.json) remain available. The
[repeated sessions](corrections-2026-12-14/sessions/) use [their own keys](corrections-2026-12-14/keys.json).
The [unchecked keys](corrections-2026-12-14/keys-unchecked.json) retain the I10 reference.
The correction key files cover only the questions repeated through the CLI. The report
integrates qualifying batches once.

## Limitations

- No prescribed question window overlapped the previous workload. Some agents chose wider
  time ranges. In the original 390 sessions, 17 returned earlier timestamps in 235 event
  rows or 18 metric points, and 12 answers cited December 13. Aggregate results may also
  include earlier data. These sessions retain their original grades. The counts and the
  original I10 traffic ratio come from run-time checks. The underlying audit files and
  telemetry copy are outside this release.
- `cx infra resources types` reported that infrastructure monitoring was disabled and
  `cx datasets list` returned permission errors. The run retained these responses.

## Reproduce

After `uv sync --locked`, rebuild the comparison and both CLI reports from the repository
root without credentials, a signed binary or any hosted requests.

```sh
uv run --locked --offline observability-mcp-bench comparison
uv run --locked --offline observability-mcp-bench comparison --check
```

For a live run, use the [Coralogix setup](../../environment/README.md#coralogix)
and [workload steps](../coralogix-archive-2026-12-13/README.md#reproduce) with the
CLI configuration, schedule and timeout above. Install the Apple Silicon
[cx 0.1.38 release](https://github.com/coralogix/cx-cli/releases/tag/v0.1.38).
The executable SHA-256 is `214fca525765b666f5daf9eaabb779d53d8dca6e3c4ef493f1a358f4bf6b0a81`.
In a local configuration copy set the client path, the absolute CLI binary path and a
mode-0600 file containing only the read key. Keep setup and ingestion credentials outside
the client. Use `run-questions --live` for the timed sessions and one serial
`run-questions` invocation for the rest. The serial loop enforces the pauses above.
Write to a new run directory. Live runs send data to Coralogix and incur model usage.
