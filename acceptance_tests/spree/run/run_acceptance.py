"""Run the Spree (C04) DMN acceptance tests against a running Spree.

Black box through Spree's Store and Admin HTTP APIs. Expected results are
computed from the DMN tables (plan_checks/check_designs.decide), never from
Spree's code.

Verdicts:
  PASS     the observable result matches the DMN output.
  PARTIAL  the observable effect matches, but Spree's answer does not
           distinguish the DMN output value (e.g. NOT_YET_STARTED vs EXPIRED).
  FAIL     the observable result contradicts the DMN output.
  BLOCKED  Spree refused to create the test's precondition (DMN row not
           reachable through the front end); the refusal is recorded.
  ERROR    the test could not run (fixture or harness problem).

Usage (PowerShell):
  & D:\\maheen\\THesisCODE\\.venv\\Scripts\\python.exe run_acceptance.py [--only ITE,TAV-01] [--base-url URL]
"""
import argparse
import csv
import json
import os
import sys
import time
import traceback
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plan_checks'))
import cases  # noqa: E402
from check_designs import decide  # noqa: E402
from spree_api import (Spree, ApiError, cart_discount, cart_codes, warning_codes,  # noqa: E402
                       error_code, error_message, money, now_utc)

DEFAULT_ENV = r'D:\thesis_revision\case_study_4_spree\spree_env'
ITEM = 50.00          # price of the standard test item: 10% coupon gives 5.00
TESTS = {}


def test(*ids):
    def deco(fn):
        for i in ids:
            TESTS[i] = fn
        return fn
    return deco


def r2(x):
    return float(Decimal(str(x)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


class Result(Exception):
    def __init__(self, verdict, observed):
        self.verdict, self.observed = verdict, observed


def inputs_of(case, code):
    return next(i['inputs'] for i in case['dmn_inputs'] if i['decision'] == code)


# ------------------------------------------------------------------ helpers
def try_coupon(sp, cart, code):
    st, body = sp.apply_code(cart, code)
    if st in (200, 201):
        disc = cart_discount(body)
        applied = code.upper() in cart_codes(body) and disc > 0
        warns = [f"{w.get('code')}: {w.get('message')}" for w in (body.get('warnings') or []) if isinstance(w, dict)]
        obs = (f'{st} applied, discount {disc:.2f}' if applied else
               f'{st} not applied (discount {disc:.2f}); warnings: {"; ".join(warns) or "none"}')
        return {'status': st, 'applied': applied, 'discount': disc, 'warnings': warning_codes(body),
                'error_code': None, 'obs': obs, 'cart': body}
    return {'status': st, 'applied': False, 'discount': 0.0, 'warnings': [],
            'error_code': error_code(body), 'obs': f'{st} {error_code(body)}: {error_message(body)}', 'cart': None}


def guest_cart_with(sp, price, qty=1, email=None):
    c = sp.cart()
    sp.add_item(c, sp.product(price)['variant_id'], qty)
    if email:
        sp.set_email(c, email)
    return c


def customer_cart_with(sp, cust, price, qty=1):
    c = sp.cart(cust)
    sp.add_item(c, sp.product(price)['variant_id'], qty)
    return c


def judge_eligibility(out, eligible, discount):
    """Coupon effect vs DMN boolean eligibility."""
    if eligible:
        if out['applied'] and abs(out['discount'] - discount) < 0.005:
            raise Result('PASS', out['obs'])
        raise Result('FAIL', out['obs'] + f' (expected discount {discount:.2f})')
    if not out['applied']:
        raise Result('PASS', out['obs'])
    raise Result('FAIL', out['obs'] + ' (expected no discount)')


def guest_checkout_with_code(sp, code, price=ITEM):
    c = guest_cart_with(sp, price)
    out = try_coupon(sp, c, code)
    if not out['applied']:
        raise Result('ERROR', f'fixture: coupon not applied before checkout: {out["obs"]}')
    return sp.checkout(c, sp.uid('guest-') + '@example.test')


# ------------------------------------------------------------------ ITE
@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'ITE'])
def t_ite(sp, ctx, case):
    i = inputs_of(case, 'ITE')
    prefs = {'amount_min': i['amountMin'], 'operator_min': i['operatorMin']}
    if i['amountMax'] is not None:
        prefs.update(amount_max=i['amountMax'], operator_max=i['operatorMax'])
    code = sp.promotion(rules=[{'type': 'item_total', 'preferences': prefs}])
    eligible, _ = decide('ITE', i)
    out = try_coupon(sp, guest_cart_with(sp, i['itemTotal']), code)
    judge_eligibility(out, eligible, r2(i['itemTotal'] * 0.10))


