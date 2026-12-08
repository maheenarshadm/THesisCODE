"""Merge the suite results with the non-executed tests (BLOCKED / UNTESTABLE, with reasons) into out/results.json,
then write ../ACCEPTANCE_TEST_REPORT.md. Every number in the report is computed here from results.json."""
import collections
import json
import os
import re

from common import OUT
from results import plan_rows

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.join(HERE, '..', 'ACCEPTANCE_TEST_REPORT.md')

CATEGORY_DEFECT = ('needs a product (product, order or invoice). jBilling cannot create a product category through its UI on this '
                   'database: the shipped 3.0.1 schema has item_type.internal NOT NULL without a default and the 3.0.1 code never '
                   'sets it. The user chose to report these tests as blocked rather than insert a category with SQL (2026-12-08).')
SQL_REFUSED = ('the precondition needs one row the UI cannot create ({what}); the user chose not to use SQL for it (decision 1, '
               '2026-12-08).')
NR = {'CFG-03': 'Not reachable from the front end: the form always posts a hidden welcome message ("placeholder_text"), and a '
                'request without it is rejected earlier by the API @NotNull check. Recorded as untestable at UI level (decision 6).',
      'PAY-07': 'Not reachable from the front end: no payment plug-in returns "Entered"; it would need a tampered request plus a '
                'router plug-in the form cannot configure. Recorded as untestable at UI level (decision 6).'}


def merge():
    rows = plan_rows()
    executed = {}
    for suite in ('CFG', 'PAY', 'BLK', 'AGE'):
        p = os.path.join(OUT, f'results_{suite}.json')
        for r in json.load(open(p, encoding='utf-8')):
            executed[r['test_id']] = r
    tests = []
    for tid, row in rows.items():
        if tid in executed:
            tests.append(executed[tid])
            continue
        base = {'test_id': tid, 'suite': row['suite'], 'title': row['title'], 'covers': row['covers'], 'expected': row['expected']}
        if tid in NR:
            tests.append({**base, 'status': 'UNTESTABLE', 'reason': NR[tid]})
        elif tid == 'TAX-07':
            tests.append({**base, 'status': 'BLOCKED', 'reason': 'SQL precondition refused: ' + SQL_REFUSED.format(what='a customer without a primary contact')
                          + ' It also needs a product: ' + CATEGORY_DEFECT})
        elif tid == 'CUR-03':
            tests.append({**base, 'status': 'BLOCKED', 'reason': 'SQL precondition refused: ' + SQL_REFUSED.format(what='a currency with no exchange rate at all')
                          + ' It also needs a product: ' + CATEGORY_DEFECT})
        else:
            tests.append({**base, 'status': 'BLOCKED', 'reason': 'Blocked by a jBilling defect: the test ' + CATEGORY_DEFECT})
    res = {'preflight': json.load(open(os.path.join(OUT, 'preflight.json'))),
           'ageing_run': json.load(open(os.path.join(OUT, 'age_run.json'))),
           'tests': tests}
    json.dump(res, open(os.path.join(OUT, 'results.json'), 'w', encoding='utf-8'), indent=1, default=str)
    return res


def rules(covers):
    return [m.group(1) + '.' + m.group(2) for m in re.finditer(r'([A-Z]{3})\.(R\d)', covers)]


