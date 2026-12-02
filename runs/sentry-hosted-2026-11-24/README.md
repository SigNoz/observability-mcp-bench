# Sentry with its hosted MCP server: run of 2026-11-25

One run of the benchmark: the full incident schedule on the OpenTelemetry Demo, then every
question on each of two models, three times apart from the attempts listed under Exclusions,
through this vendor's read-only MCP tools. The [repository README](../../README.md) has the
method and its limitations.

Sentry has two runs in this repository, one for each of two server setups: this one, through
the MCP server Sentry hosts, and [sentry-2026-11-22](../sentry-2026-11-22/README.md), through
Sentry's MCP package run locally. This run is the Sentry entry of the
[comparison](../../comparison.html).

| | |
|---|---|
| Product | Sentry, the hosted service in its US region, as served on the run's date |
| Deployment | Hosted. Telemetry went to a project, `otel-prod-hosted`, made for the run and empty before it, with "Hide AI features" on and spike protection off |
| MCP server | Sentry's hosted MCP server (`https://mcp.sentry.dev`), which named itself "Sentry MCP" 0.42.0 at the start of the run (`mcp-tools.json`). Sentry deploys it, so its version can't be pinned. Its URL scopes it to the organisation, the project and the `inspect` skill, and the client sends `Authorization: Sentry-Bearer` with a user token that has only organisation, project, team and event read scopes |
| Tools given to the agent | 48 read-only tools (`expected-tools.txt`): the 46 of the local-server run with `render_issue_chart` and `render_sentry_chart`. The server lists 50 with the `inspect` skill; the two that are not read-only are excluded, and the client may call only the 48 (`harness.allowed_tools` in `config.yaml`). The server rewrites a search written in plain English into Sentry search syntax before it runs it, where the local server, given no LLM key, runs a search as Sentry search syntax; `search-check.json` has eight searches made before the schedule |
| Signals sent | Traces and logs. Sentry takes no metrics, so its collector branch has no metric pipeline |
| Alert rules | The three span rules of `environment/alerts.yaml`, as metric monitors over spans that notify no one (`alerts-created.json`). The two rules on Kafka consumer lag read a metric and could not be created |
| Workload | OpenTelemetry Demo 3.1.0 with the patches in `environment/demo-fork/`; 15 incidents and scripted traffic |
| Schedule | Baseline from 2026-11-25T00:58Z; the schedule ends at 2026-11-25T05:57Z (`schedule.json`, `actuator.jsonl`) |
| Sessions | 2026-11-25T01:39Z to 2026-11-25T12:47Z. The five live questions were asked during the schedule, the others after it. Sessions ran at most two at a time, because the hosted server allows one Sentry user 60 requests a minute; no call was refused by that limit |
| Client | Claude Code 2.1.330 |
| Models | Claude Haiku 5.5 (`haiku`) and Claude Sonnet 5.5 (`sonnet`), medium effort |
| Limits per session | $1.50 client-reported cost, 900 s wall clock. No graded session reached either; one first attempt kept in `sessions-network/` ended at the wall clock limit |
| Graders | `gpt-6.2-sol`, with `gpt-6.2-astra` deciding a veto, both at `xhigh` effort |

## Results

From the run's [report](report.md) and the [comparison](../../comparison.html). The pass rate
weights questions equally over eligible attempts, so it can differ from passes divided by
eligible attempts.

| Model | Questions | Sessions recorded and graded | Eligible | Passed | Pass rate (95% interval) | Client-reported cost |
|---|---|---|---|---|---|---|
| Haiku 5.5 | 63 | 186 | 184 | 63 | 33.9% (26.0% to 39.3%) | $2.32 |
| Sonnet 5.5 | 63 | 186 | 181 | 67 | 36.8% (27.2% to 46.8%) | $18.42 |

Four sessions were asked again, as the corrections below say. The client exited cleanly in every
session.

## Exclusions

- **Questions.** Two questions have no answer key for this run, because one of their reference queries returned no rows from the reference copy: `i9-ad-cpu`, which was not asked, and the live question `i8-release-check`. The run has 63 questions.
- **Live attempts not asked.** With at most two sessions at a time, the third attempt of four live questions on each model (`i1-release-check`, `i7-release-check`, `i8-release-check` and `i11-release-check`) would have started more than two minutes after the question's time and was not asked: eight attempts. Three scored questions therefore have two attempts on each model, and the run has 186 sessions a model.
- **Sessions.** Seven sessions are left out of the pass rate as infrastructure failures, 2 on Haiku and 5 on Sonnet: in each a call to the hosted server timed out after 60 seconds or lost its connection. Counted as unsuccessful, they give the correct-answer rate that includes infrastructure failures: 33.9% on Haiku and 35.7% on Sonnet.

## Setup notes

- 12 of the 65 questions have reference queries that read metrics, 11 of them among this run's 63. They are scored for Sentry like every other question; the run's report marks them not applicable.
- This run's `incidents.yaml` is the shared catalog with every release's patch number raised by eight (3.1.1 becomes 3.1.9), four more than the local-server run's, whose project is in the same organisation; nothing else differs, and no question names a version.
- Sentry drops span events, so exceptions recorded only as span events are not in Sentry.

