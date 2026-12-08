"""Build ACCEPTANCE_TEST_REPORT.md from run/out/results.json (+ the catalogue for rule traceability).

    python acceptance_tests/openmrs/run/build_report.py
"""
import json, os, sys
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(ROOT, 'plan_tools'))
sys.path.insert(0, os.path.join(ROOT, 'plan_checks'))
from cases import CASES, DECISIONS, VERDICTS, SUITES  # noqa: E402
import check_designs  # noqa: E402
import gen_plan  # noqa: E402

STATUSES = ['PASS', 'FAIL', 'BLOCKED', 'UNTESTABLE']
CORE = 'openmrs-core `api/src/main/java/org/openmrs`'

# Analysis of every failed test: category and cause, with the source lines that explain it.
FAIL_ANALYSIS = {
    'PER-04': ('Predicted deviation',
               'OpenMRS refused a birthdate 140 years and 6 months ago with `error.date.nonsensical` on `birthdate`. '
               'The DMN counts whole years (`yearsSinceBirthdate > 140`), so 140 years is still valid; '
               '`validator/PersonValidator.java:206-212` compares the exact date with today minus 140 years, so any date '
               'before that instant is refused. The other boundary tests of the rule (PER-02, PER-05) passed.'),
    'PID-03': ('Front-end auto-correction',
               'Two identifiers, neither marked preferred, were accepted (HTTP 201) and read back with one preferred '
               'identifier. The REST module marks the first identifier preferred when none is '
               '(webservices.rest `PatientResource1_8.java:111-114`, "Mark the first one as preferred if none marked"), '
               'so the core rule (`validator/PatientValidator.java:85-94`, which rejects this state) never sees it. '
               'The rule itself is enforced: PID-04 (no identifier) was rejected with `error.preferredIdentifier`. '
               'Through the REST front end the DMN rejection for two or more identifiers is not observable.'),
    'PID-12': ('Predicted deviation',
               'Adding the same identifier value at a second location, for a location-required type with uniqueness '
               'behaviour UNIQUE, was refused ("already in use by this patient", `DuplicateIdentifierException`). The '
               'DMN accepts it (only LOCATION-unique types are checked per location). '
               '`validator/PatientIdentifierValidator.java:113-127` treats UNIQUE as globally unique, so location does not '
               'matter. PID-11 (LOCATION-unique type, other location) and PID-13 passed.'),
    'CPT-04': ('Rule mined from unreachable code',
               'Voiding the preferred synonym was accepted (HTTP 204); afterwards the fully specified name was the '
               'preferred name. The DMN rejects a voided preferred name (`Concept.error.preferredName.is.voided`). '
               'The check exists in `validator/ConceptValidator.java:146-149`, but the validator iterates '
               '`Concept.getNames(locale)`, which is built from `getNames()` and excludes voided names '
               '(`Concept.java:791-793`, `1032-1046`), so the branch can never run. `ConceptServiceImpl.saveConcept` '
               'then makes the fully specified name preferred (`ensurePreferredNameForLocale`, `api/impl/ConceptServiceImpl.java:191` and `:229`). '
               'CPN.R4 has no other test; CPN.R1 passed in CPT-01.'),
    'ORD-12': ('Outcome agrees, reason differs',
               'Discontinuing order O with a date before O was activated was refused, but with HTTP 500 '
               '`CannotStopInactiveOrderException` ("Cannot stop an order that is already stopped, expired or voided") '
               'instead of `Order.error.dateActivatedAfterDiscontinuedDate`. `api/impl/OrderServiceImpl.java:885-893` '
               'refuses to stop an order that was not active at the discontinue date, so a stop date before the '
               'activation date (the state ODV.R2 checks in `validator/OrderValidator.java:116-119`) cannot be produced '
               'by discontinuing. Setting the stop date is only possible through discontinuation in the REST API; the '
               'global property `order.allowSettingStopDateOnInactiveOrders` would lift the guard but changes default '
               'behaviour and was not tried.'),
}

# The rule each failed test fails on (other rules in its Covers column held in that test: for ORD-12 the
# order was refused, so ODC=false holds; in CPT-04 the non-preferred name stayed valid, CPN.R1).
FAULT = {'PER-04': ['BDV.R3'], 'PID-03': ['PIR.R3'], 'PID-12': ['IUC.R4'], 'CPT-04': ['CPN.R4'], 'ORD-12': ['ODV.R2']}

