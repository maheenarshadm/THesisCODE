"""G2: test_cases.csv is well-formed."""
import re

from common import (CSV_COLUMNS, FEASIBILITY, TECHNIQUES, Checker, PLAN_MD, load_cases, parse_covers,
                    parse_vectors, read_text)

c = Checker('catalogue')
fields, rows = load_cases()
c.require(fields == CSV_COLUMNS, f'columns are {fields}, expected {CSV_COLUMNS}')
c.require(len(rows) > 0, 'catalogue is empty')

suites = re.findall(r'^### ([A-Z]{3}): ', read_text(PLAN_MD), re.M)
c.require(len(suites) > 0, 'no suite headings in TEST_PLAN.md')

seen = set()
per_suite = {s: 0 for s in suites}
for r in rows:
    tid = r['test_id']
    c.require(tid not in seen, f'duplicate test id {tid}')
    seen.add(tid)
    c.require(re.fullmatch(r'[A-Z]{3}-\d{2}', tid or ''), f'bad test id {tid!r}')
    c.require(r['suite'] in per_suite, f'{tid}: suite {r["suite"]!r} has no section in TEST_PLAN.md')
    c.require(tid[:3] == r['suite'], f'{tid}: id prefix does not match suite {r["suite"]}')
    per_suite[r['suite']] = per_suite.get(r['suite'], 0) + 1
    c.require(r['feasibility'] in FEASIBILITY, f'{tid}: unknown feasibility {r["feasibility"]!r}')
    for col in ('title', 'covers', 'expected', 'dmn_inputs'):
        c.require(r[col].strip() != '', f'{tid}: empty {col}')
    try:
        for _code, _rule, tech in parse_covers(r['covers']):
            c.require(tech in TECHNIQUES, f'{tid}: unknown technique {tech}')
    except ValueError as e:
        c.require(False, f'{tid}: {e}')
    if r['feasibility'] == 'NR':
        c.require(r['notes'].startswith('Not reachable'), f'{tid}: NR test must explain "Not reachable: ..." in notes')
    else:
        for col in ('arrange', 'act'):
            c.require(r[col].strip() not in ('', '-'), f'{tid}: {col} is empty for a runnable test')
    try:
        vectors = parse_vectors(r['dmn_inputs'])
        c.require(len(vectors) > 0, f'{tid}: no DMN input vectors')
        for v in vectors:
            c.require(isinstance(v, dict) and set(v) == {'decision', 'rule', 'inputs'},
                      f'{tid}: malformed vector {v}')
    except ValueError as e:
        c.require(False, f'{tid}: dmn_inputs is not valid JSON ({e})')

for s, n in per_suite.items():
    c.require(n > 0, f'suite {s} has no tests')

c.finish('catalogue verification passed', f'{len(rows)} tests in {len(per_suite)} suites')
