---
name: scheduled-expectation-checks
description: Evaluate whether a scheduled report, standup, or other expected submission was received for its stated period and grace window.
---

# Scheduled Expectation Checks

## Procedure

1. Require an explicit schedule or expectation record, its owner or scope, due time, reporting period, and grace period.
2. Compare expected submissions only with supplied submission records for the same scope and period.
3. Classify as received, due-soon, overdue, or unknown. Use unknown if the schedule, grace period, or submission coverage is incomplete.
4. Cite both the expectation and the matching submission search/coverage evidence when available.
5. State the as-of time and avoid duplicate alerts for the same expectation and period.

## Limits

Do not infer a missed report from a missing row unless the source package confirms complete coverage. Do not infer negligence or work failure from a late or absent submission.