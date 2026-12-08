"""Design check for the Spree acceptance tests.

For every test case, evaluates the DMN input values it produces (column
dmn_inputs) against the decision tables read straight from the .dmn files,
applies the hit policy, and confirms the test selects exactly the rules its
Covers column claims. Also checks the tag definitions:
  HP  - at least two non-default rows match and the tagged row is the first;
  BV  - moving one numeric input by one unit (0.01 money/percent, 1 for counts
        and quantities, 3 minutes for times) changes the selected rows.
Finally reports rule coverage and the best feasibility class per rule.

Independent of generator/ and validation_oracle/ (its own tiny FEEL subset).
Usage: python check_designs.py
"""
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'run'))
import cases  # noqa: E402

DMN_DIR = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'spree_dmn', 'dmn'))
FEAS_ORDER = ['API', 'API-T', 'NR']
EPS = {'itemTotal': Decimal('0.01'), 'orderAmount': Decimal('0.01'), 'percentage': Decimal('0.01'),
       'purchaseQuantity': 1, 'adjustedCreditsCount': 1, 'usageLimit': 1, 'minQuantity': 1,
       'siblingTierCount': 1, 'priorCompletedOrderCount': 1, 'priorPromotionUsageCount': 1,
       'matchingCustomerGroupCount': 1, 'evaluationTime': 3}


def load_tables():
    tables = {}
    for fn in os.listdir(DMN_DIR):
        root = ET.parse(os.path.join(DMN_DIR, fn)).getroot()
        ns = {'d': root.tag.split('}')[0][1:]}
        for dec in root.findall('d:decision', ns):
            dt = dec.find('d:decisionTable', ns)
            if dt is None:
                continue
            ins = [i.find('d:inputExpression/d:text', ns).text.strip() for i in dt.findall('d:input', ns)]
            rules = [[e.find('d:text', ns).text.strip() for e in r.findall('d:inputEntry', ns)]
                     for r in dt.findall('d:rule', ns)]
            outs = [r.find('d:outputEntry/d:text', ns).text.strip() for r in dt.findall('d:rule', ns)]
            tables[dec.get('name')] = {'hit': dt.get('hitPolicy', 'UNIQUE'), 'inputs': ins, 'rules': rules,
                                       'outputs': outs}
    return tables


