# OpenMRS acceptance test report

Run date: 2026-12-08 (run tag `1208100037`, 10:00:37 to 10:09:25). System under test: OpenMRS 3.0.0 SNAPSHOT Build 24946d (openmrs-core commit `24946d8`, the commit the C03 DMN rules were mined from) with REST Web Services 5.0.0-SNAPSHOT (`4d6d9cc`), run from `D:\thesis_revision\case_study_3_openmrs\openmrs_env` at `http://localhost:8081/openmrs`. Test basis: `TEST_PLAN.md` / `test_cases.csv` (111 tests tracing all 79 rules of the C03 DMN model, plus its 5 verdict decisions). Raw results: `run/out/results.json` (every REST call: `run/out/requests.jsonl`); test code: `run/`.

## Summary

| Status | Tests |
|---|---|
| PASS | 106 |
| FAIL | 5 |
| BLOCKED | 0 |
| UNTESTABLE | 0 |
| Total | 111 |

- **Executed: 111 of 111 tests. Passed: 106 of 111 executed.**
- DMN rules: every one of the 79 rules has at least one executed test. All tests passed for 74 rules; 5 rules have a failing test (BDV.R3, PIR.R3, IUC.R4, CPN.R4, ODV.R2), and for 2 of them every test failed (CPN.R4, ODV.R2).
- Verdict decisions (`count(violations) = 0`): 10 of 10 outcomes (5 decisions, true and false) passed in every test that covers them.
- The 5 failures: 2 were predicted from the code during test design (PER-04, PID-12), 1 is a REST-layer auto-correction that hides the rule (PID-03), 1 is a rule mined from code that can never run (CPT-04), and 1 is refused for a different reason (ORD-12). Details below.
- One OpenMRS defect (D1) blocks `POST /order` and the default encounter representation; the order tests used the REST API's other order route (orders inside `POST /encounter`).

| Suite | PASS | FAIL | BLOCKED | UNTESTABLE |
|---|---|---|---|---|
| PER | 13 | 1 | 0 | 0 |
| PID | 16 | 2 | 0 | 0 |
| OBS | 31 | 0 | 0 | 0 |
| CPT | 9 | 1 | 0 | 0 |
| ORD | 11 | 1 | 0 | 0 |
| PRG | 12 | 0 | 0 | 0 |
| REL | 6 | 0 | 0 | 0 |
| ENC | 8 | 0 | 0 | 0 |

Rules by their status in the BRIDGE evaluation (`BUSINESS_RULES_HANDOFF.md`, C03):

| Thesis status | Rules | All tests passed | Failing test | Failing rules |
|---|---|---|---|---|
| trivial | 51 | 49 | 2 | PIR.R3, CPN.R4 |
| non-trivial | 2 | 2 | 0 | - |
| unreached | 2 | 2 | 0 | - |
| excluded | 24 | 21 | 3 | BDV.R3, IUC.R4, ODV.R2 |

## How the tests were run

