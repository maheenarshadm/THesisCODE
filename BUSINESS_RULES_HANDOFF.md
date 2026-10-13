# Business rules handoff: all four case studies

Generated from `generator/compiled_constraints.json` (the rules the search ran on), `experiment_harness/out/thesis20` (20 runs, reps 10-29) and `validation_oracle/out_of_scope/` (rules excluded before the evaluation).

## Summary

| ID | Case study | Decisions | Rules | Objectives | Trivial | Non-trivial | Unreached | Out of scope | Excluded before evaluation |
|---|---|---|---|---|---|---|---|---|---|
| C01 | FLEX2 | 9 | 50 | 77 | 42 | 7 | 1 | 0 | 5 |
| C02 | jBilling | 10 | 20 | 20 | 17 | 1 | 2 | 0 | 19 |
| C03 | OpenMRS | 17 | 55 | 55 | 51 | 2 | 2 | 0 | 24 |
| C04 | Spree | 7 | 22 | 22 | 16 | 5 | 0 | 1 | 9 |

**How to read the rule tables**

- **Condition**: the compiled condition of the rule itself (its own row of the decision table). Under the First hit policy the rule is selected only if every earlier rule of the same decision does NOT match.
- **Obj.**: number of search objectives built for the rule (more than one when the rule is grounded through alternative upstream rules of another decision).
- **BRIDGE / GM / GS**: in how many of the 20 runs the independent validator verified the rule, with budget 1B (union of archive and final population). GM = Grounded Mutation, GS = Grounded Sampling.
- **Status**: *trivial* = verified by every technique in every run at every budget, *non-trivial* = everything else that some technique verified, *unreached* = verified by no technique, *out of scope* = excluded from the evaluation.

## C01 FLEX2

9 decisions, 50 rules, 77 search objectives. Trivial 42, non-trivial 7, unreached 1, out of scope 0. 5 further rules were excluded before compilation (listed at the end of this section).

### Academic Warning Status

Hit policy: **UNIQUE**. DMN file: `Academic_Standing.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `cumulativeGPA >= 2.0 AND priorWarningCount = 0` | newWarningCount = 0, admissionStatus = "Active", warningAction = "None" | 1 | 20 | 20 | 20 | trivial |
| 2 | `cumulativeGPA >= 2.0 AND priorWarningCount = 1` | newWarningCount = 0, admissionStatus = "Active", warningAction = "Warning cleared" | 1 | 20 | 20 | 0 | non-trivial |
| 3 | `cumulativeGPA >= 2.0 AND priorWarningCount = 2` | newWarningCount = 0, admissionStatus = "Active", warningAction = "Warning cleared" | 1 | 20 | 20 | 20 | trivial |
| 4 | `cumulativeGPA < 2.0 AND priorWarningCount = 0` | newWarningCount = 1, admissionStatus = "Active", warningAction = "Issue 1st academic warning" | 1 | 20 | 20 | 20 | trivial |
| 5 | `cumulativeGPA < 2.0 AND priorWarningCount = 1` | newWarningCount = 2, admissionStatus = "Active", warningAction = "Issue 2nd academic warning; parents/guardian called to campus" | 1 | 20 | 20 | 20 | trivial |
| 6 | `cumulativeGPA < 2.0 AND priorWarningCount = 2` | newWarningCount = 3, admissionStatus = "Closed", warningAction = "3rd consecutive low-CGPA semester: admission automatically closed" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `cumulativeGPA`: `student_program.cgpa`
- `priorWarningCount`: `student_program.warning`

### Attendance Eligibility For Final Exam

Hit policy: **UNIQUE**. DMN file: `Grading_and_Attendance.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `attendancePercentage >= 80` | eligibleForFinalExam = true, assignedGradeOverride = "null" | 1 | 20 | 0 | 20 | non-trivial |
| 2 | `attendancePercentage < 80` | eligibleForFinalExam = false, assignedGradeOverride = "FA" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `attendancePercentage`: computed by decision "Attendance Percentage"

### Course Load Limit

Hit policy: **UNIQUE**. DMN file: `Academic_Standing.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `(semesterType = "Regular" AND newWarningCount = 0) AND (cumulativeGPA >= 2.0 AND priorWarningCount = 0)` | maxCoursesAllowed = 99, courseLoadBasis = "Per approved study plan (rule 1.17) - not capped by this rule" | 3 | 20 | 20 | 20 | trivial |
| 2 | `(semesterType = "Regular" AND newWarningCount = 1) AND ((cumulativeGPA < 2.0 AND priorWarningCount = 0) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 0)) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 1)) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 2)))` | maxCoursesAllowed = 5, courseLoadBasis = "Capped at 5 due to 1st academic warning" | 1 | 20 | 20 | 20 | trivial |
| 3 | `(semesterType = "Regular" AND newWarningCount = 2) AND ((cumulativeGPA < 2.0 AND priorWarningCount = 1) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 0)) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 1)) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 2)) AND (NOT (cumulativeGPA < 2.0 AND priorWarningCount = 0)))` | maxCoursesAllowed = 5, courseLoadBasis = "Capped at 5 due to 2nd academic warning; new-course registration additionally restricted" | 1 | 20 | 20 | 20 | trivial |
| 4 | `semesterType = "Summer" AND (cumulativeGPA >= 2.0 AND priorWarningCount = 0)` | maxCoursesAllowed = 2, courseLoadBasis = "Summer semester cap of 2 courses" | 6 | 20 | 20 | 20 | trivial |

Inputs:

- `newWarningCount`: output of "Academic Warning Status" (1)
- `semesterType`: `SEMESTER.TITLE` (mapped to categories)
- `cumulativeGPA`: `student_program.cgpa`
- `priorWarningCount`: `student_program.warning`

### Course Registration Eligibility

Hit policy: **FIRST**. DMN file: `Academic_Standing.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `unmetPrerequisiteCount > 0` | canRegisterCourse = false, reason = "Pre-requisite course(s) not passed" | 1 | 20 | 20 | 20 | trivial |
| 2 | `(newWarningCount = 2 AND NOT (previousGradeInCourse in [{'kind': 'literal', 'value': 'F', 'type': 'string'}, {'kind': 'literal', 'value': 'D', 'type': 'string'}, {'kind': 'literal', 'value': 'D+', 'type': 'string'}, {'kind': 'literal', 'value': 'C-', 'type': 'string'}])) AND ((cumulativeGPA < 2.0 AND priorWarningCount = 1) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 0)) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 1)) AND (NOT (cumulativeGPA >= 2.0 AND priorWarningCount = 2)) AND (NOT (cumulativeGPA < 2.0 AND priorWarningCount = 0)))` | canRegisterCourse = false, reason = "On 2nd academic warning: may not register for a new (non-mandatory) course without HoD recommendation + Controller approval" | 1 | 20 | 20 | 20 | trivial |
| 3 | `projectedTotalCoursesThisRegistration > maxCoursesAllowed AND ((semesterType = "Regular" AND newWarningCount = 0) AND (cumulativeGPA >= 2.0 AND priorWarningCount = 0)) AND (cumulativeGPA >= 2.0 AND priorWarningCount = 0)` | canRegisterCourse = false, reason = "Exceeds maximum permitted course load" | 11 | 20 | 20 | 20 | trivial |
| 4 | `true AND (cumulativeGPA >= 2.0 AND priorWarningCount = 0) AND ((semesterType = "Regular" AND newWarningCount = 0) AND (cumulativeGPA >= 2.0 AND priorWarningCount = 0))` | canRegisterCourse = true, reason = "Eligible" | 11 | 20 | 20 | 20 | trivial |

