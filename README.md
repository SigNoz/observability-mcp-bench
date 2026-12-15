# Observability MCP Open Benchmark

A benchmark of observability MCP servers. It asks an AI agent questions about incidents on a
demo application and grades its answers using a reference copy of the telemetry. Each
session uses one read-only interface. The main comparison uses MCP servers. For Coralogix,
we also tested the same questions through its CLI.

## Results

The tables cover seven vendors, with one more run each for Coralogix, Sentry and SigNoz
([the runs](#the-runs)). The full report in [comparison.html](comparison.html) shows seven
runs by default, covering 2,712 graded sessions. It includes effort, cost, reliability and
per-capability views. Each run's own report and evidence are under [runs/](runs/README.md).

Each table is sorted by the default MCP run’s pass rate, highest first.

Claude Haiku 5.5:

| Vendor | Questions | Eligible of graded sessions | Passed | Pass rate (95% interval) | Correct, infrastructure failures counted | Tool call error rate |
|---|---|---|---|---|---|---|
| SigNoz | 65 | 195 of 195 | 150 | 76.9% (61.9% to 86.9%) | 76.9% | 1.4% |
| ClickStack | 65 | 195 of 195 | 148 | 75.9% (61.3% to 84.7%) | 75.9% | 5.2% |
| Dash0 | 65 | 194 of 195 | 140 | 72.3% (58.5% to 81.0%) | 71.8% | 13.8% |
| Datadog | 65 | 181 of 195 | 126 | 70.8% (57.2% to 78.8%) | 64.6% | 3.7% |
| Coralogix, hosted MCP<br>Coralogix, CLI | 58<br>64 | 174 of 195<br>184 of 192 | 122<br>127 | 70.1% (57.2% to 80.2%)<br>66.7% (50.4% to 78.8%) | 70.1%<br>66.1% | 27.0%<br>N/A |
| Grafana | 65 | 195 of 195 | 122 | 62.6% (50.9% to 70.3%) | 62.6% | 5.1% |
| Sentry, hosted server<br>Sentry, local server | 63<br>64 | 184 of 186<br>192 of 192 | 63<br>58 | 33.9% (26.0% to 39.3%)<br>30.2% (21.7% to 40.8%) | 33.9%<br>30.2% | 9.7%<br>22.0% |

Claude Sonnet 5.5:

| Vendor | Questions | Eligible of graded sessions | Passed | Pass rate (95% interval) | Correct, infrastructure failures counted | Tool call error rate |
|---|---|---|---|---|---|---|
| SigNoz | 65 | 195 of 195 | 153 | 78.5% (63.7% to 87.4%) | 78.5% | 0.7% |
| ClickStack | 65 | 195 of 195 | 149 | 76.4% (66.7% to 82.5%) | 76.4% | 2.4% |
| Dash0 | 65 | 194 of 195 | 144 | 73.8% (59.1% to 82.2%) | 73.8% | 16.9% |
| Grafana | 65 | 195 of 195 | 144 | 73.8% (62.9% to 81.2%) | 73.8% | 5.6% |
| Coralogix, hosted MCP<br>Coralogix, CLI | 58<br>64 | 174 of 195<br>188 of 192 | 124<br>129 | 71.3% (62.1% to 79.5%)<br>67.2% (51.3% to 77.4%) | 71.3%<br>67.2% | 19.8%<br>N/A |
| Datadog | 64 | 185 of 195 | 130 | 70.6% (58.9% to 77.6%) | 66.7% | 6.0% |
| Sentry, hosted server<br>Sentry, local server | 63<br>64 | 181 of 186<br>192 of 192 | 67<br>58 | 36.8% (27.2% to 46.8%)<br>30.2% (21.1% to 39.3%) | 35.7%<br>30.2% | 13.7%<br>27.3% |

How to read the tables:

- **Coralogix’s row** shows hosted MCP first and the [cx CLI](runs/coralogix-cli-2026-12-14/README.md)
  second. In [comparison.html](comparison.html), select **Coralogix MCP and CLI** and
  **Shared eligible questions** to compare the same 57 questions on either model.
  The CLI has no MCP tool error rate. Commands exited with a nonzero status on 13.3%
  of Haiku calls and 14.2% of Sonnet calls across the CLI’s 64 scored questions,
  including discovery and excluding infrastructure failures and launcher denials.
- **Sentry's row** has two lines, one for each of its runs. The first is the run through the
  MCP server Sentry hosts, which is the Sentry entry of `comparison.html`. The second is the
  run through Sentry's MCP package run locally.
- **Pass rate** takes each question's pass fraction over its eligible attempts, then averages
  the questions with equal weight, so it can differ from passed divided by eligible.
- **Eligible** leaves out sessions that ended on an infrastructure failure, such as a vendor's
  rate limit. "Correct, infrastructure failures counted" puts them back as unsuccessful.
  Both measures exclude questions whose telemetry failed the parity check. For Coralogix MCP,
  that leaves 58 questions and 174 eligible attempts per model.
- **Differences between two vendors** are in `comparison.html`: pick any run as the reference
  and it shows every other run's pass-rate difference from it, paired on the questions both
  runs share, with an interval that resamples whole incidents. An interval that includes zero
  does not separate the two. The intervals are not adjusted for comparing several vendors.
- **Tool call error rate** is the share of calls to the vendor's own tools that the server
  rejected or failed, including ones the agent recovered from. The client's own calls, such
  as its tool search, are left out. It describes friction, not answer quality.

SigNoz's second run reads SigNoz v0.117.0 through MCP server v0.1.0, both released on
2026-03-25, with the same questions, client, models and graders. Its pass rate is 62.1% on
Haiku (121 of 195 sessions; 50.0% to 69.6%) and 66.2% on Sonnet (129 of 195; 53.1% to 75.0%).
That is 14.9 points (6.2 to 21.7) and 12.3 points (2.1 to 20.0) below the SigNoz row. Its tool
call error rate is 3.2% on Haiku and 2.0% on Sonnet.

The numbers come from `comparison.html`; `uv run observability-mcp-bench comparison --check`
confirms the page matches the saved sessions and grades.

## Method

**Workload.** The [OpenTelemetry Demo](https://github.com/open-telemetry/opentelemetry-demo)
3.1.0 on a local Kubernetes cluster, with a small fork that rewords the telemetry strings
that name a fault. A seeded schedule of about five hours runs 15 incidents (bad releases, lock
contention, a memory leak, a dependency that can't be reached, a traffic surge and others)
and a block of scripted checkouts. [questions/scenarios.md](questions/scenarios.md) describes
each one.

**Telemetry.** One collector strips fault and harness markers from the demo's telemetry and
sends the same stream to the vendor and to a reference ClickHouse copy. Each vendor is given
the same five alert rules, where it can hold them.

**Questions.** 65 questions an operator would ask: 24 investigations, 19 aggregations, 18
lookups and 4 verifications, over traces, logs, metrics, alerts and Kubernetes data. Five
are asked during the schedule, in words relative to now ("we released a new version of quote
about 10 minutes ago"); the rest are asked after it, with explicit time windows. Each
question file has its text, its reference SQL and its rubric
([questions/public/](questions/public/)).

**Answer keys.** Reference SQL runs over the reference copy, never over a vendor. A parity
check compares the vendor's store with the copy minute by minute. It excludes a question whose
window touches a damaged minute, one where the two differ by more than a set margin. Numeric
answers are held to declared tolerances.

**Sessions.** Each attempt is a new headless Claude Code 2.1.330 session. MCP runs give the
agent one vendor's read-only tools. The CLI run gives it one local tool to invoke the signed
`cx` executable with read-only arguments. The client can read its own saved
tool results and nothing else on the machine, and has no memory, project instructions or web
access. The agent gets the question, the current time and a fixed request for supporting
evidence. Every question is asked three times on Claude Haiku 5.5 and three times on Claude
Sonnet 5.5, at medium effort, with a 900-second limit and a $1.50 client-reported cost cap.
The hosted-server Sentry run left eight attempts unasked because they would have started late
([Limitations](#limitations)). [docs/harness.md](docs/harness.md) has the exact command and
the isolation checks.

**Grading.** `gpt-6.2-sol` judges each rubric check and quotes the span of the answer, or of
the tool evidence, that decides it. A check that fails because the answer leaves something out
needs no quote. The judge reads the answer as written. For a question with a check decided on
tool evidence, it also reads that evidence with the vendor's name masked. In one session of
the hosted-server Sentry run, whose server connected after the session started, the name was
not masked. Code decides numeric checks from the answer keys, and a quote that isn't found
leaves its check unresolved. When the judge reports a forbidden claim or a wrong core
conclusion, `gpt-6.2-astra` decides it independently before it fails a session.
[docs/offline-core.md](docs/offline-core.md) has the rules.

**Infrastructure failures.** A session in which a tool call met a transport failure, a
timeout or a rate limit, or whose server offered no tools, keeps its record and is left out
of the pass rate. No client failed in these runs. The corrections below describe the hosted
Sentry sessions repeated after connection problems and the Coralogix questions repeated
after telemetry discrepancies or rate limits.
[docs/reporting.md](docs/reporting.md) defines every metric and exclusion.

## The runs

| Vendor | Product | Interface | Tools given | Where it ran | Dates (UTC) |
|---|---|---|---|---|---|
| ClickStack | ClickStack 2.46.0 | Built into ClickStack 2.46.0 | 23 | Self-hosted | 2026-11-21 to 2026-11-22 |
| Coralogix | Coralogix, hosted (EU2) | [Hosted ws-ai-mcp 2.0.0](runs/coralogix-archive-2026-12-13/README.md)<br>[cx CLI 0.1.38](runs/coralogix-cli-2026-12-14/README.md) | 66<br>1 | Hosted<br>Local CLI | 2026-12-13 to 2026-12-14<br>2026-12-14 |
| Dash0 | Dash0, hosted (eu-west-1) | Dash0's hosted server | 37 | Hosted | 2026-11-21 |
| Datadog | Datadog, hosted (US1) | Datadog's hosted server | 52 | Hosted | 2026-11-21 to 2026-11-22 |
| Grafana | Grafana 13.3.1, Tempo 3.1.1, Loki 3.7.10, Mimir 3.2.6 | mcp-grafana 2.3.0 | 46 | Self-hosted | 2026-11-21 |
| Sentry | Sentry, hosted (US) | Two setups, one run each. Sentry's hosted server (`mcp.sentry.dev`, "Sentry MCP" 0.42.0): [sentry-hosted-2026-11-24](runs/sentry-hosted-2026-11-24/README.md), the entry the comparison uses. `@sentry/mcp-server` 0.50.0 run locally: [sentry-2026-11-22](runs/sentry-2026-11-22/README.md) | 48 hosted<br>46 local | Hosted | 2026-11-25 hosted<br>2026-11-22 local |
| SigNoz | SigNoz v0.151.0 | SigNoz MCP server v1.0.0 | 33 | Self-hosted | 2026-11-22 to 2026-11-23 |
| SigNoz, older release | SigNoz v0.117.0 | SigNoz MCP server v0.1.0 | 19 | Self-hosted | 2026-11-24 |

The default view shows seven MCP runs, including the hosted servers for Coralogix and
Sentry. The Coralogix CLI, local Sentry server and older SigNoz release are available in
the vendor views and the full list. Selecting a new dataset can change which questions
all selected runs share, including the scores shown for existing vendors in the shared view.
Each run's [card](runs/README.md) has its configuration, its exclusions and the
corrections made to its records or grades after the sessions were recorded. Session records and
transcripts are published with identifiers redacted
([runs/TRANSCRIPTS.md](runs/TRANSCRIPTS.md)).

### Corrections after the sessions were recorded

The first three corrections fixed grading and reporting code across vendors. When a session
or a question was repeated, the run card links to the original evidence.

| Correction | Applied to | Effect |
|---|---|---|
| **Call labels.** The word `timeout` appeared in the tool's input schema or in the vendor's error text, so some of an agent's own rejected calls were labelled infrastructure failures, which leaves a session out of the pass rate | Every saved call in the five of these runs recorded at the time, labelled again with the corrected classifier | 8 ClickStack and 19 Sentry sessions count in the pass rate again. ClickStack's pass rate fell by 0.3 points on Haiku and 0.5 on Sonnet; Sentry's stayed at 30.2% on both |
| **Quote check.** A judge's quote with a changed first capital or an unescaped quotation mark was not found, which left its check unresolved and the session not passed | Every session that had failed on an unverified quote, graded again whole with the same judges | One SigNoz and one ClickStack session on Haiku now pass |
| **Servers that connected late.** A session counted as an infrastructure failure, which leaves it out of the pass rate, when the client's first event listed none of the server's tools, though the server connected afterwards and the agent called its tools | The rule every run's report and the comparison use. The hosted-server Sentry run's report and the comparison were built again | Three sessions of the hosted-server Sentry run count in the pass rate. Its pass rate went from 34.1% to 33.9% on Haiku and stayed at 36.8% on Sonnet, with one more pass. No other run's numbers differ under the corrected rule |
| **One more grade under the quote rule.** A judge's quote left out one field from the middle of the span it quoted and was not found, which left its check unresolved and the session not passed | The one session of the SigNoz v0.117.0 run that had failed on an unverified quote, graded again whole with the same judges | It now passes: Sonnet went from 128 to 129 passes of 195, 65.6% to 66.2% |
| **Two rubric checks.** The version before a release is also accepted as the one the vendor's own deploy event names | The Datadog run, whose deploy events named another version than the one running | 10 Datadog sessions changed from fail to pass |
| **Four sessions asked again.** One session ended at the 900-second limit with no answer after the client's own API retries, one ran across the machine's sleep, and in two the server was not connected when the session started and no Sentry tool was called | The hosted-server Sentry run: the four sessions, asked once more | The new attempts are the ones graded, and one of them passed. The first attempts were never graded and are kept in the run's folder |
| **Telemetry parity.** Repeated the 19 Coralogix questions whose windows contained excess logs or duplicate spans | Both models and all three attempts per question, with a new workload and matching keys | The 46 originally eligible questions scored 73.2% on Haiku and 73.9% on Sonnet. Including 12 recovered questions gives 70.1% and 71.3% across 58. Seven remain excluded. |
| **CLI rate limits.** All three Haiku attempts hit HTTP 429 on two Coralogix questions | Repeated both complete Haiku batches with their own workload and keys | Both questions became eligible, bringing Haiku coverage from 62 to 64 questions. Two of the six new sessions still hit rate limits. |

One further session of the hosted-server Sentry run was graded again for a veto that saved
queries contradict, and failed again.

Run `uv run observability-mcp-bench relabel-sessions --records runs/<run>/sessions` to check
call labels offline. The classifier proposes no changes for the ten runs. No MCP grade fails
because of an unverified quote. The [Coralogix MCP card](runs/coralogix-archive-2026-12-13/README.md)
lists the five affected Sonnet grades. In the Coralogix CLI run, JSON escaping can
prevent quote verification. Four eligible Haiku attempts and seven eligible Sonnet
attempts remained unresolved and count as non-passes. The [CLI card](runs/coralogix-cli-2026-12-14/README.md)
shows how much this could change the comparison.

## Limitations

- **One client.** Every session used Claude Code 2.1.330. How a client loads tool schemas and
  handles large tool results differs between clients and versions, so these results may not
  carry over to another client.
- **Two models.** Claude Haiku 5.5 and Claude Sonnet 5.5 at medium effort. No other model or
  model family was run.
- **Three attempts a question, 65 questions, 16 groups.** The groups are the 15 incidents and
  one more that holds the 16 questions belonging to none. Questions about one incident pass
  or fail together, so the intervals resample groups and are wide: a difference of a few
  points is not resolved. The intervals describe this mix of questions and incidents. They
  don't estimate the variability between repeated workload executions or grader uncertainty.
- **Different workload executions.** Each vendor ran on its own telemetry. Coralogix MCP uses
  46 questions from the first workload and 12 from a second one with the same schedule seed.
  The original CLI workload reused the first team on another schedule. Some CLI sessions
  queried earlier data. Both interfaces used the same fresh team and workload for repeated
  questions. Timed clients ran concurrently and post-run CLI clients ran serially.
  Answer keys depend on the execution, so the effect of vendor and workload cannot be separated.
- **Sentry takes no metrics.** It was sent traces and logs, and two of the five alert rules
  could not be created. The 12 questions whose reference queries read metrics are scored for
  Sentry like the rest. Two questions had no answer key for the hosted-server run, which has
  63, and one had none for the local-server run, which has 64.
- **Sentry's two server setups.** The comparison uses the run through Sentry's hosted MCP
  server. The run through its MCP package run locally was made three days before it, with 46
  tools where the hosted server gave 48. That local server was given no LLM key and runs a
  search as Sentry search syntax, where the hosted one rewrites plain English into that syntax
  itself. Each is one run of one setup, so the difference between the two lines is not a
  controlled comparison of the servers. In the hosted-server run, sessions ran at most two at
  a time to stay under the server's rate limit. Eight third attempts of live questions would
  have started more than two minutes late and were not asked, and 7 of its 372 sessions are
  left out of the pass rate as infrastructure failures.
- **Datadog's excluded sessions.** 24 of its 390 sessions are left out of the pass rate as
  infrastructure failures: 22 met Datadog's rate limit and 2 started without its tools. One
  question lost all three Sonnet attempts that way. Counting them as unsuccessful gives 64.6%
  on Haiku and 66.7% on Sonnet. Its run also used other version numbers for the demo's
  releases, and two rubric checks differ for it; its
  [run card](runs/datadog-2026-11-22/README.md) has both.
- **Versions are those of the run dates.** Hosted services have no version to pin, and every
  server here has changed or will change.
- **Cost is client-reported.** It is an API-equivalent figure, not a bill, and excludes the
  judge, hosting and telemetry.

## Reproduce

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and make.

```sh
uv sync --locked
make check                                      # lint, types, offline tests, report freshness
uv run observability-mcp-bench comparison       # rebuild comparison.html from the saved runs
```

Neither `make check` nor the rebuild makes a model call or contacts a vendor. To run the
benchmark against a vendor you need its account or a local deployment, a Claude account for
the sessions and access to the grader models:

1. Prepare the environment and the vendor: [environment/README.md](environment/README.md).
2. Follow the "Reproduce" section of that vendor's [run card](runs/README.md): a new run
   folder with a copy of the configuration, then schedule, actuator, live questions, answer
   keys, the other questions, grading, reports.
3. Add the run to `comparison.yaml` and rebuild the comparison.

A new run makes new telemetry, so its answer keys and its numbers will differ from these.
[docs/adding-evals.md](docs/adding-evals.md) covers writing a question.

## Report a misconfiguration

If you work on one of these servers, or you see a setting, a version, a permission, an answer
key or a grade here that misrepresents a vendor, open an issue on this repository with:

- the run folder and, where it applies, the session (`runs/<run>/sessions/<model>/<question>-<n>`);
- what is wrong, and what the setting or the answer should be;
- a source: the vendor's documentation, or the tool call in the transcript.

Corrections are recorded in the affected run's card.

## Repository layout

| Path | Contents |
|---|---|
| `src/observability_mcp_bench/` | The CLI, vendor adapters, session harness, grading and reports. |
| `questions/` | The questions with their reference SQL and rubrics, and the scenario notes. |
| `environment/` | The demo workload, telemetry pipeline, fault injection and each vendor's setup. |
| `runs/` | Sessions, transcripts, answer keys, grades and reports for all ten runs. |
| `tests/`, `docs/` | Offline tests and guides. |

Guides: [repository layout](docs/repository.md) · [harness](docs/harness.md) ·
[contracts and grading](docs/offline-core.md) · [reporting](docs/reporting.md) ·
[adding evals](docs/adding-evals.md) · [environment](environment/README.md) ·
[contributing](CONTRIBUTING.md)
