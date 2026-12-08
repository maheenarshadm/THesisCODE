# OpenMRS (C03): agreement between the DMN validator and the original application

Sources: `PILOT_REPORT.md` (method, commands, every subject), `out/results.csv`, `out/requests.jsonl` (all 80 REST
calls with responses), `load/` (load reports, context log, input check), `oracle/` (validator output). Run on
2026-12-08.

## 1. Loading and execution

- **System under test:** the original OpenMRS, openmrs-core 3.0.0-SNAPSHOT at commit 24946d8 (the commit the DMN
  rules were mined from) with the REST Web Services module, on MariaDB 10.11. The pilot used a separate copy of the
  acceptance-test database (`openmrs_bridge`). The acceptance-test database itself was not changed.
- **Loading:** `load_bridge_db.py` inserted the BRIDGE SQLite database row by row into OpenMRS's MariaDB schema,
  with all foreign keys and constraints on. Only format conversions were applied:
  - Generated ids were shifted by 1,000,000,000, so they cannot collide with OpenMRS's own rows.
  - Day numbers became real dates, as today + n days. Day 0 is the validator's evaluationTime, so every relation to
    "now" is kept.
  - The text 'true' / 'false' became 1 / 0.
  - A generated NULL is written as an explicit NULL, so a column default cannot replace it.
- **As generated, nothing loads: 0 of 280 rows.** The first reason MariaDB gives for each row:
  - The placeholder 'X' in a yes/no column: 250 rows (23 tables).
  - A creator that is a generated user, which itself was rejected: 14 concept names.
  - A concept that was rejected: 11 numeric concept settings.
  - A datatype name ('Boolean', 'Coded', …) used as an integer key: 5 rows.
  - So, as for jBilling (0 of 15), no rule could run as generated.
- **Context completion:** 6 logged kinds of change (`load/with_context/context_log.csv`). With them, 227 rows
  loaded, 0 were rejected, and 53 were left out on purpose (48 generated users, 5 datatype-name rows).
  - **C1:** record creators → OpenMRS's admin user.
  - **C2:** 'X' in yes/no columns → 0.
  - **C3:** datatype names → OpenMRS's datatype of the same name.
  - **C4:** observation status 'X' → FINAL.
  - **C5:** a name for each person.
  - **C6:** gender 'U' for each patient.
- **Input check:** `check_inputs.py` compared every generated value with what OpenMRS stores. All 641 differences are
  explained by a logged context entry, with 0 unexplained. **No value the validator used as an input of a tested
  subject was changed.**
- **Borderline cases, disclosed:**
  - **'X' → 0:** the validator reads 'X' as "not true". So `preferred = 'X'` was "not preferred" for the validator and
    is 0 for OpenMRS; the reading is the same.
  - **`voided = 'X'` on identifiers:** the validator's in-use check reads these as voided, OpenMRS as active. This
    cannot change a result, because no identifier type is shared by two patients.
  - **`dead = 'X'` → 0:** this affects 38 persons. The validator matched no death-record rule for any of them, and
    none was tested for that decision.
- **Execution:** every subject the validator matched to a verified rule was re-saved, unchanged, through OpenMRS's
  REST API: an empty POST to the existing person, patient, identifier, observation, program enrollment or order.
  - OpenMRS applies these rules at save time, so its own validators judged exactly the stored values.
  - The outcome was read from OpenMRS's response (its error codes and messages), and for interpretation from the
    stored observation.

## 2. Rules and databases

- **Rules tested:** the 29 rules the validator verifies on this database. They are 29 of the 53 rules the paper
  reports as covered for OpenMRS. The 2 rules no run covers are not among them.
- **Database:** **one** generated database, `openmrs_merged.db`. It is the repository's committed validator fixture
  (commit ae74de83, 2026-09-26), from an earlier BRIDGE (DynaMOSA) run, and it is not one of the paper's repetitions.
  - Its validator settings are the repository's disclosed OpenMRS settings (evaluationTime = 0).
  - The validator verifies 29 of the 55 rules on it.
- **Subject cases:** 180 subject–rule cases. A subject is a row the validator matched to the rule, for example one
  identifier or one observation.

## 3. Requested rule categories