DEFECTS = """### D1: Orders cannot be saved through `POST /order`, and encounters cannot be read in the default representation

- **Observed:** every `POST /order` for an existing encounter fails with HTTP 500 "JDBC exception executing SQL ... Too many tables; MariaDB can only use 61 tables in a join". In the first execution all 12 ORD tests got this error (11 FAIL, 1 BLOCKED) (`run/out/earlier/results_first_run_ORD_via_POST_order.json`); the final run repeats one valid order as a diagnostic (`diagnostics` in `run/out/results.json`, HTTP {diag_status}). `GET /encounter/{{uuid}}` in the default or full representation fails the same way (HTTP 400) for any encounter, with or without orders; the `ref` representation, custom representations and searches work.
- **Cause:** `validator/OrderValidator.java:85` calls Spring's `ValidationUtils.rejectIfEmpty(errors, "encounter", ...)`, which calls `toString()` on the value; `Encounter.toString()` (`Encounter.java:654`) reads `getOrders().size()`, which loads the encounter's order collection. For that collection Hibernate 7.4.7 builds one SELECT joining 119 tables (the Order, Concept and Patient joined-subclass tables of every eagerly fetched association). MariaDB and MySQL allow at most 61. The REST encounter representations load the same collection.
- **Impact on this run:** the ORD tests send each order inside `POST /encounter` instead (the REST API accepts orders there). That encounter's order collection is still in memory, so the same `OrderValidator` runs without the failing query; saved orders are read back through `GET /order?patient=...`. Under that route 11 of 12 ORD tests passed.
- **Configuration tried:** the runtime property `hibernate.max_fetch_depth=2` (the value Hibernate 5's MySQL dialect used to set) does not change the query; it was removed again, so the runtime properties are as the installer wrote them.
- **Scope:** found on the pinned development snapshot (core 3.0.0-SNAPSHOT `24946d8`, Hibernate 7.4.7) with MariaDB 10.11.20. Not checked against a released OpenMRS version or against PostgreSQL."""

OBSERVATIONS = [
    'Identifier exceptions (`IdentifierNotUniqueException`, `DuplicateIdentifierException`, '
    '`InvalidIdentifierFormatException`, missing location) reach the REST client only as an English message in '
    '`globalErrors`, without a code. The oracle matches the message of the key used at the cited `throw` '
    '(`run/run_all.py`, `EXCEPTION_KEYS`).',
    'A refused discontinuation (ORD-12) is reported as HTTP 500 with a Java stack trace in `error.detail`, not as '
    'a 4xx validation error.',
    'The REST module rejects more than one preferred identifier itself ("Only one preferred identifier allowed", '
    '`PatientResource1_8.java:101-109`), before the core validator.',
    'Design-time observations (auto-corrections that made some states reachable only through sub-resources) are '
    'in `TEST_PLAN.md` section 8; all of them held during the run.',
]


def observed(r):
    if r['status'] in ('BLOCKED', 'UNTESTABLE'):
        return '; '.join(r.get('detail') or [])[:300]
    parts = [f"HTTP {r.get('http')}"]
    real = [c for c in r.get('codes', []) if ' ' not in c]  # globalErrors without a code carry the message
    msgs = [c for c in r.get('codes', []) if ' ' in c]
    codes = sorted(c for c in real if '@' in c) or sorted(real)
    if (codes or msgs) and r.get('http', 0) >= 400:
        if codes:
            parts.append('codes ' + ', '.join(f'`{c}`' for c in codes))
        if msgs:
            parts.append('message ' + ', '.join(f'"{m}"' for m in sorted(msgs)))
    elif r.get('http', 0) >= 400 and r.get('error_text'):
        lines = [l for l in r['error_text'].splitlines() if l and 'webservices.rest.error' not in l
                 and l != 'Invalid Submission']
        parts.append('"' + (lines[0] if lines else r['error_text'].splitlines()[0])[:160] + '"')
    if r.get('reads'):
        parts.append('read-back ' + ', '.join(f'{k} = {v}' for k, v in r['reads'].items()))
    if r['status'] == 'FAIL':
        parts.append('**' + '; '.join(r.get('detail') or []) + '**')
    return '; '.join(parts)


