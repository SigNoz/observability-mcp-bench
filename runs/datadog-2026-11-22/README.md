# Datadog: run of 2026-11-21 to 2026-11-22

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

| | |
|---|---|
| Product | Datadog, the hosted service on the US1 site (`datadoghq.com`), as served on the run's dates |
| Deployment | Hosted, in a trial organisation. Telemetry was sent as OTLP to Datadog's intake, without the Datadog Agent |
| MCP server | Datadog's hosted MCP server (`https://mcp.datadoghq.com/v1/mcp`) with the `core`, `alerting`, `kubernetes`, `ddsql`, `error-tracking` and `documentation` toolsets, authenticated with the organisation's API key and the application key of a service account with Datadog's Read Only role |
| Tools given to the agent | 52 read-only tools (`expected-tools.txt`). The 21 that write, send feedback, hand work to a Datadog model or are internal "do-not-call" tools are omitted at the server and disallowed in the client |
| Signals sent | Traces, logs and metrics |
| Alert rules | All five rules of `environment/alerts.yaml`, as trace analytics and metric monitors that notify no one (`alerts-created.json`) |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-21T22:06Z; the schedule ends at 2026-11-22T03:14Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-21T22:46Z to 2026-11-22T05:52Z. The five live questions were asked during the schedule, the others after it |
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
| Haiku 5.5 | 65 | 195 | 181 | 126 | 70.8% (57.2% to 78.8%) | $3.04 |
| Sonnet 5.5 | 64 | 195 | 185 | 130 | 70.6% (58.9% to 77.6%) | $27.61 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** None. All 65 questions have answer keys.
- **Sessions.** 24 sessions are left out of the pass rate as infrastructure failures, 14 on Haiku and 10 on Sonnet: in 22 a tool call was rate-limited by Datadog, and 2 Haiku sessions started with none of the server's tools offered. All three Sonnet attempts of `i11-release-check` are among them, so Sonnet's pass rate is over 64 questions. Counted as unsuccessful, the 24 give the correct-answer rate that includes infrastructure failures: 64.6% on Haiku and 66.7% on Sonnet.

## Setup notes

- This run's `incidents.yaml` is the shared catalog with every release's patch number raised by four (3.1.1 becomes 3.1.5); nothing else differs, and no question names a version.
- Datadog's Kubernetes tools read the explorer the Datadog Agent fills. With OTLP alone they return nothing, though every signal carries the Kubernetes attributes as tags.
- Datadog rate-limits the organisation's API. A tool call that met the limit is an infrastructure failure, counted below.

## Corrections after the sessions were recorded

- **Two rubric checks, 2026-11-22** (`rubric-change-2026-11-22/`). For this run only, the `rollout` check of `i1-what-changed` and of `i11-what-changed` also accepts the earlier version that Datadog's own deploy event names (3.2.1 for payment, 3.1.2 for cart) beside the version the service was running (3.1.0). The event's `previous_version` came from the organisation's history, and agents that found the right rollout and quoted the event failed on that check alone. The sentence added to each check is in `keys.json`; the 12 sessions of the two questions were graded again whole with the same graders, and 10 changed from fail to pass. The earlier keys and grades are in `rubric-change-2026-11-22/before/`, and `outcomes.txt` lists every verdict before and after.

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
| `incidents.yaml` | This run's incident catalog: the shared one with other release versions |
| `expected-tools.txt` | The 52 tools a session may list |
| `alerts-created.json` | The IDs of the monitors created for the run |

Transcripts and records are published as recorded apart from the changes listed in
[TRANSCRIPTS.md](../TRANSCRIPTS.md).

## Reproduce

A new run makes new telemetry, so its answer keys and results differ from this one's. From the
repository root, with the [environment](../../environment/README.md) prepared and an authorized
model budget:

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-datadog --datadog-site datadoghq.com
DATADOG_API_KEY=<key> uv run python environment/k8s_profile.py up
# then `datadog-ready` and `alerts create`: see Datadog in environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/datadog-2026-11-22/config.yaml runs/datadog-2026-11-22/incidents.yaml $RUN/
# the saved configuration has /home/user for the home directory; `install-claude-code` puts the
# pinned client under yours
uv run observability-mcp-bench install-claude-code
sed -i.bak "s|/home/user/|$HOME/|" $RUN/config.yaml && rm $RUN/config.yaml.bak
# in $RUN/config.yaml, both URLs name the site (mcp.datadoghq.com); sessions read the keys
# from DATADOG_API_KEY and DATADOG_MCP_APP_KEY, the second a Read Only service account's
uv run observability-mcp-bench schedule --spec $RUN/incidents.yaml --start <UTC> --output $RUN/schedule.json
uv run observability-mcp-bench actuate --kubernetes --schedule $RUN/schedule.json --log $RUN/actuator.jsonl &
uv run observability-mcp-bench run-questions questions/public/*.yaml --live --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3
# after the schedule's ready time:
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule $RUN/schedule.json \
  --log $RUN/actuator.jsonl --output $RUN/keys.json --clickhouse-command "<copy's clickhouse-client>" \
  --datadog-site datadoghq.com   # with DATADOG_API_KEY and DATADOG_APP_KEY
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
