# Transcripts and records

Session records (`sessions/<model>/<question>-<n>.json`), the client's transcripts
(`.stream.jsonl`) and grades (`.grade.json`) are published as recorded, except that
identifiers were replaced by fixed placeholders, and that the reference queries copied into
each record carry the comments of the question files as published. The transcripts leave
out the client's `rate_limit_event` lines, which report the usage state of the account the
sessions ran on and nothing about a session. The Opus exports also remove the
nested `rate_limit_info` account details and replace the reset time and local
time zone in three Datadog client errors with `[time and zone hidden]`. Their
transcripts, records and veto quotes retain the same diagnostic, including
the refusal reason. Apart from these substitutions and
omissions, answers, calls, tool results, timestamps, usage, model and tool versions,
and grades are unchanged. Every other file of a run, such as its index, answer keys and reports,
uses the same placeholders.

Corrections made to a run's records or grades before publication, such as call labels derived
again, a session graded again or a session asked again, are listed in that run's card under
"Corrections after the sessions were recorded", with the session records and grades as they were
kept beside them.

## What was replaced

| Kind of identifier | Placeholder |
|---|---|
| Home directories of the machines' users, in the client's path and in configuration | `/home/user` |
| The per-user temporary directory of macOS, where each session's work folder lived | `var/folders/xx/xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`, and the same with dashes in the client's folder names |
| Email addresses of the accounts used with hosted vendors | `user@example.com` |
| Sentry: the organisation's slug, each project's numeric ID, and the account's user ID and name | `example-org`, `0000000000000000`, `0000000` and `User` |
| November Datadog organization name and numeric ID | `ExampleOrg` and `0000000` |
| Datadog snapshot links in both runs | Zeroed organization and snapshot UUIDs |
| Coralogix and Opus session work directories and derived project paths | `/tmp/bench-session-NNNN` with a distinct number per session, and its dashed form |
| Coralogix and Opus local client socket paths, including process numbers | `/tmp/agent/client.sock` |
| Opus container guest kernel release and build string | `0.0.00-linuxkit` and `example-kernel-build (timestamp suppressed)` |
| Datadog Opus operator, organization and audit event owner | `ops@example.invalid`, `example-org` and `00000000-0000-0000-0000-000000000001` |
| Coralogix container guest kernel release and build string | `example-linuxkit` and `example-kernel-build` |
| Coralogix team subdomains in links for the two workload executions | `example-team` and `example-retry` |
| Coralogix numeric team and company IDs in CLI output, log index names, queries and repeated text | `0` on the first team and `1` on the second |
| Dash0: the organisation's ID in links | `00000000-0000-0000-0000-000000000000` |

The same identifier is the same placeholder everywhere, so a quote in a grade still matches the
answer or the tool result it was taken from. No key, token or password was found in the
records; the harness replaces credential values in what it captures, and the files were
searched for the shapes of keys and tokens before publication.

The [Coralogix CLI records](coralogix-cli-2026-12-14/README.md) include the argument
lists, standard output, standard error and exit statuses, or a denial if the launcher
refused the command. Each recorded result was checked against the native command journal
after the same substitutions. The public configuration uses example paths to the signed
binary and the credential file.

In the Opus runs, the client saved some large results separately. The
`large-results/<question>-<n>.json` files map anonymized paths in the stream
to the corresponding tool outputs. Replay reads these files as data. The paths
inside them do not need to exist on your machine. The
[offline tests](../tests/test_opus_runs.py) reconstruct the records and check the
saved grading decisions, including the three redacted quotes.

The SigNoz and Grafana Opus journals keep the original start and finish events
in `attempts.jsonl`, without the `limits` lists that duplicate account usage
information. The SigNoz journal omits one account reset event and retains the
stop after its smoke check. Its [run card](signoz-opus-2026-12-15/README.md#setup)
explains the stop and where to find the three archived attempts.

## What this means for a reader

- A placeholder can be longer or shorter than what it replaced. A recorded size, such as a
  tool result's `result_size_bytes`, is the size of the text as it was, and a report's "N more
  characters" note counts the original text. For the Opus runs the substitutions
  inside tool result text preserved byte lengths. Every published tool result still
  matches the original recorded byte count.
- Where a report cut a tool result in the middle of an organisation's link, the cut link's
  host is a cut placeholder.
- Left as recorded, because they identify nothing private: addresses on reserved example
  domains and example addresses in vendors' tool descriptions, the service account address SigNoz
  generates for an account named `mcp-server`, paths inside vendors' own documentation and
  stack traces, dataset and project names such as `otel-prod`, resource IDs such as monitor
  and rule IDs, the names of the Docker Compose projects, and the URLs a vendor's server
  returned about its own service. Coralogix run labels, including the `-mcp-` labels on
  repeated sessions, and demo cluster node names identify the workload and are also retained.
  The Opus streams retain client request, session and message IDs and provider
  signatures. Datadog's `mcp-reader` is the generic name of the read-only benchmark
  account. Datadog Watchdog story keys are resource IDs that also appear in links
  to the same stories.
