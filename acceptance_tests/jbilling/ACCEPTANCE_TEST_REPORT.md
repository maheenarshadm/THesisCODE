# jBilling acceptance test report

Run date: 2026-12-08. System under test: jBilling 3.0.1 at commit 748ed1d (the commit the C02 DMN rules were mined from), run from `D:\thesis_revision\case_study_2_jbilling\jbilling_env`. Test basis: `TEST_PLAN.md` / `test_cases.csv` (72 tests tracing all 16 decisions / 53 rules of the C02 DMN model). Raw results: `run/out/results.json`; test code: `run/`.

## Summary

| Status | Tests |
|---|---|
| PASS | 21 |
| FAIL | 1 |
| BLOCKED | 48 |
| UNTESTABLE | 2 |
| Total | 72 |

- **Executed: 22 of 72 tests. Passed: 21 of 22 executed.**
- DMN rules exercised by executed tests: 14 of 53 rules referenced by the plan (ACV.R1, ACV.R3, ACV.R4, ACV.R5, ASA.R3, ASA.R4, BFE.R1, BFE.R2, IAR.R1, IAR.R2, PBA.R1, PBA.R2, POR.R1, POR.R2); all executed tests of 14 of them passed; rules with a failing test: IAR.R1.
- 48 tests were not run because they need a product, and jBilling cannot create a product category through its UI on this database (defect J1 below); 2 of them would also have needed one SQL row, which the user declined.
- 2 tests are not reachable from the front end (as the plan already stated).

| Suite | PASS | FAIL | BLOCKED | UNTESTABLE |
|---|---|---|---|---|
| CFG | 11 | 0 | 0 | 1 |
| AST | 0 | 0 | 5 | 0 |
| AGE | 2 | 1 | 7 | 0 |
| ORD | 0 | 0 | 6 | 0 |
| INV | 0 | 0 | 6 | 0 |
| FEE | 0 | 0 | 7 | 0 |
| PAY | 6 | 0 | 0 | 1 |
| BLK | 2 | 0 | 0 | 0 |
| PRO | 0 | 0 | 5 | 0 |
| TAX | 0 | 0 | 9 | 0 |
| CUR | 0 | 0 | 3 | 0 |

## How the tests were run

- **Starting state:** jBilling's built-in system data only (`load-system-data.ps1`); before the first sign-up the database held 0 companies and 0 users. The previous database state (BRIDGE pilot) was backed up first (`backups\jbilling_test_after_bridge_pilot_2026-12-08.dump`).
- **Black box through the front end:** test scripts (Python, standard library) drive jBilling's web pages over HTTP. Each form is fetched, all its fields are read with their current values, only the test's values are changed, and the form is posted to its own action URL, as a browser would. Outcomes are read from the pages (message boxes, detail pages, values read back after re-opening a screen); the database and jBilling's log are used only as supporting evidence.
- **Fresh data per test:** each CFG test signs up its own company (so it starts from the sign-up default); PAY, BLK and AGE use one company per suite (AGE: two), with a new customer per test.
- **Scheduled ageing (decision 5):** ageing has no UI trigger. The ageing plug-in's start time was set to 2026-12-08T08:49:00, jBilling was restarted at 2026-12-08T08:42:11, and the suite waited for the run.
- **Decisions taken by the user before the run** (plan section 6): values a widget cannot produce are sent in the form request (CFG-06, CFG-10); elapsed time for AGE-09/AGE-10 is produced by back-dating the last status change with SQL; tests needing a SQL-created precondition (TAX-07, CUR-03) are reported BLOCKED; CFG-03 and PAY-07 are recorded as untestable; product-dependent tests are reported BLOCKED (defect J1). The cancellation-fee rules-file decision became moot, since the FEE suite needs products.

## Results of the executed tests

