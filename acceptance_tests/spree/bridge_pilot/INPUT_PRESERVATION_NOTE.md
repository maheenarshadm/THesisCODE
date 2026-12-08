# Spree (C04): were the DMN rule inputs preserved?

Automated check: the function `preservation()` in `execute_rules.py`, run after all checks (and after the temporary
change C8 and the diagnostic were restored). It re-reads every rule input of every subject from Spree's PostgreSQL and
compares it with the value in `spree_merged.db`. Output: `execution/input_preservation.csv`.

## Result: 82 of 82 inputs equal to the generated values

| Subjects | Inputs compared | Equal |
|---|---|---|
| 11 subject orders (1, 2, 16000004/05/06/14/16/17/18/19/20) | customer reference, email, completed (yes/no), item_total | 44 / 44 |
| Customers 1 and 10000001 | number of completed orders | 2 / 2 |
| 8 generated promotions | starts_at (as a day number), expires_at (day), usage_limit, number of discount rows on its actions | 32 / 32 |
| Generated line items 1-3 | quantity | 3 / 3 |
| Customer 1 | discount rows on completed orders | 1 / 1 |

Dates are compared as generator day numbers: day 100 = 2026-12-08, the same mapping the load used. For example, the
far-future start of promotion 30000002 is still day 16777216.

## What this does not cover

- **Raw values that are not rule inputs** and were changed (both logged):
  - discount amount 1 -> -1 (C5);
  - order 16000014's completion, removed during two checks and restored (C8). The check confirms it is completed
    again.
- **Derived values Spree recomputes:**
  - `item_total` is equal because the test-side line items (C7) rebuild it at the generated amount.
  - The volume-tier line items' price is the decision output itself, which Spree recomputed during the check.
- **The validator's own evaluation.** It ran on the unmodified `spree_merged.db` (step 1), not on Spree's database. The
  comparison above shows that the two hold the same input values.
