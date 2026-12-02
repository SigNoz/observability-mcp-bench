# Sentry with its local MCP server: run of 2026-11-22

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

Sentry has two runs in this repository, one for each of two server setups: this one, through
Sentry's MCP package run locally, and
[sentry-hosted-2026-11-24](../sentry-hosted-2026-11-24/README.md), through the MCP server Sentry
hosts. The hosted-server run is the Sentry entry of the [comparison](../../comparison.html),
which holds this run as a second Sentry dataset, outside its default view.

| | |
|---|---|
| Product | Sentry, the hosted service in its US region, as served on the run's date |
| Deployment | Hosted. Telemetry went to a project, `otel-prod`, made for the run and empty before it, with "Hide AI features" on and spike protection off |
| MCP server | `@sentry/mcp-server` 0.50.0, run locally over stdio with `--skills=inspect`, pinned to the organisation and the project, on a token with only organisation, project, team and event read scopes, and started with `SENTRY_CLI_NO_TELEMETRY=1` |
| Tools given to the agent | 46 read-only tools (`expected-tools.txt`). The server lists 48 with the `inspect` skill; the two that are not read-only are excluded, with the 22 writing tools of the other skills. No LLM key reaches the server, so a search runs as Sentry search syntax |
| Signals sent | Traces and logs. Sentry takes no metrics, so its collector branch has no metric pipeline |
| Alert rules | The three span rules of `environment/alerts.yaml`, as metric monitors over spans that notify no one (`alerts-created.json`). The two rules on Kafka consumer lag read a metric and could not be created |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-22T06:20Z; the schedule ends at 2026-11-22T11:00Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-22T07:20Z to 2026-11-22T13:41Z. The five live questions were asked during the schedule, the others after it |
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
| Haiku 5.5 | 64 | 192 | 192 | 58 | 30.2% (21.7% to 40.8%) | $2.94 |
| Sonnet 5.5 | 64 | 192 | 192 | 58 | 30.2% (21.1% to 39.3%) | $23.61 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** One question, `i10-diagnose-ad-stalls`, has no answer key for this run: one of its reference queries returned no rows from the reference copy, so it was not asked. The run has 64 questions and 192 sessions a model.
- **Sessions.** None. No session is labelled an infrastructure failure.

## Setup notes

- 12 of the 65 questions have reference queries that read metrics. They are scored for Sentry like every other question; the run's report marks them not applicable.
- This run's `incidents.yaml` is the shared catalog with every release's patch number raised by four (3.1.1 becomes 3.1.5), the same file as the Datadog run's; nothing else differs, and no question names a version.
- Sentry drops span events, so exceptions recorded only as span events are not in Sentry.

## Corrections after the sessions were recorded

- **Call labels, 2026-11-22** (`relabel-2026-11-22/`). 19 session records, 16 on Haiku and 3 on Sonnet, had tool calls labelled as infrastructure failures, which leaves a session out of the pass rate, though the calls were the agent's own rejected searches: in 8 the word `timeout` came from the tool's input schema, which the client appends to a failed call, and in 11 from Sentry's own explanation of a search it could not parse, which quotes `(error OR timeout)`. The classifier was corrected for every vendor and the saved calls were labelled again with `relabel-sessions`. The 19 sessions now count in the pass rate. No answer, transcript or grade changed; the records as they were are in `relabel-2026-11-22/before/`.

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
| `expected-tools.txt` | The 46 tools a session may list |
| `mcp-tools.json` | The server's tool list at the start of the run |
| `alerts-created.json` | The IDs of the monitors created for the run |

Transcripts and records are published as recorded apart from the changes listed in
[TRANSCRIPTS.md](../TRANSCRIPTS.md).

## Reproduce

A new run makes new telemetry, so its answer keys and results differ from this one's. From the
repository root, with the [environment](../../environment/README.md) prepared and an authorized
model budget:

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-sentry <OTLP endpoint of the project>
SENTRY_AUTH_HEADER='sentry sentry_key=<DSN public key>' uv run python environment/k8s_profile.py up
uv run observability-mcp-bench install-sentry-mcp
# then `alerts create`: see Sentry in environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/sentry-2026-11-22/config.yaml runs/sentry-2026-11-22/incidents.yaml $RUN/
# the saved configuration has /home/user for the home directory; `install-claude-code` puts the
# pinned client under yours
uv run observability-mcp-bench install-claude-code
sed -i.bak "s|/home/user/|$HOME/|" $RUN/config.yaml && rm $RUN/config.yaml.bak
# in $RUN/config.yaml, set --org and --project to yours; sessions read the token from
# SENTRY_MCP_TOKEN
uv run observability-mcp-bench schedule --spec $RUN/incidents.yaml --start <UTC> --output $RUN/schedule.json
uv run observability-mcp-bench actuate --kubernetes --schedule $RUN/schedule.json --log $RUN/actuator.jsonl &
uv run observability-mcp-bench run-questions questions/public/*.yaml --live --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3
# after the schedule's ready time:
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule $RUN/schedule.json \
  --log $RUN/actuator.jsonl --output $RUN/keys.json --clickhouse-command "<copy's clickhouse-client>" \
  --sentry-org <org> --sentry-project <project ID>   # with SENTRY_API_TOKEN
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