Inputs:

- `unmetPrerequisiteCount`: count via `COURSE_PREREQ` joined with `COURSE_REGISTRATION`
- `newWarningCount`: output of "Academic Warning Status" (5)
- `previousGradeInCourse`: `course_registration.grade`
- `cumulativeGPA`: `student_program.cgpa`
- `priorWarningCount`: `student_program.warning`
- `maxCoursesAllowed`: output of "Course Load Limit" (1)
- `projectedTotalCoursesThisRegistration`: COUNT over `COURSE_REGISTRATION` where `ROLL_NO=<student> AND SEM_ID=<semester>`
- `semesterType`: `SEMESTER.TITLE` (mapped to categories)

### Course Replacement Eligibility

Hit policy: **FIRST**. DMN file: `Course_Replacement_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `courseTypeId = "CORE"` | eligibleForReplacement = false, reason = "Core courses cannot be replaced" | 1 | 20 | 20 | 20 | trivial |
| 2 | `NOT (gradeInCourseToReplace = "F")` | eligibleForReplacement = false, reason = "Only a course with grade F may be replaced" | 1 | 20 | 20 | 20 | trivial |
| 3 | `creditsEarned < degreeTotalCredits` | eligibleForReplacement = false, reason = "Student has not completed / is not completing degree requirements this semester" | 1 | 20 | 20 | 20 | trivial |
| 4 | `courseOfferedInFollowingSemesters = true` | eligibleForReplacement = false, reason = "Course to be replaced was offered again in a following semester" | 1 | 20 | 20 | 20 | trivial |
| 5 | `replacingCoursePassedAtLeastOneSemesterAfter = false` | eligibleForReplacement = false, reason = "Replacing course must be passed at least one semester after the course being replaced" | 1 | 20 | 17 | 20 | non-trivial |
| 6 | `true` | eligibleForReplacement = true, reason = "Eligible for course replacement, subject to Dean's approval" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `courseTypeId`: `course.course_type_id`
- `gradeInCourseToReplace`: `course_registration.grade`
- `creditsEarned`: `student_program.credits_earned`
- `degreeTotalCredits`: SUM(COURSE.CREDIT_HRS) over `PROGRAM_COURSE, COURSE` where `PROGRAM_COURSE.COURSE_ID = COURSE.COURSE_ID AND PROGRAM_COURSE.PROG_ID=<program> AND PROGRAM_COURSE.BATCH_NO=<batch>`
- `courseOfferedInFollowingSemesters`: exists in `COURSE_OFFER` where `COURSE_ID = <COURSE_ID>`
- `replacingCoursePassedAtLeastOneSemesterAfter`: `course_registration.is_replaced`

### Credit Transfer Exemption

Hit policy: **FIRST**. DMN file: `Credit_Transfer_Exemption.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `cumulativeExemptedCreditPercentIfGranted > 50` | exemptionGranted = false, creditGivenForPrerequisite = false, countsTowardCGPA = false, reason = "Would exceed the 50% cap on exempted credit hours of the degree program" | 1 | 20 | 0 | 0 | non-trivial |
| 2 | `unmetPrerequisiteAlsoPassedCount = 0` | exemptionGranted = true, creditGivenForPrerequisite = true, countsTowardCGPA = false, reason = "Exemption granted; credit also given for the passed pre-requisite course" | 1 | 20 | 20 | 20 | trivial |
| 3 | `unmetPrerequisiteAlsoPassedCount > 0` | exemptionGranted = true, creditGivenForPrerequisite = false, countsTowardCGPA = false, reason = "Exemption granted; only credit hours transfer, CGPA from previous institution does not" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `cumulativeExemptedCreditPercentIfGranted`: `course.credit_hrs`
- `unmetPrerequisiteAlsoPassedCount`: count via `COURSE_PREREQ` joined with `COURSE_REGISTRATION`

### Grade Points and Interpretation

