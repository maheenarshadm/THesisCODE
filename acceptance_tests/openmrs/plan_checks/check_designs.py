"""Design check for the OpenMRS acceptance tests.

Reads the C03 DMN tables straight from openmrs_dmn/dmn/*.dmn, evaluates every test's DMN input
values (cases.py, field `dmn`) with the table's hit policy, and checks that:
  1. each test selects exactly the rules listed in its Covers column (verdict decisions: the
     count(violations) = 0 result equals the listed true/false);
  2. the technique tags mean what TEST_PLAN.md section 2 says (HP, CO, BV);
  3. every one of the 79 rules is covered by at least one test;
  4. ids are unique and feasibility classes are known.
The corrected readings of section 1 are applied explicitly; for the tests they affect, the check
also shows what the table as written would select.

Run:  python acceptance_tests/openmrs/plan_checks/check_designs.py
"""
import os, re, sys, glob
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'plan_tools'))
from cases import CASES, DECISIONS, VERDICTS  # noqa: E402

FEAS = {"API", "API-SEQ", "NR"}
TECHS = {"RC", "BV", "HP", "CO", "DRD"}


def load_tables():
    tables = {}
    for f in sorted(glob.glob(os.path.join(REPO, 'openmrs_dmn', 'dmn', '*.dmn'))):
        root = ET.parse(f).getroot()
        ns = root.tag.split('}')[0].strip('{')
        q = lambda t: '{%s}%s' % (ns, t)
        for d in root.iter(q('decision')):
            dt = d.find(q('decisionTable'))
            if dt is None:
                continue
            inputs = [i.find(q('inputExpression')).findtext(q('text')).strip() for i in dt.findall(q('input'))]
            rules = [[(e.findtext(q('text')) or '').strip() for e in r.findall(q('inputEntry'))]
                     for r in dt.findall(q('rule'))]
            tables[d.get('name')] = dict(hit=dt.get('hitPolicy', 'UNIQUE'), inputs=inputs, rules=rules,
                                         file=os.path.basename(f))
    return tables


def _val(tok, env):
    tok = tok.strip()
    if tok == 'true':
        return True
    if tok == 'false':
        return False
    if tok.startswith('"'):
        return tok.strip('"')
    if re.fullmatch(r'-?\d+(\.\d+)?', tok):
        return float(tok)
    return env.get(tok)  # a variable name (another input of the same table)


def entry_matches(entry, x, env, witness):
    """FEEL unary test, the subset used by the C03 tables. Returns True/False/None (null)."""
    if entry in ('-', ''):
        return True
    m = re.fullmatch(r'(<=|>=|<|>|!=)\s*(.+)', entry)
    if m:
        op, rhs = m.group(1), _val(m.group(2), env)
        if op == '!=':
            if isinstance(rhs, str) and isinstance(x, str) and rhs != x:
                witness.append(('cat', entry))
            return not (x == rhs)  # FEEL: x != null is true unless x is null too
        if x is None or rhs is None:
            return None
        if abs(float(x) - float(rhs)) <= 1:
            witness.append(('edge', entry, x, rhs))
        return {'<': x < rhs, '<=': x <= rhs, '>': x > rhs, '>=': x >= rhs}[op]
    if ',' in entry:  # list of string literals
        opts = [_val(t, env) for t in entry.split(',')]
        if x in opts and opts.index(x) > 0:
            witness.append(('cat', entry))
        return x in opts
    return x == _val(entry, env)


def corrected(code, rule_no, env):
    """Corrected readings (TEST_PLAN.md section 1). Returns False when the guard removes the rule."""
    if code == 'EDV' and rule_no == 1:
        return env.get('visitSet') is True
    if code == 'ODV' and rule_no in (2, 3, 4):
        return env.get('dateActivated') is not None and env['dateActivated'] <= env['evaluationTime']
    return True


def evaluate(tables, code, env, apply_corrections=True):
    name = DECISIONS[code][0]
    t = tables[name]
    var_of = t['inputs']
    hits, witness, defaults = [], [], []
    for n, entries in enumerate(t['rules'], 1):
        ok = True
        for var, e in zip(var_of, entries):
            r = entry_matches(e, env.get(var), env, witness)
            if r is not True:
                ok = False
                break
        if ok and apply_corrections and not corrected(code, n, env):
            ok = False
        if ok:
            hits.append(n)
        if all(e in ('-', '') for e in entries):
            defaults.append(n)
    hp = t['hit']
    if hp == 'FIRST':
        sel = hits[:1]
    elif hp == 'UNIQUE':
        if len(hits) > 1:
            raise ValueError(f'{code}: UNIQUE table matched rules {hits} for {env}')
        sel = hits
    else:  # COLLECT
        sel = hits
    return dict(selected=sel, hits=hits, witness=witness, defaults=defaults, hit=hp)


