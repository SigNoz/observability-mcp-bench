# SigNoz v0.117.0 with MCP server v0.1.0: run of 2026-11-24

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

This run reads SigNoz v0.117.0 through MCP server v0.1.0, both released on 2026-03-25, with
the same questions, client, models and graders as
[signoz-2026-11-23](../signoz-2026-11-23/README.md), which is the SigNoz entry of the
[comparison](../../comparison.html). The comparison holds this run as a second SigNoz dataset,
outside its default view.

| | |
|---|---|
| Product | SigNoz v0.117.0 with its collector v0.144.2, deployed with Foundry v0.2.6; images pinned by digest (`environment/local/signoz-v0.117.0-20261124b/`) |
| Deployment | Self-hosted on the run's machine, in Docker beside the reference copy |
| MCP server | SigNoz MCP server v0.1.0, the official Linux/arm64 release of [SigNoz/signoz-mcp-server](https://github.com/SigNoz/signoz-mcp-server) (tag commit `7b68d0d2c78d518b44974cc9a665585969f256ba`), over HTTP (`http://127.0.0.1:18000/mcp`). The release's checksum manifest, archive and binary are checked against the digests in the pin set. The binary names its version `0.0.1` |
| Tools given to the agent | 19 read-only tools (`expected-tools.txt`). The server lists 21; the two that create and update dashboards are excluded. It lists firing alerts and gets one alert rule and its history by the rule's ID, and has no tool that lists alert rules |
| Signals sent | Traces, logs and metrics |
| Alert rules | All five rules of `environment/alerts.yaml`, as SigNoz trace and metric alerts with no notification channel (`alerts-created.json`) |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-24T10:44Z; the schedule ends at 2026-11-24T15:45Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-24T12:05Z to 2026-11-24T17:40Z. The five live questions were asked during the schedule, the others after it |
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
| Haiku 5.5 | 65 | 195 | 195 | 121 | 62.1% (50.0% to 69.6%) | $2.15 |
| Sonnet 5.5 | 65 | 195 | 195 | 129 | 66.2% (53.1% to 75.0%) | $21.23 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** None. All 65 questions have answer keys.
- **Sessions.** None. No session ended on infrastructure.

## Setup notes

- Foundry v0.2.6 deploys v0.117.0 with one ClickHouse 25.5.6 node and ClickHouse Keeper 25.5.6 (`casting.yaml.lock` in the pin set), where the release's own Compose file uses ZooKeeper.
- v0.117.0 has no service accounts, so the MCP server's key is a personal access token of the admin user with the `ADMIN` role, held in the server's environment. Sessions send no key.
- v0.117.0 keeps alert rules at `/api/v1/rules` and takes a threshold's compare operation and match type as codes; the adapter sends them that way (`vendors/signoz.py`).
- The server ran with the settings a user gets by default. `agent-visible.txt` holds its instructions, its tool list and what its listing tools returned at the start of the run.
- Two Kubernetes control-plane pods, `kube-scheduler` and `kube-controller-manager`, restarted during the schedule, so the answer key of `i3-pod-restarts` lists their restarts beside the email service's. All six attempts of that question failed.

## Corrections after the sessions were recorded

- **One grade, 2026-11-25** (`regrade-2026-11-25/`). In `sonnet/i8-release-check-3` the judge agreed with the answer, but its quote was not found because it left out one field from the middle of the span it quoted, so the check was unresolved. The session had lost a pass to an unverified quote, and was graded again whole with the same graders: unresolved to pass. Sonnet went from 128 to 129 passes of 195, 65.6% to 66.2%. The grade as it was is in `regrade-2026-11-25/before/`.

## Files

| File | Contents |
|---|---|
| `config.yaml` | The harness configuration: the MCP connection, the excluded tools, the client, the two models and the limits |
| `schedule.json`, `actuator.jsonl` | The fault schedule as planned and as applied; questions and answer keys render from the applied times |
| `keys.json`, `keys-unchecked.json` | The answer keys: each question as rendered, its reference queries and what they returned, after and before the parity check |
| `parity.json` | The minute-by-minute comparison of the vendor's telemetry with the reference copy |
| `sessions/<model>/` | For each attempt: the record (`.json`), the client's transcript (`.stream.jsonl`) and the grade (`.grade.json`) |
| `sessions/sessions.jsonl` | The runner's index, one line per session it ran |
| `report.md`, `report.html` | The run's report; the HTML page shows every session with its checks, answer and tool calls |
| `smoke/` | Two sessions on an ad-hoc question and a parity check, made before the schedule started; not scored |
| `expected-tools.txt` | The 19 tools a session may list |
| `mcp-tools.json` | The server's tool list at the start of the run |
| `agent-visible.txt` | The server's instructions and what its listing tools returned |
| `alerts-created.json` | The IDs of the alert rules created for the run |

Transcripts and records are published as recorded apart from the changes listed in
[TRANSCRIPTS.md](../TRANSCRIPTS.md).

## Reproduce

A new run makes new telemetry, so its answer keys and results differ from this one's. From the
repository root, with the [environment](../../environment/README.md) prepared and an authorized
model budget:

```sh
# v0.117.0 refuses a root password without a symbol: set BENCH_ROOT_PASSWORD in
# environment/.env.local first. `prepare` downloads the MCP release with `gh`.
uv run python environment/local_profile.py prepare --demo-fork \
  --pins local/signoz-v0.117.0-20261124b/pins.json
uv run python environment/k8s_profile.py prepare --demo-fork --with-signoz
uv run python environment/k8s_profile.py up
# then `alerts create --url http://127.0.0.1:18080`: see environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/signoz-v0.117-2026-11-24/config.yaml $RUN/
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
  --signoz-clickhouse-command "docker exec -i <SigNoz ClickHouse container> clickhouse-client"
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