Hit policy: **UNIQUE**. DMN file: `Grading_and_Attendance.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `letterGrade = "A+"` | gradePoints = 4.0, interpretation = "Outstanding" | 1 | 20 | 20 | 20 | trivial |
| 2 | `letterGrade = "A"` | gradePoints = 4.0, interpretation = "Excellent" | 1 | 20 | 20 | 20 | trivial |
| 3 | `letterGrade = "A-"` | gradePoints = 3.67, interpretation = "Excellent" | 1 | 20 | 20 | 20 | trivial |
| 4 | `letterGrade = "B+"` | gradePoints = 3.33, interpretation = "Good" | 1 | 20 | 20 | 20 | trivial |
| 5 | `letterGrade = "B"` | gradePoints = 3.0, interpretation = "Good" | 1 | 20 | 20 | 20 | trivial |
| 6 | `letterGrade = "B-"` | gradePoints = 2.67, interpretation = "Good" | 1 | 20 | 20 | 20 | trivial |
| 7 | `letterGrade = "C+"` | gradePoints = 2.33, interpretation = "Adequate" | 1 | 20 | 20 | 20 | trivial |
| 8 | `letterGrade = "C"` | gradePoints = 2.0, interpretation = "Adequate" | 1 | 20 | 20 | 20 | trivial |
| 9 | `letterGrade = "C-"` | gradePoints = 1.67, interpretation = "Pass, the student may repeat the course" | 1 | 20 | 20 | 20 | trivial |
| 10 | `letterGrade = "D+"` | gradePoints = 1.33, interpretation = "Pass, the student may repeat the course" | 1 | 20 | 20 | 20 | trivial |
| 11 | `letterGrade = "D"` | gradePoints = 1.0, interpretation = "Pass, the student may repeat the course" | 1 | 20 | 20 | 20 | trivial |
| 12 | `letterGrade = "F"` | gradePoints = 0.0, interpretation = "Fail" | 1 | 20 | 20 | 20 | trivial |
| 13 | `letterGrade = "FA"` | gradePoints = 0.0, interpretation = "Fail due to shortage of attendance" | 1 | 20 | 20 | 20 | trivial |
| 14 | `letterGrade = "I"` | gradePoints = "null", interpretation = "Incomplete" | 1 | 20 | 20 | 20 | trivial |
| 15 | `letterGrade = "W"` | gradePoints = "null", interpretation = "Withdrawn" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `letterGrade`: `course_registration.grade`

### Graduation Eligibility

Hit policy: **FIRST**. DMN file: `Graduation_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `creditHoursEarned < degreeMinimumCreditHours` | eligibleToGraduate = false, reason = "Credit hours earned below the program's required minimum" | 1 | 20 | 20 | 20 | trivial |
| 2 | `cumulativeGPA < 2.0` | eligibleToGraduate = false, reason = "CGPA below the minimum 2.00 required for graduation" | 1 | 20 | 20 | 20 | trivial |
| 3 | `semestersElapsed < 8` | eligibleToGraduate = false, reason = "Cannot graduate before completing the minimum duration of 4 years / 8 regular semesters" | 1 | 20 | 20 | 20 | trivial |
| 4 | `yearsElapsed > 7` | eligibleToGraduate = false, reason = "Exceeded the maximum allowed duration of 7 years" | 1 | 20 | 4 | 20 | non-trivial |
| 5 | `true` | eligibleToGraduate = true, reason = "Meets minimum credit-hour, CGPA, and duration requirements for graduation" | 1 | 20 | 1 | 20 | non-trivial |

Inputs:

- `creditHoursEarned`: `student_program.credits_earned`
- `degreeMinimumCreditHours`: `batch_program.min_cr_hrs`
- `cumulativeGPA`: `student_program.cgpa`
- `semestersElapsed`: COUNT over `STUDENT_SEMESTER` where `ROLL_NO = :ROLL_NO`
- `yearsElapsed`: computed by decision "elapsed years since student_program.created_date (vs today())"

### Summer Semester Registration

Hit policy: **FIRST**. DMN file: `Summer_Semester_Registration.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `courseTypeId = "RESEARCH"` | registrationAllowed = false, reason = "Research courses/projects are not offered in summer" | 1 | 20 | 20 | 20 | trivial |
| 2 | `NOT (courseTypeId = "RESEARCH") AND priorRegistrationCount = 0 AND isElectiveTaughtByVisitingScholarUnavailableOtherwise = false AND isNeededToGraduateThisSummer = false` | registrationAllowed = false, reason = "New (non-exempt) course registration is not allowed in summer" | 1 | 0 | 0 | 0 | unreached |
| 3 | `NOT (courseTypeId = "RESEARCH") AND repeatCourseCountRequested > 2` | registrationAllowed = false, reason = "Maximum of 2 repeat courses (with associated labs) allowed in summer" | 1 | 20 | 20 | 20 | trivial |
| 4 | `NOT (courseTypeId = "RESEARCH") AND enrolledStudentCount < 10` | registrationAllowed = false, reason = "Course requires a minimum of 10 registered students to run" | 1 | 20 | 20 | 20 | trivial |
| 5 | `NOT (courseTypeId = "RESEARCH")` | registrationAllowed = true, reason = "Eligible for summer registration" | 1 | 20 | 2 | 20 | non-trivial |

Inputs:

- `courseTypeId`: `course.course_type_id`
- `isElectiveTaughtByVisitingScholarUnavailableOtherwise`: SQL condition over `COURSE_OFFER, EMPLOYEE, D_EMP_TYPE`
- `isNeededToGraduateThisSummer`: SQL condition over `STUDENT_PROGRAM, COURSE, BATCH_PROGRAM`
- `priorRegistrationCount`: COUNT over `COURSE_REGISTRATION` where `ROLL_NO = :ROLL_NO AND COURSE_ID = :COURSE_ID AND OFFER_ID != :OFFER_ID`
- `repeatCourseCountRequested`: COUNT over `REPEAT_COURSE` where `OFFER_ID IN (SELECT OFFER_ID FROM COURSE_OFFER WHERE SEM_ID = <semester>)`
- `enrolledStudentCount`: COUNT over `COURSE_REGISTRATION` where `OFFER_ID = :OFFER_ID`

### Excluded before the evaluation (5 rules)

Reasons are documented in `validation_oracle/out_of_scope/permanent/README.md` and `validation_oracle/out_of_scope/pending_investigation/README.md`.

| Decision | Rule | Hit policy | List |
|---|---|---|---|
| Admission Closure Eligibility | 1 | FIRST | pending_investigation |
| Admission Closure Eligibility | 2 | FIRST | pending_investigation |
| Admission Closure Eligibility | 3 | FIRST | pending_investigation |
| Admission Closure Eligibility | 4 | FIRST | pending_investigation |
| Admission Closure Eligibility | 5 | FIRST | pending_investigation |

## C02 jBilling

10 decisions, 20 rules, 20 search objectives. Trivial 17, non-trivial 1, unreached 2, out of scope 0. 19 further rules were excluded before compilation (listed at the end of this section).

### Ageing Status Change Order Action

Hit policy: **FIRST**. DMN file: `Ageing_and_Dunning.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 4 | `newStatusIsDeleted = false` | orderAction = "NO_ORDER_ACTION" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `newStatusIsDeleted`: `generic_status.id`
- `oldStatusCanLogin`: `generic_status.can_login`
- `newStatusCanLogin`: `generic_status.can_login`

