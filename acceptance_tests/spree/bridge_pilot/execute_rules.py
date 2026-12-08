"""Step 4 of the Spree pilot: run each validator-verified rule through the real Spree and compare.

Front end: Spree's Admin API, the API the Spree admin dashboard uses:
  - promotion eligibility (First-Order, One-Use-Per-User, Temporal Availability, Usage Limit, Tiered
    Percent): apply the coupon to a draft order (POST /orders/:id/discount_codes), the merchant's
    "add discount code" action. Eligible = Spree applies the discount; not eligible = Spree keeps the code
    pending (201, no discount) or refuses it (422).
  - Volume tier selection: "revert to catalog price" on the generated line item
    (PATCH /orders/:id/items/:id {price: null}); Spree re-prices the line at its quantity.

Expected values are the validator's predictions for the unmodified generated database
(oracle/decision_trace.json). Step 5 at the end re-reads every rule input from Spree's database and
compares it with the generated value (input preservation, automated).

Usage: python execute_rules.py
"""
import csv
import json
import os
import sqlite3
import subprocess
import sys
import time
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import spree_api  # noqa: E402
from complete_context import psql, log, LOG, OUT as COMPLETION_DIR  # noqa: E402

ENV = r'D:\thesis_revision\case_study_4_spree\spree_env'
EXE = os.path.join(HERE, 'execution')
os.makedirs(EXE, exist_ok=True)
TRACE = json.load(open(os.path.join(HERE, 'oracle', 'decision_trace.json'), encoding='utf-8'))
RESULTS = []
RUN_ID = 'pilot' + time.strftime('%H%M')   # unique codes/SKUs per run


def predicted(decision, subject):
    for t in TRACE:
        if t['decision_name'] == decision and t['subject_pk_values'] == [subject]:
            return (t['selected_rule_id'] or '').split('_')[-1], t['decision_output'], {
                k: v.get('value') for k, v in t['resolved_inputs'].items() if not k.startswith('__')}
    raise KeyError((decision, subject))


def record(cid, decision, rule, category, subject, proc, pred_out, spree_obs, spree_out, agree, note=''):
    RESULTS.append({'check': cid, 'decision': decision, 'rule': rule, 'category': category, 'subject': subject,
                    'procedure': proc, 'validator_predicts': json.dumps(pred_out), 'spree_observed': spree_obs,
                    'spree_outcome': json.dumps(spree_out), 'agree': agree, 'note': note})
    print(f'{cid:6s} {decision[:34]:34s} {rule:7s} subj {subject:<9} agree={agree:9s} {spree_obs[:110]}')


class Pilot:
    def __init__(self):
        self.sp = spree_api.Spree('http://localhost:3000', ENV, EXE, RUN_ID)
        self.sp.bootstrap()
        _, o = self.sp.admin('GET', '/orders?per_page=200', expect=200)
        self.order = {int(d['number'][1:]): d['id'] for d in o['data'] if d.get('number', '').startswith('B')}
        _, p = self.sp.admin('GET', '/promotions?per_page=200', expect=200)
        self.promo = {int(d['code'][6:]): d['code'] for d in p['data'] if (d.get('code') or '').startswith('bridge')}

    def raw_id(self, table, where):
        return int(psql(f'SELECT id FROM {table} WHERE {where}'))

    def add_line(self, gen_order, price):
        v = self.sp.product(price)['variant_id']
        st, b = self.sp.admin('POST', f'/orders/{self.order[gen_order]}/items', {'variant_id': v, 'quantity': 1})
        return st, b

    def host_order(self, label):
        """A test-side draft order with one 50.00 item, for checks whose inputs live on the promotion."""
        _, o = self.sp.admin('POST', '/orders', {'email': f'host-{label}@example.test'}, expect=(200, 201))
        self.sp.admin('POST', f'/orders/{o["id"]}/items',
                      {'variant_id': self.sp.product(50.00)['variant_id'], 'quantity': 1}, expect=(200, 201))
        return o['id']

    def apply(self, order_id, code, remove=False):
        """Apply `code`; the outcome is the discount rows Spree wrote for THIS code (other promotions on the
        order, e.g. one linked by a generated spree_order_promotions row, are reported but not counted)."""
        st, b = self.sp.admin('POST', f'/orders/{order_id}/discount_codes', {'code': code})
        if st in (200, 201):
            _, d = self.sp.admin('GET', f'/orders/{order_id}/discounts?per_page=100', expect=200)
            rows = d.get('data') or []
            mine = [r for r in rows if (r.get('code') or '').lower() == code.lower()]
            other = [r for r in rows if r not in mine]
            disc = round(sum(abs(float(r.get('amount') or 0)) for r in mine), 2)
            obs = (f'{st}; {code}: discount {disc:.2f} ' + ('applied' if disc > 0 else '(code kept pending, not applied)')
                   + f'; item_total {b.get("item_total")}')
            if other:
                obs += '; other discount rows on the order: ' + ', '.join(
                    f'{r.get("code") or r.get("label")} {r.get("amount")}' for r in other)
            out = {'applied': disc > 0, 'discount': disc, 'status': st}
            if remove:
                self.sp.admin('DELETE', f'/orders/{order_id}/discount_codes/{code}')
        else:
            err = (b or {}).get('error') or {}
            obs = f'{st} {err.get("code")}: {err.get("message") or (b or {}).get("_raw", "")[:120]}'
            out = {'applied': False, 'status': st, 'message': err.get('message')}
        return out, obs


