# Spree (C04): agreement between the DMN validator and the original application

Sources: `PILOT_REPORT.md`, `COMPLETION_RUN_REPORT.md`, `INPUT_PRESERVATION_NOTE.md`, `oracle/`, `load/`,
`completion/completion_log.csv`, `execution/` (results.csv, results.json, input_preservation.csv, http_log.jsonl).
Run on 2026-12-08.

## 1. Loading and execution

- **System under test:** the original Spree (spree/spree @ `835e1ed`, the commit the DMN rules were mined from), in
  the spree-starter host app @ `5493317`, on PostgreSQL 18.4. Spree's own seed data only. No Spree code was changed.
- **Loading:** `load_bridge_db.py` inserted the BRIDGE SQLite database row by row into Spree's PostgreSQL. The
  conversions were:
  - day numbers became real dates, with generator day 100 set to the run date, so each date keeps its position
    relative to "now";
  - `spree_orders.user_id` was renamed `customer_id` (Spree's current column name);
  - NULL values were left out, so Spree's column defaults apply.

  44 of 59 rows loaded as generated. **All 15 `spree_discounts` rows were refused** by the CHECK `amount <= 0`. The
  generator wrote amount 1, although the thesis's own Spree schema declares that CHECK.
- **As generated, no rule could run.** Spree's Admin API saw 0 of 25 orders, 0 of 8 promotions and no customers. The
  generated rows have no store link and the database has no customer rows.
- **Context completion:** 10 logged groups of changes added that context, listed in `COMPLETION_RUN_REPORT.md`:
  - customers, store, currency and order numbers;
  - promotion codes, actions and calculators;
  - test-side promotions carrying the first-order, one-use and tiered-percent rules;
  - line items that rebuild the generated order amounts;
  - a price list for the volume tiers.

  **No value BRIDGE generated as a DMN rule input was changed.** 82 of 82 rule inputs re-read from Spree's database
  equal the generated values (`INPUT_PRESERVATION_NOTE.md`). Two raw values were changed, and both are disclosed:
  - discount amount 1 became -1, which the CHECK requires;
  - order 16000014 was reopened during two checks and then restored, because Spree applies coupons to open orders
    only.
- **Execution:** each rule ran through Spree's own front end, its Admin API (the API the Spree admin dashboard
  calls):
  - Promotion rules: the merchant's "apply discount code to order" action.
  - Volume tiers: "revert line item to catalog price".

  The outcome was read from Spree's answer: the discount rows Spree wrote for that code, the error message, or the
  re-priced line.

## 2. Rules and databases

- **Rules tested:** all 19 rules the validator verifies on this database, in 6 decisions. BRIDGE targets 22 Spree
  rules. The other 3 are Promotion Customer Group Eligibility R1, R2 and R4, and the validator cannot resolve that
  decision on this database ("no such table: spree_promotion_rules"), so they were not tested.
- **Validator settings:**
  - With its default settings the validator verifies 16 of the 22 rules.
  - Promotion Temporal Availability needs "now" (`evaluationTime`), which is not stored in the database. With the
    disclosed override `evaluationTime = 100` (day 100 = the run date, as in the load), the validator verifies 19.
  - The search itself claims 21 of the 22.
- **Database:** **one** generated database, `spree_merged.db`. It is the repository's committed validator fixture,
  built from an earlier BRIDGE (DynaMOSA) run: budget 1x, seed 0, commit ae74de83 (2026-09-26). It is **not** one of
  the 30 paper repetitions, which kept no databases. It was not generated for this check and was not changed.

## 3. Requested rule categories

