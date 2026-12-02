# Adding evals

An eval is a question YAML file with reference SQL, answer-key declarations, and a rubric.
Start with a read-only question under `questions/public/`. Write operations are not yet
supported by the runner.

## 1. Copy a similar question

Use an existing [public question](../questions/public/), such as
[the latency comparison](../questions/public/i2-getproduct-p95.yaml):

```sh
cp questions/public/i2-getproduct-p95.yaml questions/public/my-question.yaml
```

Change `id` to match the new filename and choose a unique ID. Set the signal, task,
difficulty, capability, and incident tags. Use a new ID when changing what an existing
eval measures so saved results retain their meaning. `examples/question.yaml` illustrates
the schema; its SQL is synthetic.

## 2. Define the question and evidence

- Write a user question without naming tools, reference SQL, or the expected answer.
- Define time windows using schedule anchors and use `{window.start}` / `{window.end}`
  in the prompt and SQL. The anchors must exist in the run's schedule or actuator log.
- Query the reference telemetry copy. Each path with numeric keys or facts returns one row;
  declare units, computations, and justified tolerances. Guard against empty data producing
  a plausible answer. Evidence-only paths must return at least one row.
- Supply all valid data paths. Use `vendors` on a path only when its data is vendor-specific.
  Every path must provide keys for every numeric check and facts referenced by check text.
- For a new incident, update [scenario notes](../questions/scenarios.md), implement its
  workload/fault and cleanup in [environment/](../environment/README.md), and include it
  in the run's incident catalog.

Questions asked relative to the current time need `ask` and execution with
`run-questions --live` during the workload. Their text must not contain window placeholders,
and their windows must end by the ask time. See [the contract guide](offline-core.md).

## 3. Define correctness

Include at least one `critical` check. Grade the answer's correctness, not the tool or query
method. Numeric checks use `numeric: true`, `decider: code`, and matching check IDs under
each path's `answer_keys`. Other reasoning checks can use `decider: judge`. Set
`missing_verdict` deliberately; add forbidden claims only for concrete, demonstrably wrong
conclusions. Keep SQL, keys, and rubrics out of the evaluated prompt.

## 4. Validate locally

```sh
uv run observability-mcp-bench lint questions/public/my-question.yaml
make check
```

Lint checks the schema and authoring rules; it does not execute SQL or establish that a
rubric is correct. Independently verify the reference query against real telemetry and
review the rubric before scoring. Extend tests only when adding new runner or grading
behavior. Full field definitions: `uv run observability-mcp-bench schema question`.

## 5. Run, inspect, and report

With the [environment](../environment/README.md) and [harness](harness.md) configured,
use a new directory under `runs/` and an authorized model-call budget:

1. `answer-keys`: compute keys using the run's schedule, actuator log, and vendor parity
   check after the question windows close. Inspect exclusions; missing evidence must stay
   unscored. `--no-parity` is for debugging.
2. `run-questions`: pass the new question files, configuration, variants, schedule, log,
   run ID, temporary work root, output directory, and pass count. Use `--live` for `ask` questions.
3. `grade-sessions`: grade those saved records against their keys. Inspect answers,
   key values, and verdicts before including the run in a comparison.
4. `report`: generate the run's Markdown report and, with `--html` and `--keys`, its HTML
   report. Keep both beside the run's evidence and link them from [the runs index](../runs/README.md).
5. Add the dataset's records and key paths to [comparison.yaml](../comparison.yaml), then run
   `uv run observability-mcp-bench comparison` and open `comparison.html`.

For live questions, start `run-questions --live` alongside the actuator before their ask
times, then compute keys after their windows close and grade the saved sessions.

These are `observability-mcp-bench` subcommands; use `uv run observability-mcp-bench
<command> --help` for required arguments. Preserve raw records and one current grade per
session. Follow the [reporting rules](reporting.md) for eligibility and aggregation.
