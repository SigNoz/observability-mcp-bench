# Regrade of one session, 2026-11-25

Decided on 2026-11-23: the sessions that lost a pass to an unverified judge quote are graded
again. In this run that is one session, `sonnet/i8-release-check-3`. No other grade changes.

## Why

A judge backs each verdict with a quote, and a quote that is not found in the answer or the tool
evidence turns the check to UNRESOLVED; an unresolved critical check makes the session count as
not passed. In `sonnet/i8-release-check-3` the answer says the new ad version was probably
unhealthy, finds three `GetAds` failures returning gRPC 14 (`UNAVAILABLE`) and no errors on the
old version, and the retrieved spans support all three. The judge agreed on `verdict`, but its
quote of the span left out the intervening `"network.peer.port":""` field, so the quote was not
found. With that field restored, the repository's quote check accepts it.

The judge's own verdict is not kept when a quote fails, so the session could only be graded
again, not recomputed. `haiku/i1-diagnose-checkout-failures-1` had the same omission on its
`release` check but already passed, so it is not graded again: the rule is for lost passes.

## What changed

The session was graded again whole, with the same pinned judges (`gpt-6.2-sol`, with the
`gpt-6.2-astra` veto when asked) and the run's keys (2026-11-25T08:15Z). Its grade as it was is in
`before/sonnet/i8-release-check-3.grade.json`, the report as it was in `before/report.md`, and
the grader's output in `regrade-sonnet-i8-release-check-3.out`. `report.md` and `report.html`
were written again. No record or transcript changed.

## Result

`sonnet/i8-release-check-3` went from UNRESOLVED (score 1.0) to PASS (score 1.0), no veto:
`verdict` went from UNRESOLVED to MET; `before` and `partial` (both MET) are as they were.

The run's pass rates in `report.md`: Sonnet from 66% (128 of 195) to 66% (129 of 195), clean /
recovered passes from 112 / 16 to 113 / 16; Haiku is unchanged at 62% (121 of 195).