def main():
    pl = Pilot()
    sp = pl.sp

    # ---------------------------------------------------------------- test-side context (logged)
    code_fo = sp.promotion(rules=[{'type': 'first_order'}])
    code_ou = sp.promotion(rules=[{'type': 'one_use_per_user'}])
    code_tp = sp.promotion(calculator={'type': 'tiered_percent', 'preferences': {
        'base_percent': 5, 'tiers': {'200': 10, '500': 20}}})
    log('C6', 'spree_promotions (test side)', f'{code_fo} (first order), {code_ou} (one use), {code_tp} (tiered)', '(new, via Admin API)', '-',
        'first_order rule / one_use_per_user rule / tiered_percent {base 5, 200: 10, 500: 20}; flat 10% otherwise',
        'context', 'no (these decisions have no promotion input in the DMN; tier thresholds are DMN constants, '
        'base percent 5 chosen for the DMN\'s free basePercent)',
        'The generated database has no promotion rules or calculators to carry these rules.')

    # 16000014 is the only R2 subject (completed order, the customer's only order): Spree evaluates promotion
    # eligibility on open orders only, so it is re-opened for these two checks and restored afterwards.
    psql("UPDATE spree_orders SET completed_at=NULL, status='draft' WHERE id=16000014")
    subjects_amount = {16000004: 1.00, 2: 1.00, 16000006: 1.00, 16000005: 1.00, 16000016: 1.00, 16000017: 1.00,
                       16000014: 1.00, 16000018: 512.00, 16000019: 256.00, 16000020: 1.00}
    added = []
    for oid, amt in subjects_amount.items():
        have = psql(f'SELECT COUNT(*) FROM spree_line_items WHERE order_id={oid}')
        if int(have) > 0:   # rerun: the context line item is already there
            added.append(f'{oid}:{amt:.2f}:present')
            continue
        st, b = pl.add_line(oid, amt)
        added.append(f'{oid}:{amt:.2f}:{st}')
    log('C7', 'spree_line_items (test side)', ', '.join(added), '(new, via Admin API)', '-',
        'one line item per subject order priced at the order\'s generated item_total',
        'context', 'preserves item_total (Spree recomputes item_total from line items on every change; the '
        'generated orders have no line items, so without this Spree would recompute 512.00 to 0.00)',
        'Spree derives the order amount from line items; the validator reads the stored item_total column.')
    log('C8', 'spree_orders', '16000014', 'completed_at, status', 'run date -99 days, placed', 'NULL, draft (restored after checks F2, O2)',
        'raw_value_change', 'no for its own decisions (the validator excludes the subject order from its own prior '
        'counts; customer 10000001 has no other order)',
        'Only R2 subject of First-Order and One-Use-Per-User. Spree applies coupons to open orders only.')

    # ---------------------------------------------------------------- First-Order
    D = 'First-Order Promotion Eligibility'
    for cid, subj, cat in [('F1', 16000004, 'upstream dependency (Prior Completed Order Count)'),
                           ('F1b', 1, 'upstream dependency'),
                           ('F2', 16000014, 'upstream dependency + aggregate over related orders'),
                           ('F3', 2, 'default row; upstream dependency + aggregate over related orders'),
                           ('F3b', 16000006, 'default row; upstream dependency + aggregate over related orders')]:
        rule, pout, pin = predicted(D, subj)
        out, obs = pl.apply(pl.order[subj], code_fo, remove=True)
        exp = pout['firstOrderEligible']
        agree = 'blocked' if out['status'] >= 500 else ('yes' if out['applied'] == exp else 'NO')
        note = ''
        if subj == 1:
            note = ('Generated spree_order_promotions row 1 links order 1 to promotion_id NULL; every update of '
                    'order 1 raises in Spree (OrderPromotion#name delegated to a nil promotion), HTTP 500.')
        record(cid, D, rule, cat, subj, f'apply {code_fo} to order B{subj}; inputs {pin}', pout, obs,
               {'firstOrderEligible': out['applied']}, agree, note)

    # ---------------------------------------------------------------- One-Use-Per-User
    D = 'One-Use-Per-User Promotion Eligibility'
    for cid, subj, cat in [('O1', 16000005, 'first row'), ('O2', 16000014, 'aggregate over related rows'),
                           ('O3', 16000016, 'default row; aggregate over related rows (discounts of the customer\'s completed orders)'),
                           ('O3b', 16000017, 'default row; aggregate over related rows')]:
        rule, pout, pin = predicted(D, subj)
        out, obs = pl.apply(pl.order[subj], code_ou, remove=True)
        exp = pout['oneUsePerUserEligible']
        agree = 'blocked' if out['status'] >= 500 else ('yes' if out['applied'] == exp else 'NO')
        note = ''
        if rule == '3':
            note = ('Validator counts discount rows on any of the customer\'s other completed orders (6). Spree\'s '
                    'used_by? counts only completed orders carrying a kind="promotion" discount of THIS promotion; '
                    'the generated discount rows have kind "X" and no promotion, so Spree counts 0.')
        record(cid, D, rule, cat, subj, f'apply {code_ou} to order B{subj}; inputs {pin}', pout, obs,
               {'oneUsePerUserEligible': out['applied']}, agree, note)
    psql("UPDATE spree_orders SET completed_at=(TIMESTAMP '2026-12-08 12:00:00' + INTERVAL '-99 days'), status='placed' "
         "WHERE id=16000014")

    # ---------------------------------------------------------------- Tiered percent
    D = 'Promotion Tiered Percent Discount Selection'
    for cid, subj, cat in [('P1', 16000018, 'first row'), ('P2', 16000019, 'middle row'),
                           ('P3', 16000020, 'default row')]:
        rule, pout, pin = predicted(D, subj)
        out, obs = pl.apply(pl.order[subj], code_tp, remove=True)
        pct = pout['discountPercent'] if isinstance(pout['discountPercent'], (int, float)) else 5
        amt = Decimal(str(pin['orderAmount']))
        exp_disc = float((amt * Decimal(pct) / 100).quantize(Decimal('0.01')))
        got_pct = round(out.get('discount', 0) / float(amt) * 100, 2) if out.get('applied') else 0
        agree = 'yes' if out.get('applied') and abs(out['discount'] - exp_disc) < 0.005 else 'NO'
        record(cid, D, rule, cat, subj, f'apply {code_tp} to order B{subj}; inputs {pin}', pout,
               obs + f' (expected {exp_disc:.2f} = {pct}%)', {'discountPercent': got_pct}, agree,
               'basePercent is a free DMN variable; the test promotion sets it to 5.' if rule == '3' else '')

    # ---------------------------------------------------------------- Volume tier (generated line items)
    D = 'Price List Volume Adjustment Tier Selection'
    cust = sp.customer('vts')
    gid = sp.customer_group('GV', [cust['id']])
    prod = sp.product(10.00)
    cat = sp.catalog('volume', group_id=gid, base_pct='-5', tiers=[{'min_quantity': 50, 'percentage': '-10'},
                                                                   {'min_quantity': 100, 'percentage': '-20'}])
    sp.admin('POST', f'/catalogs/{cat["id"]}/products', {'product_ids': [prod['product_id']]}, expect=(200, 201))
    sp.admin('PATCH', f'/catalogs/{cat["id"]}/activate', {}, expect=(200, 201))
    variant_raw = int(psql(f"SELECT id FROM spree_variants WHERE sku LIKE 'AT-{RUN_ID}%' AND sku LIKE '%-10\\_00' ORDER BY id DESC LIMIT 1"))
    hosts = []
    for cid, li, cat_txt in [('V1', 1, 'first row'), ('V2', 2, 'middle row'), ('V3', 3, 'default row')]:
        _, o = sp.admin('POST', '/orders', {'customer_id': cust['id']}, expect=(200, 201))
        o_raw = pl.raw_id('spree_orders', f"number='{o['number']}'")
        psql(f"UPDATE spree_line_items SET order_id={o_raw}, variant_id={variant_raw}, currency='USD' WHERE id={li}")
        hosts.append(f'li {li} -> order {o["number"]}')
        _, items = sp.admin('GET', f'/orders/{o["id"]}/items', expect=200)
        li_pid = items['data'][0]['id']
        rule, pout, pin = predicted(D, li)
        st, b = sp.admin('PATCH', f'/orders/{o["id"]}/items/{li_pid}', {'price': None})
        _, items = sp.admin('GET', f'/orders/{o["id"]}/items', expect=200)
        line = items['data'][0]
        price, qty = float(line['price']), line['quantity']
        pct = pout['adjustmentPercentage'] if isinstance(pout['adjustmentPercentage'], (int, float)) else -5
        exp_price = float((Decimal('10.00') * (1 + Decimal(pct) / 100)).quantize(Decimal('0.01')))
        got_pct = round((price / 10.0 - 1) * 100, 2)
        agree = 'yes' if abs(price - exp_price) < 0.005 and qty == pin['purchaseQuantity'] else 'NO'
        record(cid, D, rule, cat_txt, li, f'revert generated line item {li} (quantity {qty}) to catalog price; inputs {pin}',
               pout, f'{st}; quantity {qty}, unit price {price:.2f} (expected {exp_price:.2f} = {pct}%)',
               {'adjustmentPercentage': got_pct}, agree,
               'priceListBasePercentage is a free DMN variable; the test price list sets it to -5.' if rule == '3' else '')
    log('C9', 'spree_line_items', '1,2,3', 'order_id, variant_id, currency', 'NULL', '; '.join(hosts) + f'; variant {variant_raw}; USD',
        'context', 'no (quantity unchanged; the generated price 1.00 is the decision output Spree recomputes)',
        'Generated line items belong to no order and no variant; Spree prices a line from its variant, for the '
        'order\'s customer. Test side: customer in group GV, active catalog with price list -5% and tiers '
        '{50: -10, 100: -20} (DMN constants), product base price 10.00.')

    # ---------------------------------------------------------------- Usage limit (generated promotions)
    D = 'Promotion Usage Limit Exceeded'
    for cid, subj, cat in [('U1', 30000005, 'first row'), ('U2', 30000006, 'guard row (limit 0)'),
                           ('U3', 28000001, 'aggregate over related rows (discounts of the promotion\'s actions)'),
                           ('U4', 30000001, 'default row; aggregate over related rows')]:
        rule, pout, pin = predicted(D, subj)
        host = pl.host_order(f'{cid}-{subj}')
        out, obs = pl.apply(host, pl.promo[subj], remove=True)
        exceeded = (not out['applied']) and 'usage limit' in (out.get('message') or '').lower()
        agree = 'yes' if exceeded == pout['usageLimitExceeded'] else 'NO'
        note = ''
        if subj in (28000001, 30000001):
            note = ('Validator counts 3 discount rows on the promotion\'s actions. Spree counts distinct checkouts of '
                    'kind="promotion" discounts joined to an order; the generated rows have kind "X" and no order, '
                    'so Spree counts 0.')
        record(cid, D, rule, cat, subj, f'apply bridge{subj} to a test-side draft order (50.00); inputs {pin}', pout,
               obs, {'usageLimitExceeded': exceeded}, agree, note)

    # ---------------------------------------------------------------- Temporal availability (generated promotions)
    D = 'Promotion Temporal Availability'
    for cid, subj, cat in [('T1', 30000002, 'first row'), ('T2', 30000003, 'middle row'),
                           ('T3', 30000004, 'default row'), ('T3b', 2000001, 'default row (no start date)')]:
        rule, pout, pin = predicted(D, subj)
        host = pl.host_order(f'{cid}-{subj}')
        out, obs = pl.apply(host, pl.promo[subj], remove=True)
        status = pout['availabilityStatus']
        if out['applied']:
            got = 'ACTIVE'
        elif 'expired' in (out.get('message') or '').lower():
            got = 'NOT_AVAILABLE (Spree: "expired")'
        else:
            got = 'NOT_APPLIED'
        if status == 'ACTIVE':
            agree = 'yes' if got == 'ACTIVE' else 'NO'
        else:
            agree = 'yes*' if got.startswith('NOT_AVAILABLE') else 'NO'
        record(cid, D, rule, cat, subj, f'apply bridge{subj} to a test-side draft order (50.00); inputs {pin}', pout,
               obs, {'availabilityStatus': got}, agree,
               '* availability agrees; Spree reports "expired" for both NOT_YET_STARTED and EXPIRED, so the status '
               'value itself is not distinguishable' if status != 'ACTIVE' else '')
    log('C10', 'spree_orders (test side)', 'host orders for U1-U4, T1-T3b', '(new, via Admin API)', '-',
        'draft order with one 50.00 item; the code is removed again after each check', 'context',
        'no (these decisions read only the promotion row and its discount rows)',
        'A coupon needs an open order to be applied to.')

    # ---------------------------------------------------------------- diagnostic: what makes Spree count the usage?
    diag = []
    host = pl.host_order('D1')
    psql("UPDATE spree_discounts SET kind='promotion' WHERE id IN (16000009,16000010,16000011)")
    out, obs = pl.apply(host, pl.promo[28000001], remove=True)
    diag.append({'step': 'D1', 'change': 'discounts 16000009-11 kind X -> promotion (order_id still NULL)',
                 'spree': obs})
    psql("UPDATE spree_discounts SET order_id=CASE id WHEN 16000009 THEN 14000001 WHEN 16000010 THEN 14000002 "
         "ELSE 14000003 END, promotion_id=28000001 WHERE id IN (16000009,16000010,16000011)")
    host = pl.host_order('D2')
    out, obs = pl.apply(host, pl.promo[28000001], remove=True)
    diag.append({'step': 'D2', 'change': '... and each linked to a different completed generated order (14000001-3)',
                 'spree': obs})
    psql("UPDATE spree_discounts SET kind='X', order_id=NULL, promotion_id=NULL WHERE id IN (16000009,16000010,16000011)")
    diag.append({'step': 'D3', 'change': 'reverted to the loaded values', 'spree': '-'})
    for d in diag:
        print('DIAG', d)

    # ---------------------------------------------------------------- step 5: input preservation
    pres = preservation()
    os.makedirs(EXE, exist_ok=True)
    with open(os.path.join(EXE, 'results.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(RESULTS[0]))
        w.writeheader()
        w.writerows(RESULTS)
    json.dump({'results': RESULTS, 'diagnostic_usage_count': diag, 'input_preservation': pres},
              open(os.path.join(EXE, 'results.json'), 'w', encoding='utf-8'), indent=2)
    with open(os.path.join(COMPLETION_DIR, 'completion_log.csv'), 'a', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(LOG[0]))
        w.writerows(LOG)
    print('input preservation:', sum(p['preserved'] for p in pres), 'of', len(pres), 'inputs equal to generated')


def preservation():
    """Re-read every rule input of every subject from Spree's database; compare with the generated value."""
    gen = sqlite3.connect(os.path.join(HERE, 'spree_merged.db'))
    rows = []

    def cmp(subject, name, gval, sval):
        rows.append({'subject': subject, 'input': name, 'generated': gval, 'in_spree': sval,
                     'preserved': str(gval) == str(sval)})

    def pg(sql):
        return psql(sql) or None

    for oid in [1, 2, 16000004, 16000005, 16000006, 16000014, 16000016, 16000017, 16000018, 16000019, 16000020]:
        u, e, c, it = gen.execute(f'SELECT user_id, email, completed_at, item_total FROM SPREE_ORDERS WHERE id={oid}').fetchone()
        cmp(oid, 'customer (user_id -> customer_id)', u, pg(f'SELECT customer_id FROM spree_orders WHERE id={oid}'))
        cmp(oid, 'email', e, pg(f'SELECT email FROM spree_orders WHERE id={oid}'))
        cmp(oid, 'completed (completed_at not null)', c is not None,
            pg(f'SELECT completed_at IS NOT NULL FROM spree_orders WHERE id={oid}') == 't')
        cmp(oid, 'item_total', f'{float(it):.2f}', f'{float(pg(f"SELECT item_total FROM spree_orders WHERE id={oid}")):.2f}')
    # prior completed orders of customer 1 / 10000001
    for cust in (1, 10000001):
        g = gen.execute(f'SELECT COUNT(*) FROM SPREE_ORDERS WHERE user_id={cust} AND completed_at IS NOT NULL').fetchone()[0]
        cmp(f'customer {cust}', 'completed orders', g,
            int(pg(f'SELECT COUNT(*) FROM spree_orders WHERE customer_id={cust} AND completed_at IS NOT NULL')))
    for pid in [2000001, 28000001, 30000001, 30000002, 30000003, 30000004, 30000005, 30000006]:
        s, x, ul = gen.execute(f'SELECT starts_at, expires_at, usage_limit FROM SPREE_PROMOTIONS WHERE id={pid}').fetchone()
        sd = pg(f"SELECT (starts_at::date - DATE '2026-12-08') + 100 FROM spree_promotions WHERE id={pid}")
        xd = pg(f"SELECT (expires_at::date - DATE '2026-12-08') + 100 FROM spree_promotions WHERE id={pid}")
        cmp(pid, 'starts_at (day)', s, int(sd) if sd else None)
        cmp(pid, 'expires_at (day)', x, int(xd) if xd else None)
        cmp(pid, 'usage_limit', ul, int(pg(f'SELECT usage_limit FROM spree_promotions WHERE id={pid}')) if pg(f'SELECT usage_limit FROM spree_promotions WHERE id={pid}') else None)
        g = gen.execute(f'SELECT COUNT(*) FROM SPREE_DISCOUNTS WHERE promotion_action_id IN '
                        f'(SELECT id FROM SPREE_PROMOTION_ACTIONS WHERE promotion_id={pid})').fetchone()[0]
        cmp(pid, 'discount rows on its actions', g, int(pg(
            f'SELECT COUNT(*) FROM spree_discounts WHERE promotion_action_id IN '
            f'(SELECT id FROM spree_promotion_actions WHERE promotion_id={pid}) AND id BETWEEN 14000000 AND 16999999')))
    for li in (1, 2, 3):
        g = gen.execute(f'SELECT quantity FROM SPREE_LINE_ITEMS WHERE id={li}').fetchone()[0]
        cmp(f'line item {li}', 'quantity', g, int(pg(f'SELECT quantity FROM spree_line_items WHERE id={li}')))
    g = gen.execute('SELECT COUNT(*) FROM SPREE_DISCOUNTS WHERE order_id IN (SELECT id FROM SPREE_ORDERS WHERE '
                    'user_id=1 AND completed_at IS NOT NULL)').fetchone()[0]
    cmp('customer 1', 'discount rows on completed orders', g, int(pg(
        'SELECT COUNT(*) FROM spree_discounts WHERE id BETWEEN 14000000 AND 16999999 AND order_id IN '
        '(SELECT id FROM spree_orders WHERE customer_id=1 AND completed_at IS NOT NULL)')))
    with open(os.path.join(EXE, 'input_preservation.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


def restore():
    """Idempotent: undo the temporary C8 reopen and the diagnostic changes even if a check crashed."""
    psql("UPDATE spree_orders SET completed_at=(TIMESTAMP '2026-12-08 12:00:00' + INTERVAL '-99 days'), "
         "status='placed' WHERE id=16000014 AND completed_at IS NULL")
    psql("UPDATE spree_discounts SET kind='X', order_id=NULL, promotion_id=NULL WHERE id IN (16000009,16000010,16000011)")


if __name__ == '__main__':
    try:
        main()
    finally:
        restore()