def esc(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def write(res):
    T = res['tests']
    c = collections.Counter(t['status'] for t in T)
    ex = [t for t in T if t['status'] in ('PASS', 'FAIL')]
    by_suite = collections.OrderedDict()
    for t in T:
        by_suite.setdefault(t['suite'], collections.Counter())[t['status']] += 1
    all_rules = sorted({r for t in T for r in rules(t['covers'])})
    exec_rules = sorted({r for t in ex for r in rules(t['covers'])})
    pass_rules = sorted({r for t in ex if t['status'] == 'PASS' for r in rules(t['covers'])})
    fail_rules = sorted({r for t in ex if t['status'] == 'FAIL' for r in rules(t['covers'])})
    pre, age = res['preflight'], res['ageing_run']

    L = []
    L.append('# jBilling acceptance test report')
    L.append('')
    L.append(f'Run date: {pre["server_date"]}. System under test: jBilling 3.0.1 at commit 748ed1d (the commit the C02 DMN rules '
             'were mined from), run from `D:\\thesis_revision\\case_study_2_jbilling\\jbilling_env`. Test basis: '
             '`TEST_PLAN.md` / `test_cases.csv` (72 tests tracing all 16 decisions / 53 rules of the C02 DMN model). '
             'Raw results: `run/out/results.json`; test code: `run/`.')
    L.append('')
    L.append('## Summary')
    L.append('')
    L.append('| Status | Tests |')
    L.append('|---|---|')
    for k in ('PASS', 'FAIL', 'BLOCKED', 'UNTESTABLE'):
        L.append(f'| {k} | {c.get(k, 0)} |')
    L.append(f'| Total | {len(T)} |')
    L.append('')
    L.append(f'- **Executed: {len(ex)} of {len(T)} tests. Passed: {c.get("PASS", 0)} of {len(ex)} executed.**')
    L.append(f'- DMN rules exercised by executed tests: {len(exec_rules)} of {len(all_rules)} rules referenced by the plan '
             f'({", ".join(exec_rules)}); all executed tests of {len(pass_rules)} of them passed'
             + (f'; rules with a failing test: {", ".join(fail_rules)}.' if fail_rules else '.'))
    L.append(f'- {c.get("BLOCKED", 0)} tests were not run because they need a product, and jBilling cannot create a product '
             'category through its UI on this database (defect J1 below); 2 of them would also have needed one SQL row, which '
             'the user declined.')
    L.append(f'- {c.get("UNTESTABLE", 0)} tests are not reachable from the front end (as the plan already stated).')
    L.append('')
    L.append('| Suite | PASS | FAIL | BLOCKED | UNTESTABLE |')
    L.append('|---|---|---|---|---|')
    for s, cc in by_suite.items():
        L.append(f'| {s} | {cc.get("PASS", 0)} | {cc.get("FAIL", 0)} | {cc.get("BLOCKED", 0)} | {cc.get("UNTESTABLE", 0)} |')
    L.append('')
    L.append('## How the tests were run')
    L.append('')
    L.append(f'- **Starting state:** jBilling\'s built-in system data only (`load-system-data.ps1`); before the first sign-up the '
             f'database held {pre["companies_before"]} companies and {pre["users_before"]} users. The previous database state '
             '(BRIDGE pilot) was backed up first (`backups\\jbilling_test_after_bridge_pilot_2026-12-08.dump`).')
    L.append('- **Black box through the front end:** test scripts (Python, standard library) drive jBilling\'s web pages over HTTP. '
             'Each form is fetched, all its fields are read with their current values, only the test\'s values are changed, and '
             'the form is posted to its own action URL, as a browser would. Outcomes are read from the pages (message boxes, '
             'detail pages, values read back after re-opening a screen); the database and jBilling\'s log are used only as '
             'supporting evidence.')
    L.append('- **Fresh data per test:** each CFG test signs up its own company (so it starts from the sign-up default); PAY, BLK '
             'and AGE use one company per suite (AGE: two), with a new customer per test.')
    L.append(f'- **Scheduled ageing (decision 5):** ageing has no UI trigger. The ageing plug-in\'s start time was set to '
             f'{age.get("planned_run_at")}, jBilling was restarted at {age.get("restart_at")}, and the suite waited for the run.')
    L.append('- **Decisions taken by the user before the run** (plan section 6): values a widget cannot produce are sent in the '
             'form request (CFG-06, CFG-10); elapsed time for AGE-09/AGE-10 is produced by back-dating the last status change '
             'with SQL; tests needing a SQL-created precondition (TAX-07, CUR-03) are reported BLOCKED; CFG-03 and PAY-07 are '
             'recorded as untestable; product-dependent tests are reported BLOCKED (defect J1). The cancellation-fee rules-file '
             'decision became moot, since the FEE suite needs products.')
    L.append('')
    L.append('## Results of the executed tests')
    L.append('')
    L.append('| Test | Title | DMN rules | Status | Observed |')
    L.append('|---|---|---|---|---|')
    for t in ex:
        L.append(f'| {t["test_id"]} | {esc(t["title"])} | {esc(t["covers"])} | **{t["status"]}** | {esc(t["observed"])[:420]} |')
    L.append('')
    fails = [t for t in ex if t['status'] == 'FAIL']
    if fails:
        L.append('### Failed tests')
        L.append('')
        for t in fails:
            L.append(f'- **{t["test_id"]} {esc(t["title"])}** ({esc(t["covers"])}). Expected: {esc(t["expected"])}')
            for ch in t['checks']:
                if not ch['ok']:
                    L.append(f'  - Failed check: {esc(ch["check"])} (observed: {esc(ch["detail"])[:200]})')
            L.append(f'  - Observed: {esc(t["observed"])[:500]}')
            note = plan_rows()[t['test_id']].get('notes', '')
            if note:
                L.append(f'  - Plan note (written before the run): {esc(note)}')
        L.append('')
    devs = [(t['test_id'], d) for t in ex for d in t.get('deviations_from_plan', [])]
    if devs:
        L.append('### Deviations from the plan in executed tests')
        L.append('')
        for tid, d in devs:
            L.append(f'- {tid}: {esc(d)}')
        L.append('- AGE suite: the plan\'s control for "the scheduled run happened" is AGE-01, which is blocked. A control customer '
                 'that is not a plan test was added to company AGE-A (status "Overdue 2", not in use, so it must be aged); '
                 'AGE-07 counts only if that control was aged. In AGE-D, AGE-09 and AGE-10 cite their own log lines.')
        L.append('- AGE suite: each company\'s billing-process plug-in was given a start time in 2099 through Configuration > '
                 'Plug-ins. Sign-up creates it without its required parameter, which otherwise aborts scheduling for the company '
                 '(defect J2); without this workaround no ageing run happens.')
        L.append('')
    L.append('## Tests not executed')
    L.append('')
    L.append('| Test | Title | DMN rules | Status | Reason |')
    L.append('|---|---|---|---|---|')
    short = {'CAT': 'needs a product; category cannot be created in the UI (J1)'}
    for t in T:
        if t['status'] in ('PASS', 'FAIL'):
            continue
        reason = t['reason']
        if reason.startswith('Blocked by a jBilling defect'):
            reason = short['CAT']
        elif reason.startswith('SQL precondition refused'):
            reason = 'needs a SQL-created row (declined by the user, decision 1); also needs a product (J1)'
        L.append(f'| {t["test_id"]} | {esc(t["title"])} | {esc(t["covers"])} | {t["status"]} | {esc(reason)} |')
    L.append('')
    L.append('## jBilling defects relevant to this run')
    L.append('')
    L.append('- **J1. Product categories cannot be created through the UI** on the shipped 3.0.1 schema: `item_type.internal` is '
             'NOT NULL without a default, and the 3.0.1 code never sets it. Every product needs a category, so no product, order '
             f'or invoice can be created through the front end. This blocks {c.get("BLOCKED", 0)} of the {len(T)} tests.')
    L.append('- **J2. Companies created by sign-up never run scheduled ageing or billing:** sign-up creates the billing-process '
             'plug-in without its required parameter, and the resulting start-up failure aborts scheduling for that company. '
             'Worked around through Configuration > Plug-ins (see deviations).')
    L.append('')
    L.append('## Limitations')
    L.append('')
    L.append(f'- Only {len(ex)} of {len(T)} tests could be executed; the blocked suites (AST, ORD, INV, FEE, PRO, TAX, CUR and most '
             'of AGE) are untested, so their DMN rules have no application-level result in this run.')
    L.append('- AGE-09 and AGE-10 rely on a SQL back-date of the customer\'s last status change instead of real elapsed time '
             '(decision 4); CFG-06 and CFG-10 send a value the widget blocks.')
    L.append('- One run on one day; each test was executed once.')
    L.append('')
    with open(REPORT, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(L))
    print('report written:', REPORT)
    print(dict(c), f'executed {len(ex)}', f'rules exec {len(exec_rules)}/{len(all_rules)}')


if __name__ == '__main__':
    write(merge())