def parse_covers(covers):
    rules, verdicts = [], []
    for c in covers:
        m = re.fullmatch(r'([A-Z]{3})\.R(\d+) ([A-Z]+)', c)
        if m:
            rules.append((m.group(1), int(m.group(2)), m.group(3)))
            continue
        m = re.fullmatch(r'([A-Z]{3})=(true|false) ([A-Z]+)', c)
        if m:
            verdicts.append((m.group(1), m.group(2) == 'true', m.group(3)))
            continue
        raise ValueError(f'bad covers item {c!r}')
    return rules, verdicts


def check():
    tables = load_tables()
    errors, notes = [], []
    seen_ids = set()
    covered = set()
    for case in CASES:
        tid = case['id']
        if tid in seen_ids:
            errors.append(f'{tid}: duplicate id')
        seen_ids.add(tid)
        if case['feas'] not in FEAS:
            errors.append(f'{tid}: unknown feasibility {case["feas"]}')
        rules, verdicts = parse_covers(case['covers'])
        for _, _, tech in rules + verdicts:
            if tech not in TECHS:
                errors.append(f'{tid}: unknown technique {tech}')
        selected = set()
        per_entry = []
        collect_results = {}
        for ent in case['dmn']:
            code, env = ent['d'], ent['in']
            res = evaluate(tables, code, env)
            raw = evaluate(tables, code, env, apply_corrections=False)
            if raw['selected'] != res['selected']:
                notes.append(f'{tid}: {code} as written selects {raw["selected"]}, corrected reading {res["selected"]}')
            per_entry.append((code, env, res))
            for n in res['selected']:
                selected.add((code, n))
            if res['hit'] == 'COLLECT':
                collect_results.setdefault(code, []).append(res['selected'])
        claimed = {(c, n) for c, n, _ in rules}
        if claimed != selected:
            errors.append(f'{tid}: covers {sorted(claimed)} but inputs select {sorted(selected)}')
        covered |= selected
        # verdicts
        for vcode, vval, tech in verdicts:
            src = VERDICTS[vcode]
            if src not in collect_results:
                errors.append(f'{tid}: verdict {vcode} without {src} inputs')
                continue
            actual = all(len(s) == 0 for s in collect_results[src])
            if actual != vval:
                errors.append(f'{tid}: {vcode}={vval} claimed, inputs give {actual}')
        # COLLECT decisions used without a verdict claim must still be consistent: covered rules listed
        for code in collect_results:
            v = [k for k, s in VERDICTS.items() if s == code][0]
            if not any(vc == v for vc, _, _ in verdicts) and any(collect_results[code]):
                pass  # violation rules are listed in covers; verdict optional
        # technique semantics
        for code, n, tech in rules:
            ents = [r for c, _, r in per_entry if c == code and n in r['selected']]
            if not ents:
                continue
            r = ents[0]
            if tech == 'HP':
                non_default = [h for h in r['hits'] if h not in r['defaults']]
                if r['hit'] != 'FIRST' or len(non_default) < 2 or r['selected'][0] != n:
                    errors.append(f'{tid}: {code}.R{n} HP but hits {r["hits"]} ({r["hit"]})')
            elif tech == 'CO':
                if r['hit'] != 'COLLECT' or len(r['selected']) < 2:
                    errors.append(f'{tid}: {code}.R{n} CO but COLLECT result {r["selected"]}')
            elif tech == 'BV':
                if not any(w for c, _, rr in per_entry if c == code for w in rr['witness']):
                    errors.append(f'{tid}: {code}.R{n} BV but no comparison sits on an edge')
        for vcode, vval, tech in verdicts:
            if tech == 'BV':
                src = VERDICTS[vcode]
                if not any(w for c, _, rr in per_entry if c == src for w in rr['witness'] if w[0] == 'edge'):
                    errors.append(f'{tid}: {vcode} BV but no comparison sits on an edge')
    # coverage of all rules
    all_rules = set()
    for code, (name, _) in DECISIONS.items():
        if name in tables:
            for n in range(1, len(tables[name]['rules']) + 1):
                all_rules.add((code, n))
    missing = sorted(all_rules - covered)
    if missing:
        errors.append(f'rules covered by no test: {missing}')
    verdict_codes = {v for c in CASES for v, _, _ in parse_covers(c['covers'])[1]}
    for vcode in VERDICTS:
        vals = {val for c in CASES for v, val, _ in parse_covers(c['covers'])[1] if v == vcode}
        if vals != {True, False}:
            errors.append(f'verdict {vcode} not tested both ways (has {vals})')
    return errors, notes, len(all_rules), len(covered & all_rules), len(CASES)


if __name__ == '__main__':
    errs, notes, n_rules, n_cov, n_cases = check()
    for n in notes:
        print('note:', n)
    for e in errs:
        print('ERROR:', e)
    print(f'{n_cases} tests, {n_cov}/{n_rules} rules covered, {len(errs)} errors')
    sys.exit(1 if errs else 0)