| Category | Rule(s) | Why it belongs there |
|---|---|---|
| Default rule | **First-Order R3, One-Use-Per-User R3, Temporal Availability R3, Usage Limit Exceeded R4, Tiered Percent R3, Volume Tier R3** | Catch-all rows (all inputs "-") of FIRST tables. They apply only when no earlier row matches, so the data must keep every earlier row from matching. |
| Upstream decision dependency | **First-Order Promotion Eligibility R1, R2, R3** | The decision requires the decision *Prior Completed Order Count* (a COUNT over the customer's orders). In Spree, the first-order rule computes that count itself, from the customer's completed orders in the store. |
| Aggregate over related rows | **First-Order R2, R3** (count of the customer's other completed orders); **One-Use-Per-User R2, R3** (count of discount rows on the customer's other completed orders); **Usage Limit Exceeded R3, R4** (count of discount rows on the promotion's actions); **Tiered Percent R1–R3** (Spree derives the order amount by summing its line items) | Their inputs are COUNT or SUM values over rows of other tables, which BRIDGE had to generate as related rows. |

## 4. Results

"Agree" means Spree produced the outcome the validator predicts for that rule.

| # | Decision | Rule | Subject (generated) | Validator-predicted outcome | Actual Spree outcome | Agree |
|---|---|---|---|---|---|---|
| 1 | First-Order Promotion Eligibility | R1 | order 16000004 (no customer, no email) | not eligible | Code kept pending, no discount | Yes |
| 2 | First-Order Promotion Eligibility | R2 | order 16000014 (customer 10000001, no other completed order) | eligible | 10% discount applied (0.10) | Yes |
| 3 | First-Order Promotion Eligibility | R3 (default) | orders 2 and 16000006 (customer 1, 12 completed orders) | not eligible | Code kept pending, no discount, on both orders | Yes |
| 4 | One-Use-Per-User Promotion Eligibility | R1 | order 16000005 (no customer) | not eligible | Code kept pending, no discount | Yes |
| 5 | One-Use-Per-User Promotion Eligibility | R2 | order 16000014 (usage count 0) | eligible | Discount applied (0.10) | Yes |
| 6 | One-Use-Per-User Promotion Eligibility | R3 (default) | orders 16000016 and 16000017 (usage count 6) | not eligible | **Discount applied (0.10) on both orders** | **No** |
| 7 | Promotion Temporal Availability | R1 | promotion 30000002 (starts in the far future) | NOT_YET_STARTED | Refused: "The coupon code is expired" | Yes* |
| 8 | Promotion Temporal Availability | R2 | promotion 30000003 (expired on day 1) | EXPIRED | Refused: "The coupon code is expired" | Yes* |
| 9 | Promotion Temporal Availability | R3 (default) | promotions 30000004 (started day 1, no end) and 2000001 (no dates) | ACTIVE | Applied (5.00 on a 50.00 order), both | Yes |
| 10 | Promotion Usage Limit Exceeded | R1 | promotion 30000005 (no limit) | not exceeded | Applied | Yes |
| 11 | Promotion Usage Limit Exceeded | R2 | promotion 30000006 (limit 0) | not exceeded | Applied | Yes |
| 12 | Promotion Usage Limit Exceeded | R3 | promotion 28000001 (limit 1, 3 discount rows) | exceeded | **Applied; Spree counts 0 uses** | **No** |
| 13 | Promotion Usage Limit Exceeded | R4 (default) | promotion 30000001 (limit 9, 3 discount rows) | not exceeded | Applied | Yes** |
| 14 | Promotion Tiered Percent Discount Selection | R1 | order 16000018 (amount 512) | 20% | 102.40 = 20% of 512.00 | Yes |
| 15 | Promotion Tiered Percent Discount Selection | R2 | order 16000019 (amount 256) | 10% | 25.60 = 10% of 256.00 | Yes |
| 16 | Promotion Tiered Percent Discount Selection | R3 (default) | order 16000020 (amount 1) | basePercent (5%) | 0.05 = 5% of 1.00 | Yes |
| 17 | Price List Volume Adjustment Tier Selection | R1 | line item 1 (quantity 128) | -20% | Unit price 8.00 = 10.00 - 20% | Yes |
| 18 | Price List Volume Adjustment Tier Selection | R2 | line item 2 (quantity 64) | -10% | Unit price 9.00 = 10.00 - 10% | Yes |
| 19 | Price List Volume Adjustment Tier Selection | R3 (default) | line item 3 (quantity 1) | priceListBasePercentage (-5%) | Unit price 9.50 = 10.00 - 5% | Yes |

\* Spree refuses both a not-yet-started and an expired promotion with the same message ("expired"). Availability
agrees; the two status values cannot be told apart from outside.

\*\* Same outcome, different count. The validator counts 3 uses and Spree counts 0. Both are below the limit of 9, so
the outcome matches; the cause is the one behind row 12.

First-Order R1 has a second generated subject, order 1. On that order the check could not run: Spree answers HTTP
500 to every update of the order, because of a generated row (see section 6).

## 5. Totals

| Measure | Value |
|---|---|
| Rules tested | 19 (6 decisions) |
| Generated databases | 1 |
| Executed test instances (subject rows) | 22, plus 1 blocked (order 1, First-Order R1) |
| Agreements, decision outcome | **17 of 19 rules (89.5%)**, 19 of 22 instances |
| Disagreements | **2 rules** (One-Use-Per-User R3, Usage Limit Exceeded R3), 3 instances |
| Agreement with the same rule input values | 16 of 19 rules (Usage Limit Exceeded R4 agrees in outcome only, see \*\*) |

**By requested category:**

| Category | Agreement |
|---|---|
| Default rules | 5 of 6 (One-Use-Per-User R3 disagrees) |
| Upstream dependency | 3 of 3 (First-Order R1–R3) |
| Aggregate or related rows | 7 of 9 (One-Use-Per-User R3 and Usage Limit Exceeded R3 disagree) |

**Decision outcome vs. rule selection.** Spree does not report which DMN rule fired. Agreement means Spree produced
the outcome the validator predicts. Where several rules of a decision share an outcome, the outcome alone does not
single out the rule. The rule is then identified by the outcome together with the loaded input values. This applies
to:

- First-Order R1 and R3 (both "not eligible");
- One-Use-Per-User R1 and R3 (both "not eligible");
- Usage Limit R1, R2 and R4 (all "not exceeded").

## 6. Why the two rules disagree

Both disagreements come from the DMN-to-schema mapping that the validator follows. They do not come from the
validator's rule evaluation. The two count inputs involved are marked **[ASSUMED]** in
`spree_dmn/provenance/variable_to_schema_mapping.csv`, where they are disclosed as simplifications that were "not
verified against the real Spree system". The pilot shows that both are looser than Spree's code. BRIDGE's search
satisfied the loose versions with rows that Spree does not count.

- **One-Use-Per-User R3**
  - The mapping counts any discount row on the customer's other completed orders. The DMN decision has no promotion
    input, so the count cannot be tied to "this promotion".
  - Spree's `used_by?` counts only completed orders that carry a `kind = 'promotion'` discount **of this promotion**.
  - BRIDGE generated 6 discount rows of kind "X", with no promotion, on customer 1's completed orders. The validator
    reads that as "used before"; Spree reads it as "never used".
- **Usage Limit Exceeded R3** (and the count behind R4)
  - The mapping counts discount rows on the promotion's actions.
  - Spree's `credits_count` counts distinct checkouts (an order or an order group) that hold a `kind = 'promotion'`
    discount, joined to an order.
  - BRIDGE generated 3 rows on the action of promotion 28000001, with kind "X" and no order. The validator counts
    3 >= limit 1, so "exceeded". Spree counts 0, so "not exceeded".
  - Diagnostic test: changing only the kind of the 3 rows to `promotion` did not change Spree's answer. When each row
    was also linked to a different completed generated order and to the promotion, Spree answered "Coupon code usage
    limit exceeded", which matches the validator. Those changes were reverted and are not counted in the results
    (`execution/results.json`, `diagnostic_usage_count`).

Other Spree findings on the generated data, independent of the 19 rules:

- The generated `spree_order_promotions` row 1 links order 1 to a NULL promotion. Spree raises an error on every
  update of order 1 (HTTP 500), so order 1 could not be used.
- Row 2 links order 2 to promotion 2000001. Spree applied that promotion to order 2 by itself, a related-row effect
  the DMN model does not describe. It does not affect the results: each check counts only the discount rows of the
  code under test.
- The validator's `schema_valid = True` checks only foreign keys. It does not catch the 15 rows that break the
  schema's CHECK constraint.

## Limitations

- One database, from an earlier run than the paper's 30 repetitions.
- Workflow context had to be completed by hand (10 logged groups; `COMPLETION_RUN_REPORT.md`). The result shows that
  BRIDGE's rule inputs drive Spree's branches as the validator predicts once context exists, not that the generated
  database runs Spree unaided.
- Three decisions in the DMN have no promotion input: First-Order, One-Use-Per-User and Tiered Percent. Their
  promotion (rule or calculator) was created on the test side. Two DMN variables are free, so the test side chose
  their values: Tiered Percent `basePercent` = 5 and Volume Tier `priceListBasePercentage` = -5. The tier thresholds
  are the DMN's own constants.
- Spree computes an order's amount from its line items. The generated orders have none, so one line item at the
  generated `item_total` was added to each Tiered Percent subject. The volume-tier line items were attached to
  test-side orders and a 10.00 product, because the generated ones belong to no order and no variant.
- Promotion Customer Group Eligibility was not tested, because the validator does not resolve it on this database.
- Front end = Spree's Admin API. The admin dashboard UI itself was not run: it needs Node.js, which was not installed.
- One context error was found and corrected during the pilot. Execution run 1 wrote the generated promotions' codes
  in upper case, but Spree stores and looks up codes in lower case, so every generated promotion was "not found".
  The codes were corrected and the run repeated. Run 1 is kept in `execution_run1_uppercase_codes/`; the results
  above are from run 2.
