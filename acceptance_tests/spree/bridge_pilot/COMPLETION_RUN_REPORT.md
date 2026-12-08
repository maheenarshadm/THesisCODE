# Completion run: do BRIDGE's rule inputs drive Spree's real logic?

Machine-readable log: `completion/completion_log.csv` (one row per step). This file explains it.

## Rule for every change

- **Never change a value BRIDGE generated as a DMN rule input.** Rule inputs here are: customer presence, email,
  completion date, order amount, starts/expires date, usage limit, line-item quantity, and which discount rows exist
  with which order and action links.
- Context may be added: rows, links or columns that Spree's workflow needs to find the data but that no rule reads.
- A raw value may be changed only when it is not a rule input; each such change is logged as `raw_value_change`.

The automated check in `INPUT_PRESERVATION_NOTE.md` confirms the result: 82 of 82 inputs are unchanged.

## Log

| Step | Table | Change | Kind | Why |
|---|---|---|---|---|
| C1 | spree_customers | New rows for ids 1 and 10000001 (email, timestamps) | context | The generated orders reference these customers, but the generated database has no customer table. |
| C2 | spree_orders (all 25) | store_id = default store, currency USD, number `B<id>` | context | Spree scopes orders to a store (the Admin API and the first-order rule read `store.orders`); money needs a currency; the admin finds orders by number. |
| C2b | spree_orders (13 with a completion date) | status `draft` (column default) -> `placed` | context | The generated status was NULL. `placed` is Spree's status for a completed order; completion itself is read from `completed_at`, which is unchanged. |
| C3 | spree_promotions (all 8) | store link, name `BRIDGE promotion <id>`, code `bridge<id>` | context | Spree finds a coupon in `store.promotions` by its lower-case code. Done in SQL, because an Admin API update runs callbacks that would set a NULL `starts_at` to "now" and refuse `usage_limit = 0`, i.e. rewrite or reject generated inputs. (Run 1 wrote upper-case codes; corrected, see `PILOT_REPORT.md`.) |
| C4 | spree_promotion_actions (6) | type NULL -> `CreateAdjustment` | context | An action with no type cannot be instantiated. The usage count reads which discount rows point at the actions, and those links are unchanged. |
| C4b | spree_promotion_actions + spree_calculators | One new action for each of the 6 action-less promotions; a flat 10% calculator for every action | context | Spree treats a promotion without actions as unusable. The new actions carry no discount rows, so no count changes. |
| C5 | spree_discounts (all 15) | amount 1 -> -1 | **raw_value_change** | Spree refuses every generated row: CHECK `amount <= 0`, which the thesis schema declares too. The amount is not a rule input; kind "X", label "X" and all links are kept as generated. |
| C5b | spree_discounts (all 15) | created_at, updated_at = run time | context | NOT NULL timestamps the generator left empty. |
| C6 | spree_promotions (test side) | 3 new promotions through the Admin API: first-order rule; one-use-per-user rule; tiered-percent calculator {base 5, 200: 10, 500: 20} | context | The DMN decisions First-Order, One-Use-Per-User and Tiered Percent have no promotion input, and the generated database has no promotion rules or calculators. The tier thresholds are the DMN's constants; base 5 is a value for the DMN's free `basePercent`. |
| C7 | spree_line_items (test side) | One line item per subject order, priced at the order's generated `item_total` (512.00, 256.00, 1.00) | context | Spree recomputes `item_total` from line items on every change. The generated orders have none, so without this Spree would turn 512.00 into 0.00. Added in run 1, reused in run 2. |
| C8 | spree_orders 16000014 | completed_at, status -> NULL, draft during checks F2 and O2; restored afterwards | **raw_value_change** | The only R2 subject of First-Order and One-Use-Per-User, and Spree applies coupons to open orders only. Its own completion is not an input of its own decisions (the validator excludes the subject order from the prior counts), and customer 10000001 has no other order. |
| C9 | spree_line_items 1, 2, 3 | order_id, variant_id, currency: NULL -> a test-side draft order each, a 10.00 product, USD | context | The generated line items belong to no order and no variant, and Spree prices a line from its variant, for the order's customer. Test side: a customer in group GV, and an active catalog with price list -5% and tiers {50: -10, 100: -20} (the DMN's constants). Quantities are unchanged. |
| C10 | spree_orders (test side) | A draft order with one 50.00 item for each Usage Limit and Temporal Availability check | context | A coupon needs an open order. These decisions read only the promotion row and its discount rows. |

## Diagnostic (not counted in the results)

This asks what makes Spree count the usage of promotion 28000001. It was run after all checks and fully reverted.

| Step | Change to discount rows 16000009-11 | Spree's answer to code `bridge28000001` |
|---|---|---|
| D1 | kind "X" -> `promotion` (still no order) | Applied (not exceeded) |
| D2 | ... and each linked to a different completed generated order (14000001-3) and to promotion 28000001 | **"Coupon code usage limit exceeded"** |
| D3 | Reverted to the loaded values | - |

Spree counts a use only for a `promotion`-kind discount that belongs to an order. The validator's mapping counts any
discount row on the promotion's actions. This is the cause of the Usage Limit R3 disagreement.

## Spree findings on the generated data

1. As loaded, Spree's API reaches none of the generated orders, promotions or customers: there is no store link and
   no customer rows.
2. 15 of 59 rows (all discounts) break a CHECK constraint of the schema BRIDGE generates for. The validator's
   `schema_valid` checks foreign keys only.
3. The generated `spree_order_promotions` row 1 (order 1, promotion NULL) makes every update of order 1 fail with
   HTTP 500 (`OrderPromotion#name` on a nil promotion). Order 1 could not be used.
4. The generated `spree_order_promotions` row 2 (order 2 -> promotion 2000001) makes Spree apply promotion 2000001 to
   order 2 by itself (discount -0.10). The DMN does not model this related-row effect.
