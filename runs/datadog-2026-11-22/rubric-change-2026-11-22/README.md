# Rubric change for this run, 2026-11-22

Decided on 2026-11-22: for this Datadog run only, two checks also accept the earlier
version that Datadog's own deploy event names. The note is carried in the check's text, so it
shows with that question's results for this run. No other run's keys or grades change.

## Why

Datadog's deploy events carry a `previous_version` tag taken from the organisation's history.
For this run's first releases they name another version, not the 3.1.0 the service was
running:

| Release in this run | `previous_version` in Datadog's event | Running before the release |
|---|---|---|
| payment 3.2.4 | 3.2.1 | 3.1.0 |
| cart 3.1.5 | 3.1.2 | 3.1.0 |

The two checks fail an answer that names a wrong earlier version. Agents identified the right
rollout and the right new version and quoted the event's earlier version, alone or beside 3.1.0.
11 of the 12 sessions failed on that check alone, with every other critical check met.

## What changed

The `rollout` check of `i1-what-changed` and of `i11-what-changed`, in this run's
`keys-unchecked.json` and `keys.json`, gained one sentence each:

- `i1-what-changed`: for this run only, 3.2.1 named as the version before, alone or beside
  3.1.0, also matches, because the deploy event the vendor recorded for this release carries
  previous_version 3.2.1 though payment was running 3.1.0.
- `i11-what-changed`: the same with 3.1.2 and cart.

The text names no vendor, because the judge reads it beside tool evidence in which the
vendor's name is masked.
Nothing else in either keys file changed. The question files under `questions/` are unchanged.

The 12 sessions of those two questions (3 passes on each model) were graded again with the same
pinned judges, each session whole, so the judge also read the other two checks again. Their
earlier grades and both keys files from before the change are in `before/`. The regrade's
output is `regrade-haiku.out` and `regrade-sonnet.out`, and `outcomes.txt` lists each session's
outcome and verdicts before and after. `report.md` and `report.html` were written again.

## Result

Regraded on 2026-11-22 at 07:55–07:58Z. Only the `rollout` verdict changed, on 10 sessions; the
`link` and `versions` verdicts are the same on all 12.

| Question | Passed before | Passed after |
|---|---|---|
| `i1-what-changed` | 0 of 6 | 6 of 6 |
| `i11-what-changed` | 1 of 6 | 5 of 6 |

`haiku/i11-what-changed-1` still fails: it says 3.1.5 replaced 3.1.4, which is neither the
running version nor the one the event names.

With the earlier grades, the run's `report.md` would show 69% (122 of 195) on Haiku and 67%
(124 of 195) on Sonnet. It shows 71% (126 of 195) and 71% (130 of 195).