### Ageing Step Advancement

Hit policy: **FIRST**. DMN file: `Ageing_and_Dunning.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `currentStatusIsActive = true` | advanceToNextStep = true, advancementReason = "INITIAL_STEP" | 1 | 20 | 20 | 20 | trivial |
| 2 | `currentStatusIsActive = false AND ageingStepConfigFound = false` | advanceToNextStep = true, advancementReason = "INVALID_STEP_RECOVERY" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `currentStatusIsActive`: `base_user.status_id`
- `ageingStepConfigFound`: exists in `ageing_entity_step` where `entity_id = <entity_id> AND status_id = <status_id>`

### Ageing Step Config Validation

Hit policy: **FIRST**. DMN file: `Ageing_and_Dunning.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `inUse = false` | validationResult = "OK" | 1 | 20 | 20 | 20 | trivial |
| 2 | `statusIsDeleted = false AND inUse = true AND welcomeMessagePresent = false` | validationResult = "ERROR_NULL_WELCOME_MESSAGE" | 1 | 0 | 0 | 0 | unreached |
| 5 | `true` | validationResult = "OK" | 1 | 0 | 0 | 0 | unreached |

Inputs:

- `inUse`: exists in `ageing_entity_step` where `entity_id = <entity_id> AND status_id = <status_id>`
- `statusIsDeleted`: `base_user.status_id`
- `welcomeMessagePresent`: exists in `INTERNATIONAL_DESCRIPTION` where `PSUDO_COLUMN = 'welcome_message'`
- `statusIsActive`: `base_user.status_id`
- `isLastSelectedStep`: computed in application code (no schema field)
- `days`: MAX(ageing_entity_step.days) over `ageing_entity_step` where `entity_id=<entity_id> AND status_id=<status_id>`

### Blacklist Filter Enabled

Hit policy: **UNIQUE**. DMN file: `Payment_Authorization_and_Blacklist.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `blacklistPluginId = 0` | blacklistEnabled = false | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `blacklistPluginId`: `preference.value`

### Currency Exchange Rate Source

Hit policy: **FIRST**. DMN file: `Currency_Exchange_Rules.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 2 | `hasEntitySpecificExchange = false AND hasSystemDefaultExchange = true` | exchangeRateSource = "SYSTEM_DEFAULT" | 1 | 20 | 20 | 20 | trivial |
| 3 | `hasEntitySpecificExchange = false AND hasSystemDefaultExchange = false` | exchangeRateSource = "ERROR_NO_RATE" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `hasEntitySpecificExchange`: exists in `currency_exchange` where `entity_id = <entity_id> AND currency_id = <currency_id>`
- `hasSystemDefaultExchange`: exists in `currency_exchange` where `entity_id = 0 AND currency_id = <currency_id>`

### Cycle Start Source

Hit policy: **FIRST**. DMN file: `Proration_and_Tax.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `hasNextBillableDay = true` | cycleStartDateSource = "purchase_order.next_billable_day" | 1 | 20 | 20 | 20 | trivial |
| 2 | `hasNextBillableDay = false AND hasCycleStarts = true` | cycleStartDateSource = "purchase_order.cycle_start" | 1 | 20 | 20 | 20 | trivial |
| 3 | `hasNextBillableDay = false AND hasCycleStarts = false` | cycleStartDateSource = "periodStart (caller-supplied billing-period start parameter)" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `hasNextBillableDay`: `purchase_order.next_billable_day` (is set / not set)
- `hasCycleStarts`: `purchase_order.cycle_start` (is set / not set)

### Invoice Overdue Check

Hit policy: **FIRST**. DMN file: `Ageing_and_Dunning.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `dueDatePlusGrace < today()` | invoiceOverdue = true | 1 | 20 | 20 | 20 | trivial |
| 2 | `true` | invoiceOverdue = false | 1 | 20 | 0 | 0 | non-trivial |

Inputs:

- `dueDatePlusGrace`: `invoice.due_date`

### Order Period Already Invoiced

Hit policy: **FIRST**. DMN file: `Order_Cancellation_and_Validity.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `candidateDateProvided = false` | periodAlreadyInvoiced = false | 1 | 20 | 20 | 20 | trivial |
| 2 | `candidateDateProvided = true AND nextBillableDayProvided = false` | periodAlreadyInvoiced = false | 1 | 20 | 20 | 20 | trivial |
| 4 | `candidateDateProvided = true AND nextBillableDayProvided = true AND candidateDate < nextBillableDay` | periodAlreadyInvoiced = true | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `candidateDateProvided`: non-persisted input (fixed value during validation)
- `nextBillableDayProvided`: `purchase_order.next_billable_day` (is set / not set)
- `candidateDate`: non-persisted input (fixed value during validation)
- `nextBillableDay`: `purchase_order.next_billable_day`

### Tax Calculation Mode

Hit policy: **UNIQUE**. DMN file: `Proration_and_Tax.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `taxItemHasPercentage = true` | taxCalculationMode = "PERCENTAGE" | 1 | 20 | 20 | 20 | trivial |
| 2 | `taxItemHasPercentage = false` | taxCalculationMode = "FLAT" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `taxItemHasPercentage`: `item.percentage` (is set / not set)

### Tax Calculation Needed