def md(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def main():
    data = json.load(open(os.path.join(HERE, 'out', 'results.json'), encoding='utf-8'))
    res = data['results']
    by_id = {r['id']: r for r in res}
    case = {t['id']: t for t in CASES}
    counts = Counter(r['status'] for r in res)
    sut = data.get('sut', {}).get('systemInfo', {}).get('SystemInfo.title.openmrsInformation', {})
    version = sut.get('SystemInfo.OpenMRSInstallation.openmrsVersion', 'unknown')
    run_date = data['started'][:10]

    # rule outcomes
    tables = check_designs.load_tables()
    rule_tests = defaultdict(list)
    for t in CASES:
        for cv in t['covers']:
            rule_tests[cv.split()[0]].append(t['id'])
    all_rules = []
    for c in DECISIONS:
        if c in VERDICTS:
            continue
        all_rules += [f'{c}.R{i}' for i in range(1, len(tables[DECISIONS[c][0]]['rules']) + 1)]
    verdict_keys = [f'{c}={v}' for c in VERDICTS for v in ('true', 'false')]

    def rule_state(key):
        st = set()
        for t in rule_tests.get(key, []):
            r = by_id[t]
            if r['status'] == 'FAIL' and key not in FAULT.get(t, []):
                continue  # this test fails on another rule (FAULT)
            st.add(r['status'])
        if not st:
            return 'no test'
        if 'FAIL' in st:
            return 'failing test'
        if st == {'PASS'}:
            return 'all passed'
        return 'not fully executed'

    rstate = {k: rule_state(k) for k in all_rules + verdict_keys}
    failing_rules = [k for k in all_rules if rstate[k] == 'failing test']
    failing_only = [k for k in failing_rules if all(by_id[t]['status'] == 'FAIL' for t in rule_tests[k])]
    for t in FAULT:
        assert by_id[t]['status'] == 'FAIL', f'{t} is in FAULT but did not fail'
    for r in res:
        assert r['status'] != 'FAIL' or r['id'] in FAULT, f"{r['id']} failed but has no FAULT entry"

    L = []
    L.append('# OpenMRS acceptance test report\n')
    L.append(f"Run date: {run_date} (run tag `{data['run_tag']}`, {data['started'][11:19]} to {data['finished'][11:19]}). "
             f"System under test: OpenMRS {version} (openmrs-core commit `24946d8`, the commit the C03 DMN rules were "
             f"mined from) with REST Web Services 5.0.0-SNAPSHOT (`4d6d9cc`), run from "
             f"`D:\\thesis_revision\\case_study_3_openmrs\\openmrs_env` at `http://localhost:8081/openmrs`. "
             f"Test basis: `TEST_PLAN.md` / `test_cases.csv` ({len(CASES)} tests tracing all {len(all_rules)} rules of "
             f"the C03 DMN model, plus its {len(VERDICTS)} verdict decisions). Raw results: `run/out/results.json` "
             f"(every REST call: `run/out/requests.jsonl`); test code: `run/`.\n")

    L.append('## Summary\n')
    L.append('| Status | Tests |\n|---|---|')
    for s in STATUSES:
        L.append(f'| {s} | {counts.get(s, 0)} |')
    L.append(f'| Total | {len(res)} |\n')
    executed = counts.get('PASS', 0) + counts.get('FAIL', 0)
    L.append(f"- **Executed: {executed} of {len(res)} tests. Passed: {counts.get('PASS', 0)} of {executed} executed.**")
    n_all_pass = sum(1 for k in all_rules if rstate[k] == 'all passed')
    L.append(f'- DMN rules: every one of the {len(all_rules)} rules has at least one executed test. All tests passed for '
             f'{n_all_pass} rules; {len(failing_rules)} rules have a failing test ({", ".join(failing_rules)}), and for '
             f'{len(failing_only)} of them every test failed ({", ".join(failing_only)}).')
    vp = sum(1 for k in verdict_keys if rstate[k] == 'all passed')
    L.append(f'- Verdict decisions (`count(violations) = 0`): {vp} of {len(verdict_keys)} outcomes (5 decisions, true and '
             f'false) passed in every test that covers them.')
    L.append('- The 5 failures: 2 were predicted from the code during test design (PER-04, PID-12), 1 is a REST-layer '
             'auto-correction that hides the rule (PID-03), 1 is a rule mined from code that can never run (CPT-04), and '
             '1 is refused for a different reason (ORD-12). Details below.')
    L.append('- One OpenMRS defect (D1) blocks `POST /order` and the default encounter representation; the order tests '
             'used the REST API\'s other order route (orders inside `POST /encounter`).\n')
    L.append('| Suite | PASS | FAIL | BLOCKED | UNTESTABLE |\n|---|---|---|---|---|')
    for s in SUITES:
        c = Counter(r['status'] for r in res if r['suite'] == s)
        L.append(f'| {s} | ' + ' | '.join(str(c.get(x, 0)) for x in STATUSES) + ' |')
    L.append('')

    # by thesis status
    status = gen_plan.thesis_status()
    by_ts, failing_by_ts = defaultdict(Counter), defaultdict(list)
    name_of = {c: DECISIONS[c][0] for c in DECISIONS}
    for k in all_rules:
        code, n = k.split('.R')
        ts = status.get((name_of[code], int(n)), 'unknown')
        ts = 'excluded' if ts.startswith('excluded') else ts
        by_ts[ts][rstate[k]] += 1
        if rstate[k] == 'failing test':
            failing_by_ts[ts].append(k)
    L.append('Rules by their status in the BRIDGE evaluation (`BUSINESS_RULES_HANDOFF.md`, C03):\n')
    L.append('| Thesis status | Rules | All tests passed | Failing test | Failing rules |\n|---|---|---|---|---|')
    for ts in ('trivial', 'non-trivial', 'unreached', 'excluded'):
        c = by_ts.get(ts, Counter())
        L.append(f"| {ts} | {sum(c.values())} | {c.get('all passed', 0)} | {c.get('failing test', 0)} | "
                 f"{', '.join(failing_by_ts.get(ts, [])) or '-'} |")
    L.append('')

    L.append('## How the tests were run\n')
    L.append('- **Starting state:** a fresh OpenMRS installation made by its own unattended installer, core installation '
             'data only (no demo data), REST Web Services as the only module. Earlier runs of this suite leave their '
             'fixtures in the database; every run creates new ones (names carry the run tag), so earlier data cannot '
             'change a result.')
    L.append('- **Black box through the front end:** test scripts (Python, standard library, `run/`) call the OpenMRS '
             'REST API (`/openmrs/ws/rest/v1`) as the admin user and read the responses; accepted resources are read '
             'back where the test names a value. No OpenMRS code was changed.')
    L.append('- **Oracle:** a rejection passes when the response carries every DMN reason of the test (as a validator '
             'code on the named field, as that code\'s English message, or, for exception reasons, as the message of '
             'the key used at the cited `throw`) and none of the test\'s *absent* reasons. An acceptance passes on HTTP '
             '2xx plus the listed read-back values.')
    cfg = data.get('configuration_changes') or []
    earlier = any('earlier run' in x for x in cfg)
    L.append('- **Configuration completions:** system settings `concept.true` = 1 and `concept.false` = 2 (the '
             'built-in True and False concepts), set through the REST API by the OBS suite'
             + (' in an earlier run on the same day and already present in this one' if earlier else '') +
             '. The Boolean obs datatype needs them; the core installation data contains the concepts but does not '
             'register them (plan section 3).')
    L.append('- **Order route:** because of defect D1, orders were sent inside `POST /encounter` and read back with '
             '`GET /order?patient=...` (plan section 3).')
    L.append('- **Dates** are computed from the clock at the moment each request is built; boundary tests sit one '
             'day (or one whole value) from the edge, so the few seconds between building and sending a request '
             'cannot move a test across a boundary.\n')

    L.append('## Results\n')
    L.append('| Test | Title | DMN rules | Status | Observed |\n|---|---|---|---|---|')
    for t in CASES:
        r = by_id[t['id']]
        L.append(f"| {t['id']} | {md(t['title'])} | {'; '.join(t['covers'])} | **{r['status']}** | {md(observed(r))} |")
    L.append('')

    L.append('### Failed tests\n')
    for tid in [r['id'] for r in res if r['status'] == 'FAIL']:
        cat, text = FAIL_ANALYSIS.get(tid, ('Not analysed', ''))
        t = case[tid]
        L.append(f"- **{tid}** ({'; '.join(t['covers'])}), *{cat}*. Expected: {t['expected']} {text}")
    L.append('')

    not_run = [r for r in res if r['status'] in ('BLOCKED', 'UNTESTABLE')]
    L.append('## Tests not executed\n')
    if not_run:
        for r in not_run:
            L.append(f"- {r['id']}: {r['status']}: {'; '.join(r.get('detail') or [])[:300]}")
    else:
        L.append('None: every test in the plan was executed.')
    L.append('')

    L.append('## OpenMRS defects found\n')
    diag = (data.get('diagnostics') or {}).get('ORD: valid order through POST /order', {})
    L.append(DEFECTS.format(diag_status=diag.get('http', 'not run')))
    L.append('')
    L.append('## Other observations\n')
    for o in OBSERVATIONS:
        L.append(f'- {o}')
    L.append('')

    L.append('## Limitations\n')
    L.append('- One run on one machine, against one development snapshot of OpenMRS; results are not checked against a '
             'released version.')
    L.append('- The REST API is the front end. The OpenMRS 3 user interface calls the same API, but its own client-side '
             'checks are not tested.')
    L.append('- The order tests use the inline-order route (D1); `POST /order` itself could not be tested.')
    L.append('- ORD-12 was not retried with `order.allowSettingStopDateOnInactiveOrders` enabled, so whether ODV.R2 can '
             'be observed at all in OpenMRS remains open.')
    L.append('- Two DMN cases have no expected result and are not tested (plan section 1: missing birthdate, identifier '
             'type without location behaviour).')
    L.append('')

    with open(os.path.join(ROOT, 'ACCEPTANCE_TEST_REPORT.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(L))
    print('ACCEPTANCE_TEST_REPORT.md written:', dict(counts))


if __name__ == '__main__':
    main()
