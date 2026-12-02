# Grafana: run of 2026-11-21

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

| | |
|---|---|
| Product | Grafana 13.3.1 with Tempo 3.1.1, Loki 3.7.10 and Mimir 3.2.6, each image pinned by digest (`GRAFANA_IMAGES` in `environment/k8s_profile.py`) |
| Deployment | Self-hosted on the run's machine, in Docker beside the reference copy |
| MCP server | mcp-grafana 2.3.0, over HTTP (`http://127.0.0.1:18000/mcp`), run with `--disable-write` |
| Tools given to the agent | 46 read-only tools, the whole list the server serves. `--disable-incident`, `--disable-oncall` and `--disable-asserts` drop Grafana Cloud apps, and `--disable-pyroscope` and `--disable-rendering` drop components this stack doesn't run |
| Signals sent | Traces to Tempo, logs to Loki, metrics to Mimir |
| Alert rules | All five rules of `environment/alerts.yaml`, as one Grafana-managed rule group over Tempo's span metrics and the lag gauge in Mimir, with a contact point that delivers nothing (`alerts-created.json`) |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-21T13:57Z; the schedule ends at 2026-11-21T19:03Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-21T14:37Z to 2026-11-21T20:58Z. The five live questions were asked during the schedule, the others after it |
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
| Haiku 5.5 | 65 | 195 | 195 | 122 | 62.6% (50.9% to 70.3%) | $2.78 |
| Sonnet 5.5 | 65 | 195 | 195 | 144 | 73.8% (62.9% to 81.2%) | $22.94 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** None. All 65 questions have answer keys.
- **Sessions.** None. No session ended on infrastructure.

## Setup notes

- Tempo's metrics-generator runs the span-metrics and service-graphs processors at their defaults and writes to Mimir; those derived series exist only in Grafana's stack. Where a question's answer is a percentile read from them, its answer key has a data path bucketed at Tempo's span-metric edges, used for this run only.
- Grafana's plugin preinstall is disabled, so the stack runs the datasource plugins bundled with the 13.3.1 image, without the Drilldown apps.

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
| `mcp-tools.json` | The server's tool list at the start of the run |
| `alerts-created.json` | The IDs of the alert rules created for the run |

Transcripts and records are published as recorded apart from the changes listed in
[TRANSCRIPTS.md](../TRANSCRIPTS.md).

## Reproduce

A new run makes new telemetry, so its answer keys and results differ from this one's. From the
repository root, with the [environment](../../environment/README.md) prepared and an authorized
model budget:

```sh
uv run python environment/k8s_profile.py prepare --demo-fork --with-grafana --project <project>
uv run python environment/k8s_profile.py up
# then `alerts create`: see Grafana in environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/grafana-2026-11-21/config.yaml $RUN/
# the saved configuration has /home/user for the home directory; `install-claude-code` puts the
# pinned client under yours
uv run observability-mcp-bench install-claude-code
sed -i.bak "s|/home/user/|$HOME/|" $RUN/config.yaml && rm $RUN/config.yaml.bak
uv run observability-mcp-bench schedule --spec runs/incidents.yaml --start <UTC> --output $RUN/schedule.json
uv run observability-mcp-bench actuate --kubernetes --schedule $RUN/schedule.json --log $RUN/actuator.jsonl &
uv run observability-mcp-bench run-questions questions/public/*.yaml --live --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3
# after the schedule's ready time:
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule $RUN/schedule.json \
  --log $RUN/actuator.jsonl --output $RUN/keys.json --clickhouse-command "<copy's clickhouse-client>" \
  --grafana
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