Hit policy: **FIRST**. DMN file: `Proration_and_Tax.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 2 | `customContactFieldConfigured = true AND primaryContactFound = false` | taxCalculationNeeded = true | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `customContactFieldConfigured`: exists in `pluggable_task_parameter` where `name = 'custom_contact_field_id'`
- `primaryContactFound`: exists in `contact`

### Excluded before the evaluation (19 rules)

Reasons are documented in `validation_oracle/out_of_scope/permanent/README.md` and `validation_oracle/out_of_scope/pending_investigation/README.md`.

| Decision | Rule | Hit policy | List |
|---|---|---|---|
| Ageing Status Change Order Action | 1 | FIRST | pending_investigation |
| Ageing Status Change Order Action | 2 | FIRST | pending_investigation |
| Ageing Status Change Order Action | 3 | FIRST | pending_investigation |
| Blacklist Filter Enabled | 2 | UNIQUE | pending_investigation |
| Currency Exchange Rate Source | 1 | FIRST | pending_investigation |
| Daily Pro-Rate Amount | 3 | FIRST | permanent |
| Is Ageing Required | 2 | FIRST | permanent |
| Order Date Range Valid | 1 | FIRST | pending_investigation |
| Order Date Range Valid | 2 | FIRST | pending_investigation |
| Order Date Range Valid | 3 | FIRST | pending_investigation |
| Order Date Range Valid | 4 | FIRST | pending_investigation |
| Order Date Range Valid | 5 | FIRST | pending_investigation |
| Order Period Already Invoiced | 3 | FIRST | pending_investigation |
| Payment Balance Assignment | 2 | FIRST | pending_investigation |
| Payment Outcome Resolution | 1 | FIRST | pending_investigation |
| Payment Outcome Resolution | 2 | FIRST | pending_investigation |
| Tax Calculation Needed | 1 | FIRST | pending_investigation |
| Tax Calculation Needed | 3 | FIRST | pending_investigation |
| Tax Calculation Needed | 4 | FIRST | pending_investigation |

## C03 OpenMRS

17 decisions, 55 rules, 55 search objectives. Trivial 51, non-trivial 2, unreached 2, out of scope 0. 24 further rules were excluded before compilation (listed at the end of this section).

### Birthdate Validity

Hit policy: **FIRST**. DMN file: `Person_Demographics_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `birthdate > evaluationTime` | birthdateValid = false, reasonCode = "birthdate.future" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `birthdate`: `person.birthdate`
- `evaluationTime`: non-persisted input (fixed value during validation)

### Concept Fully-Specified-Name Presence Requirement

Hit policy: **FIRST**. DMN file: `Concept_Name_Uniqueness_And_Presence.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `fullySpecifiedNameCount >= 1` | fullySpecifiedNamePresent = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |
| 2 | `fullySpecifiedNameCount = 0` | fullySpecifiedNamePresent = false, reasonCode = "Concept.error.no.FullySpecifiedName" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `fullySpecifiedNameCount`: COUNT over `concept_name` where `concept_id = :concept_id AND concept_name_type = 'FULLY_SPECIFIED' AND voided = false`

### Concept Fully-Specified-Name Uniqueness Per Locale

Hit policy: **FIRST**. DMN file: `Concept_Name_Uniqueness_And_Presence.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `fullySpecifiedNameCountInLocale >= 2` | fullySpecifiedNameValid = false, reasonCode = "Concept.error.multipleFullySpecifiedNames" | 1 | 20 | 20 | 20 | trivial |
| 2 | `fullySpecifiedNameCountInLocale <= 1` | fullySpecifiedNameValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `fullySpecifiedNameCountInLocale`: COUNT over `concept_name` where `concept_id = :concept_id AND locale = :locale AND concept_name_type = 'FULLY_SPECIFIED' AND voided = false`

### Concept Locale-Preferred-Name Uniqueness

Hit policy: **FIRST**. DMN file: `Concept_Name_Uniqueness_And_Presence.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `localePreferredNameCount >= 2` | localePreferredNameValid = false, reasonCode = "Concept.error.multipleLocalePreferredNames" | 1 | 20 | 20 | 20 | trivial |
| 2 | `localePreferredNameCount <= 1` | localePreferredNameValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `localePreferredNameCount`: COUNT over `concept_name` where `concept_id = :concept_id AND locale = :locale AND locale_preferred = true AND voided = false`

### Concept Preferred Name Validity

Hit policy: **FIRST**. DMN file: `Concept_and_Observation_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `localePreferred = false` | preferredNameValid = true, reasonCode = "notApplicable" | 1 | 20 | 20 | 20 | trivial |
| 2 | `localePreferred = true AND isIndexTerm = true` | preferredNameValid = false, reasonCode = "Concept.error.preferredName.is.indexTerm" | 1 | 20 | 20 | 20 | trivial |
| 3 | `localePreferred = true AND isIndexTerm = false AND isShortName = true` | preferredNameValid = false, reasonCode = "Concept.error.preferredName.is.shortName" | 1 | 20 | 20 | 20 | trivial |
| 4 | `localePreferred = true AND isIndexTerm = false AND isShortName = false AND voided = true` | preferredNameValid = false, reasonCode = "Concept.error.preferredName.is.voided" | 1 | 20 | 20 | 20 | trivial |
| 5 | `localePreferred = true AND isIndexTerm = false AND isShortName = false AND voided = false` | preferredNameValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `localePreferred`: `concept_name.locale_preferred`
- `isIndexTerm`: `concept_name.concept_name_type` (mapped to categories)
- `isShortName`: `concept_name.concept_name_type` (mapped to categories)
- `voided`: `concept_name.voided`

### Concept Short-Name Uniqueness Per Locale

Hit policy: **FIRST**. DMN file: `Concept_Name_Uniqueness_And_Presence.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `shortNameCountInLocale >= 2` | shortNameValid = false, reasonCode = "Concept.error.multipleShortNames" | 1 | 20 | 20 | 20 | trivial |
| 2 | `shortNameCountInLocale <= 1` | shortNameValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `shortNameCountInLocale`: COUNT over `concept_name` where `concept_id = :concept_id AND locale = :locale AND concept_name_type = 'SHORT' AND voided = false`

### Death Record Consistency

Hit policy: **FIRST**. DMN file: `Person_Demographics_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `dead = false` | deathRecordValid = true, reasonCode = "notApplicable" | 1 | 20 | 20 | 20 | trivial |
| 2 | `dead = true AND causeOfDeathSet = true AND causeOfDeathNonCodedSet = true` | deathRecordValid = false, reasonCode = "Person.dead.shouldHaveOnlyOneCauseOfDeathOrCauseOfDeathNonCodedSet" | 1 | 20 | 20 | 20 | trivial |
| 3 | `dead = true AND causeOfDeathSet = false AND causeOfDeathNonCodedSet = false` | deathRecordValid = false, reasonCode = "Person.dead.causeOfDeathAndCauseOfDeathNonCodedNull" | 1 | 20 | 20 | 20 | trivial |
| 4 | `dead = true AND causeOfDeathSet = true AND causeOfDeathNonCodedSet = false` | deathRecordValid = true, reasonCode = "codedCauseOnly" | 1 | 20 | 20 | 20 | trivial |
| 5 | `dead = true AND causeOfDeathSet = false AND causeOfDeathNonCodedSet = true` | deathRecordValid = true, reasonCode = "nonCodedCauseOnly" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `dead`: `person.dead`
- `causeOfDeathNonCodedSet`: `person.cause_of_death_non_coded` (is set / not set)
- `causeOfDeathSet`: `person.cause_of_death` (is set / not set)