- **Starting state:** a fresh OpenMRS installation made by its own unattended installer, core installation data only (no demo data), REST Web Services as the only module. Earlier runs of this suite leave their fixtures in the database; every run creates new ones (names carry the run tag), so earlier data cannot change a result.
- **Black box through the front end:** test scripts (Python, standard library, `run/`) call the OpenMRS REST API (`/openmrs/ws/rest/v1`) as the admin user and read the responses; accepted resources are read back where the test names a value. No OpenMRS code was changed.
- **Oracle:** a rejection passes when the response carries every DMN reason of the test (as a validator code on the named field, as that code's English message, or, for exception reasons, as the message of the key used at the cited `throw`) and none of the test's *absent* reasons. An acceptance passes on HTTP 2xx plus the listed read-back values.
- **Configuration completions:** system settings `concept.true` = 1 and `concept.false` = 2 (the built-in True and False concepts), set through the REST API by the OBS suite in an earlier run on the same day and already present in this one. The Boolean obs datatype needs them; the core installation data contains the concepts but does not register them (plan section 3).
- **Order route:** because of defect D1, orders were sent inside `POST /encounter` and read back with `GET /order?patient=...` (plan section 3).
- **Dates** are computed from the clock at the moment each request is built; boundary tests sit one day (or one whole value) from the edge, so the few seconds between building and sending a request cannot move a test across a boundary.

## Results

| Test | Title | DMN rules | Status | Observed |
|---|---|---|---|---|
| PER-01 | Birthdate tomorrow | BDV.R1 RC | **PASS** | HTTP 400; codes `error.date.future@birthdate` |
| PER-02 | Birthdate today | BDV.R3 BV | **PASS** | HTTP 201 |
| PER-03 | Birthdate 141 years ago | BDV.R2 RC | **PASS** | HTTP 400; codes `error.date.nonsensical@birthdate` |
| PER-04 | Birthdate 140 years and 6 months ago | BDV.R3 BV | **FAIL** | HTTP 400; codes `error.date.nonsensical@birthdate`; **expected accepted, got HTTP 400** |
| PER-05 | Birthdate one day short of 140 years | BDV.R3 BV | **PASS** | HTTP 201 |
| PER-06 | Living person, birthdate 30 years ago | BDV.R3 RC; DRC.R1 RC | **PASS** | HTTP 201 |
| PER-07 | Dead with coded and non-coded cause | DRC.R2 RC | **PASS** | HTTP 400; codes `Person.dead.shouldHaveOnlyOneCauseOfDeathOrCauseOfDeathNonCodedSet@causeOfDeath` |
| PER-08 | Dead with no cause | DRC.R3 RC | **PASS** | HTTP 400; codes `Person.dead.causeOfDeathAndCauseOfDeathNonCodedNull@causeOfDeath` |
| PER-09 | Dead yesterday, coded cause only | DRC.R4 RC; BDV.R3 RC; DDC=true DRD | **PASS** | HTTP 201 |
| PER-10 | Dead, non-coded cause only | DRC.R5 RC | **PASS** | HTTP 201 |
| PER-11 | Death date tomorrow | DDV.R1 RC; DDC=false DRD | **PASS** | HTTP 400; codes `error.date.future@deathDate` |
| PER-12 | Death date one day before birthdate | DDV.R2 RC; DDC=false DRD | **PASS** | HTTP 400; codes `error.deathdate.before.birthdate@deathDate` |
| PER-13 | Death date equal to birthdate | DDC=true BV | **PASS** | HTTP 201 |
| PER-14 | Future death date that is also before a future birthdate | DDV.R1 CO; DDV.R2 CO; BDV.R1 RC; DDC=false DRD | **PASS** | HTTP 400; codes `error.date.future@birthdate`, `error.date.future@deathDate`, `error.deathdate.before.birthdate@deathDate` |
| PID-01 | Two identifiers, one preferred | PIR.R1 RC | **PASS** | HTTP 201 |
| PID-02 | One identifier, not preferred | PIR.R2 RC | **PASS** | HTTP 201; read-back preferred_ids = 1 |
| PID-03 | Two identifiers, none preferred | PIR.R3 RC | **FAIL** | HTTP 201; read-back preferred_ids = 1; **expected rejected, got HTTP 201 (accepted)** |
| PID-04 | No identifier at all | PIR.R3 BV | **PASS** | HTTP 400; codes `error.preferredIdentifier` |
| PID-05 | Location given where required | ILR.R1 RC | **PASS** | HTTP 201 |
| PID-06 | Location missing where required | ILR.R2 RC | **PASS** | HTTP 400; message "Identifier Location cannot be null for P1208100037-024" |
| PID-07 | Location missing where not used | ILR.R3 RC | **PASS** | HTTP 201 |
| PID-08 | Non-unique type, value used by another patient | IUC.R1 RC; IUC.R1 HP | **PASS** | HTTP 201 |
| PID-09 | Unique type, value used by another patient | IUC.R2 RC | **PASS** | HTTP 400; message "Identifier U1208100037-031 already in use by another patient" |
| PID-10 | Same patient, same value, same location (location-unique type) | IUC.R3 RC | **PASS** | HTTP 400; message "Identifier V1208100037-034 already in use by this patient" |
| PID-11 | Same patient, same value, other location (location-unique type) | IUC.R4 RC | **PASS** | HTTP 201 |
| PID-12 | Same patient, same value, other location (globally unique type) | IUC.R4 RC | **FAIL** | HTTP 400; message "Identifier V1208100037-038 already in use by this patient"; **expected accepted, got HTTP 400** |
| PID-13 | Fresh unique identifier | IUC.R4 RC | **PASS** | HTTP 201 |
| PID-14 | Blank identifier | IFV.R1 RC | **PASS** | HTTP 400; codes `PatientIdentifier.error.nullOrBlank` |
| PID-15 | Identifier not matching the type format | IFV.R2 RC | **PASS** | HTTP 400; message "Identifier "12AB" does not match : "[0-9]{4}"" |
| PID-16 | Identifier matching the type format | IFV.R3 RC | **PASS** | HTTP 201 |
| PID-17 | Type without format | IFV.R4 RC | **PASS** | HTTP 201 |
| PID-18 | Blank identifier for a type with a format | IFV.R1 RC | **PASS** | HTTP 400; codes `PatientIdentifier.error.nullOrBlank` |
| OBS-01 | Obs group without own value | OVR.R1 RC; OGX.R2 RC; OVR.R5 RC; OGX.R4 RC | **PASS** | HTTP 201 |
| OBS-02 | Obs group carrying a value | OGX.R1 RC; OVR.R1 RC; OVR.R5 RC; OGX.R4 RC | **PASS** | HTTP 400; codes `error.not.null@valueText` |
| OBS-03 | Numeric obs without value | OGX.R3 RC; OVR.R5 RC | **PASS** | HTTP 400; codes `error.null@valueNumeric` |
| OBS-04 | Numeric obs with value | OGX.R4 RC; OVR.R5 RC | **PASS** | HTTP 201; read-back value = 5.0 |
| OBS-05 | Text obs without value | OGX.R3 RC; OVR.R6 RC | **PASS** | HTTP 400; codes `error.null@valueText` |
| OBS-06 | Text obs with value | OGX.R4 RC; OVR.R6 RC | **PASS** | HTTP 201; read-back value = abc |
| OBS-07 | Coded obs without value | OGX.R3 RC; OVR.R3 RC | **PASS** | HTTP 400; codes `error.null@valueCoded` |
| OBS-08 | Coded obs with value | OGX.R4 RC; OVR.R3 RC | **PASS** | HTTP 201; read-back value = AT ANS 1208100037 |
| OBS-09 | Boolean obs without value | OGX.R3 RC; OVR.R2 RC | **PASS** | HTTP 400; codes `error.null@valueBoolean` |
| OBS-10 | Boolean obs with value | OGX.R4 RC; OVR.R2 RC | **PASS** | HTTP 201; read-back value = True |
| OBS-11 | Date obs without value | OGX.R3 RC; OVR.R4 RC | **PASS** | HTTP 400; codes `error.null@valueDatetime` |
| OBS-12 | Datetime obs without value | OGX.R3 RC; OVR.R4 RC | **PASS** | HTTP 400; codes `error.null@valueDatetime` |
| OBS-13 | Time obs without value | OGX.R3 RC; OVR.R4 BV | **PASS** | HTTP 400; codes `error.null@valueDatetime` |
| OBS-14 | Datetime obs with value | OGX.R4 RC; OVR.R4 RC | **PASS** | HTTP 201 |
| OBS-15 | Decimal value, decimals allowed | NPV.R1 RC | **PASS** | HTTP 201 |
| OBS-16 | Whole value, decimals not allowed | NPV.R2 RC | **PASS** | HTTP 201 |
| OBS-17 | Decimal value, decimals not allowed | NPV.R3 RC | **PASS** | HTTP 400; codes `Obs.error.precision@valueNumeric` |
| OBS-18 | Value above hi absolute | NAR.R1 RC | **PASS** | HTTP 400; codes `error.value.outOfRange.high@valueNumeric` |
| OBS-19 | Value equal to hi absolute | NAR.R3 BV | **PASS** | HTTP 201 |
| OBS-20 | Value below low absolute | NAR.R2 RC | **PASS** | HTTP 400; codes `error.value.outOfRange.low@valueNumeric` |
| OBS-21 | Value equal to low absolute | NAR.R3 BV | **PASS** | HTTP 201 |
| OBS-22 | No absolute range configured | NAR.R3 RC | **PASS** | HTTP 201 |
| OBS-23 | Value above hi critical | NIC.R1 RC; NIC.R1 HP | **PASS** | HTTP 201; read-back interpretation = CRITICALLY_HIGH |
| OBS-24 | Value equal to hi critical | NIC.R1 BV | **PASS** | HTTP 201; read-back interpretation = CRITICALLY_HIGH |
| OBS-25 | Value just below hi critical | NIC.R2 BV | **PASS** | HTTP 201; read-back interpretation = HIGH |
| OBS-26 | Value equal to hi normal | NIC.R5 BV | **PASS** | HTTP 201; read-back interpretation = NORMAL |
| OBS-27 | Value equal to low critical | NIC.R3 BV; NIC.R3 HP | **PASS** | HTTP 201; read-back interpretation = CRITICALLY_LOW |
| OBS-28 | Value just above low critical | NIC.R4 BV | **PASS** | HTTP 201; read-back interpretation = LOW |
| OBS-29 | Value equal to low normal | NIC.R5 BV | **PASS** | HTTP 201; read-back interpretation = NORMAL |
| OBS-30 | Value inside the normal range | NIC.R5 RC | **PASS** | HTTP 201; read-back interpretation = NORMAL |
| OBS-31 | No reference values configured | NIC.R5 RC | **PASS** | HTTP 201; read-back interpretation = NORMAL |
| CPT-01 | Well-formed names: preferred FSN, synonym, short name | CPN.R5 RC; CPN.R1 RC; CLP.R2 RC; CFU.R2 RC; CSU.R2 RC; CFP.R1 RC | **PASS** | HTTP 201 |
| CPT-02 | Index term marked preferred | CPN.R2 RC; CPN.R1 RC | **PASS** | HTTP 400; codes `Concept.error.preferredName.is.indexTerm` |
| CPT-03 | Short name marked preferred | CPN.R3 RC; CPN.R1 RC | **PASS** | HTTP 400; codes `Concept.error.preferredName.is.shortName` |
| CPT-04 | Preferred name voided | CPN.R4 RC; CPN.R1 RC | **FAIL** | HTTP 204; read-back preferred_names = ['FULLY_SPECIFIED:FSN']; **expected rejected, got HTTP 204 (accepted)** |
| CPT-05 | Second fully specified name in a locale | CFU.R1 RC | **PASS** | HTTP 400; codes `Concept.error.multipleFullySpecifiedNames` |
| CPT-06 | One fully specified name in each of two locales | CFU.R2 BV; CFP.R1 RC | **PASS** | HTTP 201 |
| CPT-07 | Second short name in a locale | CSU.R1 RC | **PASS** | HTTP 400; codes `Concept.error.multipleShortNames` |
| CPT-08 | Second preferred name in a locale | CLP.R1 RC | **PASS** | HTTP 400; codes `Concept.error.multipleLocalePreferredNames` |
| CPT-09 | No fully specified name left | CFP.R2 RC | **PASS** | HTTP 400; codes `Concept.error.no.FullySpecifiedName` |
| CPT-10 | Only fully specified name is in another locale | CFP.R1 BV; CFU.R2 RC | **PASS** | HTTP 201 |
| ORD-01 | Scheduled date with ON_SCHEDULED_DATE urgency | OSU.R1 RC; ODC=true DRD | **PASS** | HTTP 201; read-back orders_saved = 1 |
| ORD-02 | Scheduled date with ROUTINE urgency | OSU.R2 RC | **PASS** | HTTP 400; codes `Order.error.urgencyNotOnScheduledDate@urgency` |
| ORD-03 | ON_SCHEDULED_DATE without scheduled date | OSU.R3 RC | **PASS** | HTTP 400; codes `Order.error.scheduledDateNullForOnScheduledDateUrgency@scheduledDate` |
| ORD-04 | ROUTINE without scheduled date | OSU.R4 RC | **PASS** | HTTP 201; read-back orders_saved = 1 |
| ORD-05 | STAT without scheduled date | OSU.R4 BV | **PASS** | HTTP 201; read-back orders_saved = 1 |
| ORD-06 | Date activated tomorrow | ODV.R1 RC; ODC=false DRD | **PASS** | HTTP 400; codes `Order.error.dateActivatedInFuture@dateActivated` |
| ORD-07 | Date activated after auto-expire date | ODV.R3 RC; ODC=false DRD | **PASS** | HTTP 400; codes `Order.error.dateActivatedAfterAutoExpireDate@autoExpireDate`, `Order.error.dateActivatedAfterAutoExpireDate@dateActivated` |
| ORD-08 | Encounter after date activated | ODV.R4 RC; ODC=false DRD | **PASS** | HTTP 400; codes `Order.error.encounterDatetimeAfterDateActivated@dateActivated` |
| ORD-09 | Auto-expire and encounter violations together | ODV.R3 CO; ODV.R4 CO; ODC=false DRD | **PASS** | HTTP 400; codes `Order.error.dateActivatedAfterAutoExpireDate@autoExpireDate`, `Order.error.dateActivatedAfterAutoExpireDate@dateActivated`, `Order.error.encounterDatetimeAfterDateActivated@dateActivated` |
| ORD-10 | Date activated equal to encounter datetime | ODC=true BV | **PASS** | HTTP 201; read-back orders_saved = 1 |
| ORD-11 | Future date activated that is also after the auto-expire date | ODV.R1 RC; ODC=false DRD | **PASS** | HTTP 400; codes `Order.error.dateActivatedInFuture@dateActivated` |
| ORD-12 | Order stopped before it was activated | ODV.R2 RC; ODC=false DRD | **FAIL** | HTTP 500; "[Cannot stop an order that is already stopped, expired or voided]"; **missing reason Order.error.dateActivatedAfterDiscontinuedDate** |
| PRG-01 | Enrolled yesterday, not completed | PEC=true DRD | **PASS** | HTTP 201 |
| PRG-02 | Enrolled tomorrow | PEV.R1 RC; PEC=false DRD | **PASS** | HTTP 400; codes `error.patientProgram.enrolledDateDateCannotBeInFuture@dateEnrolled` |
| PRG-03 | Completed tomorrow | PEV.R2 RC; PEC=false DRD | **PASS** | HTTP 400; codes `error.patientProgram.completionDateCannotBeInFuture@dateCompleted` |
| PRG-04 | Completed before enrolled | PEV.R3 RC; PEC=false DRD | **PASS** | HTTP 400; codes `error.patientProgram.enrolledDateShouldBeBeforecompletionDate@dateCompleted` |
| PRG-05 | Enrolled and completed in the future | PEV.R1 CO; PEV.R2 CO; PEC=false DRD | **PASS** | HTTP 400; codes `error.patientProgram.completionDateCannotBeInFuture@dateCompleted`, `error.patientProgram.enrolledDateDateCannotBeInFuture@dateEnrolled` |
| PRG-06 | All three enrollment violations | PEV.R1 CO; PEV.R2 CO; PEV.R3 CO; PEC=false DRD | **PASS** | HTTP 400; codes `error.patientProgram.completionDateCannotBeInFuture@dateCompleted`, `error.patientProgram.enrolledDateDateCannotBeInFuture@dateEnrolled`, `error.patientProgram.enrolledDateShouldBeBeforecompletionDate@dateCompleted` |
| PRG-07 | Completed on the enrollment date | PEC=true BV | **PASS** | HTTP 201 |
| PRG-08 | State ended after it started | PSD.R3 RC | **PASS** | HTTP 201 |
| PRG-09 | State ended before it started | PSD.R1 RC | **PASS** | HTTP 400; codes `PatientState.error.endDateCannotBeBeforeStartDate@states` |
| PRG-10 | State with end date but no start date | PSD.R2 RC | **PASS** | HTTP 400; codes `PatientState.error.endDateCannotBeBeforeStartDate@states` |
| PRG-11 | Open-ended state | PSD.R4 RC | **PASS** | HTTP 201 |
| PRG-12 | State ended on its start date | PSD.R3 BV | **PASS** | HTTP 201 |
| REL-01 | Relationship with past start before end | RDC=true DRD | **PASS** | HTTP 201 |
| REL-02 | Relationship starting after it ends | RDV.R1 RC; RDC=false DRD | **PASS** | HTTP 400; codes `Relationship.InvalidEndDate.error` |
| REL-03 | Relationship starting tomorrow | RDV.R2 RC; RDC=false DRD | **PASS** | HTTP 400; codes `error.date.future` |
| REL-04 | Future start after a future end | RDV.R1 CO; RDV.R2 CO; RDC=false DRD | **PASS** | HTTP 400; codes `Relationship.InvalidEndDate.error`, `error.date.future` |
| REL-05 | Relationship starting and ending the same day | RDC=true BV | **PASS** | HTTP 201 |
| REL-06 | Relationship without dates | RDC=true RC | **PASS** | HTTP 201 |
| ENC-01 | Encounter inside its own patient's visit | EDC=true DRD | **PASS** | HTTP 201 |
| ENC-02 | Encounter in another patient's visit | EDV.R1 RC; EDC=false DRD | **PASS** | HTTP 400; codes `Encounter.visit.patients.dontMatch@visit` |
| ENC-03 | Encounter tomorrow, no visit | EDV.R2 RC; EDC=false DRD | **PASS** | HTTP 400; codes `Encounter.datetimeShouldBeBeforeCurrent@encounterDatetime` |
| ENC-04 | Encounter before the visit started | EDV.R3 RC; EDC=false DRD | **PASS** | HTTP 400; codes `Encounter.datetimeShouldBeInVisitDatesRange@encounterDatetime` |
| ENC-05 | Encounter after the visit stopped | EDV.R4 RC; EDC=false DRD | **PASS** | HTTP 400; codes `Encounter.datetimeShouldBeInVisitDatesRange@encounterDatetime` |
| ENC-06 | Past encounter without visit | EDC=true RC | **PASS** | HTTP 201 |
| ENC-07 | Encounter exactly at the visit start | EDC=true BV | **PASS** | HTTP 201 |
| ENC-08 | Other patient's visit and after its stop | EDV.R1 CO; EDV.R4 CO; EDC=false DRD | **PASS** | HTTP 400; codes `Encounter.datetimeShouldBeInVisitDatesRange@encounterDatetime`, `Encounter.visit.patients.dontMatch@visit` |

### Failed tests

- **PER-04** (BDV.R3 BV), *Predicted deviation*. Expected: Accepted: 140 whole years is not more than 140. OpenMRS refused a birthdate 140 years and 6 months ago with `error.date.nonsensical` on `birthdate`. The DMN counts whole years (`yearsSinceBirthdate > 140`), so 140 years is still valid; `validator/PersonValidator.java:206-212` compares the exact date with today minus 140 years, so any date before that instant is refused. The other boundary tests of the rule (PER-02, PER-05) passed.
- **PID-03** (PIR.R3 RC), *Front-end auto-correction*. Expected: Rejected: error.preferredIdentifier. Two identifiers, neither marked preferred, were accepted (HTTP 201) and read back with one preferred identifier. The REST module marks the first identifier preferred when none is (webservices.rest `PatientResource1_8.java:111-114`, "Mark the first one as preferred if none marked"), so the core rule (`validator/PatientValidator.java:85-94`, which rejects this state) never sees it. The rule itself is enforced: PID-04 (no identifier) was rejected with `error.preferredIdentifier`. Through the REST front end the DMN rejection for two or more identifiers is not observable.
- **PID-12** (IUC.R4 RC), *Predicted deviation*. Expected: Accepted per the DMN input as named (not at the same or a null location). Adding the same identifier value at a second location, for a location-required type with uniqueness behaviour UNIQUE, was refused ("already in use by this patient", `DuplicateIdentifierException`). The DMN accepts it (only LOCATION-unique types are checked per location). `validator/PatientIdentifierValidator.java:113-127` treats UNIQUE as globally unique, so location does not matter. PID-11 (LOCATION-unique type, other location) and PID-13 passed.
- **CPT-04** (CPN.R4 RC; CPN.R1 RC), *Rule mined from unreachable code*. Expected: Rejected: Concept.error.preferredName.is.voided. Voiding the preferred synonym was accepted (HTTP 204); afterwards the fully specified name was the preferred name. The DMN rejects a voided preferred name (`Concept.error.preferredName.is.voided`). The check exists in `validator/ConceptValidator.java:146-149`, but the validator iterates `Concept.getNames(locale)`, which is built from `getNames()` and excludes voided names (`Concept.java:791-793`, `1032-1046`), so the branch can never run. `ConceptServiceImpl.saveConcept` then makes the fully specified name preferred (`ensurePreferredNameForLocale`, `api/impl/ConceptServiceImpl.java:191` and `:229`). CPN.R4 has no other test; CPN.R1 passed in CPT-01.
- **ORD-12** (ODV.R2 RC; ODC=false DRD), *Outcome agrees, reason differs*. Expected: Rejected: Order.error.dateActivatedAfterDiscontinuedDate. Discontinuing order O with a date before O was activated was refused, but with HTTP 500 `CannotStopInactiveOrderException` ("Cannot stop an order that is already stopped, expired or voided") instead of `Order.error.dateActivatedAfterDiscontinuedDate`. `api/impl/OrderServiceImpl.java:885-893` refuses to stop an order that was not active at the discontinue date, so a stop date before the activation date (the state ODV.R2 checks in `validator/OrderValidator.java:116-119`) cannot be produced by discontinuing. Setting the stop date is only possible through discontinuation in the REST API; the global property `order.allowSettingStopDateOnInactiveOrders` would lift the guard but changes default behaviour and was not tried.

## Tests not executed

None: every test in the plan was executed.

## OpenMRS defects found

### D1: Orders cannot be saved through `POST /order`, and encounters cannot be read in the default representation

- **Observed:** every `POST /order` for an existing encounter fails with HTTP 500 "JDBC exception executing SQL ... Too many tables; MariaDB can only use 61 tables in a join". In the first execution all 12 ORD tests got this error (11 FAIL, 1 BLOCKED) (`run/out/earlier/results_first_run_ORD_via_POST_order.json`); the final run repeats one valid order as a diagnostic (`diagnostics` in `run/out/results.json`, HTTP 500). `GET /encounter/{uuid}` in the default or full representation fails the same way (HTTP 400) for any encounter, with or without orders; the `ref` representation, custom representations and searches work.
- **Cause:** `validator/OrderValidator.java:85` calls Spring's `ValidationUtils.rejectIfEmpty(errors, "encounter", ...)`, which calls `toString()` on the value; `Encounter.toString()` (`Encounter.java:654`) reads `getOrders().size()`, which loads the encounter's order collection. For that collection Hibernate 7.4.7 builds one SELECT joining 119 tables (the Order, Concept and Patient joined-subclass tables of every eagerly fetched association). MariaDB and MySQL allow at most 61. The REST encounter representations load the same collection.
- **Impact on this run:** the ORD tests send each order inside `POST /encounter` instead (the REST API accepts orders there). That encounter's order collection is still in memory, so the same `OrderValidator` runs without the failing query; saved orders are read back through `GET /order?patient=...`. Under that route 11 of 12 ORD tests passed.
- **Configuration tried:** the runtime property `hibernate.max_fetch_depth=2` (the value Hibernate 5's MySQL dialect used to set) does not change the query; it was removed again, so the runtime properties are as the installer wrote them.
- **Scope:** found on the pinned development snapshot (core 3.0.0-SNAPSHOT `24946d8`, Hibernate 7.4.7) with MariaDB 10.11.20. Not checked against a released OpenMRS version or against PostgreSQL.

## Other observations

- Identifier exceptions (`IdentifierNotUniqueException`, `DuplicateIdentifierException`, `InvalidIdentifierFormatException`, missing location) reach the REST client only as an English message in `globalErrors`, without a code. The oracle matches the message of the key used at the cited `throw` (`run/run_all.py`, `EXCEPTION_KEYS`).
- A refused discontinuation (ORD-12) is reported as HTTP 500 with a Java stack trace in `error.detail`, not as a 4xx validation error.
- The REST module rejects more than one preferred identifier itself ("Only one preferred identifier allowed", `PatientResource1_8.java:101-109`), before the core validator.
- Design-time observations (auto-corrections that made some states reachable only through sub-resources) are in `TEST_PLAN.md` section 8; all of them held during the run.

## Limitations

- One run on one machine, against one development snapshot of OpenMRS; results are not checked against a released version.
- The REST API is the front end. The OpenMRS 3 user interface calls the same API, but its own client-side checks are not tested.
- The order tests use the inline-order route (D1); `POST /order` itself could not be tested.
- ORD-12 was not retried with `order.allowSettingStopDateOnInactiveOrders` enabled, so whether ODV.R2 can be observed at all in OpenMRS remains open.
- Two DMN cases have no expected result and are not tested (plan section 1: missing birthdate, identifier type without location behaviour).
