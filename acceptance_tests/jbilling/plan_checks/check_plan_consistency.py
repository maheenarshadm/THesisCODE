"""G3: TEST_PLAN.md agrees with test_cases.csv; its traceability and summary figures are recomputed here."""
import collections
import re

from common import FEASIBILITY, PLAN_MD, Checker, load_cases, parse_covers, plan_decision_codes, read_text

REQUIRED_HEADINGS = [
    '## 1. Scope and test basis', '### Test basis issues', '## 2. Approach',
    '## 3. Starting state, test data and common fixtures', '### Where the test data comes from',
    '## 4. Test cases', '## 5. Traceability: every DMN rule to its tests', '## 6. Decisions needed before automation',
    '## 7. Predicted deviations and risks', '## 9. Entry and exit criteria, and how this plan is verified',
]

c = Checker('plan consistency')
md = read_text(PLAN_MD)
lines = md.splitlines()
_, rows = load_cases()
cases = {r['test_id']: r for r in rows}


def cells(line):
    inner = line.strip()[1:-1].replace('\\|', '\x00')
    return [p.strip().replace('\x00', '|') for p in inner.split(' | ')]


for h in REQUIRED_HEADINGS:
    c.require(h in lines, f'missing section heading: {h}')

# test tables: same ids, titles, covers, feasibility as the CSV
md_tests = {}
for line in lines:
    if re.match(r'^\| [A-Z]{3}-\d{2} \|', line):
        cl = cells(line)
        if c.require(len(cl) == 7, f'test row has {len(cl)} cells: {line[:60]}'):
            c.require(cl[0] not in md_tests, f'{cl[0]} appears twice in TEST_PLAN.md')
            md_tests[cl[0]] = cl
c.require(set(md_tests) == set(cases),
          f'ids differ: only in plan {sorted(set(md_tests) - set(cases))}, only in CSV {sorted(set(cases) - set(md_tests))}')
for tid, cl in md_tests.items():
    r = cases.get(tid)
    if r is None:
        continue
    c.require(cl[1] == r['title'], f'{tid}: title differs')
    c.require(cl[2] == r['covers'], f'{tid}: covers differ')
    c.require(cl[6] == r['feasibility'], f'{tid}: feasibility differs')
    c.require(cl[3] == r['arrange'] and cl[4] == r['act'], f'{tid}: arrange/act differ')
    c.require(cl[5].startswith(r['expected']), f'{tid}: expected differs')

# traceability recomputed from the CSV
codes = plan_decision_codes()
refs = collections.OrderedDict()
for code, d in codes.items():
    for n in range(1, d['rules'] + 1):
        refs[f'{code}.R{n}'] = []
for r in rows:
    for code, n, tech in parse_covers(r['covers']):
        refs.setdefault(f'{code}.R{n}', []).append((r['test_id'], tech, r['feasibility']))


def best(entries):
    return min((e[2] for e in entries), key=FEASIBILITY.index) if entries else None


md_trace = {}
for line in lines:
    if re.match(r'^\| [A-Z]{3}\.R\d+ \|', line):
        cl = cells(line)
        md_trace[cl[0]] = cl
c.require(set(md_trace) == set(refs), f'traceability rows differ: {sorted(set(md_trace) ^ set(refs))}')
for ref, entries in refs.items():
    cl = md_trace.get(ref)
    if cl is None:
        continue
    expect_tests = ', '.join(f'{t} ({tech})' for t, tech, _ in entries)
    c.require(cl[2] == expect_tests, f'{ref}: traceability lists "{cl[2]}", CSV gives "{expect_tests}"')
    c.require(cl[3] == best(entries), f'{ref}: best feasibility "{cl[3]}", recomputed "{best(entries)}"')

# summary table recomputed
by_best = collections.Counter(best(v) for v in refs.values())
by_test = collections.Counter(r['feasibility'] for r in rows)
for line in lines:
    m = re.match(r'^\| (UI|UI-R|UI-T|UI-X|UI-F|UI-S|NR) \| [^|]+ \| (\d+) \| (\d+) \|$', line)
    if m:
        k = m.group(1)
        c.require(int(m.group(2)) == by_best.get(k, 0), f'summary {k}: rules {m.group(2)}, recomputed {by_best.get(k, 0)}')
        c.require(int(m.group(3)) == by_test.get(k, 0), f'summary {k}: tests {m.group(3)}, recomputed {by_test.get(k, 0)}')
m = re.search(r'^\| \*\*Total\*\* \| \| \*\*(\d+)\*\* \| \*\*(\d+)\*\* \|$', md, re.M)
if c.require(m, 'summary total row missing'):
    c.require(int(m.group(1)) == len(refs), f'total rules {m.group(1)}, recomputed {len(refs)}')
    c.require(int(m.group(2)) == len(rows), f'total tests {m.group(2)}, recomputed {len(rows)}')
m = re.search(r'(\d+) of the (\d+) rules \(UI \+ UI-R\)', md)
if c.require(m, 'UI-only sentence missing'):
    c.require(int(m.group(1)) == by_best.get('UI', 0) + by_best.get('UI-R', 0), 'UI-only rule count is wrong')
    c.require(int(m.group(2)) == len(refs), 'rule total in UI-only sentence is wrong')

# every test id named in sections 6 and 7 exists
tail = md[md.index('## 6. Decisions needed'):] if '## 6. Decisions needed' in md else ''
for tid in set(re.findall(r'\b([A-Z]{3}-\d{2})\b', tail)):
    c.require(tid in cases, f'sections 6-9 mention unknown test {tid}')

c.finish('plan consistency verification passed',
         f'{len(md_tests)} test rows, {len(md_trace)} traceability rows and the summary table match the CSV')
