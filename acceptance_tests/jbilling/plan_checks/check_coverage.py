"""G1: every rule parsed from the DMN files has at least one test; every catalogue reference exists in the DMN."""
from common import Checker, load_cases, load_dmn, parse_covers, plan_decision_codes

c = Checker('coverage')
dmn = load_dmn()
codes = plan_decision_codes()
_, rows = load_cases()

c.require(len(dmn) > 0, 'no decisions parsed from the DMN files')
c.require(len(codes) > 0, 'no decision table found in TEST_PLAN.md')

# the plan's code table must name exactly the DMN decisions, with the DMN's rule counts and hit policies
by_name = {v['name']: k for k, v in codes.items()}
for name, d in dmn.items():
    code = by_name.get(name)
    if not c.require(code is not None, f'DMN decision "{name}" has no code in the plan'):
        continue
    c.require(codes[code]['rules'] == len(d['rules']),
              f'{code}: plan says {codes[code]["rules"]} rules, DMN has {len(d["rules"])}')
    c.require(codes[code]['hit_policy'] == d['hit_policy'],
              f'{code}: plan says {codes[code]["hit_policy"]}, DMN says {d["hit_policy"]}')
    c.require(codes[code]['file'] == d['file'], f'{code}: plan says file {codes[code]["file"]}, DMN file is {d["file"]}')
for code, v in codes.items():
    c.require(v['name'] in dmn, f'plan code {code} names "{v["name"]}", which is not in the DMN files')

# every DMN rule covered, every reference valid
covered = {}
for r in rows:
    try:
        refs = parse_covers(r['covers'])
    except ValueError as e:
        c.require(False, f'{r["test_id"]}: {e}')
        continue
    for code, rule, _tech in refs:
        if not c.require(code in codes, f'{r["test_id"]}: unknown decision code {code}'):
            continue
        name = codes[code]['name']
        n = len(dmn[name]['rules']) if name in dmn else 0
        c.require(1 <= rule <= n, f'{r["test_id"]}: {code}.R{rule} does not exist (decision has {n} rules)')
        covered.setdefault((code, rule), []).append(r['test_id'])

total = 0
for name, d in dmn.items():
    code = by_name.get(name)
    for rule in range(1, len(d['rules']) + 1):
        total += 1
        c.require((code, rule) in covered, f'{code}.R{rule} ({name}) has no test')

c.finish('coverage verification passed',
         f'{len(dmn)} decisions, {total} rules parsed from {len(set(d["file"] for d in dmn.values()))} DMN files; '
         f'{sum(1 for k in covered)} rules covered by {len(rows)} tests')
