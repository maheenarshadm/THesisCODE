"""Generate TEST_PLAN.md and test_cases.csv from cases.py (+ plan_template.md).

    python acceptance_tests/openmrs/plan_tools/gen_plan.py
"""
import csv, json, os, re, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
REPO = os.path.abspath(os.path.join(ROOT, '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'plan_checks'))
from cases import CASES, DECISIONS, VERDICTS, SUITES  # noqa: E402
import check_designs  # noqa: E402

FEAS_TEXT = {
    'API': 'One REST request with the DMN inputs, after the suite fixtures',
    'API-SEQ': 'A sequence of REST requests: the state is built step by step or through a sub-resource, because the main resource repairs or rejects it on create',
    'NR': 'Not reachable from the front end (reason given)',
}
SUITE_INTRO = {
    'PER': ('POST /person.', 'One cause-of-death concept (class Diagnosis).',
            'HTTP status; validator codes on the named field.'),
    'PID': ('POST /patient; API-SEQ tests add an identifier with POST /patient/{uuid}/identifier.',
            'Locations L1, L2; identifier types PLAIN (location not used, unique), FMT (format `[0-9]{4}`), '
            'LOCREQ (location required, unique), NONUNIQ (non-unique), LOCUNIQ (location required, unique per location).',
            'HTTP status; validator code or the message of the cited exception.'),
    'OBS': ('POST /obs for one patient, obs time one hour ago.',
            'Concepts NUM-R (numeric, decimals allowed, absolute 0-200, critical 20/150, normal 50/100), NUM-I (numeric, '
            'no decimals), NUM-N (numeric, no ranges), TXT, COD with answer ANS, BOOL, DATE, DATETIME, TIME, GRP (class ConvSet); '
            'system settings concept.true / concept.false (section 3).',
            'HTTP status; validator codes on the named value field; read-back of value and interpretation (GET /obs/{uuid}?v=full).'),
    'CPT': ('POST /concept; API-SEQ tests change or delete one name with POST / DELETE /concept/{uuid}/name/{uuid}.',
            'None (each test creates its own concept, names carry the run tag).',
            'HTTP status; global validator codes.'),
    'ORD': ('POST /encounter for a new patient carrying one test order (type testorder, action NEW); ORD-12 discontinues an order. '
            '(POST /order fails for every order on this SUT, section 3.)',
            'Encounter type, provider, test concept (class Test); built-in Test Order type and Outpatient care setting.',
            'HTTP status; validator codes on the named field; accepted orders read back with GET /order?patient=....'),
    'PRG': ('POST /programenrollment; API-SEQ tests add a state with POST /programenrollment/{uuid}/state.',
            'Program with one workflow and states S1 (initial) and S2 (terminal).',
            'HTTP status; validator codes on the named field.'),
    'REL': ('POST /relationship between two persons.', 'Two persons; built-in Sibling/Sibling relationship type.',
            'HTTP status; validator codes.'),
    'ENC': ('POST /encounter for a new patient, optionally with a visit of that patient or of another patient.',
            'Encounter type, visit type; each visit runs from 3 days ago 09:00 to yesterday 09:00.',
            'HTTP status; validator codes on the named field.'),
}


def md(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def thesis_status():
    """(decision name, rule no) -> status, from the C03 section of BUSINESS_RULES_HANDOFF.md."""
    path = os.path.join(REPO, 'BUSINESS_RULES_HANDOFF.md')
    text = open(path, encoding='utf-8').read()
    c03 = text.split('## C03 OpenMRS', 1)[1].split('\n## C04', 1)[0]
    status, decision = {}, None
    for line in c03.splitlines():
        if line.startswith('### '):
            decision = line[4:].strip()
            continue
        m = re.match(r'\|\s*(\d+)\s*\|.*\|\s*([a-z -]+)\s*\|\s*$', line)
        if m and decision and not decision.startswith('Excluded'):
            status[(decision, int(m.group(1)))] = m.group(2).strip()
        m = re.match(r'\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*[A-Z]+\s*\|\s*(permanent|pending_investigation)\s*\|', line)
        if m:
            status[(m.group(1), int(m.group(2)))] = 'excluded (' + m.group(3).replace('_', ' ') + ')'
    return status


def main():
    tables = check_designs.load_tables()
    errors, notes, n_rules, n_cov, n_tests = check_designs.check()
    name_to_code = {v[0]: k for k, v in DECISIONS.items()}
    table_codes = [c for c in DECISIONS if c not in VERDICTS]

    # decision table
    rows = ['| Code | Decision | Hit policy | Rules | DMN file |', '|---|---|---|---|---|']
    for c in table_codes:
        name, f = DECISIONS[c]
        t = tables[name]
        rows.append(f"| {c} | {name} | {t['hit']} | {len(t['rules'])} | `{f}` |")
    for c, base in VERDICTS.items():
        name, f = DECISIONS[c]
        rows.append(f"| {c} | {name} | literal: `count({base} reasons) = 0` | - | `{f}` |")
    decision_table = '\n'.join(rows)

    # feasibility
    best = {}
    order = ['API', 'API-SEQ', 'NR']
    for t in CASES:
        rules, _ = check_designs.parse_covers(t['covers'])
        for code, n, _ in rules:
            r = f'{code}.R{n}'
            if r not in best or order.index(t['feas']) < order.index(best[r]):
                best[r] = t['feas']
    frows = ['| Feasibility | Meaning | Rules (best test) | Test cases |', '|---|---|---|---|']
    for f in order:
        frows.append(f"| {f} | {FEAS_TEXT[f]} | {sum(1 for v in best.values() if v == f)} | "
                     f"{sum(1 for t in CASES if t['feas'] == f)} |")
    frows.append(f"| **Total** | | **{len(best)}** | **{len(CASES)}** |")
    feas_table = '\n'.join(frows)

    # test cases per suite
    out = []
    for s, title in SUITES.items():
        act, setup, oracle = SUITE_INTRO[s]
        out.append(f'### {s}: {title}\n')
        out.append(f'**Action:** {act} **Setup:** {setup} **Oracle:** {oracle}\n')
        out.append('| ID | Test | Covers | Arrange | Act | Expected (DMN) | Feas. |')
        out.append('|---|---|---|---|---|---|---|')
        for t in [t for t in CASES if t['suite'] == s]:
            exp = md(t['expected'])
            if t['notes']:
                exp += f" *Note: {md(t['notes'])}*"
            out.append(f"| {t['id']} | {md(t['title'])} | {'; '.join(t['covers'])} | {md(t['arrange'])} | "
                       f"{md(t['act'])} | {exp} | {t['feas']} |")
        out.append('')
    test_cases = '\n'.join(out)

    # traceability
    status = thesis_status()
    by_rule = defaultdict(list)
    for t in CASES:
        for cv in t['covers']:
            key, tech = cv.split()
            by_rule[key].append(f"{t['id']} ({tech})")
    trows = ['| Rule | Decision | Tests (technique) | Best feasibility | Thesis status |', '|---|---|---|---|---|']
    for c in table_codes:
        name = DECISIONS[c][0]
        for i in range(1, len(tables[name]['rules']) + 1):
            key = f'{c}.R{i}'
            trows.append(f"| {key} | {name} | {', '.join(by_rule.get(key, [])) or '**none**'} | {best.get(key, '-')} | "
                         f"{status.get((name, i), 'not in handoff')} |")
    for c in VERDICTS:
        for v in ('true', 'false'):
            key = f'{c}={v}'
            trows.append(f"| {key} | {DECISIONS[c][0]} | {', '.join(by_rule.get(key, [])) or '**none**'} | - | - |")
    traceability = '\n'.join(trows)

    check_result = (f'{n_tests} tests, {n_cov}/{n_rules} rules covered, {len(errors)} errors'
                    + (' (' + '; '.join(errors) + ')' if errors else '') + '.')
    tpl = open(os.path.join(HERE, 'plan_template.md'), encoding='utf-8').read()
    for k, v in dict(N_TABLES=len(table_codes), N_RULES=n_rules, N_VERDICTS=len(VERDICTS),
                     DECISION_TABLE=decision_table, FEAS_TABLE=feas_table, TEST_CASES=test_cases,
                     TRACEABILITY=traceability, CHECK_RESULT=check_result).items():
        tpl = tpl.replace('{{' + k + '}}', str(v))
    assert '{{' not in tpl, re.findall(r'\{\{\w+\}\}', tpl)
    with open(os.path.join(ROOT, 'TEST_PLAN.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(tpl)

    with open(os.path.join(ROOT, 'test_cases.csv'), 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['test_id', 'suite', 'title', 'covers', 'feasibility', 'arrange', 'act', 'expected', 'notes',
                    'dmn_inputs'])
        for t in CASES:
            w.writerow([t['id'], t['suite'], t['title'], '; '.join(t['covers']), t['feas'], t['arrange'], t['act'],
                        t['expected'], t['notes'], json.dumps(t['dmn'])])
    print(f'TEST_PLAN.md and test_cases.csv written: {check_result}')
    if errors:
        sys.exit(1)


if __name__ == '__main__':
    main()
