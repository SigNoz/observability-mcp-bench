# Regrade of one session, 2026-11-23

Decided on 2026-11-23: the sessions that lost a pass to an unverified judge quote are
graded again. In this run that is one session, `haiku/i1-triage-checkout-alert-2`. No other grade changes.

## Why

A judge backs each verdict with a quote, and a quote that is not found in the answer or the tool
evidence turns the check to UNRESOLVED; an unresolved critical check makes the session count as
not passed. In `haiku/i1-triage-checkout-alert-2` the judge agreed with the answer on `real`, but
the judge wrote a plain quotation mark in its quote where the JSON tool result has it escaped (`\"`), so the quote was not found and the check was marked UNRESOLVED.

The check on quotes (`grading.verify_quote`) was corrected for two copying
slips: a sentence's first capital and an escaped quotation mark. The quote now verifies under the corrected check.

The judge's own verdict is not kept when a quote fails, so the session could only be graded
again, not recomputed.

## What changed

The session was graded again whole, with the same pinned judges and the run's keys, from a
checkout with the corrected check (2026-11-23T03:34Z). Its grade as it was is in `before/haiku/i1-triage-checkout-alert-2.grade.json`, the
report as it was in `before/report.md`, and the grader's output in `regrade-haiku-i1-triage-checkout-alert-2.out`.
`report.md` and `report.html` were written again. No record or transcript changed.

## Result

`haiku/i1-triage-checkout-alert-2` went from UNRESOLVED (score 0.6) to PASS (score 0.75): `real` went from UNRESOLVED to MET; `cause` (MET) and `release` (NOT_MET) are as they were.

The run's pass rates in `report.md`: Haiku from 75% (147 of 195) to 76% (148 of 195); Sonnet is unchanged at 76% (149 of 195).
