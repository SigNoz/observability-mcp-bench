# Coralogix hosted MCP

[HTML report](report.html) · [Markdown report](report.md) · [Comparison](../../comparison.html)

To compare interfaces, select **Coralogix MCP and CLI** in the comparison. The
[CLI run](../coralogix-cli-2026-12-14/README.md) used the same question catalog.

The comparison scores 58 of 65 questions on both models. Haiku passed 122 of 174 eligible
attempts and Sonnet passed 124 of 174. Each question has three attempts per model. The other
seven questions have grades, but their telemetry failed the parity check on both executions.

## Setup

Coralogix EU2, with managed 14-day archives for logs and traces, received the cleaned
OpenTelemetry Demo stream. The collector also derived request counts and latency histograms
from spans for the five silent alert rules. The reference copy received the cleaned stream
before these Coralogix-specific changes. See the [collector configuration](../../environment/collector/vendors/coralogix.yaml)
and [setup instructions](../../environment/README.md#coralogix).

Claude Code 2.1.330 used Haiku 5.5 and Sonnet 5.5 at medium effort. The [configuration](config.yaml)
points to the hosted ws-ai-mcp 2.0.0 endpoint. It requests read-only mode and permits only
the [66 listed tools](expected-tools.txt). Management tools and Olly were excluded. The
client received the server's own instructions and schemas, with no query or archive hints.
Two Haiku sessions saw `show_view` in discovery, the scored `s1-order-shipping-1` and
the excluded December 14 `consumer-lag-alerts-1`. Neither had permission to call it
and neither did.

## Corrections after the sessions were recorded

The December 13 workload had repeated spans or extra logs in eight minutes. The
[parity check](parity.json) excluded 19 questions. The collector logged 169 retries
after export deadlines. The retry count comes from the collector log, which is outside
this release. In all seven minutes with excess spans, the distinct span count
matched the reference copy. That is consistent with redelivery after timeouts, although
the counts alone cannot establish the cause.

On December 14 we repeated those 19 questions on a fresh EU2 team with the same schedule
seed, both models and three attempts per model. The CLI repeats used this same workload.
For `i1-fix-release-check`, six MCP sessions and three CLI sessions started together.
We increased the collector export timeout from 5 to 30 seconds, the default in the
published configuration. Both executions used the same queries, rubrics, alert rules and
parity thresholds. Live questions followed the applied incident times on their own workload.

The two parity reports determine which questions qualify, independently of grades. The
grades carry no timestamps, so the files alone cannot establish the order of selection
and grading. All 46 originally eligible questions kept their attempts and keys. The
following 12 questions use all six attempts and the keys from December 14.

- `i1-count-failures-by-message`, `i1-diagnose-checkout-failures`, `i1-fix-release-check`,
  `i1-release-check`, `i1-triage-checkout-alert`, `i1-verify-fix`, `i1-what-changed`
- `i13-cache-hits`, `i13-verify-fix`, `i13-what-changed`
- `i14-diagnose-traffic-jump`, `i14-frontend-health`

The [second parity check](corrections-2026-12-14/parity.json) found 3,019 logs in Coralogix
and 2,686 in the reference copy at 19:31 UTC. The excess of 12.4% exceeded the 10% limit.
We observed no export retries on this workload. The cause of this log discrepancy remains
unknown. Seven questions span the full run and still fail parity. They are
`cart-distinct-users`, `checkout-alert-firings`, `consumer-lag-alerts`, `i1-error-budget`,
`i2-latency-trend`, `list-alert-rules` and `order-value-by-currency`. Their original records
stay in the report, marked unscored. Neither execution contributes a score for them.

### Effect on the pass rates

Each cell gives passes out of attempts. Only the first two rows contribute to the total.
The unscored rows show how the other attempts were graded.

| Questions and workload | Haiku | Sonnet |
|---|---:|---:|
| 46 eligible on December 13 | 101/138 (73.2%) | 102/138 (73.9%) |
| 12 recovered on December 14 | 21/36 | 22/36 |
| **58 scored questions** | **122/174 (70.1%)** | **124/174 (71.3%)** |
| 12 superseded on December 13, unscored | 21/36 | 23/36 |
| 7 excluded on December 13, unscored | 19/21 | 18/21 |
| Same 7 on December 14, unscored | 20/21 | 19/21 |

## Evidence and limitations

- [Current sessions](sessions/) contain 318 original and 72 replacement records, each with
  its transcript and grade. [keys.json](keys.json) determines eligibility.
  [keys-unchecked.json](keys-unchecked.json) includes the seven excluded keys.
- The first [schedule](schedule.json) and [actuator log](actuator.jsonl) apply to December 13.
  [Before correction](corrections-2026-12-14/before/) holds the first keys and the 72
  superseded attempts. The [December 14 folder](corrections-2026-12-14/) holds the second
  schedule, actuator log, parity report and keys for the 19 repeated questions. Its
  [excluded folder](corrections-2026-12-14/excluded/) holds the 42 unused second attempts.
  Only the current sessions directory feeds the comparison.
- The parity checks use settled data. Recent rows were sometimes still arriving when a live
  question was asked. Some 10-second metric series, including consumer lag, were available
  at lower resolution in PromQL. The working-set gauge passed parity on both executions.
- The server set `isError` on “No matching fields found” and “No relevant metrics found”.
  The common tool error rule counts these responses. They account for 200 of 749 failed
  calls on Haiku and 51 of 241 on Sonnet.
- DataPrime sometimes returned warnings alongside an empty list of records. The recorded
  classifier treats the warning as content and labels the call accepted with data. Both
  empty and nonempty successful responses count as accepted in the comparison. A successful
  call alone does not establish that the agent retrieved telemetry.
- Five Sonnet grades have one unresolved check each because a judge's quote could not be
  verified. The two `i2-verify-fix` attempts 1 and 2 passed. `i1-fix-release-check-3`,
  `i11-triage-cart-alert-1` and `i8-release-check-3` each failed a separate critical check.
  Resolving the five checks either way can affect the mean rubric score, but leaves all
  five pass or fail outcomes unchanged.
- [Transcript policy](../TRANSCRIPTS.md) describes the identifier substitutions and the
  account usage events removed from transcripts.

## Rebuild offline

From the repository root after `uv sync --locked`, the HTML report shows every attempt
and flags excluded questions. The Markdown summary takes the 58 scored question files.

```sh
RUN=runs/coralogix-archive-2026-12-13
uv run observability-mcp-bench report questions/public/*.yaml --records "$RUN/sessions" \
  --keys "$RUN/keys.json" --title 'Coralogix hosted MCP' --html "$RUN/report.html"
uv run python -c 'import json,sys
for key in json.load(open(sys.argv[1]))["keys"]:
    print("questions/public/" + key["question_id"] + ".yaml")' "$RUN/keys.json" |
  xargs uv run observability-mcp-bench report --title 'Coralogix hosted MCP' \
    --records "$RUN/sessions" > "$RUN/report.md"
uv run observability-mcp-bench comparison --check
```

## Reproduce

A new workload creates new telemetry and answer keys. Start with the
[Coralogix setup](../../environment/README.md#coralogix), [session harness](../../docs/harness.md)
and an authorized model budget. Use a fresh directory and a future UTC start time. In a copy
of `config.yaml`, set the client path to the pinned installation under your home directory.
The example assumes the Compose project name from the setup instructions.

The example runs post-workload sessions serially. On December 13, all six attempts for
each post-run question started together. On December 14 the 102 post-run attempts ran
one at a time, alternating Haiku and Sonnet with at least five seconds between sessions.
The example does not recreate that scheduling. Live attempts start at their incident
offsets on both executions.

```sh
RUN=reports/coralogix-new
mkdir "$RUN"
sed "s|/home/user/|$HOME/|" runs/coralogix-archive-2026-12-13/config.yaml > "$RUN/config.yaml"
uv run observability-mcp-bench schedule --spec runs/incidents.yaml --start "$START_UTC" \
  --seed 4206806487 --output "$RUN/schedule.json"
uv run observability-mcp-bench actuate --kubernetes --schedule "$RUN/schedule.json" \
  --log "$RUN/actuator.jsonl" &
ACTUATOR=$!
uv run observability-mcp-bench run-questions questions/public/*.yaml --live \
  --variants haiku sonnet --config "$RUN/config.yaml" --schedule "$RUN/schedule.json" \
  --log "$RUN/actuator.jsonl" --run-id coralogix-new --output-dir "$RUN/sessions" --passes 3
wait "$ACTUATOR"
```

After the schedule's ready time, stop the collector, leaving the reference copy available.
Allow time for the archive to settle. We checked at least ten minutes after the final window.
Compute both sets of keys from this same copy. Grade every keyed question using the unchecked
keys. Use the parity-checked keys for eligibility and reporting.

```sh
docker compose -p otel-coralogix -f environment/.local/k8s/copy.json stop collector
COPY="docker exec -i otel-coralogix-clickhouse-1 clickhouse-client"
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule "$RUN/schedule.json" \
  --log "$RUN/actuator.jsonl" --output "$RUN/keys-unchecked.json" --clickhouse-command "$COPY" \
  --no-parity --vendor coralogix
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule "$RUN/schedule.json" \
  --log "$RUN/actuator.jsonl" --output "$RUN/keys.json" --clickhouse-command "$COPY" \
  --coralogix eu2 --parity-output "$RUN/parity.json"
uv run observability-mcp-bench run-questions questions/public/*.yaml --config "$RUN/config.yaml" \
  --variants haiku sonnet --schedule "$RUN/schedule.json" --log "$RUN/actuator.jsonl" \
  --run-id coralogix-new --output-dir "$RUN/sessions" --passes 3 --resume
uv run observability-mcp-bench grade-sessions questions/public/*.yaml \
  --keys "$RUN/keys-unchecked.json" --records "$RUN/sessions"
```

After the last vendor read, [remove the rules and stop the stack](../../environment/README.md#coralogix).
Keep any unkeyed attempts outside the current sessions folder and follow the
[eligibility rules](../../docs/reporting.md#grading-and-eligibility) before reporting.