### Identifier Format Validity

Hit policy: **FIRST**. DMN file: `Patient_Identifier_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `identifierBlank = true` | identifierFormatValid = false, reasonCode = "PatientIdentifier.error.nullOrBlank" | 1 | 0 | 0 | 0 | unreached |
| 2 | `identifierBlank = false AND formatSet = true AND identifierMatchesFormat = false` | identifierFormatValid = false, reasonCode = "InvalidIdentifierFormatException" | 1 | 20 | 20 | 20 | trivial |
| 3 | `identifierBlank = false AND formatSet = true AND identifierMatchesFormat = true` | identifierFormatValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |
| 4 | `identifierBlank = false AND formatSet = false` | identifierFormatValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `identifierBlank`: `patient_identifier.identifier` (is set / not set)
- `formatSet`: `patient_identifier_type.format` (is set / not set)
- `identifierMatchesFormat`: identifier matches its type format (regex)

### Identifier Location Requirement

Hit policy: **FIRST**. DMN file: `Patient_Identifier_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `locationSet = true` | locationRequirementValid = true, reasonCode = "locationProvided" | 1 | 20 | 20 | 20 | trivial |
| 2 | `locationSet = false AND locationBehavior = "REQUIRED"` | locationRequirementValid = false, reasonCode = "PatientIdentifier.location.null" | 1 | 20 | 20 | 20 | trivial |
| 3 | `locationSet = false AND locationBehavior = "NOT_USED"` | locationRequirementValid = true, reasonCode = "locationNotRequired" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `locationSet`: `patient_identifier.location_id` (is set / not set)
- `locationBehavior`: `patient_identifier_type.location_behavior`

### Identifier Uniqueness Check

Hit policy: **FIRST**. DMN file: `Patient_Identifier_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `uniquenessBehavior = "NON_UNIQUE"` | identifierUniquenessValid = true, reasonCode = "nonUniqueTypeExempt" | 1 | 20 | 20 | 20 | trivial |
| 2 | `inUseByAnotherPatient = true` | identifierUniquenessValid = false, reasonCode = "IdentifierNotUniqueException" | 1 | 0 | 0 | 0 | unreached |
| 3 | `inUseByAnotherPatient = false AND duplicateWithinSamePatient = true` | identifierUniquenessValid = false, reasonCode = "DuplicateIdentifierException" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `uniquenessBehavior`: `patient_identifier_type.uniqueness_behavior`
- `inUseByAnotherPatient`: exists in `patient_identifier` where `identifier = :identifier AND identifier_type = :identifier_type AND patient_id != :patient_id AND voided = false`
- `duplicateWithinSamePatient`: exists in `patient_identifier`

### Numeric Absolute Range Validity

Hit policy: **FIRST**. DMN file: `Concept_and_Observation_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `hiAbsoluteSet = true AND valueNumeric > hiAbsolute` | absoluteRangeValid = false, reasonCode = "error.value.outOfRange.high" | 1 | 20 | 20 | 20 | trivial |
| 2 | `lowAbsoluteSet = true AND valueNumeric < lowAbsolute` | absoluteRangeValid = false, reasonCode = "error.value.outOfRange.low" | 1 | 20 | 20 | 20 | trivial |
| 3 | `true` | absoluteRangeValid = true, reasonCode = "withinRange" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `hiAbsolute`: `concept_numeric.hi_absolute`
- `hiAbsoluteSet`: `concept_numeric.hi_absolute` (is set / not set)
- `valueNumeric`: `obs.value_numeric`
- `lowAbsolute`: `concept_numeric.low_absolute`
- `lowAbsoluteSet`: `concept_numeric.low_absolute` (is set / not set)

### Numeric Interpretation Classification

Hit policy: **FIRST**. DMN file: `Concept_and_Observation_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `valueNumeric >= hiCritical` | interpretation = "CRITICALLY_HIGH" | 1 | 20 | 20 | 20 | trivial |
| 2 | `valueNumeric > hiNormal` | interpretation = "HIGH" | 1 | 20 | 20 | 20 | trivial |
| 3 | `valueNumeric <= lowCritical` | interpretation = "CRITICALLY_LOW" | 1 | 20 | 20 | 20 | trivial |
| 4 | `valueNumeric < lowNormal` | interpretation = "LOW" | 1 | 20 | 15 | 20 | non-trivial |
| 5 | `true` | interpretation = "NORMAL" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `hiCritical`: `concept_numeric.hi_critical`
- `valueNumeric`: `obs.value_numeric`
- `hiNormal`: `concept_numeric.hi_normal`
- `lowCritical`: `concept_numeric.low_critical`
- `lowNormal`: `concept_numeric.low_normal`

### Numeric Precision Validity

Hit policy: **FIRST**. DMN file: `Concept_and_Observation_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `allowDecimal = true` | precisionValid = true, reasonCode = "decimalAllowed" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `allowDecimal`: `concept_numeric.allow_decimal`

### Obs Value Required By Datatype

