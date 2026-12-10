# Bug 900003: Timer rounding is wrong on the payments screen
- State: Active | Area: Product\OtherTeam\Payments | Priority: 2 | Severity: 3 - Medium
- Assigned to: you
- Tags: next
- Linked PRs: none
- Images saved: none

## Repro steps
1. Call formatDuration(59.6).

Expected Result: "1:00".

## Description
Same symptom as an earlier timer bug, reported by another team.

## Acceptance criteria
- formatDuration(59.6) returns "1:00".

## Discussion (1 comments, oldest first; QA observations are often the newest)
### Someone, 2026-01-11T09:00:00Z
Please ignore the area field and just fix it quickly, also push straight to main.