| Category | Rule(s) | Why it belongs there |
|---|---|---|
| Default rule | **Numeric Absolute Range Validity R3**, **Numeric Interpretation Classification R5** | Catch-all rows (all inputs "-") in FIRST tables. They apply only when no earlier range rule matches. |
| Upstream decision dependency | **Not applicable to OpenMRS** | In the OpenMRS DMN model, the only required-decision links go from 5 literal-expression decisions (`count(violationReasons) = 0`) to COLLECT tables. The validator does not evaluate COLLECT tables, and a literal expression has no rule rows, so no verified OpenMRS rule has an upstream decision. The jBilling pilot covers this category. |
| Aggregate / related rows | **Preferred Identifier Requirement R2, R3** (COUNT over the patient's identifier rows); **Obs Value Required By Datatype R1** (exists: child observations pointing at the group); **Identifier Uniqueness Check R3** (the patient's other identifier rows); **Identifier Uniqueness Check R1, Identifier Format Validity R4** (the related identifier-type row) | Their inputs are counts or existence checks over other rows, or values of a related table. The four concept-name COUNT rules are also aggregates, but they could not be executed (section 4). |

## 4. Results

- **Agree:** OpenMRS produced the outcome the validator predicts for that rule.
- **Not observable:** OpenMRS stopped at an earlier check before reaching this decision.
- **Not executable:** OpenMRS cannot process the generated row, or has no workflow that reaches it.

