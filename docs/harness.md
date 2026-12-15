# Claude Code session harness

The harness runs one already-resolved variant against one rendered question. It owns the
session directory, generated configuration, Claude process and descendants. It does not
start vendor backends, implement vendor adapters, grade answers, schedule trials, or manage
the whole-run spend cap. The caller supplies the endpoint of an already-running server and
stops scheduling sessions when the run budget is exhausted.

## Configuration and entry point

Add `harness` to the base configuration or a variant patch. A harness patch replaces the
whole harness object; it does not merge individual limits or headers.

```yaml
harness:
  cost_cap_usd: 10  # An example; choose the scored-run cap after the pilot.
  wall_clock_seconds: 1800
  mcp_timeout_ms: 60000
  interrupt_grace_seconds: 10
  terminate_grace_seconds: 5
  server_name: vendor
  connection:
    type: http
    url: https://example.invalid/mcp
    headers:
      Authorization:
        variable: BENCH_VENDOR_TOKEN
        prefix: 'Bearer '
```

`cost_cap_usd` is required when running a session. Existing offline configurations remain
valid without `harness`. A URL server build supplies the connection URL when `connection`
is omitted; git/image builds need a connection. HTTP URLs must have no userinfo or fragment; nonsecret query parameters are retained.
Credentials belong in headers, which contain environment variable names rather than values. Generated
JSON contains `Bearer ${BENCH_VENDOR_TOKEN}`. Reserved client/provider/proxy environment
names cannot be used as vendor credentials. `type: stdio`, an absolute `command`, `args` and
`env` are supported, for the local client-check server and vendors whose MCP server runs locally
(Sentry's). `env` maps the server's variable names to environment variables like headers do, so
the generated JSON holds `${SENTRY_ACCESS_TOKEN}`, never the value. A header's `prefix` is
empty, `Bearer `, `Basic ` or `Sentry-Bearer `, the scheme Sentry's hosted server takes for a
user token.

```sh
uv run observability-mcp-bench run-session \
  --config config.yaml --variant baseline \
  --rendered-question rendered-question.json --run-id run-1 \
  --output reports/session.json \
  --transcript reports/session.stream.jsonl
```

The question file is a serialized `RenderedQuestion`. Only its question text is sent to
Claude; reference SQL remains out of the prompt. The prompt adds current UTC time
and a fixed request for supporting evidence, with nobody available for follow-up questions.
The Python API is `harness.run_session(variant, question, run_id=...)`.
It returns a `SessionRun` with the normalized record, redacted stream JSON, and any full
persisted tool-result files in memory. The caller can retain these artifacts; all session
files are removed before the function returns, including on failure.

Every session runs in a random `session-…` directory under the system temporary directory.
The client sends the model its working directory in the first request, and it saves an
oversized tool result in a folder named after that directory and tells the model the path. So
the caller cannot name any part of it: `work_root` and `--work-root` are accepted and ignored.
A directory the caller named could show the model the benchmark's name, the vendor or the
variant. `TMPDIR` decides the location and has to be a neutral path. If the temporary directory is inside a Git repository, including a worktree or a
path reached through a symlink, the harness fails before launching the client; set `TMPDIR`
to a location outside repositories. Saved records and transcripts still go to the requested
output paths. The init event records the actual workspace.

## Command verified on 2026-11-21

The client is pinned to Claude Code 2.1.330 (`harness/claude_code.py`).
`observability-mcp-bench install-claude-code` downloads npm's darwin-arm64, linux-arm64 or
linux-x64 package of that version, checks it against the integrity hash recorded there, and
installs the binary as `~/.local/share/observability-mcp-bench/claude-code/2.1.330/claude`.
Nothing else updates that copy, where a shared install would move with a routine upgrade. Its
`--version` returned `2.1.330 (Claude Code)`, and every
flag below was present in its `--help`. The runner repeats both checks using the isolated
environment before each session and rejects a version or missing-flag mismatch.

This is the complete argument vector for the client-check variant, with the home directory
shortened to `~` and the freshly generated session directory and UUID substituted. It runs in
`$SESSION/workspace`, an empty directory:

```sh
~/.local/share/observability-mcp-bench/claude-code/2.1.330/claude \
  -p --output-format stream-json --verbose \
  --strict-mcp-config --mcp-config "$SESSION/mcp.json" \
  --tools Read,ToolSearch,ListMcpResourcesTool,ReadMcpResourceTool \
  --allowedTools 'ToolSearch,ListMcpResourcesTool,ReadMcpResourceTool,mcp__probe__*' \
  --permission-mode dontAsk --permission-prompts none \
  --no-session-persistence \
  --model claude-haiku-5-5 --effort medium \
  --settings "$SESSION/settings.json" --setting-sources '' \
  --disable-slash-commands --no-chrome --session-id "$UUID" \
  --add-dir "$SESSION/.claude/projects"
```

The harness passes the prompt on stdin and uses no shell. For scored variants, server
namespace, cost cap, model, effort and binary come from the variant. Excluded unqualified
MCP tool names become a `--disallowedTools mcp__<server>__<tool>,...` argument. With
`harness.allowed_tools`, `--allowedTools` names each of those tools in place of
`mcp__<server>__*`, so a tool the server lists outside them can't be called.
Arbitrary `client.flags`, enabled skills, and extra settings other than `tool_search: true`
are rejected rather than silently changing the fixed client.

- `-p`, `--output-format stream-json`, `--verbose`: noninteractive streaming output.
- `--strict-mcp-config`, `--mcp-config`: only the vendor's MCP server.
- `--tools`, `--allowedTools`, `--disallowedTools`: built-in and vendor tool boundaries.
- `--permission-mode dontAsk`, `--permission-prompts none`: deny anything requiring a prompt.
- `--no-session-persistence`, `--model`, `--effort`: no saved transcript, and the model pins.
- `--settings`, `--setting-sources ''`: explicit settings without user/project/local settings.
- `--disable-slash-commands`: no skills or commands resolve.
- `--no-chrome`: disable browser integration.
- `--session-id`: select the UUID used by the tool-results read permission before launch.
- `--add-dir`: the config directory's `projects` folder, the only readable place outside the
  empty workspace; it holds just this session's oversized tool results.

The client runs without `--bare`, because `--bare` reads only
`ANTHROPIC_API_KEY` and benchmark sessions run on a Claude subscription's OAuth token. What
`--bare` turned off is covered instead: empty setting sources and an explicit settings file
(no user/project settings or plugin hooks), a session-local config directory (no user plugins,
local memory or keychain login), `autoMemoryEnabled: false`, `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1` (no
CLAUDE.md discovery) and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` (no telemetry, error
reports or background traffic). Offline wire checks place CLAUDE.md directly above the actual
session to verify that ancestor instructions don't reach the model.

The environment is built from scratch: fixed PATH/LANG, session-local HOME, XDG config/cache,
`CLAUDE_CONFIG_DIR` and `TMPDIR`, the isolation switches above with `DISABLE_AUTOUPDATER=1`,
one `MCP_TIMEOUT` and `MCP_TOOL_TIMEOUT`, explicitly referenced vendor variables, and one
credential: `ANTHROPIC_API_KEY` if set, otherwise `CLAUDE_CODE_OAUTH_TOKEN`.
Proxy variables, provider selection and result-limit overrides are absent.
`ENABLE_TOOL_SEARCH` is absent for hosted and local MCP servers. The CLI sets it to
`false` to expose its one local tool immediately. The server config also has the same
tool timeout in milliseconds.
Credential values are omitted from object representations and replaced if echoed in captured
output. The generated configuration contains no credential values.

Git context is disabled with both `includeGitInstructions: false` and
`CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS=1`. The workspace is outside Git repositories. Inherited
`GIT_*` variables are dropped; vendor credential mappings cannot override Git or XDG
configuration. The environment supplies a Git discovery ceiling and excludes global/system
Git configuration for subprocesses that honor those variables; the pinned client strips the
ceiling from its own Git calls, so client isolation relies on workspace placement and its Git
context controls. `CLAUDE_CODE_DISABLE_FILE_MENTIONS=1` disables automatic `@` file expansion.
MCP server instructions and deferred-tool announcements remain enabled; disabling all
attachments would remove both. Settings disable local memory and hooks, and the environment
also sets `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` and `CLAUDE_CODE_DISABLE_ORG_MEMORY=1`.
The clean environment excludes remote host/account-memory context variables, including
`SYSTEM_REMINDER_MEMORY_CONTEXT`, which vendor credential mappings cannot supply.

Claude Code normally adds a Git-status snapshot and recent commit subjects independently
of its file tools. Restricting Read and disabling CLAUDE.md alone do not suppress it.
See [Git context controls](https://code.claude.com/docs/en/settings-reference#includegitinstructions)
and [context outside the system prompt](https://code.claude.com/docs/en/agent-sdk/modifying-system-prompts#turn-off-the-context-your-agent-replaces).

Reads are confined by layout. The workspace is empty; the config directory, temp files and
the session's `mcp.json` and `settings.json` sit beside it, and
`blockReadsOutsideWorkingDirectories` refuses reads outside the workspace and the added
`projects` folder, where an allow rule names `*/<UUID>/tool-results/**`. Denying the whole
working directory and reopening tool-results inside it with "!" carve-outs does not work: the
deny wins, so the model can't read its own oversized results. Symlink escapes are also subject
to Claude's permission checks.

Three things about oversized results matter here:

- **The client deletes them when the session ends.** A `--no-session-persistence` session
  removes its saved tool results on exit, so the runner copies them while the session runs
  (`saved_tool_results`) and the record still holds the full result. Without that the record would hold only the note naming the file, and
  the call would count as rejected. Dropping `--no-session-persistence` also keeps the files,
  but then the client saves the session's transcript into the same `projects` folder, which
  the model may read. `CLAUDE_CODE_FORCE_SESSION_PERSISTENCE=1` breaks the output stream.
- **The note the model gets** reads "Error: result (N characters) exceeds maximum allowed
  tokens. Output has been saved to <path>".
- **The model can read a saved result back whole.** `Read` refuses a file over 25,000 tokens and
  offers `allow_large: true`; in the live check Haiku 5.5 used it and got all 76,038 characters.

These are client context and tool-permission controls, not an OS sandbox. A stdio MCP server
still runs as the current OS user. Run reference benchmarks on a worker without managed
Claude settings: OS or subscription-managed settings can override session settings and are
outside this guarantee. The checks do not establish isolation for remote-host account memory
or arbitrary administrative policies.

## Process lifecycle

Every invocation is a fresh session, so other Claude processes cannot be reused. The runner
starts its own POSIX session/process group, records the process identity, and tracks descendants
through psutil while Claude runs. The wall-clock deadline sends SIGINT to Claude first, allowing
it to emit its final record. After the interrupt grace period, remaining owned processes receive
SIGTERM, then SIGKILL after the termination grace period. Normal completion also cleans up
remaining descendants. Process groups catch orphaned children; tracked identities cover
detached descendants. No unrelated process is signalled. Cleanup failure raises an error.

The cost cap is applied to the finished session, not by the client. A session that
completes without an error and whose client-reported cost is over `cost_cap_usd` gets the
`cost_cap` stop. Nothing stops a session at the cap while it runs: the wall-clock deadline limits
how long it can accrue cost, and a session it interrupts keeps the `wall_clock` stop. The
client's own `--max-budget-usd` isn't used, because with it the
client adds a line to every model turn, `USD budget: $0.0007461/$1.5; $1.4992539 remaining`. A
model can read the first figure as what is left and stop before running a query, saying the
budget is nearly spent. No session in the runs under `runs/` reached its cap.

`wall_clock` and `cost_cap` stops produce FAIL with the safety-stop failure label. If interrupted
output has no result record, the record says so and warns that usage and cost are incomplete.
An early stop before init retains an empty init snapshot and `model_verified=false`.
`usage_complete=false` marks unknown totals; zero token/cost fields in such a record are only
the recorded lower bound and must not be used as a complete run-spend measurement.

## Normalization and classification

`normalize_transcript()` records the original init event, ordered tool names and their canonical
SHA-256, tool-use IDs, arguments, raw results and decoded result text, UTF-8 text byte counts,
error/protocol flags, final answer, usage, cost, CLI version and served-model evidence. It pairs
parallel calls by ID. Unexpected or duplicated result IDs, malformed JSON, extra/excluded tools,
and CLI/model mismatches fail loudly. A truncated last JSON line is tolerated only for a known
interruption. Full saved results are loaded before session cleanup when the client result
references their path. `SessionRun.result_files` preserves the saved bytes as decoded text.

A successful record needs served-model proof from assistant messages or `modelUsage`; the init
model alone is not proof. Every observed model must match the pin. Failed initialization or
client execution is infrastructure; a safety stop is still a failed attempt.

Stream JSON does not provide complete timing and token diagnostics. Tool timestamps are
nullable and used only when explicitly present. Session tool time is the union of tool intervals,
so overlapping calls are counted once. Model time and tool-definition/result token counts are
null when unavailable. The record carries warnings; no estimated clock or token breakdown is
presented as a measurement. Hooks/OpenTelemetry collection is a proposed follow-up, not enabled.

`classify_call()` applies the same generic rules to all tools. Transport/timeouts/429 and
permission/safety refusals take precedence over error flags; 5xx remain server errors. Other
flags, protocol errors, error envelopes and fixed error-shaped text are rejected. Successful
empty results stay accepted. Numeric HTTP codes inside retrieved rows/logs are not transport
status. Ambiguous error vocabulary is retained as `classification_ambiguous` without a model
call. `VendorHook(evidence, generic)` runs after generic rules and may override a classification
or mark field/tool discovery. Generic ToolSearch and resource-listing calls are discovery.
The ambiguity flag and raw evidence are the seam for a future offline LLM-assisted review.

For Coralogix the HTTP configuration sets the fixed public header `mcp-read-only: true`.
The bearer token still comes from the environment. The classifier checks the hosted v2
response envelope for DataPrime and service catalog errors or empty results and for empty
PromQL vectors and matrices. It treats DataPrime warnings as content, even with no records.

A failed call counts as a transport failure only for what its result itself reports. The words
are not read in the input schema Claude Code appends to a failed call of a deferred tool, nor in
the field names of a JSON result: a schema's examples (`e.g. timeout`) and a batch summary's
`"timeout": 0` once made calls the agent had got wrong look like infrastructure, which leaves a
session out of the pass rate.
Sentry's hook keeps a result its server heads `**Input Error**` rejected: the server's
explanation of a search it couldn't parse quotes `(error OR timeout)`.

`relabel-sessions --records <dir>` classifies a run's saved calls again and derives each
session's result from them, the transcript's final event and the client's exit code, for a rule
corrected after the sessions ran. It lists the records that would change; with
`--write <before dir>` it rewrites those, first copying each as it was. Answers, results,
transcripts and grades are not touched.

## Client checks and present limitations

The official Python MCP SDK is pinned to 2.3.0 in the dev group. The synthetic stdio server in
`tests/harness/check_server.py` exposes 41 catalog tools, one result tool exceeding 50,000 characters, and
one resource, plus a server-instruction canary. An offline test exercises the real SDK catalog,
resource and result contracts. With the pinned binary installed, two additional offline checks
capture exact requests at an ephemeral localhost fake API, which rejects the request without
making a model call. They verify that server instructions, deferred MCP names and resource
tools are present, while ancestor CLAUDE.md and Git-commit canaries are absent. One case
deliberately stays inside Git to test the client control independently of relocation; the
other has a non-Git ancestor. All probe processes, sockets and temporary files are cleaned up.
The paid suite shares one Haiku 5.5 session with a $0.75 cap and a three-minute safety deadline:

```sh
uv run pytest --live -m live -s -rs
```

It checks ToolSearch references before MCP invocation, resource readback, full persisted-result
readback, denied unrelated reads (a file beside the session, synthetic answer keys and rubric,
and the session's own settings), CLAUDE.md isolation, and catalog equality. The fixture
creates a disposable Git repository and caller home containing synthetic canaries.
It inspects request bodies using `OTEL_LOG_RAW_API_BODIES=file:<directory>`;
every request must parse with a system prompt and messages, contain the server instructions
and tool name, and exclude Git, local-home, answer-key, rubric, and project-file canaries.
The check rejects withheld-content markers (including account-memory redaction) and correlates
every successful transcript response with its request through the capture index. Missing,
truncated or withheld captures fail verification. The logger redacts extended thinking, so
this is not an exact-byte capture; the separate localhost tests inspect the wire directly.
Raw payloads are deleted with the fixture's temporary
directory. Request logging is enabled only by this test. A paid run
saves a path-sanitized stream/result-files/normalized-record fixture as
`tests/fixtures/harness/live-client-check.json`, with path slugs sanitized too; a replay test
normalizes it again and compares everything but result byte sizes, which sanitizing changes.
The checked-in `synthetic-stream.jsonl` is hand-authored and explicitly not a real transcript.
Default pytest runs skip all paid checks. Temporary test files stay under `.pytest-tmp/`.

Credentials and raw requests are not saved in the repository. On a subscription, the client's
reported cost is the API-equivalent figure, not a charge.

On 2026-11-21 all eight live checks passed with pinned 2.1.330 and Haiku 5.5. Request
captures correlated with transcript responses; each retained MCP instructions and tool
context and excluded the canaries. The probes of files the agent must not read were denied;
resource and oversized-result reads succeeded; no request reported the spend to the model.
Reported API-equivalent usage was $0.0097.

Sources: the pinned 2.1.330 `--help`/`--version`,
[Claude CLI reference](https://code.claude.com/docs/en/cli-reference),
[permissions](https://code.claude.com/docs/en/permissions),
[MCP configuration and tool search](https://code.claude.com/docs/en/mcp),
[official Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0), and
[psutil process APIs](https://psutil.readthedocs.io/en/latest/).

## Coralogix CLI

The [CLI configuration](../runs/coralogix-cli-2026-12-14/config.yaml) uses a `cx` connection.
Claude Code gets one local tool, `mcp__coralogix__cx`, and `Read` for saved output.
The launcher uses MCP over stdio to receive an argument list. It runs the signed CLI
directly, with no shell, no deferred tool discovery and no connection to hosted MCP.
The model gets the command’s stdout, stderr and exit code or a launcher denial.
The prompt asks for supporting evidence “from the cx CLI” in place of “from the
available MCP server”. Both use the same question template.

Before starting the client the harness checks the Apple Silicon executable digest and
the credential file’s permissions. Only the [launcher](../src/observability_mcp_bench/vendors/cx_cli.py)
loads the read key. It checks each command against an allowlist.
Each invocation uses a temporary home, the EU2 region and the query credential. The
agent cannot choose another host, profile or credential. See the [run card](../runs/coralogix-cli-2026-12-14/README.md)
for the release, command limits and spacing between sessions.