| Test | Title | DMN rules | Status | Observed |
|---|---|---|---|---|
| CFG-01 | No step in use except Active | ACV.R1 RC; ACV.R5 RC | **PASS** | Messages ['Done Ageing configuration steps updated successfully']; in use after save: {'Active': '0'}, grace 5. |
| CFG-02 | Step taken out of use is skipped | ACV.R1 RC; ACV.R5 RC | **PASS** | Messages ['Done Ageing configuration steps updated successfully']; in use after save: {'Active': '0', 'Suspended': '0'}. |
| CFG-04 | Non-last in-use step with 0 days | ACV.R3 RC | **PASS** | Sent {'Overdue': 0, 'Suspended': 0}; messages ['Error The Ageing Configuration has an error in the days field: Days cannot be zero for in use steps']; in use after save: {'Active': '0'}. |
| CFG-05 | Non-last step with 1 day (just valid) | ACV.R3 BV; ACV.R5 RC | **PASS** | Messages ['Done Ageing configuration steps updated successfully']; in use after save: {'Active': '0', 'Overdue': '1', 'Suspended': '0'}. |
| CFG-06 | Non-last step with -1 days | ACV.R3 RC | **PASS** | Sent {'Overdue': -1, 'Suspended': 0}; messages ['Error The Ageing Configuration has an error in the days field: Days cannot be zero for in use steps']; in use after save: {'Active': '0'}. |
| CFG-07 | Last in-use step with days > 0 | ACV.R4 RC | **PASS** | Sent {'Overdue': 3, 'Suspended': 5}; messages ['Error The Ageing Configuration has an error in the days field: The days for the last selected step has to be 0']; in use after save: {'Active': '0'}. |
| CFG-08 | Deleted step as last step with days > 0 | ACV.R4 RC | **PASS** | Sent {'Overdue': 3, 'Deleted': 1}; messages ['Error The Ageing Configuration has an error in the days field: The days for the last selected step has to be 0']; in use after save: {'Active': '0'}. |
| CFG-09 | Valid multi-step configuration | ACV.R5 RC; ACV.R1 RC | **PASS** | Messages ['Done Ageing configuration steps updated successfully']; in use after save: {'Active': '0', 'Overdue': '3', 'Overdue 2': '7', 'Suspended': '0'}, grace 2. |
| CFG-10 | Last step with -1 days is normalised to 0 | ACV.R5 RC | **PASS** | Messages ['Done Ageing configuration steps updated successfully']; in use after save: {'Active': '0', 'Overdue': '3', 'Suspended': '0'}. |
| CFG-11 | Rows are checked in screen order | ACV.R3 RC | **PASS** | Sent {'Overdue': 0, 'Deleted': 5}; messages ['Error The Ageing Configuration has an error in the days field: Days cannot be zero for in use steps']; in use after save: {'Active': '0'}. |
| CFG-12 | Which step is "last" decides R3 vs R5 | ACV.R5 RC; ACV.R3 RC | **PASS** | (a) messages ['Done Ageing configuration steps updated successfully'], in use {'Active': '0', 'Overdue': '3', 'Overdue 2': '0'}; (b) messages ['Error The Ageing Configuration has an error in the days field: Days cannot be zero for in use steps'], in use after (b) {'Active': '0', 'Overdue': '3', 'Overdue 2': '0'}. |
| AGE-07 | Step found, days not yet elapsed | ASA.R4 RC; IAR.R2 RC | **PASS** | Step "Overdue" in use with 30 days; status set to Overdue on the run day, so not expired. Status after the scheduled run: Overdue; last status change now 2026-12-08 08:41:50.509; log: ['2026-12-08 08:49:00,104 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] Ageing user 10801', '2026-12-08 08:49:00,104 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] User does not need to be aged ( |
| AGE-09 | Step expired after its days | IAR.R1 RC; ASA.R3 RC | **PASS** | Step "Overdue" with 1 day; last status change back-dated with SQL to two days before (expiry yesterday). Status after the scheduled run: Suspended; last status change now 2026-12-08 08:49:00.024; log: ['2026-12-08 08:49:00,104 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] Ageing user 10804', '2026-12-08 08:49:00,104 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] User status ha |
| AGE-10 | Expiry date = today (date level) | IAR.R1 BV | **FAIL** | Step "Overdue" with 1 day; last status change back-dated with SQL to yesterday, later in the day than the run (expiry = today, date level). Status after the scheduled run: Overdue; last status change now 2026-12-07 10:49:00; log: ['2026-12-08 08:49:00,237 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] Ageing user 10805', '2026-12-08 08:49:00,256 DEBUG [com.sapienter.jbilling.server.process.task.Ba |
| PAY-01 | Processor unavailable | POR.R1 RC; PBA.R2 DRD | **PASS** | Flash ['There has been an error: Failed to process new payment 1,900: Transaction failed']; Payment Result Processor unavailable; Remaining Balance US$0.00; Total Owed US$0.00. |
| PAY-02 | Processor approves | POR.R2 RC; PBA.R1 DRD | **PASS** | Flash ['Done Successfully processed new credit card payment 1,901.']; Payment Result Successful; Remaining Balance US$100.00; Total Owed -US$100.00. |
| PAY-03 | Processor declines | POR.R2 RC; PBA.R2 DRD | **PASS** | Flash ['There has been an error: Failed to process new payment 1,902: Transaction failed']; Payment Result Failed; Remaining Balance US$0.00; Total Owed US$0.00. |
| PAY-04 | Unavailable after all tasks in a chain | POR.R1 RC | **PASS** | Flash ['There has been an error: Failed to process new payment 1,904: Transaction failed']; Payment Result Processor unavailable; Remaining Balance US$0.00; Total Owed US$0.00. |
| PAY-05 | An earlier task's "unavailable" does not stick when a later task answers | POR.R2 RC | **PASS** | Flash ['Done Successfully processed new credit card payment 1,905.']; Payment Result Successful; Remaining Balance US$100.00; Total Owed -US$100.00. |
| PAY-06 | Entered payment keeps its amount as balance | PBA.R1 RC | **PASS** | Flash ['Info: Entered new cheque payment 1,903.']; Payment Result Entered; Remaining Balance US$100.00; Total Owed -US$100.00. |
| BLK-01 | Blacklist preference 0: filtering off | BFE.R1 RC | **PASS** | Preference 43 = 0; B1 on Blacklist screen: True; "Blacklist Matches" box shown: False. |
| BLK-02 | Blacklist preference = filter plug-in id: filtering on | BFE.R2 RC | **PASS** | Preference 43 = 6345; box: Blacklist Matches User id is blacklisted. Address Name Cust blk_b1_12080844 Organization Name Telephone Fax Email Address blk_b1_12080844@example.test Address C. |

### Failed tests

- **AGE-10 Expiry date = today (date level)** (IAR.R1 BV). Expected: DMN (expiry date <= today): G9 "Suspended".
  - Failed check: status after the run = "Suspended" (observed: Overdue)
  - Observed: Step "Overdue" with 1 day; last status change back-dated with SQL to yesterday, later in the day than the run (expiry = today, date level). Status after the scheduled run: Overdue; last status change now 2026-12-07 10:49:00; log: ['2026-12-08 08:49:00,237 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] Ageing user 10805', '2026-12-08 08:49:00,256 DEBUG [com.sapienter.jbilling.server.process.task.BasicAgeingTask] User does not need to be aged (last change 2026-12-07 10:49:00.0 
  - Plan note (written before the run): Predicted deviation: jBilling compares date-times, so G9 is likely still "Overdue" at this run (expected FAIL); exact equality to the millisecond is not producible.

### Deviations from the plan in executed tests

- CFG-06: Days -1 sent in the form request (the field's key filter blocks the minus key), per decision 2.
- CFG-10: Days -1 sent in the form request (the field's key filter blocks the minus key), per decision 2.
- AGE-09: Elapsed time produced by back-dating the last status change with SQL (decision 4).
- AGE-10: Run on a separate customer G10 (the plan reuses G9 before its own run); the moment of expiry was produced by back-dating with SQL (decision 4) instead of waiting a day.
- PAY-04: PaymentFakeTask re-saved with its existing parameter all=yes (the edit form does not show existing values, plan section 8.4).
- PAY-05: PaymentFakeTask re-saved with its existing parameter all=yes (the edit form does not show existing values, plan section 8.4).
- PAY-06: Paid by cheque (the plan allows cheque or card without real time).
- AGE suite: the plan's control for "the scheduled run happened" is AGE-01, which is blocked. A control customer that is not a plan test was added to company AGE-A (status "Overdue 2", not in use, so it must be aged); AGE-07 counts only if that control was aged. In AGE-D, AGE-09 and AGE-10 cite their own log lines.
- AGE suite: each company's billing-process plug-in was given a start time in 2099 through Configuration > Plug-ins. Sign-up creates it without its required parameter, which otherwise aborts scheduling for the company (defect J2); without this workaround no ageing run happens.

## Tests not executed

| Test | Title | DMN rules | Status | Reason |
|---|---|---|---|---|
| CFG-03 | In-use step without welcome message | ACV.R2 RC | UNTESTABLE | Not reachable from the front end: the form always posts a hidden welcome message ("placeholder_text"), and a request without it is rejected earlier by the API @NotNull check. Recorded as untestable at UI level (decision 6). |
| AST-01 | Can-login to cannot-login suspends active orders (R2 before R4) | AOA.R2 RC; AOA.R2 HP | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AST-02 | Cannot-login to can-login reactivates auto-suspended orders (R3 before R4) | AOA.R3 RC; AOA.R3 HP | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AST-03 | Can-login to can-login: no order action | AOA.R4 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AST-04 | Cannot-login to cannot-login: no order action | AOA.R4 RC; AOA.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AST-05 | Deleted status deletes the customer, orders not suspended | AOA.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-01 | Active customer with overdue invoice moves to first step | IOC.R1 RC; ASA.R1 RC; AOA.R4 DRD | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-02 | Due + grace = yesterday | IOC.R1 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-03 | Due + grace = today | IOC.R2 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-04 | Due + grace = tomorrow | IOC.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-05 | Grace period keeps a past-due invoice from being overdue | IOC.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-06 | Customer in a status with no step configured | ASA.R2 RC; AOA.R2 DRD | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| AGE-08 | Chain: overdue -> first step -> suspend orders | IOC.R1 DRD; ASA.R1 DRD; AOA.R2 DRD | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| ORD-01 | No Active Until | ODR.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| ORD-02 | Until one day after Since | ODR.R4 RC; ODR.R4 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| ORD-03 | Until equal to Since | ODR.R5 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| ORD-04 | Until before Since | ODR.R5 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| ORD-05 | No Active Since | ODR.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| ORD-06 | Dates that cannot be parsed | ODR.R1 RC; ODR.R4 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| INV-01 | New Until one day before next billable day | OPI.R4 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| INV-02 | New Until well before next billable day | OPI.R4 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| INV-03 | New Until equal to next billable day | OPI.R3 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| INV-04 | New Until after next billable day | OPI.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| INV-05 | Active Until removed | OPI.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| INV-06 | Order never invoiced | OPI.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-01 | Active Until removed | CFE.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-02 | Active Until extended | CFE.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-03 | Active Until shortened | CFE.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-04 | Active Until set where none existed | CFE.R4 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-05 | Quantity increased | CFE.R5 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-06 | Quantity decreased | CFE.R6 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| FEE-07 | Active Until shortened by less than 30 days | CFE.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| PAY-07 | Pass-through of result 4 (Entered) from a processor | POR.R2 RC | UNTESTABLE | Not reachable from the front end: no payment plug-in returns "Entered"; it would need a tampered request plus a router plug-in the form cannot configure. Recorded as untestable at UI level (decision 6). |
| PRO-01 | No next billable day, no cycle start: full period | CSS.R3 RC; DPR.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| PRO-02 | Cycle start used, partial first period | CSS.R2 RC; DPR.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| PRO-03 | One day short of a full period | DPR.R3 BV | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| PRO-04 | Next billable day used although a cycle start is also set | CSS.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| PRO-05 | One-time order is not prorated | DPR.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-01 | Percentage tax, no exemption field configured | TCM.R1 RC; TCN.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-02 | Exempt value has no effect when no field is configured | TCN.R1 RC; TCM.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-03 | Exempt customer | TCN.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-04 | Exempt value in other case | TCN.R3 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-05 | Non-exempt value | TCN.R4 RC; TCM.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-06 | Field left blank | TCN.R4 RC; TCM.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-07 | Customer without a primary contact | TCN.R2 RC; TCM.R1 RC | BLOCKED | needs a SQL-created row (declined by the user, decision 1); also needs a product (J1) |
| TAX-08 | Flat tax | TCM.R2 RC; TCN.R4 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| TAX-09 | Exempt customer gets no flat tax either | TCN.R3 DRD; TCM.R2 DRD | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| CUR-01 | System default rate | CER.R2 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| CUR-02 | Company rate used while a system rate also exists | CER.R1 RC | BLOCKED | needs a product; category cannot be created in the UI (J1) |
| CUR-03 | No rate at all | CER.R3 RC | BLOCKED | needs a SQL-created row (declined by the user, decision 1); also needs a product (J1) |

## jBilling defects relevant to this run

- **J1. Product categories cannot be created through the UI** on the shipped 3.0.1 schema: `item_type.internal` is NOT NULL without a default, and the 3.0.1 code never sets it. Every product needs a category, so no product, order or invoice can be created through the front end. This blocks 48 of the 72 tests.
- **J2. Companies created by sign-up never run scheduled ageing or billing:** sign-up creates the billing-process plug-in without its required parameter, and the resulting start-up failure aborts scheduling for that company. Worked around through Configuration > Plug-ins (see deviations).

## Limitations

- Only 22 of 72 tests could be executed; the blocked suites (AST, ORD, INV, FEE, PRO, TAX, CUR and most of AGE) are untested, so their DMN rules have no application-level result in this run.
- AGE-09 and AGE-10 rely on a SQL back-date of the customer's last status change instead of real elapsed time (decision 4); CFG-06 and CFG-10 send a value the widget blocks.
- One run on one day; each test was executed once.
