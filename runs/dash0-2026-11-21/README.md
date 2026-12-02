# Dash0: run of 2026-11-21

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

| | |
|---|---|
| Product | Dash0, the hosted service in `eu-west-1`, as served on the run's date |
| Deployment | Hosted. Telemetry went to the dataset `otel-prod`, which held nothing before the run's demo was started |
| MCP server | Dash0's hosted MCP server (`https://api.eu-west-1.aws.dash0.com/mcp`), with a bearer token |
| Tools given to the agent | 37 read-only tools. Agent0's five tools, which hand the question to Dash0's own model, are excluded, and "Agent0 via MCP" was switched off in the organisation's settings |
| Signals sent | Traces, logs and metrics |
| Alert rules | All five rules of `environment/alerts.yaml`, as PromQL check rules with no notification channel |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-21T14:02Z; the schedule ends at 2026-11-21T18:59Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-21T15:29Z to 2026-11-21T21:06Z. The five live questions were asked during the schedule, the others after it |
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
| Haiku 5.5 | 65 | 195 | 194 | 140 | 72.3% (58.5% to 81.0%) | $2.32 |
| Sonnet 5.5 | 65 | 195 | 194 | 144 | 73.8% (59.1% to 82.2%) | $18.52 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** None. All 65 questions have answer keys.
- **Sessions.** Two sessions, one on each model, are left out of the pass rate as infrastructure failures: a Dash0 tool call timed out in each. They count as unsuccessful in the correct-answer rate that includes infrastructure failures.

## Setup notes

- The run's token can read only the dataset `otel-prod`. A call that names another dataset is refused: 124 of 2,288 calls to Dash0's tools on Haiku (in 116 of 195 sessions) and 14 of 1,444 on Sonnet (in 13 sessions) asked for the dataset `default` and got `access to dataset 'default' is not permitted (HTTP 403)`. These calls count in the tool call error rate.
- No Dash0 tool lists the check rules themselves; `getFailedChecks` and `getFailedCheckDetails` show a rule only while it fails.

## Corrections after the sessions were recorded

None.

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

Transcripts and records are published as recorded apart from the changes listed in
[TRANSCRIPTS.md](../TRANSCRIPTS.md).

## Reproduce

A new run makes new telemetry, so its answer keys and results differ from this one's. From the
repository root, with the [environment](../../environment/README.md) prepared and an authorized
model budget:

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-dash0 --dash0-dataset <dataset>
DASH0_AUTH_TOKEN=<token> uv run python environment/k8s_profile.py up
# then `alerts create`: see Dash0 in environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/dash0-2026-11-21/config.yaml $RUN/
# the saved configuration has /home/user for the home directory; `install-claude-code` puts the
# pinned client under yours
uv run observability-mcp-bench install-claude-code
sed -i.bak "s|/home/user/|$HOME/|" $RUN/config.yaml && rm $RUN/config.yaml.bak
# in $RUN/config.yaml, both URLs name the region (eu-west-1); sessions read the token from
# DASH0_MCP_TOKEN
uv run observability-mcp-bench schedule --spec runs/incidents.yaml --start <UTC> --output $RUN/schedule.json
uv run observability-mcp-bench actuate --kubernetes --schedule $RUN/schedule.json --log $RUN/actuator.jsonl &
uv run observability-mcp-bench run-questions questions/public/*.yaml --live --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3
# after the schedule's ready time:
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule $RUN/schedule.json \
  --log $RUN/actuator.jsonl --output $RUN/keys.json --clickhouse-command "<copy's clickhouse-client>" \
  --dash0-dataset <dataset>   # with DASH0_API_TOKEN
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