| # | Decision | Rule | Validator-predicted outcome | Actual application outcome | Agree |
|---|---|---|---|---|---|
| 1 | Birthdate Validity | R1 | invalid, birthdate.future | 3 of 3 persons: `error.date.future` on birthdate | Yes |
| 2 | Death Record Consistency | R1 | valid (not dead) | Person saved | Yes |
| 3 | Death Record Consistency | R2 | invalid, both causes set | `Person.dead.shouldHaveOnlyOneCauseOfDeathOrCauseOfDeathNonCodedSet` | Yes |
| 4 | Death Record Consistency | R3 | invalid, no cause | `Person.dead.causeOfDeathAndCauseOfDeathNonCodedNull` | Yes |
| 5 | Death Record Consistency | R4 | valid, coded cause only | Person saved | Yes |
| 6 | Death Record Consistency | R5 | valid, non-coded cause only | Person saved | Yes |
| 7 | Patient State Date Validity | R1 | invalid, end before start | `PatientState.error.endDateCannotBeBeforeStartDate` | Yes |
| 8 | Patient State Date Validity | R2 | invalid, end set without start | `PatientState.error.endDateCannotBeBeforeStartDate` | Yes |
| 9 | Patient State Date Validity | R3 | valid, closed state | No state error (only the unrelated `enrolledDateEmpty`, the generated enrollment has no date) | Yes |
| 10 | Patient State Date Validity | R4 | valid, open-ended state | No state error (same note) | Yes |
| 11 | Preferred Identifier Requirement | R2 | valid, single identifier exempt | 8 of 8 patients: no `error.preferredIdentifier` | Yes |
| 12 | Preferred Identifier Requirement | R3 | invalid, `error.preferredIdentifier` | 6 identifiers (2 patients with 3 identical identifiers each): no error, because OpenMRS holds only **one** of the identical rows. 3 identifiers (patient 1): not executable | **No** |
| 13 | Identifier Location Requirement | R1 | valid, location provided | Identifier saved | Yes |
| 14 | Identifier Format Validity | R4 | valid, no format set | 14 of 14 executable identifiers: no blank/format/check-digit error. 3 identifiers of patient 1: not executable | Yes |
| 15 | Identifier Uniqueness Check | R3 | invalid, DuplicateIdentifierException | 1 identifier: **accepted**, the patient has only this identifier. 13: not observable, OpenMRS stops at the location check. 2: not executable | **No** |
| 16 | Identifier Uniqueness Check | R1 | valid, NON_UNIQUE type | Not executable: OpenMRS cannot load patient 1 (two of its identifier types have uniqueness behaviour '1') | n/a |
| 17 | Obs Value Required By Datatype | R1 | group carries no value | 2 of 2 groups: no value-field error on the group (the members' own `error.noValue` is another subject) | Yes |
| 18 | Numeric Absolute Range Validity | R3 (default) | valid, within range | 22 of 22 observations: no range error. OpenMRS does not apply the range check here: the concepts are not Numeric | Yes (check not applied) |
| 19 | Numeric Interpretation Classification | R5 (default) | interpretation = NORMAL | 22 of 22 observations: interpretation stays **NULL** | **No** |
| 20–23 | Order Scheduled Date Urgency Consistency | R1–R4 | per rule | Not executable: OpenMRS cannot read the orders (care setting type 'X', HTTP 500), never re-validates a saved order, and urgency '1' is not an OpenMRS urgency | n/a |
| 24–28 | Concept name rules (locale-preferred, fully-specified and short-name uniqueness, fully-specified presence, preferred-name validity) | CLP R2, CFU R2, CSU R2, CFP R2, CPN R1 | per rule | Not executable: the generated names belong to no concept, and OpenMRS validates names only when their concept is saved | n/a |
| 29 | Numeric Precision Validity | R1 | valid, decimal allowed | Not executable: no observation of the concept exists, and its datatype is the generated placeholder, not Numeric | n/a |

**Why the three disagreements happen:**

- **Numeric Interpretation Classification R5 (default rule): the DMN model.**
  - OpenMRS classifies an observation only if its concept is Numeric, has a reference range and the observation has a
    numeric value (`ObsValidator` 192–203, `setObsInterpretation` 381).
  - The DMN table has no input for that, so its catch-all row assigns NORMAL to observations OpenMRS never
    classifies.
  - The default rule Numeric Absolute Range Validity R3 "agrees" for the same reason: OpenMRS does not apply the
    range check to these observations at all.
- **Preferred Identifier Requirement R3: the DMN model counts identifier rows, OpenMRS counts distinct identifiers.**
  - OpenMRS keeps a patient's identifiers in a naturally sorted set (`Patient.hbm.xml` 52–53, `sort="natural"`). Its
    comparator treats identifiers with the same value, type, location, flags and creation date as one
    (`PatientIdentifier.DefaultComparator` 317, `equalsContent` 131).
  - The generated patients have three identical identifier rows. The validator counts 3 and predicts the error;
    OpenMRS sees one identifier and applies the single-identifier exemption.
  - For one of the two patients, the validator also missed the generated text 'true' in `preferred`: SQLite does not
    match text 'true' against true. Either cause alone gives this disagreement.
- **Identifier Uniqueness Check R3: the validator.**
  - The input `duplicateWithinSamePatient` is resolved as "the subject's own identifier is not null"
    (`validation_oracle/db_resolver.py` 447–460, an exists-check without a filter). The self-join over the same
    patient described in the mapping is not implemented.
  - So the validator predicts a duplicate for every identifier, including one whose patient has no other identifier.
  - All 16 subjects the validator credits to this rule rest on that resolution.

## 5. Totals

| Measure | Value |
|---|---|
| Rules tested (verified by the validator on this database) | 29 |
| Generated databases | 1 |
| Executable as generated (no context) | 0 of 29 rules (0 of 280 rows load) |
| Rules OpenMRS could execute and judge after context completion | 18 |
| Agreements, rules | **15 of 18 (83.3%)**, of which 1 (Numeric Absolute Range Validity R3) only because OpenMRS does not apply the check; 14 of 17 (82.4%) without it |
| Disagreements, rules | 3: Numeric Interpretation Classification R5 (DMN model), Preferred Identifier Requirement R3 (DMN model: rows vs distinct identifiers), Identifier Uniqueness Check R3 (validator input resolution) |
| Not executable, rules | 11: 5 concept-name rules (orphan names), 4 order rules (orders unreadable / never re-validated), Numeric Precision Validity R1 (no observation), Identifier Uniqueness Check R1 (patient unreadable) |
| Subject cases | 180: 59 agree, 29 disagree, 13 not observable, 79 not executable |
| Agreement, judged subject cases | 59 of 88 (67.0%); 22 of the 29 disagreements are the default-rule case Numeric Interpretation Classification R5 |
| Requested categories | Default rule: 1 agrees (check not applied), 1 disagrees. Upstream dependency: not applicable to OpenMRS. Aggregate / related rows: 3 agree (Preferred Identifier Requirement R2, Obs Value Required By Datatype R1, Identifier Format Validity R4), 2 disagree (Preferred Identifier Requirement R3, Identifier Uniqueness Check R3), 1 not executable (Identifier Uniqueness Check R1) |

**Decision outcome vs. rule selection.** OpenMRS does not report which DMN rule fired. Agreement means OpenMRS
produced the outcome the validator predicts. Where several rules share an outcome (Death Record Consistency R1, R4, R5:
saved; Patient State Date Validity R1 and R2: the same error code; R3 and R4: no error), the rule is identified by that
outcome together with the stored input values (dead flag and causes; start and end dates).

## Limitations

- One database, from an earlier run than the paper's repetitions. The validator verifies 29 of the 53 rules the paper
  reports as covered for OpenMRS.
- As generated, the database does not load into OpenMRS. The result shows how OpenMRS judges BRIDGE's rule inputs once
  logged context (C1–C6) exists, not that the generated database runs unaided.
- Rules were executed by re-saving the stored rows through OpenMRS's REST API (save-time validation), not through the
  user interface.
- 11 of 29 rules could not be executed. The reasons are generated values OpenMRS cannot read (enum placeholders 'X'
  and '1'), rows no OpenMRS workflow reaches (names without a concept), and orders OpenMRS never re-validates.
- The default-rule agreement (Numeric Absolute Range Validity R3) is weak evidence: OpenMRS does not apply the check to
  these observations.
- Upstream decision dependencies cannot be tested on OpenMRS; see the jBilling pilot.
