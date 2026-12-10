# Bug 900002: Fixed discount larger than subtotal gives a negative total
- State: Active | Area: Product\BugTeam\Checkout | Priority: 1 | Severity: 2 - High
- Assigned to: unassigned
- Tags: next
- Linked PRs: none
- Images saved: none

## Repro steps
1. Subtotal 20.
2. Apply a fixed discount of 25: applyDiscount(20, { type: 'fixed', value: 25 }).

Actual: -5.
Expected Result: 0. A fixed discount can reduce the total to zero but never below.

## Description
Customers saw negative totals at checkout with large vouchers.

## Acceptance criteria
- Fixed discount never makes the total negative; it is clamped at 0.
- Percent discounts behave exactly as today.

## Discussion (0 comments, oldest first; QA observations are often the newest)
