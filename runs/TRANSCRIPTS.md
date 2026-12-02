# Transcripts and records

Session records (`sessions/<model>/<question>-<n>.json`), the client's transcripts
(`.stream.jsonl`) and grades (`.grade.json`) are published as recorded, except that
identifiers were replaced by fixed placeholders, and that the reference queries copied into
each record carry the comments of the question files as published. The transcripts leave
out the client's `rate_limit_event` lines, which report the usage state of the account the
sessions ran on and nothing about a session. Nothing else was changed:
answers, tool calls and their results, timestamps, token counts, costs, versions and grades
are untouched. Every other file of a run, such as its index, answer keys and reports,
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
| Datadog: the organisation's name as the creator of monitors and events, its numeric ID, and the IDs in public snapshot links | `ExampleOrg`, `0000000` and zeroed UUIDs |
| Dash0: the organisation's ID in links | `00000000-0000-0000-0000-000000000000` |

The same identifier is the same placeholder everywhere, so a quote in a grade still matches the
answer or the tool result it was taken from. No key, token or password was found in the
records; the harness replaces credential values in what it captures, and the files were
searched for the shapes of keys and tokens before publication.

## What this means for a reader

- A placeholder can be longer or shorter than what it replaced. A recorded size, such as a
  tool result's `result_size_bytes`, is the size of the text as it was, and a report's "N more
  characters" note counts the original text.
- Where a report cut a tool result in the middle of an organisation's link, the cut link's
  host is a cut placeholder.
- Left as recorded, because they identify nothing private: addresses on reserved example
  domains in vendors' tool descriptions and documentation, the service account address SigNoz
  generates for an account named `mcp-server`, paths inside vendors' own documentation and
  stack traces, dataset and project names such as `otel-prod`, resource IDs such as monitor
  and rule IDs, the names of the Docker Compose projects, and the URLs a vendor's server
  returned about its own service.