Hit policy: **UNIQUE**. DMN file: `Concept_and_Observation_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `isObsGroup = true` | requiredValueColumn = "none (obs group must carry no value column)" | 1 | 20 | 20 | 20 | trivial |
| 2 | `isObsGroup = false AND conceptDatatype = "Boolean"` | requiredValueColumn = "value_coded (via true/false concept -- no value_boolean column exists)" | 1 | 20 | 20 | 20 | trivial |
| 3 | `isObsGroup = false AND conceptDatatype = "Coded"` | requiredValueColumn = "value_coded" | 1 | 20 | 20 | 20 | trivial |
| 4 | `isObsGroup = false AND conceptDatatype in [{'kind': 'literal', 'value': 'Datetime', 'type': 'string'}, {'kind': 'literal', 'value': 'Date', 'type': 'string'}, {'kind': 'literal', 'value': 'Time', 'type': 'string'}]` | requiredValueColumn = "value_datetime" | 1 | 20 | 20 | 20 | trivial |
| 5 | `isObsGroup = false AND conceptDatatype = "Numeric"` | requiredValueColumn = "value_numeric" | 1 | 20 | 20 | 20 | trivial |
| 6 | `isObsGroup = false AND conceptDatatype = "Text"` | requiredValueColumn = "value_text" | 1 | 20 | 18 | 20 | non-trivial |

Inputs:

- `isObsGroup`: exists in `obs` where `obs_group_id = :obs_id`
- `conceptDatatype`: `concept.datatype_id`

### Order Scheduled Date Urgency Consistency

Hit policy: **UNIQUE**. DMN file: `Order_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `scheduledDateSet = true AND urgency = "ON_SCHEDULED_DATE"` | scheduledDateUrgencyValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |
| 2 | `scheduledDateSet = true AND urgency != "ON_SCHEDULED_DATE"` | scheduledDateUrgencyValid = false, reasonCode = "Order.error.urgencyNotOnScheduledDate" | 1 | 20 | 20 | 20 | trivial |
| 3 | `scheduledDateSet = false AND urgency = "ON_SCHEDULED_DATE"` | scheduledDateUrgencyValid = false, reasonCode = "Order.error.scheduledDateNullForOnScheduledDateUrgency" | 1 | 20 | 20 | 20 | trivial |
| 4 | `scheduledDateSet = false AND urgency != "ON_SCHEDULED_DATE"` | scheduledDateUrgencyValid = true, reasonCode = "none" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `scheduledDateSet`: `orders.scheduled_date` (is set / not set)
- `urgency`: `orders.urgency`

### Patient State Date Validity

Hit policy: **FIRST**. DMN file: `Program_Enrollment_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `startDateSet = true AND endDateSet = true AND endDate < startDate` | patientStateDatesValid = false, reasonCode = "PatientState.error.endDateCannotBeBeforeStartDate" | 1 | 20 | 20 | 20 | trivial |
| 2 | `startDateSet = false AND endDateSet = true` | patientStateDatesValid = false, reasonCode = "PatientState.error.endDateCannotBeBeforeStartDate" | 1 | 20 | 20 | 20 | trivial |
| 3 | `startDateSet = true AND endDateSet = true AND endDate >= startDate` | patientStateDatesValid = true, reasonCode = "closedStateValid" | 1 | 20 | 20 | 20 | trivial |
| 4 | `endDateSet = false` | patientStateDatesValid = true, reasonCode = "openEndedState" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `endDate`: `patient_state.end_date`
- `endDateSet`: `patient_state.end_date` (is set / not set)
- `startDate`: `patient_state.start_date`
- `startDateSet`: `patient_state.start_date` (is set / not set)

### Preferred Identifier Requirement

Hit policy: **FIRST**. DMN file: `Patient_Identifier_Validation.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `preferredIdentifierCount >= 1` | preferredIdentifierValid = true, reasonCode = "preferredChosen" | 1 | 20 | 20 | 20 | trivial |
| 2 | `preferredIdentifierCount = 0 AND identifierCount = 1` | preferredIdentifierValid = true, reasonCode = "singleIdentifierExempt" | 1 | 20 | 20 | 20 | trivial |
| 3 | `preferredIdentifierCount = 0 AND identifierCount != 1` | preferredIdentifierValid = false, reasonCode = "error.preferredIdentifier" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `preferredIdentifierCount`: COUNT over `patient_identifier` where `patient_id = :patient_id AND preferred=true`
- `identifierCount`: COUNT over `patient_identifier` where `patient_id = :patient_id`

### Excluded before the evaluation (24 rules)

Reasons are documented in `validation_oracle/out_of_scope/permanent/README.md` and `validation_oracle/out_of_scope/pending_investigation/README.md`.

| Decision | Rule | Hit policy | List |
|---|---|---|---|
| Birthdate Validity | 2 | FIRST | pending_investigation |
| Birthdate Validity | 3 | FIRST | pending_investigation |
| Death Date Consistency Violations | 1 | COLLECT | permanent |
| Death Date Consistency Violations | 2 | COLLECT | permanent |
| Encounter Datetime Validity Violations | 1 | COLLECT | permanent |
| Encounter Datetime Validity Violations | 2 | COLLECT | permanent |
| Encounter Datetime Validity Violations | 3 | COLLECT | permanent |
| Encounter Datetime Validity Violations | 4 | COLLECT | permanent |
| Identifier Uniqueness Check | 4 | FIRST | permanent |
| Numeric Precision Validity | 2 | FIRST | pending_investigation |
| Numeric Precision Validity | 3 | FIRST | pending_investigation |
| Obs Group Value Exclusivity | 1 | UNIQUE | permanent |
| Obs Group Value Exclusivity | 2 | UNIQUE | permanent |
| Obs Group Value Exclusivity | 3 | UNIQUE | permanent |
| Obs Group Value Exclusivity | 4 | UNIQUE | permanent |
| Order Date Activated Consistency Violations | 1 | COLLECT | permanent |
| Order Date Activated Consistency Violations | 2 | COLLECT | permanent |
| Order Date Activated Consistency Violations | 3 | COLLECT | permanent |
| Order Date Activated Consistency Violations | 4 | COLLECT | permanent |
| Program Enrollment Date Consistency Violations | 1 | COLLECT | permanent |
| Program Enrollment Date Consistency Violations | 2 | COLLECT | permanent |
| Program Enrollment Date Consistency Violations | 3 | COLLECT | permanent |
| Relationship Date Validity Violations | 1 | COLLECT | permanent |
| Relationship Date Validity Violations | 2 | COLLECT | permanent |

## C04 Spree

7 decisions, 22 rules, 22 search objectives. Trivial 16, non-trivial 5, unreached 0, out of scope 1. 9 further rules were excluded before compilation (listed at the end of this section).

