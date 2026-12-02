# Regrade of one session, 2026-11-23

Decided on 2026-11-23: the sessions that lost a pass to an unverified judge quote are
graded again. In this run that is one session, `haiku/i11-what-changed-2`. No other grade changes.

## Why

A judge backs each verdict with a quote, and a quote that is not found in the answer or the tool
evidence turns the check to UNRESOLVED; an unresolved critical check makes the session count as
not passed. In `haiku/i11-what-changed-2` the judge agreed with the answer on `rollout`, but it
lowered one capital in its quote: the answer reads "**What changed:** The cart service was
rolled…" and the quote "the cart service was rolled…", so the quote was not found.

The check on quotes (`grading.verify_quote`) was corrected for two copying
slips: a sentence's first capital and an escaped quotation mark. That quote verifies under the
corrected check.

The judge's own verdict is not kept when a quote fails, so the session could only be graded
again, not recomputed.

## What changed

The session was graded again whole, with the same pinned judges and the run's keys, from a
checkout with the corrected check (2026-11-23T03:37Z). Its grade as it was is in `before/haiku/i11-what-changed-2.grade.json`,
the report as it was in `before/report.md`, and the grader's output in
`regrade-haiku-i11-what-changed-2.out`. `report.md` and `report.html` were written again. No
record or transcript changed.

## Result

`haiku/i11-what-changed-2` went from UNRESOLVED (score 1.0) to PASS (score 1.0): `rollout` went
from UNRESOLVED to MET; `link` and `versions` (both MET) are as they were.

The run's pass rates in `report.md`: Haiku from 76% (149 of 195) to 77% (150 of 195); Sonnet is
unchanged at 78% (153 of 195).