# ------------------------------------------------------------------ TAV
@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'TAV'])
def t_tav(sp, ctx, case):
    i = inputs_of(case, 'TAV')
    status, _ = decide('TAV', i)
    now = now_utc()
    starts = None if case['test_id'] == 'TAV-04' else now + timedelta(minutes=i['startsAt'])
    expires = None if i['expiresAt'] is None else now + timedelta(minutes=i['expiresAt'])
    st, p, code = sp.promotion(starts_at=starts, expires_at=expires, raw_response=True)
    if st not in (200, 201):
        raise Result('BLOCKED', f'promotion refused: {st} {error_code(p)}: {error_message(p)}')
    out = try_coupon(sp, guest_cart_with(sp, ITEM), code)
    if status == 'ACTIVE':
        judge_eligibility(out, True, 5.00)
    if out['applied']:
        raise Result('FAIL', out['obs'] + f' (DMN: {status}, coupon must not apply)')
    msg = out['obs'].lower()
    if status == 'EXPIRED':
        raise Result('PASS' if out['error_code'] == 'coupon_code_expired' else 'PARTIAL', out['obs'])
    # NOT_YET_STARTED
    if 'start' in msg or 'not yet' in msg or 'not active' in msg:
        raise Result('PASS', out['obs'])
    raise Result('PARTIAL', out['obs'] + ' (refused, but the answer does not say NOT_YET_STARTED)')


# ------------------------------------------------------------------ ULE
@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'ULE'])
def t_ule(sp, ctx, case):
    i = inputs_of(case, 'ULE')
    exceeded, _ = decide('ULE', i)
    st, p, code = sp.promotion(usage_limit=i['usageLimit'], raw_response=True)
    if st not in (200, 201):
        raise Result('BLOCKED', f'promotion with usage_limit {i["usageLimit"]} refused: {st} '
                                f'{error_code(p)}: {error_message(p)}')
    for _ in range(i['adjustedCreditsCount']):
        guest_checkout_with_code(sp, code)
    out = try_coupon(sp, guest_cart_with(sp, ITEM), code)
    if not exceeded:
        judge_eligibility(out, True, 5.00)
    if out['applied']:
        raise Result('FAIL', out['obs'] + ' (DMN: limit exceeded, coupon must not apply)')
    raise Result('PASS' if out['error_code'] == 'coupon_code_max_usage' else 'PARTIAL', out['obs'])


# ------------------------------------------------------------------ TPD
@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'TPD'])
def t_tpd(sp, ctx, case):
    i = inputs_of(case, 'TPD')
    if 'tpd_code' not in ctx:
        ctx['tpd_code'] = sp.promotion(calculator={'type': 'tiered_percent', 'preferences': {
            'base_percent': i['basePercent'], 'tiers': {'200': 10, '500': 20}}})
    pct, _ = decide('TPD', i)
    out = try_coupon(sp, guest_cart_with(sp, i['orderAmount']), ctx['tpd_code'])
    judge_eligibility(out, True, r2(Decimal(str(i['orderAmount'])) * pct / 100))


# ------------------------------------------------------------------ CGE
def cge_fixture(sp, ctx):
    if 'cge' in ctx:
        return ctx['cge']
    a, b, n = sp.customer('cga'), sp.customer('cgb'), sp.customer('cgn')
    g = {'G1': sp.customer_group('G1', [a['id'], b['id']]),
         'G2': sp.customer_group('G2', [b['id']]),
         'G3': sp.customer_group('G3', [])}
    ctx['cge'] = {'A': a, 'B': b, 'N': n, 'groups': g}
    return ctx['cge']


@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'CGE'])
def t_cge(sp, ctx, case):
    item = case['dmn_inputs'][0]
    i, li = item['inputs'], item['literal_inputs']
    fx = cge_fixture(sp, ctx)
    targets = [fx['groups'][t] for t in li['promotionTargetGroupIds']]
    st, p, code = sp.promotion(rules=[{'type': 'customer_group', 'preferences': {'customer_group_ids': targets}}],
                               raw_response=True)
    if st not in (200, 201):
        raise Result('BLOCKED', f'promotion refused: {st} {error_code(p)}: {error_message(p)}')
    if len(p.get('rule_ids') or []) != 1:
        raise Result('ERROR', f'customer_group rule not stored (rule_ids={p.get("rule_ids")})')
    eligible, _ = decide('CGE', i)
    who = {'A': 'A', 'B': 'B', 'N': 'N'}
    title_who = next((k for k in who if f'Customer {k} ' in case['act']), None)
    cart = customer_cart_with(sp, fx[title_who], ITEM) if title_who else guest_cart_with(sp, ITEM)
    judge_eligibility(try_coupon(sp, cart, code), eligible, 5.00)


