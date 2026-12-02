# ClickStack: run of 2026-11-21 to 2026-11-22

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

| | |
|---|---|
| Product | ClickStack 2.46.0, the `clickhouse/clickstack-all-in-one` image pinned by digest (`CLICKSTACK_IMAGE` in `environment/k8s_profile.py`) |
| Deployment | Self-hosted on the run's machine, in Docker beside the reference copy |
| MCP server | The MCP server built into ClickStack 2.46.0, over HTTP at the API's own endpoint (`http://127.0.0.1:18001/mcp`), with a personal access key |
| Tools given to the agent | 23 read-only tools. The server lists 32; the nine that write (each `save_*`, `delete_*` and `patch_dashboard`) are excluded |
| Signals sent | Traces, logs and metrics |
| Alert rules | All five rules of `environment/alerts.yaml`, as inline ClickStack alerts with a webhook that delivers nothing (`alerts-created.json`) |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-21T21:38Z; the schedule ends at 2026-11-22T02:18Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-21T22:38Z to 2026-11-22T03:39Z. The five live questions were asked during the schedule, the others after it |
| Client | Claude Code 2.1.330 |
| Models | Claude Haiku 5.5 (`haiku`) and Claude Sonnet 5.5 (`sonnet`), medium effort |
| Limits per session | $1.50 client-reported cost, 900 s wall clock. No session reached either |
| Graders | `gpt-6.2-sol`, with `gpt-6.2-astra` deciding a veto, both at `xhigh` effort |

## Results

From the run's [report](report.md) and the [comparison](../../comparison.html). The pass rate
weights questions equally over eligible attempts, so it can differ from passes divided by
eligible attempts.

| Model | Questions | Sessions recorded and graded | Eligible | Passed | Pass rate (95% interval) | Client-reported cost |
|---|---|---|---|---|---|---|
| Haiku 5.5 | 65 | 195 | 195 | 148 | 75.9% (61.3% to 84.7%) | $2.42 |
| Sonnet 5.5 | 65 | 195 | 195 | 149 | 76.4% (66.7% to 82.5%) | $23.99 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** None. All 65 questions have answer keys.
- **Sessions.** None. No session ended on infrastructure.

## Setup notes

- Sessions use the API's endpoint and not the app's proxy at `18080/api/mcp`: in 2.46.0 the proxy answered every second request with an empty 400, while the API answered every request with the same 32 tools. `endpoint-evidence.txt` has the requests.
- For a gauge, ClickStack's alert takes each series' last sample in a five-minute window, not the window's highest, so the two rules on Kafka consumer lag can read lower than the lag reached. No graded check depends on when those two rules fire.

## Corrections after the sessions were recorded

- **Call labels, 2026-11-22** (`relabel-2026-11-22/`). Eight session records had one tool call labelled as an infrastructure failure, which leaves a session out of the pass rate, though the call was the agent's own rejected call: the word `timeout` appeared in the tool's input schema or in a JSON field name of the result, not in what the call reported. The classifier was corrected for every vendor and the saved calls were labelled again with `relabel-sessions`. The eight sessions now count in the pass rate. No answer, transcript or grade changed; the records as they were are in `relabel-2026-11-22/before/`.
- **One grade, 2026-11-23** (`regrade-2026-11-23/`). In `haiku/i1-triage-checkout-alert-2` the judge agreed with the answer, but its quote was not found because it wrote a plain quotation mark where the JSON tool result has it escaped, so the check was unresolved. The quote check was corrected and the session graded again whole with the same graders: unresolved to pass. The grade as it was is in `regrade-2026-11-23/before/`.

## Files

| File | Contents |
|---|---|
| `config.yaml` | The harness configuration: the MCP connection, the excluded tools, the client, the two models and the limits |
| `schedule.json`, `actuator.jsonl` | The fault schedule as planned and as applied; questions and answer keys render from the applied times |
| `keys.json`, `keys-unchecked.json` | The answer keys: each question as rendered, its reference queries and what they returned, after and before the parity check |
| `parity.json` | The minute-by-minute comparison of the vendor's telemetry with the reference copy |
| `sessions/<model>/` | For each attempt: the record (`.json`), the client's transcript (`.stream.jsonl`) and the grade (`.grade.json`) |
| `sessions/sessions.jsonl` | The runner's index, one line per session |
| `report.md`, `report.html` | The run's report; the HTML page shows every session with its checks, answer and tool calls |
| `smoke/` | Two sessions on an ad-hoc question and a parity check, made before the schedule started; not scored |
| `endpoint-evidence.txt` | Requests to the two MCP endpoints, compared |
| `mcp-tools.json` | The server's tool list at the start of the run |
| `alerts-created.json` | The IDs of the alert rules created for the run |

Transcripts and records are published as recorded apart from the changes listed in
[TRANSCRIPTS.md](../TRANSCRIPTS.md).

## Reproduce

A new run makes new telemetry, so its answer keys and results differ from this one's. From the
repository root, with the [environment](../../environment/README.md) prepared and an authorized
model budget:

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-clickstack --project <project>
# start ClickStack, create its first account and its keys, then `up` and `alerts create`:
# see ClickStack in environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/clickstack-2026-11-22/config.yaml $RUN/
# the saved configuration has /home/user for the home directory; `install-claude-code` puts the
# pinned client under yours
uv run observability-mcp-bench install-claude-code
sed -i.bak "s|/home/user/|$HOME/|" $RUN/config.yaml && rm $RUN/config.yaml.bak
# sessions read ClickStack's personal access key from CLICKSTACK_MCP_TOKEN
uv run observability-mcp-bench schedule --spec runs/incidents.yaml --start <UTC> --output $RUN/schedule.json
uv run observability-mcp-bench actuate --kubernetes --schedule $RUN/schedule.json --log $RUN/actuator.jsonl &
uv run observability-mcp-bench run-questions questions/public/*.yaml --live --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3
# after the schedule's ready time:
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule $RUN/schedule.json \
  --log $RUN/actuator.jsonl --output $RUN/keys.json --clickhouse-command "<copy's clickhouse-client>" \
  --clickstack-clickhouse-command "docker exec -i <project>-clickstack-1 clickhouse-client"
uv run observability-mcp-bench run-questions questions/public/*.yaml --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3 --resume
uv run observability-mcp-bench grade-sessions questions/public/*.yaml --keys $RUN/keys.json --records $RUN/sessions
# grade-sessions prints `<model>/<question>-<n>: no key` for an attempt of a question that got no
# answer key, and leaves it ungraded. The comparison refuses a run with an ungraded session, so
# move each one out of sessions/ before adding the run to comparison.yaml:
#   mkdir -p $RUN/sessions-unkeyed/<model>
#   mv $RUN/sessions/<model>/<question>-<n>.* $RUN/sessions-unkeyed/<model>/
uv run observability-mcp-bench report questions/public/*.yaml --records $RUN/sessions > $RUN/report.md
uv run observability-mcp-bench report questions/public/*.yaml --records $RUN/sessions --keys $RUN/keys.json --html $RUN/report.html
```

Each subcommand's `--help` lists its arguments. To report a setting here that misrepresents the
vendor, see [reporting a misconfiguration](../../README.md#report-a-misconfiguration).
