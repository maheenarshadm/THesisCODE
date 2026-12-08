# Pilot: does BRIDGE's generated Spree database drive the real Spree?

Question (reviewer): run a generated database through the original application logic and report its agreement with
the DMN validator, including a default rule, a rule with an upstream dependency and a rule over aggregates or related
rows. The method is the same as the jBilling pilot (`D:\thesis_revision\case_study_2_jbilling\bridge_pilot`). The
answer is in `REVIEWER_VALIDATION_SUMMARY.md`; this file records the steps.

SUT: spree/spree @ `835e1ed` + spree-starter @ `5493317`, environment
`D:\thesis_revision\case_study_4_spree\spree_env` (see its `SETUP_NOTES.md`). No Spree code was changed.

## Step 1: validator on the generated database

- Input: `spree_merged.db`, a byte copy of `validation_oracle/tests/fixtures/spree_merged.db` (59 rows, 6 tables).
- `validation_oracle/coverage.py` ran unchanged, with the not-persisted override `evaluationTime = 100`
  (`oracle/not_persisted_override.json`). Output: `oracle/`.
- Result: 19 of 22 targeted rules verified, `schema_valid = True` (foreign keys only).
  - Unresolved: Promotion Customer Group Eligibility ("no such table: spree_promotion_rules").
  - Without the override, Promotion Temporal Availability is also unresolved, and 16 of 22 rules are verified.
- `oracle/decision_trace.json` gives, for every subject row, the rule the validator selects and its resolved inputs.
  These are the expected values of step 4.

## Step 2: load into Spree's PostgreSQL

`load_bridge_db.py` (output `load/load_report.csv`, `load/load_summary.json`):

- **Pass A, as generated.** Each row is inserted alone and rolled back. 44 of 59 rows are accepted.
  - The 15 `spree_discounts` rows are refused because `created_at` is NULL.
- **Pass B, load.** NOT NULL timestamps without a default are filled, and the rows are committed. The 15 discounts are
  still refused, now by the CHECK `chk_spree_discounts_amount_nonpositive` (`amount <= 0`): every generated amount is
  1. The CHECK is in the thesis schema too (`spree_schema_full.json`, `spree_discounts.checks`). The generator treats
  CHECKs as a soft fitness term, and the validator does not check them.
- Conversions:
  - day numbers to timestamps (day 100 = 2026-12-08 12:00);
  - `spree_orders.user_id` renamed to `customer_id`;
  - NULLs omitted, so column defaults apply: promotions get kind `coupon_code` and orders get status `draft`.

## Step 3: can Spree reach the loaded rows?

Through the Admin API, as loaded: **0 of 25 orders, 0 of 8 promotions, no customers**.

- Spree scopes orders and promotions to a store, and the generated rows have no `store_id`.
- The orders reference customers 1 and 10000001, but the generated database has no customer table.

As in jBilling, no rule could run on the database as generated.

## Step 4: context completion and execution

- **Context completion:** `complete_context.py`, steps C1–C5b; `execute_rules.py`, steps C6–C10.
  - Every change is in `completion/completion_log.csv`, with an explanation in `COMPLETION_RUN_REPORT.md`.
  - No generated rule input was changed.
- **Execution:** `execute_rules.py` runs the checks below through the Admin API, the API the Spree admin dashboard
  uses.

| Decision | Spree action used | Outcome read from |
|---|---|---|
| First-Order, One-Use-Per-User, Tiered Percent | Apply a test-side promotion code (first-order rule / one-use rule / tiered-percent calculator) to the generated subject order | Discount rows Spree wrote for that code (`GET /orders/:id/discounts`) |
| Usage Limit Exceeded, Temporal Availability | Apply the generated promotion's own code to a test-side draft order with one 50.00 item | Discount applied, or Spree's error message ("usage limit exceeded", "expired") |
| Volume Tier | "Revert to catalog price" on the generated line item (`PATCH /orders/:id/items/:id {price: null}`) | Unit price Spree computes for the line's quantity |

After each check the code is removed again. Order 16000014 is reopened only for checks F2 and O2, and is restored
afterwards (and again in a `finally` block).

## Step 5: input preservation

At the end, `execute_rules.py` re-reads every rule input of every subject from Spree's database and compares it with
the generated value. All 82 inputs are equal (`execution/input_preservation.csv`, `INPUT_PRESERVATION_NOTE.md`).

## Runs

- **Run 1.** All Usage Limit and Temporal Availability checks gave "The coupon code you entered doesn't exist".
  - Cause: context step C3 had written the codes as `BRIDGE<id>`. Spree lower-cases codes when saving
    (`Promotion#downcase_code`), and SQL bypasses that callback.
  - Run 1 also measured the whole order's discount. On order 2 this picked up the discount of generated promotion
    2000001, which Spree applies by itself through the generated `spree_order_promotions` row 2.
  - Kept in `execution_run1_uppercase_codes/`.
- **Run 2 (reported).**
  - Codes were set to `bridge<id>`. This is context only; the code is not a rule input.
  - Each check now counts only the discount rows of the code under test.
  - The C7 line items from run 1 were reused (logged as `present`).

## Rerun

Spree and PostgreSQL must be running:

```powershell
& D:\thesis_revision\case_study_4_spree\spree_env\start-spree.ps1
```

From scratch: stop Spree, reset the database to the seed state, start Spree again, then load, complete and execute:

```powershell
& D:\thesis_revision\case_study_4_spree\spree_env\stop-spree.ps1
```

```powershell
& D:\thesis_revision\case_study_4_spree\spree_env\reset-spree-db.ps1
```

```powershell
& D:\thesis_revision\case_study_4_spree\spree_env\start-spree.ps1
```

```powershell
cd D:\thesis_revision\case_study_4_spree\bridge_pilot; & D:\maheen\THesisCODE\.venv\Scripts\python.exe -I load_bridge_db.py spree_merged.db load
```

```powershell
cd D:\thesis_revision\case_study_4_spree\bridge_pilot; & D:\maheen\THesisCODE\.venv\Scripts\python.exe complete_context.py
```

```powershell
cd D:\thesis_revision\case_study_4_spree\bridge_pilot; & D:\maheen\THesisCODE\.venv\Scripts\python.exe execute_rules.py
```

Validator (step 1):

```powershell
cd D:\maheen\THesisCODE\.claude\worktrees\dreamy-ramanujan-d12b98\validation_oracle; & D:\maheen\THesisCODE\.venv\Scripts\python.exe coverage.py --db D:\thesis_revision\case_study_4_spree\bridge_pilot\spree_merged.db --case-study Spree --algorithm dynamosa_nsga2 --run-id bridge_pilot --construction-strategy merged_archive --not-persisted-json D:\thesis_revision\case_study_4_spree\bridge_pilot\oracle\not_persisted_override.json --out-dir D:\thesis_revision\case_study_4_spree\bridge_pilot\oracle
```
