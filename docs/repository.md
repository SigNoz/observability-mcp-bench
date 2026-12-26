# Repository layout

| Path | Contents |
|---|---|
| `src/observability_mcp_bench/` | The CLI, vendor adapters, session harness, grading, statistics and reports. |
| `tests/` | Offline tests. `make check` runs them with lint, formatting, types and report freshness. |
| `questions/public/` | The 65 questions: text, time windows, reference SQL, answer-key declarations and rubric. |
| `questions/scenarios.md` | The incidents and scripted traffic the questions are about. |
| `environment/` | The demo workload, the fan-out collector, the reference ClickHouse copy and each vendor's setup. |
| `runs/incidents.yaml` | The incident catalog and timeline a run's schedule is built from. |
| `runs/<run>/` | Configuration, workload evidence, answer keys, sessions, grades and reports. The [run cards](../runs/README.md) describe coverage and missing files. |
| `comparison.yaml`, `comparison.html` | The datasets of the comparison and the report generated from them. |
| `examples/` | A small configuration and a question with synthetic SQL, to show the schemas. |

From a clone of the repository, with Python 3.12+, uv and make:

```sh
make check
```

`make check` is the local and CI entry point. It installs locked dependencies and the pinned
client, then checks lint, formatting, types, offline tests and report freshness. It makes no
model call and contacts no vendor.

The [comparison report](../comparison.html) is the single cross-vendor report. Its
configuration is [comparison.yaml](../comparison.yaml); the [reporting guide](reporting.md)
explains how it is built and how its metrics are defined. The [runs index](../runs/README.md)
links to each run's report and saved evidence.

Credentials belong in environment variables or the gitignored `environment/.env.local`.
Virtual environments, caches, generated runtime stacks, process IDs and session work
directories are not tracked. See the [environment guide](../environment/README.md) to prepare
a deployment, the [harness guide](harness.md) for how a session is run and isolated, and
[adding evals](adding-evals.md) for writing a question and running it.