# ------------------------------------------------------------------ FOE
@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'FOE'])
def t_foe(sp, ctx, case):
    i = inputs_of(case, 'FOE')
    if 'foe_code' not in ctx:
        ctx['foe_code'] = sp.promotion(rules=[{'type': 'first_order'}])
    code = ctx['foe_code']
    eligible, _ = decide('FOE', i)
    tid = case['test_id']
    if tid == 'FOE-01':
        cart = guest_cart_with(sp, ITEM)
    elif tid == 'FOE-02':
        cart = guest_cart_with(sp, ITEM, email=sp.uid('fo-new-') + '@example.test')
    elif tid == 'FOE-03':
        cart = customer_cart_with(sp, sp.customer('fo3'), ITEM)
    elif tid == 'FOE-04':
        cust = sp.customer('fo4')
        sp.checkout(customer_cart_with(sp, cust, ITEM), cust['email'])
        cart = customer_cart_with(sp, cust, ITEM)
    elif tid == 'FOE-05':
        email = sp.uid('fo5-') + '@example.test'
        sp.checkout(guest_cart_with(sp, ITEM), email)
        cart = guest_cart_with(sp, ITEM, email=email)
    elif tid == 'FOE-06':
        email = sp.uid('fo6-') + '@example.test'
        sp.checkout(guest_cart_with(sp, ITEM), email)
        cart = customer_cart_with(sp, sp.customer('fo6', email=email), ITEM)
    else:
        raise Result('ERROR', 'no implementation')
    judge_eligibility(try_coupon(sp, cart, code), eligible, 5.00)


# ------------------------------------------------------------------ OUP
@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'OUP'])
def t_oup(sp, ctx, case):
    i = inputs_of(case, 'OUP')
    if 'oup_code' not in ctx:
        ctx['oup_code'] = sp.promotion(rules=[{'type': 'one_use_per_user'}])
    code = ctx['oup_code']
    eligible, _ = decide('OUP', i)
    tid = case['test_id']
    if tid == 'OUP-01':
        cart = guest_cart_with(sp, ITEM)
    elif tid == 'OUP-04':
        cart = guest_cart_with(sp, ITEM, email=sp.uid('ou4-') + '@example.test')
    elif tid == 'OUP-02':
        ctx['oup_cust'] = sp.customer('ou2')
        cart = customer_cart_with(sp, ctx['oup_cust'], ITEM)
        out = try_coupon(sp, cart, code)
        try:
            judge_eligibility(out, eligible, 5.00)
        except Result as r:
            if r.verdict == 'PASS':
                order = sp.checkout(cart, ctx['oup_cust']['email'])
                ctx['oup_used'] = True
                r.observed += f'; checkout completed ({order.get("number")}, discount_total {order.get("discount_total")})'
            raise
    elif tid == 'OUP-03':
        if not ctx.get('oup_used'):
            raise Result('ERROR', 'precondition from OUP-02 (completed order with the coupon) missing')
        cart = customer_cart_with(sp, ctx['oup_cust'], ITEM)
    else:
        raise Result('ERROR', 'no implementation')
    judge_eligibility(try_coupon(sp, cart, code), eligible, 5.00)


# ------------------------------------------------------------------ VTS
def vts_fixture(sp, ctx):
    if 'vts' in ctx:
        return ctx['vts']
    cust = sp.customer('vts')
    gid = sp.customer_group('GV', [cust['id']])
    prod = sp.product(10.00)
    cat = sp.catalog('volume', group_id=gid, base_pct='-5',
                     tiers=[{'min_quantity': 50, 'percentage': '-10'}, {'min_quantity': 100, 'percentage': '-20'}])
    sp.admin('POST', f'/catalogs/{cat["id"]}/products', {'product_ids': [prod['product_id']]}, expect=(200, 201))
    sp.admin('PATCH', f'/catalogs/{cat["id"]}/activate', {}, expect=(200, 201))
    ctx['vts'] = {'cust': cust, 'variant': prod['variant_id'], 'catalog': cat}
    return ctx['vts']