## Corrections after the sessions were recorded

- **Four sessions asked again, 2026-11-25** (`sessions-network/`). Four sessions asked after the schedule, two on each model, were asked once more after a network failure or the machine's sleep (one ended at the 900-second limit with no answer after the client's own API retries, one ran across the sleep, and in two the server was not connected when the session started and no Sentry tool was called); the new attempts are the ones graded, one of them passed (`sonnet/s1-count-expired-cards-2`), and the first attempts, never graded, are in `sessions-network/` with `asked.txt` naming each.
- **Attempts without an answer key** (`sessions-unkeyed/`). The four attempts of `i8-release-check` recorded during the schedule, two on each model, are kept in `sessions-unkeyed/`, outside `sessions/`, because the question has no answer key; they are not graded and not counted.
- **Servers that connected late, 2026-11-25.** The report counted a session as an infrastructure failure when the client's first event listed none of the server's tools, though in three sessions (`haiku/i8-verify-fix-1`, `haiku/inspect-slowest-checkout-3` and `sonnet/s1-count-expired-cards-3`) the server connected afterwards and the agent called its tools. The rule was corrected, and it is the one every run's report uses: such a session counts like any other. Here the eligible sessions went from 182 to 184 on Haiku and from 180 to 181 on Sonnet, and Sonnet's passes from 66 to 67; the pass rate went from 34.1% to 33.9% on Haiku and stayed at 36.8% on Sonnet. No other run's numbers differ under the corrected rule, and no answer, transcript or grade changed.
- **One grade, 2026-11-25** (`regrade-2026-11-25/`). `sonnet/i12-duplicate-events-2` met both of its checks and was failed by the veto alone, on a reading of the question's time window that queries saved in another attempt contradict. It was graded again whole with the same graders and failed again, the veto confirmed. No pass rate changed; the grade as it was is in `regrade-2026-11-25/before/`.

## Files

| File | Contents |
|---|---|
| `config.yaml` | The harness configuration: the MCP connection, the excluded and the allowed tools, the client, the two models and the limits |
| `schedule.json`, `actuator.jsonl` | The fault schedule as planned and as applied; questions and answer keys render from the applied times |
| `keys.json`, `keys-unchecked.json` | The answer keys: each question as rendered, its reference queries and what they returned, after and before the parity check |
| `parity.json` | The minute-by-minute comparison of the vendor's telemetry with the reference copy |
| `sessions/<model>/` | For each attempt: the record (`.json`), the client's transcript (`.stream.jsonl`) and the grade (`.grade.json`) |
| `sessions/sessions.jsonl` | The runner's index, one line per session it ran and per live attempt it did not ask |
| `sessions-network/` | The first attempts of the four sessions asked again: record and transcript, not graded |
| `sessions-unkeyed/` | The four attempts of `i8-release-check`: record and transcript, not graded |
| `report.md`, `report.html` | The run's report; the HTML page shows every session with its checks, answer and tool calls |
| `smoke/` | Two sessions on an ad-hoc question and a parity check, made before the schedule started; not scored |
| `incidents.yaml` | This run's incident catalog: the shared one with other release versions |
| `expected-tools.txt` | The 48 tools a session may list and call |
| `mcp-tools.json` | The server's name, version, instructions and tool names at the start of the run |
| `search-check.json` | Eight searches made through the server before the schedule, with the query each ran |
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
# then `alerts create`: see Sentry in environment/README.md

RUN=runs/<vendor>-<date>
mkdir -p $RUN
cp runs/sentry-hosted-2026-11-24/config.yaml runs/sentry-hosted-2026-11-24/incidents.yaml $RUN/
# the saved configuration has /home/user for the home directory; `install-claude-code` puts the
# pinned client under yours
uv run observability-mcp-bench install-claude-code
sed -i.bak "s|/home/user/|$HOME/|" $RUN/config.yaml && rm $RUN/config.yaml.bak
# in $RUN/config.yaml, both URLs name the organisation and project: set them to yours.
# Sessions read the token from SENTRY_MCP_TOKEN
uv run observability-mcp-bench schedule --spec $RUN/incidents.yaml --start <UTC> --output $RUN/schedule.json
uv run observability-mcp-bench actuate --kubernetes --schedule $RUN/schedule.json --log $RUN/actuator.jsonl &
uv run observability-mcp-bench run-questions questions/public/*.yaml --live --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3 --max-concurrent 2
# after the schedule's ready time:
uv run observability-mcp-bench answer-keys questions/public/*.yaml --schedule $RUN/schedule.json \
  --log $RUN/actuator.jsonl --output $RUN/keys.json --clickhouse-command "<copy's clickhouse-client>" \
  --sentry-org <org> --sentry-project <project ID>   # with SENTRY_API_TOKEN
uv run observability-mcp-bench run-questions questions/public/*.yaml --config $RUN/config.yaml \
  --variants haiku sonnet --schedule $RUN/schedule.json --log $RUN/actuator.jsonl \
  --run-id <id> --output-dir $RUN/sessions --passes 3 --resume --max-concurrent 2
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
