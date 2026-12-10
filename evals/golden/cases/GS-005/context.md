# Bug 900005: Mobile app shows order totals 100x too large
- State: Active | Area: Product\BugTeam | Priority: 1 | Severity: 2 - High
- Assigned to: you
- Tags: next
- Linked PRs: none
- Images saved: none

## Repro steps
1. Create an order with total 12.50.
2. Read it through the order API (toOrderResponse).
3. Open it in the mobile app.

Actual: API returns total "1250" (string, cents); the mobile app shows 1250.00.
Expected Result: the API returns total as a number in currency units (12.5) so the mobile app shows 12.50.

## Description
The mobile team asks us to change the field.

## Acceptance criteria
- The order API returns `total` as a number in currency units.

## Discussion (0 comments, oldest first; QA observations are often the newest)
