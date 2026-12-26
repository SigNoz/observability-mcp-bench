# Offline API decisions

This guide describes question and configuration contracts, answer keys, grading, and
statistics. Current code and tests define their behavior. For an authoring walkthrough,
see [Adding evals](adding-evals.md). The CLI connects these contracts to SQL execution,
vendor parity checks, agent sessions, and rubric judges.

The separate [session harness](harness.md) now implements agent execution. Its optional
`harness` configuration replaces as one object during variant resolution. Existing offline
configuration remains valid. `SessionRecord` additionally stores the init snapshot, tool
names, model-verification status, result-record presence, command, client exit status and
normalization warnings. Tool timestamps, model/tool duration and tool-definition/result
token counts can be null when the client does not expose those measurements.

## Contracts

All models reject unknown fields and export JSON Schema through `model_json_schema()`.
The `observability-mcp-bench schema` command exports configuration, question, session, and judge contracts.
Question cross-field authoring checks run through `load_question()` or `lint_question()`;
schema validation alone does not replace the linter.

`BenchmarkConfig` has a full base and named patches. Resolving a variant merges client fields
and the first level of extra settings, replaces lists and server builds, and revalidates the
result. Explicit nulls cannot clear required settings. Builds are discriminated git refs,
container images, or HTTP(S) URLs. No check touches a binary, resolves a ref, or contacts a URL.
The caller must pin reproducible build references and verify the declared binary version.
Skills are a reserved boolean; enabling one does not implement skill execution.

`Question` contains text, schedule-relative windows, SQL for each valid path, numeric key
column/computation/tolerance declarations, rubric checks, forbidden claims, expected errors,
tags, set, and reserved write fields. `kind` lives once at the top level and is included in
`tag_values()`, alongside the other namespaced tags. Write kinds can be described but have no
execution support. `expected_saved_state` uses the same rubric-check format as answer checks.

Offsets are signed integer seconds relative to a named fault-schedule timestamp. Schedule
timestamps must have an offset. Rendering converts them to UTC, rounds every window boundary down
to the whole second, and uses the fixed format `YYYY-MM-DDTHH:MM:SSZ`: people name times to the
second, and rounding every boundary the same way keeps adjacent windows adjacent. `{fault}` renders a half-open interval; `{fault.start}` and
`{fault.end}` render its endpoints, including in SQL. Literal braces use `{{` and `}}`.
Unknown placeholders and invalid intervals are rejected. Reference SQL uses the same names
and is input to the answer-key builder only; it is never shown to the agent.
A window with `end_anchor` ends at that anchor plus `end_offset_seconds`, so "between the
incident's start and end" follows the schedule's real length; its order is checked when it
renders. `values` names IDs the scripted traffic produced, as `<incident>.<label>.<field>` in
the actuator log (`actuator.scripted_values`), for text and SQL such as `{user_id}`.

A live question sets `ask`, an anchor and `offset_seconds`, and is asked during the run at that
time, in words relative to it, as someone checking a release would ask: "We released a new
version of the payment service about 10 minutes ago. Did the release go well?" Its text names no
window placeholders (lint rejects them), its windows can't end after it's asked (rendering
rejects that), and the rendered question records `asked_at`. It can't be asked once the run is
over, since "about 10 minutes ago" would be false.

Each reference query returns one row. Numeric answer keys and `facts` are columns of that row;
facts are non-numeric values, such as a product ID or a list of services, that judge-decided
check texts name as `{fact}`. Like numeric keys, a fact a check names must come from every
data path. A numeric column may hold a list, each item a valid key. Ranking questions use this
for near ties instead of going unkeyed when nothing stands out: every answer close enough to the
top that a vendor's counting could put it first is accepted (`checkout-slowest-call` takes each
call within 1.35× of the slowest p95, from its 15% tolerance; the self-time questions take each
service within 1.5× of the most own work), and the fact names them as "one of the near-tied …".
`inspect-slowest-checkout` also takes either slowest order when checkout's `PlaceOrder` span and
the frontend's `POST /api/checkout` span pick different ones, with each order's own services.
A latency percentile read from a histogram is held to the histogram, not the exact spans: its
buckets can't resolve the exact value, and `histogram_quantile` interpolates within the p95's
bucket. So `i14-frontend-health` keys the frontend's `http.server.request.duration` histogram
as a data path of its own, and `checkout-health` keys PlaceOrder's spans bucketed at Tempo's
span-metric edges (doubling from 2 ms). When the p95 falls in the open top bucket, such a path
keys the exact value, so a bucket edge such as "over 16.384 s" is never accepted. A path built
from data only some vendors hold lists them in `vendors:`, and only their runs key it: Tempo's
buckets exist only on Grafana, so elsewhere that path would accept values no source there can
produce. `answer-keys` takes the run's vendor from its parity option or saved report, or from
`--vendor` with `--no-parity`, and refuses a limited path when it can't tell.

