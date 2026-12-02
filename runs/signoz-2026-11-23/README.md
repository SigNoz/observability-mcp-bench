# SigNoz: run of 2026-11-22 to 2026-11-23

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then the
questions, three times on each of two models, through this vendor's read-only MCP tools.
The [repository README](../../README.md) has the method and its limitations.

This run is the SigNoz entry of the [comparison](../../comparison.html). The repository also
holds [signoz-v0.117-2026-11-24](../signoz-v0.117-2026-11-24/README.md), the same benchmark on
SigNoz v0.117.0 with MCP server v0.1.0.

| | |
|---|---|
| Product | SigNoz v0.151.0 with its collector v0.144.18, deployed with Foundry v0.5.0; images pinned by digest (`environment/local/signoz-v0.151.0-20261123/`) |
| Deployment | Self-hosted on the run's machine, in Docker beside the reference copy |
| MCP server | The SigNoz MCP server built from source at commit `c2b1f319632756ace57114e606ba675914db4413` of [SigNoz/signoz-mcp-server](https://github.com/SigNoz/signoz-mcp-server), over HTTP (`http://127.0.0.1:18000/mcp`). Its source tree is the one release v1.0.0 was cut from: the release commit adds the changelog, the version strings and a refreshed documentation index. The reports name it signoz-mcp-server v1.0.0 |
| Tools given to the agent | 33 read-only tools (`expected-tools.txt`). The server lists 48; the 14 that create, change or delete alerts, dashboards, views and notification channels are excluded, with `signoz_submit_feedback`, which sends a message to SigNoz's team |
| Signals sent | Traces, logs and metrics |
| Alert rules | All five rules of `environment/alerts.yaml`, as SigNoz trace and metric alerts with no notification channel (`alerts-created.json`) |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-22T19:11Z; the schedule ends at 2026-11-23T00:17Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-22T19:51Z to 2026-11-23T01:34Z. The five live questions were asked during the schedule, the others after it |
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
| Haiku 5.5 | 65 | 195 | 195 | 150 | 76.9% (61.9% to 86.9%) | $1.89 |
| Sonnet 5.5 | 65 | 195 | 195 | 153 | 78.5% (63.7% to 87.4%) | $19.91 |

No session was asked again: the client exited cleanly in every one.

## Exclusions

- **Questions.** None. All 65 questions have answer keys.
- **Sessions.** None. No session ended on infrastructure.

## Setup notes

- The MCP server is a build from source. The linux/arm64 binary's SHA256 is `d09b663979fbc9dec9e08ae80b78e8803fc199abafd50e58e7e5952cb1f29a69`.
- The server ran with the settings a user gets by default. `agent-visible.txt` holds its instructions, its tool list and what its listing tools returned at the start of the run.

## Corrections after the sessions were recorded

- **One grade, 2026-11-23** (`regrade-2026-11-23/`). In `haiku/i11-what-changed-2` the judge agreed with the answer, but its quote was not found because it lowered one capital of the answer's text, so the check was unresolved. The quote check was corrected and the session graded again whole with the same graders: unresolved to pass. The grade as it was is in `regrade-2026-11-23/before/`.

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
| `expected-tools.txt` | The 33 tools a session may list |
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
uv run python environment/local_profile.py prepare --demo-fork \
  --mcp-repo <clone of SigNoz/signoz-mcp-server> --pins local/signoz-v0.151.0-20261123/pins.json
uv run python environment/k8s_profile.py prepare --demo-fork --with-signoz
uv run python environment/k8s_profile.py up
# then `alerts create --url http://127.0.0.1:18080`: see environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/signoz-2026-11-23/config.yaml $RUN/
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