@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'VTS'])
def t_vts(sp, ctx, case):
    i = inputs_of(case, 'VTS')
    fx = vts_fixture(sp, ctx)
    pct, _ = decide('VTS', i)
    expected = r2(Decimal('10.00') * (1 + Decimal(pct) / 100))
    cart = sp.cart(fx['cust'])
    if case['test_id'] == 'VTS-07':
        c = sp.add_item(cart, fx['variant'], 49)
        li = c['items'][0]['id']
        before = money(c['items'][0]['price'])
        c = sp.set_qty(cart, li, i['purchaseQuantity'])
        note = f'price at 49: {before:.2f}; '
    else:
        c = sp.add_item(cart, fx['variant'], i['purchaseQuantity'])
        note = ''
    line = c['items'][0]
    price, qty = money(line['price']), line['quantity']
    obs = f'{note}quantity {qty}, unit price {price:.2f}, line total {line.get("total")}'
    if qty != i['purchaseQuantity']:
        raise Result('ERROR', obs + f' (cart quantity is not {i["purchaseQuantity"]})')
    raise Result('PASS' if abs(price - expected) < 0.005 else 'FAIL', obs + f' (DMN {pct}% -> {expected:.2f})')


# ------------------------------------------------------------------ TVV
SPREE_REASON = {  # DMN reason -> (Spree error attribute suffix, message fragment)
    'min_quantity must be greater than 1': ('min_quantity', 'greater than 1'),
    'percentage must be greater than -100': ('percentage', 'greater than -100'),
    'percentage must be less than 1000': ('percentage', 'less than 1000'),
    'percentage cannot be exactly zero': ('percentage', 'other than 0'),
}


def reason_reported(reason, payload):
    attr, frag = SPREE_REASON.get(reason, ('base', 'at most 10'))
    details = ((payload or {}).get('error') or {}).get('details') or {}
    for key, errs in details.items():
        if key.endswith(attr):
            for e in errs if isinstance(errs, list) else [errs]:
                text = e.get('message', '') if isinstance(e, dict) else str(e)
                if frag in text:
                    return True
    return frag in (error_message(payload) or '') and attr.replace('_', ' ') in (error_message(payload) or '').lower()


def tiers_of(pl):
    return sorted((int(t['min_quantity']), r2(t['percentage'])) for t in (pl.get('price_adjustment_tiers') or []))


@test(*[c['test_id'] for c in cases.CASES if c['suite'] == 'TVV'])
def t_tvv(sp, ctx, case):
    if 'tvv_pl' not in ctx:
        cat = sp.catalog('tiers', base_pct='-5')
        ctx['tvv_pl'] = (cat.get('price_list') or {}).get('id')
        if not ctx['tvv_pl']:
            raise Result('ERROR', f'catalog response had no price_list id: {json.dumps(cat)[:300]}')
    pl = ctx['tvv_pl']
    # rebuild the tier list this test sends from its title/act (cases.py keeps the list)
    tiers = TVV_TIERS[case['test_id']]
    reasons = []
    for t in tiers:
        out, _ = decide('TVV', {'minQuantity': t[0], 'percentage': t[1], 'siblingTierCount': len(tiers) - 1})
        reasons += [r for r in out if r not in reasons]
    _, before = sp.admin('GET', f'/price_lists/{pl}', expect=200)
    st, body = sp.admin('PATCH', f'/price_lists/{pl}', {'price_adjustment_tiers': [
        {'min_quantity': t[0], 'percentage': str(t[1])} for t in tiers]})
    _, after = sp.admin('GET', f'/price_lists/{pl}', expect=200)
    if not reasons:
        ok = st == 200 and tiers_of(after) == sorted((t[0], r2(t[1])) for t in tiers)
        raise Result('PASS' if ok else 'FAIL', f'{st}; stored tiers {tiers_of(after)}'
                     + ('' if st == 200 else f'; {error_message(body)}'))
    missing = [r for r in reasons if not reason_reported(r, body)]
    unchanged = tiers_of(after) == tiers_of(before)
    obs = f'{st} {error_code(body)}: {error_message(body)}; stored tiers unchanged: {unchanged}'
    if st == 422 and not missing and unchanged:
        raise Result('PASS', obs)
    raise Result('FAIL', obs + (f'; reasons not reported: {missing}' if missing else ''))


