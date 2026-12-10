# Bug 900004: Percent discount above 100 gives a negative total
- State: Active | Area: Product\BugTeam | Priority: 2 | Severity: 3 - Medium
- Assigned to: you
- Tags: next
- Linked PRs: none
- Images saved: none

## Repro steps
1. applyDiscount(100, { type: 'percent', value: 120 }).

Actual: -20.
Expected Result: 0 (clamp the total at zero).

## Description
Found during exploratory testing.

## Acceptance criteria
- A percent discount above 100 is rejected with a validation error; no total is computed.

## Discussion (0 comments, oldest first; QA observations are often the newest)