def num(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    return v


def term(t, env):
    t = t.strip()
    if t in ('true', 'false'):
        return t == 'true'
    if t.startswith('"'):
        return t.strip('"')
    if re.fullmatch(r'-?\d+(\.\d+)?', t):
        return Decimal(t)
    return num(env.get(t))


def unary(entry, value, env):
    """FEEL unary test subset used by the Spree tables. None = null (no match)."""
    e = entry.strip()
    if e == '-':
        return True
    if e.startswith('not(') and e.endswith(')'):
        r = unary(e[4:-1], value, env)
        return None if r is None else not r
    m = re.fullmatch(r'\[(.+)\.\.(.+)\]', e)
    if m:
        lo, hi = term(m.group(1), env), term(m.group(2), env)
        if value is None or lo is None or hi is None:
            return None
        return lo <= value <= hi
    m = re.fullmatch(r'(<=|>=|<|>)\s*(.+)', e)
    if m:
        rhs = term(m.group(2), env)
        if value is None or rhs is None or isinstance(value, bool):
            return None
        return {'<': value < rhs, '<=': value <= rhs, '>': value > rhs, '>=': value >= rhs}[m.group(1)]
    rhs = term(e, env)
    if value is None or rhs is None:
        return None
    return value == rhs


def literals(code, env):
    env = dict(env)
    if code == 'ITE':
        amin = num(env['amountMin'])
        env['effectiveMinThreshold'] = amin if env.get('operatorMin') == 'gte' else amin + Decimal('0.01')
        amax = num(env.get('amountMax'))
        env['effectiveMaxThreshold'] = (None if amax is None else
                                        amax if env.get('operatorMax') == 'lte' else amax - Decimal('0.01'))
    return env


def evaluate(table, code, env):
    env = literals(code, {k: num(v) for k, v in env.items()})
    matches = []
    for idx, row in enumerate(table['rules'], 1):
        if all(unary(entry, env.get(name), env) is True for entry, name in zip(row, table['inputs'])):
            matches.append(idx)
    hit = table['hit']
    if hit == 'FIRST':
        return matches, matches[:1]
    if hit == 'UNIQUE':
        return matches, matches if len(matches) == 1 else ['UNIQUE-VIOLATION'] + matches
    return matches, matches  # COLLECT


_TABLES = None


def decide(code, inputs):
    """DMN output(s) of decision `code` for `inputs`, read from the .dmn file:
    one value for FIRST/UNIQUE, a list for COLLECT. Identifiers resolve to inputs."""
    global _TABLES
    if _TABLES is None:
        _TABLES = load_tables()
    table = _TABLES[cases.DECISIONS[code][0]]
    _, selected = evaluate(table, code, inputs)
    vals = [term(table['outputs'][i - 1], {k: num(v) for k, v in inputs.items()}) for i in selected
            if isinstance(i, int)]
    return vals if table['hit'] == 'COLLECT' else (vals[0] if vals else None), selected


def is_default(table, idx):
    return all(e == '-' for e in table['rules'][idx - 1])


def parse_covers(covers):
    tags = defaultdict(lambda: defaultdict(set))  # code -> rule -> {tags}
    for part in covers.split(';'):
        m = re.fullmatch(r'\s*([A-Z]{3})\.R(\d+)\s+(RC|BV|HP)\s*', part)
        if m:
            tags[m.group(1)][int(m.group(2))].add(m.group(3))
    return tags


def main():
    tables = load_tables()
    problems = []
    best = {}  # (code, rule) -> best feasibility
    for c in cases.CASES:
        tags = parse_covers(c['covers'])
        for item in c['dmn_inputs']:
            code = item['decision']
            name = cases.DECISIONS[code][0]
            table = tables[name]
            if code == 'CGE':
                li = item['literal_inputs']
                cnt = len(set(li['customerGroupIds']) & set(li['promotionTargetGroupIds']))
                if cnt != item['inputs']['matchingCustomerGroupCount']:
                    problems.append(f"{c['test_id']}: CGM literal gives {cnt}, inputs say "
                                    f"{item['inputs']['matchingCustomerGroupCount']}")
            matches, selected = evaluate(table, code, item['inputs'])
            claimed = set(tags.get(code, {}).keys())
            if set(selected) != claimed:
                problems.append(f"{c['test_id']}: {code} selects {selected} (matches {matches}), covers claims "
                                f"{sorted(claimed)}")
                continue
            for rule, tset in tags.get(code, {}).items():
                key = (code, rule)
                if key not in best or FEAS_ORDER.index(c['feasibility']) < FEAS_ORDER.index(best[key]):
                    best[key] = c['feasibility']
                if 'HP' in tset:
                    nondefault = [m for m in matches if not is_default(table, m)]
                    if len(nondefault) < 2 or matches[0] != rule:
                        problems.append(f"{c['test_id']}: HP on {code}.R{rule} but matching rows {matches}")
                if 'BV' in tset:
                    changed = False
                    for var, step in EPS.items():
                        v = item['inputs'].get(var)
                        if v is None or isinstance(v, bool):
                            continue
                        for d in (step, -step):
                            env2 = dict(item['inputs'])
                            env2[var] = num(v) + d
                            if evaluate(table, code, env2)[1] != selected:
                                changed = True
                    if not changed:
                        problems.append(f"{c['test_id']}: BV on {code}.R{rule} but no one-unit move changes the result")
        # tests that claim no row (validity boundary partners) must select none
        if not tags and any(i['decision'] == 'TVV' for i in c['dmn_inputs']):
            pass
    # coverage
    total = sum(v[2] for v in cases.DECISIONS.values())
    print(f'{len(cases.CASES)} test cases, {total} DMN rule rows in {len(cases.DECISIONS)} decision tables '
          f'(+{len(cases.LITERALS)} literal decisions)')
    missing = [f'{code}.R{r}' for code, v in cases.DECISIONS.items() for r in range(1, v[2] + 1)
               if (code, r) not in best]
    by_feas = defaultdict(int)
    for k, f in best.items():
        by_feas[f] += 1
    tests_feas = defaultdict(int)
    for c in cases.CASES:
        tests_feas[c['feasibility']] += 1
    print('Rules by best feasibility:', dict(by_feas), ' tests by feasibility:', dict(tests_feas))
    lit_cov = {code for code in cases.LITERALS if any(code in [p.strip() for p in c['covers'].split(';')]
                                                      for c in cases.CASES)}
    print('Literal decisions exercised:', sorted(lit_cov))
    if missing:
        problems.append('rules with no test: ' + ', '.join(missing))
    for p in problems:
        print('PROBLEM', p)
    print('design check:', 'OK' if not problems else f'{len(problems)} problem(s)')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