### First-Order Promotion Eligibility

Hit policy: **FIRST**. DMN file: `Customer_Segment_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `userOrEmailPresent = false` | firstOrderEligible = false | 1 | 20 | 20 | 20 | trivial |
| 2 | `priorCompletedOrderCount = 0` | firstOrderEligible = true | 1 | 20 | 20 | 20 | trivial |
| 3 | `true` | firstOrderEligible = false | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `userOrEmailPresent`: any of `spree_orders.email, spree_orders.user_id` is set
- `priorCompletedOrderCount`: computed by decision "Prior Completed Order Count"

### One-Use-Per-User Promotion Eligibility

Hit policy: **FIRST**. DMN file: `Customer_Segment_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `customerPresent = false` | oneUsePerUserEligible = false | 1 | 20 | 20 | 20 | trivial |
| 2 | `priorPromotionUsageCount = 0` | oneUsePerUserEligible = true | 1 | 20 | 20 | 20 | trivial |
| 3 | `true` | oneUsePerUserEligible = false | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `customerPresent`: `spree_orders.user_id` (is set / not set)
- `priorPromotionUsageCount`: COUNT over `spree_discounts` where `order_id IN (SELECT id FROM spree_orders WHERE user_id = <user_id> AND completed_at IS NOT NULL AND id != self) AND 1=1`

### Price List Volume Adjustment Tier Selection

Hit policy: **FIRST**. DMN file: `Volume_and_Tiered_Pricing.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `purchaseQuantity >= 100` | adjustmentPercentage = -20 | 1 | 20 | 0 | 0 | non-trivial |
| 2 | `purchaseQuantity >= 50` | adjustmentPercentage = -10 | 1 | 20 | 0 | 0 | non-trivial |
| 3 | `true` | adjustmentPercentage = "priceListBasePercentage" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `purchaseQuantity`: `spree_line_items.quantity`

### Promotion Customer Group Eligibility

Hit policy: **FIRST**. DMN file: `Customer_Segment_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `customerIdPresent = false` | customerGroupEligible = false | 1 | 20 | 20 | 20 | trivial |
| 2 | `promotionTargetGroupsConfigured = false` | customerGroupEligible = false | 1 | 20 | 20 | 20 | trivial |
| 4 | `true` | customerGroupEligible = false | 1 | 0 | 0 | 0 | out of scope |

Inputs:

- `customerIdPresent`: `spree_orders.user_id` (is set / not set)
- `promotionTargetGroupsConfigured`: exists in `spree_promotion_rules` where `promotion_id = <promotion_id> AND type = 'Spree::Promotion::Rules::CustomerGroup'`
- `matchingCustomerGroupCount`: computed by decision "Customer Group Match Count"

### Promotion Temporal Availability

Hit policy: **FIRST**. DMN file: `Promotion_Order_Level_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `evaluationTime < startsAt` | availabilityStatus = "NOT_YET_STARTED" | 1 | 17 | 0 | 0 | non-trivial |
| 2 | `evaluationTime > expiresAt AND expiresAtSet = true` | availabilityStatus = "EXPIRED" | 1 | 20 | 20 | 20 | trivial |
| 3 | `true` | availabilityStatus = "ACTIVE" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `evaluationTime`: non-persisted input (fixed value during validation)
- `startsAt`: `spree_promotions.starts_at`
- `expiresAt`: `spree_promotions.expires_at`
- `expiresAtSet`: `spree_promotions.expires_at` (is set / not set)

### Promotion Tiered Percent Discount Selection

Hit policy: **FIRST**. DMN file: `Volume_and_Tiered_Pricing.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `orderAmount >= 500` | discountPercent = 20 | 1 | 20 | 0 | 0 | non-trivial |
| 2 | `orderAmount >= 200` | discountPercent = 10 | 1 | 20 | 0 | 0 | non-trivial |
| 3 | `true` | discountPercent = "basePercent" | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `orderAmount`: `spree_orders.item_total`

### Promotion Usage Limit Exceeded

Hit policy: **FIRST**. DMN file: `Promotion_Order_Level_Eligibility.dmn`.

| Rule | Condition | Outputs | Obj. | BRIDGE | GM | GS | Status |
|---|---|---|---|---|---|---|---|
| 1 | `usageLimitSet = false` | usageLimitExceeded = false | 1 | 20 | 20 | 20 | trivial |
| 2 | `usageLimitSet = true AND usageLimit <= 0` | usageLimitExceeded = false | 1 | 20 | 20 | 20 | trivial |
| 3 | `usageLimitSet = true AND usageLimit > 0 AND adjustedCreditsCount >= usageLimit` | usageLimitExceeded = true | 1 | 20 | 20 | 20 | trivial |
| 4 | `true` | usageLimitExceeded = false | 1 | 20 | 20 | 20 | trivial |

Inputs:

- `usageLimitSet`: `spree_promotions.usage_limit` (is set / not set)
- `usageLimit`: `spree_promotions.usage_limit`
- `adjustedCreditsCount`: COUNT over `spree_discounts` where `promotion_action_id IN (SELECT id FROM spree_promotion_actions WHERE promotion_id = self) AND 1=1`

### Excluded before the evaluation (9 rules)

Reasons are documented in `validation_oracle/out_of_scope/permanent/README.md` and `validation_oracle/out_of_scope/pending_investigation/README.md`.

| Decision | Rule | Hit policy | List |
|---|---|---|---|
| Price Adjustment Tier Validity Violations | 1 | COLLECT | permanent |
| Price Adjustment Tier Validity Violations | 2 | COLLECT | permanent |
| Price Adjustment Tier Validity Violations | 3 | COLLECT | permanent |
| Price Adjustment Tier Validity Violations | 4 | COLLECT | permanent |
| Price Adjustment Tier Validity Violations | 5 | COLLECT | permanent |
| Promotion Item Total Eligibility | 1 | UNIQUE | pending_investigation |
| Promotion Item Total Eligibility | 2 | UNIQUE | pending_investigation |
| Promotion Item Total Eligibility | 3 | UNIQUE | pending_investigation |
| Promotion Item Total Eligibility | 4 | UNIQUE | pending_investigation |