TVV_TIERS = {
    'TVV-01': [(1, -10)], 'TVV-02': [(2, -10)], 'TVV-03': [(5, -100)], 'TVV-04': [(5, -99.99)],
    'TVV-05': [(5, 1000)], 'TVV-06': [(5, 999.99)], 'TVV-07': [(5, 0)],
    'TVV-08': [(2 + k, -1 - k) for k in range(11)], 'TVV-09': [(2 + k, -1 - k) for k in range(10)],
    'TVV-10': [(1, 0)], 'TVV-11': [(0, -150)], 'TVV-12': [(1, 1000)],
}

SUITE_ORDER = ['TVV', 'ITE', 'TAV', 'TPD', 'ULE', 'CGE', 'FOE', 'OUP', 'VTS']


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default='http://localhost:3000')
    ap.add_argument('--env-dir', default=DEFAULT_ENV)
    ap.add_argument('--only', default='', help='comma list of test ids or suite codes')
    ap.add_argument('--out', default=os.path.join(HERE, '..', 'results'))
    args = ap.parse_args()

    run_id = time.strftime('%m%d%H%M')
    out_dir = os.path.normpath(os.path.join(args.out, time.strftime('%Y%m%d-%H%M%S')))
    os.makedirs(out_dir, exist_ok=True)
    only = {x.strip() for x in args.only.split(',') if x.strip()}
    selected = [c for s in SUITE_ORDER for c in cases.CASES if c['suite'] == s
                and (not only or c['test_id'] in only or c['suite'] in only)]

    sp = Spree(args.base_url, args.env_dir, out_dir, run_id)
    print(f'Spree acceptance tests: {len(selected)} cases -> {out_dir}')
    sp.bootstrap()
    ctx, rows = {}, []
    for case in selected:
        sp.http.current_test = case['test_id']
        t0 = time.monotonic()
        try:
            TESTS[case['test_id']](sp, ctx, case)
            verdict, observed = 'ERROR', 'test returned without a verdict'
        except Result as r:
            verdict, observed = r.verdict, r.observed
        except ApiError as e:
            verdict, observed = 'ERROR', f'{e.method} {e.path} -> {e.status}: {json.dumps(e.body)[:500]}'
        except Exception as e:  # noqa: BLE001
            verdict, observed = 'ERROR', f'{type(e).__name__}: {e} | {traceback.format_exc(limit=2)[-400:]}'
        dt = time.monotonic() - t0
        rows.append({'test_id': case['test_id'], 'suite': case['suite'], 'title': case['title'],
                     'covers': case['covers'], 'feasibility': case['feasibility'], 'verdict': verdict,
                     'expected': case['expected'], 'observed': observed,
                     'predicted_deviation': case.get('predicted', ''), 'seconds': f'{dt:.1f}'})
        print(f'{case["test_id"]:8s} {verdict:8s} {observed[:150]}')

    with open(os.path.join(out_dir, 'results.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    write_summary(out_dir, rows)
    print('verdicts:', dict(Counter(r['verdict'] for r in rows)))
    print('results:', out_dir)
    return 0


def write_summary(out_dir, rows):
    rule_best = defaultdict(list)
    for r in rows:
        for part in r['covers'].split(';'):
            part = part.strip()
            if '.R' in part:
                rule_best[part.split()[0]].append((r['test_id'], r['verdict']))
    lines = ['# Spree acceptance test run', '', f'Results directory: `{out_dir}`', '',
             '| Verdict | Tests |', '|---|---|']
    for v, n in sorted(Counter(r['verdict'] for r in rows).items()):
        lines.append(f'| {v} | {n} |')
    lines += ['', '## Per suite', '', '| Suite | ' + ' | '.join(['PASS', 'PARTIAL', 'FAIL', 'BLOCKED', 'ERROR']) + ' |',
              '|---|---|---|---|---|---|']
    for s in SUITE_ORDER:
        cnt = Counter(r['verdict'] for r in rows if r['suite'] == s)
        if cnt:
            lines.append(f'| {s} | ' + ' | '.join(str(cnt.get(v, 0)) for v in
                                                   ['PASS', 'PARTIAL', 'FAIL', 'BLOCKED', 'ERROR']) + ' |')
    lines += ['', '## Per DMN rule', '', '| Rule | Tests |', '|---|---|']
    for rule in sorted(rule_best):
        lines.append(f'| {rule} | ' + ', '.join(f'{t} {v}' for t, v in rule_best[rule]) + ' |')
    lines += ['', '## Not passing', '']
    for r in rows:
        if r['verdict'] != 'PASS':
            lines.append(f'- **{r["test_id"]}** {r["verdict"]}: {r["observed"]}')
    with open(os.path.join(out_dir, 'summary.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    sys.exit(main())
