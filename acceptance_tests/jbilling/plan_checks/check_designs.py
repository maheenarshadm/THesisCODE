"""G4: each test's DMN inputs, evaluated against the DMN tables, select exactly the rules it claims.

Also checks that BV tests sit on a boundary and HP tests really exercise FIRST precedence.
"""
import copy

from common import Checker, is_catch_all, load_cases, load_dmn, matching_rules, parse_covers, parse_vectors, plan_decision_codes

# Documented test-basis correction (TEST_PLAN.md, "Test basis issues"): in Order Period Already
# Invoiced, rules 3 and 4 put the date comparison in the nextBillableDay column; the cited Java
# compares candidateDate with nextBillableDay. Move the entry to the candidateDate column.
CORRECTIONS = {('Order Period Already Invoiced', 3): ('nextBillableDay', 'candidateDate'),
               ('Order Period Already Invoiced', 4): ('nextBillableDay', 'candidateDate')}

c = Checker('designs')
raw = load_dmn()
codes = plan_decision_codes()
_, rows = load_cases()

dmn = copy.deepcopy(raw)
for (name, rule), (src, dst) in CORRECTIONS.items():
    d = dmn[name]
    i_src, i_dst = d['inputs'].index(src), d['inputs'].index(dst)
    entries = d['rules'][rule - 1]
    still_wrong = 'nextBillableDay' in entries[i_src] and entries[i_dst] in ('-', '')
    c.require(still_wrong, f'correction for {name} R{rule} no longer matches the DMN file; review it')
    if still_wrong:
        entries[i_dst], entries[i_src] = entries[i_src], '-'


def table(code, corrected=True):
    return (dmn if corrected else raw)[codes[code]['name']]


def select(code, values, corrected=True):
    d = table(code, corrected)
    hits = matching_rules(d, values)
    if d['hit_policy'] == 'UNIQUE':
        return (hits[0] if len(hits) == 1 else None), hits
    return (hits[0] if hits else None), hits


# ---- controls: the evaluator must get known answers right before it judges the catalogue ----
controls = [
    ('IOC', {'dueDatePlusGrace': -1}, 1), ('IOC', {'dueDatePlusGrace': 0}, 2),
    ('IAR', {'expiryDate': 0}, 1), ('IAR', {'expiryDate': 1}, 2),
    ('AOA', {'newStatusIsDeleted': False, 'oldStatusCanLogin': True, 'newStatusCanLogin': False}, 2),
    ('PBA', {'resultCode': 4, 'paymentAmount': 100}, 1), ('PBA', {'resultCode': 3, 'paymentAmount': 100}, 2),
    ('BFE', {'blacklistPluginId': 0}, 1), ('BFE', {'blacklistPluginId': 7}, 2),
    ('CFE', {'eventType': 'NEW_QUANTITY', 'newActiveUntilProvided': None, 'oldActiveUntilProvided': None,
             'newActiveUntil': None, 'oldActiveUntil': None, 'newQuantity': 3, 'oldQuantity': 2}, 5),
    ('DPR', {'daysInCycle': 30, 'daysInPeriod': 30, 'fullPrice': 30}, 2),
]
for code, values, want in controls:
    got, _ = select(code, values)
    c.require(got == want, f'evaluator control failed: {code} {values} gave R{got}, expected R{want}')
_, aoa_hits = select('AOA', {'newStatusIsDeleted': False, 'oldStatusCanLogin': True, 'newStatusCanLogin': False})
c.require(aoa_hits == [2, 4], f'evaluator control failed: AOA overlap gave {aoa_hits}, expected [2, 4]')
# the uncorrected OPI table must pick the wrong rule, proving the correction is load-bearing
opi = {'candidateDateProvided': True, 'nextBillableDayProvided': True, 'candidateDate': -1, 'nextBillableDay': 0}
c.require(select('OPI', opi, corrected=False)[0] == 3 and select('OPI', opi)[0] == 4,
          'OPI correction control failed: raw table should select R3 and corrected table R4 for candidate < next billable day')


def numeric_neighbours(values):
    for k, v in values.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            for delta in (-1, 1):
                n = dict(values)
                n[k] = v + delta
                yield k, n


checked = 0
for r in rows:
    tid = r['test_id']
    try:
        covers = parse_covers(r['covers'])
        vectors = parse_vectors(r['dmn_inputs'])
    except ValueError as e:
        c.require(False, f'{tid}: {e}')
        continue
    selected = []  # (code, rule, values, hits)
    for v in vectors:
        code = v.get('decision')
        if not c.require(code in codes, f'{tid}: unknown decision {code}'):
            continue
        d = table(code)
        values = v.get('inputs', {})
        c.require(set(values) == set(d['inputs']),
                  f'{tid}: {code} inputs {sorted(values)} != DMN inputs {sorted(d["inputs"])}')
        try:
            got, hits = select(code, values)
        except (KeyError, ValueError) as e:
            c.require(False, f'{tid}: cannot evaluate {code}: {e}')
            continue
        checked += 1
        if d['hit_policy'] == 'UNIQUE':
            c.require(len(hits) == 1, f'{tid}: UNIQUE table {code} matched {hits}')
        c.require(got == v.get('rule'), f'{tid}: {code} inputs {values} select R{got} (matches {hits}), test says R{v.get("rule")}')
        selected.append((code, got, values, hits))

    sel = {(code, rule) for code, rule, _, _ in selected}
    claimed = {(code, rule) for code, rule, _ in covers}
    for code, rule, tech in covers:
        if tech in ('RC', 'HP', 'DRD'):
            c.require((code, rule) in sel, f'{tid}: claims {code}.R{rule} {tech} but no vector selects it')
        if tech == 'HP':
            ok = any(cd == code and got == rule and any(h != rule and not is_catch_all(table(cd), h) for h in hits)
                     for cd, got, _, hits in selected)
            c.require(ok, f'{tid}: {code}.R{rule} HP but its inputs match no other non-default rule')
        if tech == 'BV':
            ok = False
            for cd, got, values, _ in selected:
                if cd != code:
                    continue
                for _, n in numeric_neighbours(values):
                    nxt, _ = select(cd, n)
                    if (got == rule and nxt != rule) or (got != rule and nxt == rule):
                        ok = True
            c.require(ok, f'{tid}: {code}.R{rule} BV but no one-unit change of an input crosses that rule\'s boundary')
        if tech == 'DRD':
            c.require(len({cd for cd, _, _, _ in selected}) >= 2, f'{tid}: DRD needs vectors for two or more decisions')
    for code, rule in sel:
        c.require((code, rule) in claimed, f'{tid}: inputs select {code}.R{rule}, which its covers column omits')

c.finish('design verification passed',
         f'{checked} DMN input vectors in {len(rows)} tests evaluated; {len(controls) + 2} evaluator controls passed; '
         f'{len(CORRECTIONS)} documented test-basis correction(s) applied')
