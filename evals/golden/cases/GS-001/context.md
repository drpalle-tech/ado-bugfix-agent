# Bug 900001: Timer shows 0:60 instead of 1:00
- State: Active | Area: Product\BugTeam | Priority: 2 | Severity: 3 - Medium
- Assigned to: you
- Tags: next
- Linked PRs: none
- Images saved: none

## Repro steps
1. Call formatDuration(59.6).
2. Observe the result.

Actual: "0:60".
Expected Result: "1:00". Seconds must never show 60; the value is rounded to the nearest whole second first.

## Description
Reported on the job timer screen. Also seen near the hour: 3599.5 seconds shows "59:60".

## Acceptance criteria
- formatDuration(59.6) returns "1:00".
- formatDuration(3599.5) returns "1:00:00".
- Existing formats are unchanged.

## Discussion (1 comments, oldest first; QA observations are often the newest)
### QA Tester, 2026-01-10T09:00:00Z
Confirmed on the latest build with 59.6 and 3599.5.