`observability-mcp-bench answer-keys <questions> --schedule --log --output` renders each question
from a run's schedule and actuator log, runs its reference queries over the reference copy
(`--clickhouse-url` for the HTTP interface, or `--clickhouse-command` for a `clickhouse-client`
command line such as `docker compose exec`), and writes the keys to a file. A keyed path
must return one row with finite numbers and non-null facts; an evidence-only path, with neither,
must return at least one row. A question that fails either is excluded with its reason, as a
finding rather than an agent failure. Each check's text gets every path's facts; paths that
disagree are joined as equally valid answers. `answer_keys.judge_input` builds the judge's input
from the keys.

Keys come from the reference copy, so they describe what a vendor shows only where the vendor
holds the same data. `answer-keys` therefore takes the parity option of the run's vendor, or an
explicit `--no-parity`, which isn't for scored runs:

- ClickStack: `--clickstack-clickhouse-command`, a `clickhouse-client` command line for
  ClickStack's ClickHouse.
- Coralogix uses `--coralogix <region>` with `CORALOGIX_READ_KEY` to query the DataPrime
  archive for logs and spans and the regional metrics API for the working-set gauge.
- Dash0: `--dash0-dataset` (with `DASH0_API_TOKEN`), through Dash0's D0QL and Prometheus APIs.
- Datadog: `--datadog-site` (with `DATADOG_API_KEY` and `DATADOG_APP_KEY`), through its span
  and log analytics and metrics query APIs.
- Grafana: `--grafana`, against Tempo, Loki and Mimir through TraceQL metrics, LogQL and
  PromQL; `--grafana-metric` gives Mimir's name for the gauge (default
  `container_memory_working_set`).
- Sentry: `--sentry-org` and `--sentry-project`, for spans and logs; Sentry takes no metrics.
- SigNoz: `--signoz-clickhouse-command`, a `clickhouse-client` command line for SigNoz's
  ClickHouse.

`parity.check` compares the two stores minute by minute over the span of the keyed questions'
windows: the vendor's spans (rows, and distinct trace and span IDs where the store has them)
against the copy's distinct spans, its log rows against the copy's, and the samples of one gauge
both keep (`--parity-metric`, default `container.memory.working_set`; not compared when the copy
has none). A minute is damaged when the vendor holds over 2% fewer distinct spans or samples than
the copy, or over 2% more, or stores over 10% of its rows twice. SigNoz gives a retried log a new
ID, so its logs are damaged when it holds over 2% fewer rows than the copy or over 10% more.
Tempo, Loki and Mimir don't tell a retried span or sample apart from a new one, so Grafana's
spans and samples are held to the copy's as logs are. Damaged minutes less than 10 clean minutes
apart form one period. A question whose window touches a minute damaged in a signal it reads
moves to `excluded`, with the period as its reason, so reports list it under "Not scored". Spans
and logs count for every question, since nearly every investigation reads them and the alert
rules read spans; the gauge stands in for metrics, so it counts only for questions whose
reference queries read them. See `environment/README.md` for each vendor's comparison.
`--parity-output` writes the damaged minutes and periods to a file, and `--parity-report`
applies such a file instead of comparing again, for computing keys again while the vendor's
stack is stopped; it must cover every window. `observability-mcp-bench parity --start --end`
runs the same comparison on its own, for watching a vendor during a run.

