# Contributing

A Python benchmark for observability MCP servers. Use `uv` from the repository root.

## Commands

- Setup: `uv sync --locked`
- All checks, the same as CI: `make check`
- Offline tests only: `uv run pytest`
- Update the comparison: `uv run observability-mcp-bench comparison`
- Check that the report is fresh: `uv run observability-mcp-bench comparison --check`

Run `make check` before proposing a change to code. A documentation-only change needs its
links and `git diff --check` to pass. Live model calls and deployments need a budget of your
own; nothing in the default checks makes one.

## Rules

- **Recorded data stays as recorded.** Don't edit answers, transcripts, tool outputs or
  grades under `runs/`. A change to a grade or a label is made by the tool that produced it,
  with the files as they were kept beside the new ones and the reason in the run card.
- **One grade per session, one comparison.** Edit the comparison's generator and template,
  then regenerate `comparison.html`; individual reports stay under `runs/`.
- **The agent sees only the question.** Keep reference SQL, answer keys and rubrics out of
  evaluated prompts, and keep MCP server instructions and tool discovery as the vendor ships
  them. Use the pinned client, model configuration, permissions and cost caps.
- **Follow the reporting rules** in `docs/reporting.md` for eligibility and aggregation. Keep
  a missing measurement unknown, and call the client's cost figure what it is: a
  client-reported API-equivalent cost, not a bill.
- **Every vendor gets the same treatment.** A change to a question, a rubric, the classifier
  or the grader applies to all vendors, and says so.
- **Tests** cover observable behaviour and important failure paths. Extend existing coverage,
  avoid tests that mirror implementation details, and keep the default suite offline.
- **Code:** strict types and Ruff's 100-character line length. Vendor behaviour lives in
  `vendors/`, session execution in `harness/`, and grading and statistics stay independent of
  network execution.
- **Credentials** belong in environment variables or ignored local files, never in the tree.
- **Processes:** every evaluated session is new. Track and clean up the processes and
  resources you start, and never stop one you didn't.
- Use conventional commits.

## Reporting a problem with a vendor's setup or a grade

See [Report a misconfiguration](README.md#report-a-misconfiguration).

## References

- Layout: `docs/repository.md`; saved runs: `runs/README.md`
- Client execution and isolation: `docs/harness.md`
- Contracts, questions, answer keys and grading: `docs/offline-core.md`
- Metrics and the comparison report: `docs/reporting.md`
- Telemetry and infrastructure: `environment/README.md`
