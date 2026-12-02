# Regrade of one session, 2026-11-25

One session, `sonnet/i12-duplicate-events-2`, was graded again because the veto that failed it
is contradicted by queries saved in this run. No other grade changes.

## Why

The answer gives 29 orders and 2,900 duplicate skips. Both numeric checks were MET and the score
was 1.0, and both figures match the reference key. The veto judge then failed the session: it
said the 2,900 skips include events at 05:07:12Z, which the question's half-open window excludes,
so the count overcounts. The saved queries contradict that: the first Sonnet pass
(`sessions/sonnet/i12-duplicate-events-1.json`) queried the window both ways, `<05:07:12Z` and
`<=05:07:12Z`, and got 2,900 both times. This pass disclosed its inclusive query and its
uncertainty about the boundary; its count was right.

A veto's decision can't be recomputed from the saved verdicts, so the session could only be
graded again.

## What changed

The session was graded again whole, with the same pinned judges (`gpt-6.2-sol`, with the
`gpt-6.2-astra` veto when asked) and the run's keys (2026-11-25T17:34Z). Its grade as it was is in
`before/sonnet/i12-duplicate-events-2.grade.json`, the report as it was in `before/report.md`, and
the grader's output in `regrade-sonnet-i12-duplicate-events-2.out`. The new grade replaces the
old in `sessions/sonnet/`, and `report.md` and `report.html` were written again. No record or
transcript changed.

## Result

`sonnet/i12-duplicate-events-2` stays FAIL (score 1.0): `orders` and `duplicates` MET again, and
the veto confirmed again, with the same reasoning (the half-open window excludes 05:07:12Z, so
2,900 overcounts). The saved queries still contradict that reasoning; the grade is kept as the
pinned judges gave it.

The regrade changed no pass rate: `report.md` came out the same as `before/report.md`, Haiku
34% (63 of 186) and Sonnet 37% (66 of 186), and `report.html` changed only by the new grade's
veto text. The report now in the folder differs from `before/report.md` by the correction to
servers that connected late, made afterwards and described in the run's card.