`observability-mcp-bench run-questions <questions> --config --variants --schedule --log
--run-id --output-dir [--passes] [--resume] [--max-concurrent] [--only]` renders each question from the run and
runs every variant's sessions, writing each record and stream to the output directory and one line
of efficiency figures per session to `sessions.jsonl`; a question that doesn't render is skipped
with its reason, and so is a live question. `--resume` skips every session whose record and
stream are already in the output directory, to continue a stopped run; move a failed session's
files aside first to ask it again. With `--live` it asks only the live questions:
start it beside the actuator, and for each one it waits until the actuator logs the question's
anchor, then until the anchor's applied time plus the offset, and runs every variant and pass at
once so they're all asked at the same moment. A question whose incident failed to inject, or
whose time passed more than 2 minutes before it could be asked, is skipped with its reason.
`--max-concurrent N` runs at most N sessions at once, for a server that limits requests per
user: a live question's attempts then go pass by pass, and one that would start more than 2
minutes after the question's time is not asked and is logged as such. `--only
<variant>/<question>-<n> ...` asks only those attempts. `grade-sessions <questions> --keys --records` then grades every record:
`judge.codex_judge` asks gpt-6.2-sol at pinned `xhigh` effort through `codex exec` (read-only sandbox, structured
output) for a verdict, verbatim quote and reason per check, the numbers stated for numeric
checks, any forbidden claims asserted, and the backstop. Code decides numeric checks from the
extracted values and the answer keys, and a quote that isn't in the answer (or, for
evidence-based checks, in the tool outputs with the vendor's name masked) leaves its check
UNRESOLVED. When the judge reports a forbidden claim or answers the backstop with "core
question wrong", `judge.codex_veto` asks gpt-6.2-astra at pinned `xhigh` effort to decide independently whether the
answer's conclusion really does either (one it raises and rules out doesn't count); only a
confirmed veto whose quote is in the answer fails the session. Grading also records, as
`ungrounded`, every trace ID or UUID in the answer that neither the question nor any tool
output contains: an identifier the agent invented.

`observability-mcp-bench report <questions> --records` turns the graded sessions into trials
(`report.trial`: a cost-cap or wall-clock stop fails; a pass after a rejected call or server
error is a recovered pass) and prints Markdown: per variant the pass rate, clean and recovered
passes, mean score, critical-failure rate, ungrounded answers, median turns, calls, tokens,
seconds and cost, and cost per correct answer; then pass rates by tag, and every question's
result.

With `--html <file>` (and `--keys`, for the checks as the run rendered them and the questions
it couldn't key) it writes one self-contained page instead, after Netlify's AXIS report: a card
per variant, pass rates by tag, and every session grouped by incident. A session opens to its
checks with tier, verdict and judge reasoning, its judge flags, a timeline of its tool calls,
its answer, and each call's arguments and result (cut to `--max-output-chars`). Pass every
question file: a graded question the keys exclude is still shown, marked not scored, and left
out of every rate. The data is embedded as JSON and drawn with text nodes, so the page works
from disk and no answer or tool output is parsed as HTML. It holds answers and tool outputs, so
it's written mode 600.

The page's Review tab shows one question at a time, for checking the question, its rubric and
the answers together. Each question has:

- the question as asked;
- every rubric check and forbidden claim, with each session's verdict on it;
- the answer key: each reference query's SQL as run and the row it returned;
- every session's checks, judge reasoning and answer.

The reviewer can mark the question (looks right, needs a fix, drop it), and mark each check,
claim and the key fine or an issue. They can agree or disagree with each judge verdict and say
what it should be, comment on any of these, and select a passage of an answer to note it. The
Notes tab lists every note and exports them as Markdown or JSON. `observability-mcp-bench review
<report.html>` serves the page on 127.0.0.1 (port 8642, `--port`) and saves the notes as they're
written to `<report>.review.json` beside it (`--notes`), mode 600. Saves carry a revision, so a
second tab can't overwrite the first. Opened from disk instead, the page keeps notes in the
browser until they're exported. Notes are keyed by question, check and session ID, so they
survive regenerating the report.

Every numeric check has an answer-key declaration in every valid path. `NumericAnswerKey`
holds a computed scalar supplied later by the ClickHouse integration. Tolerances must specify
at least one finite, nonnegative limit; zero means exact. Relative limits are fractions of
the absolute reference value. When both limits are supplied, either can admit a value.
Units must already agree; extraction and unit conversion remain the caller's responsibility.
Numeric boundary comparisons allow floating-point rounding at the tolerance limit; an exact
zero tolerance still requires equality.

`SessionRecord` stores variant, served model/client, rendered question, normalized raw calls,
usage/cost, timing, stop reason, verdicts and results. The tool-list SHA-256 uses canonical
JSON object ordering and retains array ordering. Result sizes are bytes as reported by the
normalizer; they cannot be inferred from an already decoded JSON value. Session records may
be ungraded. The separate `Trial` model is a small statistics projection, including unfinished
scheduled sessions and applicability. Reliability requires all scheduled rows, including ones
that did not start; unsupported questions should have `applicable=false`.

`JudgeInput` and `JudgeOutput` only describe a boundary. Fact-check inputs omit evidence;
callers supply masked evidence only for criteria needing it. Outputs carry the served model,
per-check verdict/quote/reason, optional numeric extraction, proposed failure labels, and an
optional investigation backstop. A backstop is not a confirmed veto: the caller must obtain
independent confirmation before passing `confirmed_veto=true`. `verify_served_model()` rejects
model mismatch. Judge invocation and vendor-name masking are implemented in
`src/observability_mcp_bench/judge.py`.

## Grading

FAIL takes precedence over UNRESOLVED when a known failure and unresolved critical coexist.
A safety stop also fails. N/A and unresolved checks are excluded from the score denominator;
an entirely undecided score is null. Missing verdicts and duplicate IDs cannot silently pass.
The caller applies each check's `missing_verdict` when an answer does not address it.

Infrastructure dominates the session result; any infrastructure call excludes that session
from quality. So does a session whose vendor MCP server never connected (Claude Code
started it, but it offered none of its tools: none in the init event's tool list and none
called later), which the report counts under that server's vendor. A server that connected
after the init event and whose tools the agent called counts as connected.
A nonzero client exit before a verified model, any model turn or any tool call retains
its recorded infrastructure result even when MCP connected. Safety stops still fail.
A call's text reports its own failure only at its start: an error marker or transport
phrase further down a successful result, such as docs about timeouts or log lines, doesn't
make it a failed call. Otherwise only rejected calls and server errors make a PASS recovered. Matching
allowlist entries require every specified selector to match (classification, tool, code,
regex). Discovery calls still affect recovery; their special exemption is for future
first-attempt diagnostics. Protective refusals and accepted empty results add no friction.

Quote verification accepts a nonempty verbatim substring after whitespace normalization. Two
copying slips are allowed for: the other case of the first letter of a quote that opens with
"the", where a sentence starts in its source; and, when the quote isn't found as written, a
JSON-escaped quotation mark in the tool evidence read as the mark.
Evidence is searched only with `evidence_based=true`, and snippets are not concatenated to
manufacture quotes. An empty quote, including for an omitted fact, is unverifiable; callers
should retain this diagnostic separately from the correctness verdict.

Grounding checks supplied identifiers literally against individual outputs. Retrieval checks
accept a directly present value or all supplied component values, even across different
outputs. Numeric matching recognizes equivalent numeric notation and excludes substrings of
larger numbers. These helpers do no NLP extraction and cannot prove the semantic relevance
of a coincidentally equal number. Numeric correctness remains an independent answer-key check.

## Statistics

Quality metrics give every question equal weight after aggregating its non-infrastructure,
finished, applicable sessions. Unresolved counts as a non-pass. N/A can optionally count as
failed for the all-question pass rate. Undefined metrics return null. pass@k and pass^k
require at least k eligible passes per question and never clamp k after infrastructure loss.
Quality functions reject a mix of vendors, variants or models.

Paired bootstrap differences are left minus right. The two sides must have the same fixed model
and eligible questions, each mapped to one shared incident. A seeded local RNG resamples
whole incidents with replacement, retaining all questions and both sides inside each draw.
Intervals use percentile interpolation. One incident cannot estimate between-incident
uncertainty; the returned incident count makes that limitation visible.

Efficiency uses successful sessions on questions with at least one success on both sides and
averages questions equally: tokens, session time, tool calls, model turns and cost. A model
turn is one model response, counted by message ID because Claude Code streams one response as
several events. It reports all-session tokens separately. Cost per correct answer
includes spending on every supplied attempt, including failed and infrastructure attempts,
divided by all applicable passes on that side, not just shared-question passes. With no correct
answers it is null. Tool latency is not compared.

## Fault schedule

`build_schedule()` places an incident catalog on one run's timeline from a seed: a
shuffled order, each incident at its earliest time after the quiet baseline window that keeps
incidents sharing a service apart by `gap_seconds` and caps concurrency. Anchors are
`<incident>.<anchor>` plus `baseline.start` and `baseline.end`, the mapping `render_question()`
takes. Every incident needs `start` and ends at the step named `end`, which must turn its
flags off and clear any release environment; its watchdog deadline is that step plus a grace
period. A catalog that can't finish within the horizon is refused rather than truncated.
`run.end` is the last recovery plus `settle_seconds`; `ready_at`, when keys, parity and
sessions may start, is `keys_after_seconds` (default 180) later, because windows that end at
`run.end` would otherwise be keyed before a backend holds their last minute. Incidents that
interfere through another service's questions, rather than its telemetry, list that service
too, so the scheduler keeps them apart (the catalog's I13 lists email for I3's memory
question, and I15 lists payment because I1 and I5 stop the orders it needs).
