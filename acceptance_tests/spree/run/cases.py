"""The Spree (C04) acceptance test cases: one list, the single source for
test_cases.csv (`python cases.py --write-csv`), the design check
(plan_checks/check_designs.py) and the runner (run_acceptance.py).

Rule references are <code>.R<n>, n = row number in the DMN decision table.
dmn_inputs holds, per decision the test drives, the DMN input values the test
produces. Times are minutes relative to the moment the coupon is applied.
"""
import csv
import json
import os
import sys

DECISIONS = {
    # code: (decision name in the .dmn, hit policy, rules, dmn file)
    'CGE': ('Promotion Customer Group Eligibility', 'FIRST', 4, 'Customer_Segment_Eligibility.dmn'),
    'FOE': ('First-Order Promotion Eligibility', 'FIRST', 3, 'Customer_Segment_Eligibility.dmn'),
    'OUP': ('One-Use-Per-User Promotion Eligibility', 'FIRST', 3, 'Customer_Segment_Eligibility.dmn'),
    'ITE': ('Promotion Item Total Eligibility', 'UNIQUE', 4, 'Promotion_Order_Level_Eligibility.dmn'),
    'TAV': ('Promotion Temporal Availability', 'FIRST', 3, 'Promotion_Order_Level_Eligibility.dmn'),
    'ULE': ('Promotion Usage Limit Exceeded', 'FIRST', 4, 'Promotion_Order_Level_Eligibility.dmn'),
    'TPD': ('Promotion Tiered Percent Discount Selection', 'FIRST', 3, 'Volume_and_Tiered_Pricing.dmn'),
    'VTS': ('Price List Volume Adjustment Tier Selection', 'FIRST', 3, 'Volume_and_Tiered_Pricing.dmn'),
    'TVV': ('Price Adjustment Tier Validity Violations', 'COLLECT', 5, 'Volume_and_Tiered_Pricing.dmn'),
}
LITERALS = {
    'CGM': ('Customer Group Match Count', 'Customer_Segment_Eligibility.dmn'),
    'PCO': ('Prior Completed Order Count', 'Customer_Segment_Eligibility.dmn'),
    'EMN': ('Effective Minimum Amount Threshold', 'Promotion_Order_Level_Eligibility.dmn'),
    'EMX': ('Effective Maximum Amount Threshold', 'Promotion_Order_Level_Eligibility.dmn'),
    'TVR': ('Price Adjustment Tier Validity', 'Volume_and_Tiered_Pricing.dmn'),
}

FIELDS = ['test_id', 'suite', 'title', 'covers', 'feasibility', 'arrange', 'act', 'expected', 'notes', 'dmn_inputs']
CASES = []


def case(test_id, title, covers, arrange, act, expected, inputs, feas='API', notes='', predicted=''):
    CASES.append({'test_id': test_id, 'suite': test_id.split('-')[0], 'title': title, 'covers': covers,
                  'feasibility': feas, 'arrange': arrange, 'act': act, 'expected': expected,
                  'notes': notes, 'dmn_inputs': inputs, 'predicted': predicted})


# ------------------------------------------------------------------ ITE
ITE_ACT = 'Guest cart with one item at the given price; POST discount_codes with the coupon.'
ITE_ARR = 'Coupon promotion: rule item_total {%s}; action create_adjustment, flat_percent_item_total 10%%.'


def ite(tid, title, covers, op_min, amin, op_max, amax, total, eligible, notes=''):
    rule = f'amount_min {amin} operator_min {op_min}' + (f', amount_max {amax} operator_max {op_max}' if amax else ', no max')
    exp = (f'Eligible: discount {round(total * 0.10 + 1e-9, 2):.2f} applied.' if eligible
           else 'Not eligible: no discount; code parked with warning coupon_code_not_eligible.')
    case(tid, title, covers, ITE_ARR % rule, f'Item total {total:.2f}. ' + ITE_ACT, exp,
         [{'decision': 'ITE', 'inputs': {'operatorMin': op_min, 'amountMin': amin, 'operatorMax': op_max,
                                         'amountMax': amax, 'amountMaxSet': amax is not None,
                                         'itemTotal': total}}], notes=notes)


ite('ITE-01', 'Above inclusive minimum, no maximum', 'ITE.R1 RC; EMN', 'gte', 100, None, None, 150.00, True)
ite('ITE-02', 'Exactly on inclusive minimum', 'ITE.R1 BV; EMN', 'gte', 100, None, None, 100.00, True)
ite('ITE-03', 'One cent below inclusive minimum', 'ITE.R2 BV; EMN', 'gte', 100, None, None, 99.99, False)
ite('ITE-04', 'On a strict minimum (effective min = min + 0.01)', 'ITE.R2 BV; EMN', 'gt', 100, None, None, 100.00, False)
ite('ITE-05', 'One cent above a strict minimum', 'ITE.R1 BV; EMN', 'gt', 100, None, None, 100.01, True)
ite('ITE-06', 'Inside an inclusive range', 'ITE.R3 RC; EMN; EMX', 'gte', 50, 'lte', 200, 150.00, True)
ite('ITE-07', 'On an inclusive maximum', 'ITE.R3 BV; EMX', 'gte', 50, 'lte', 200, 200.00, True)
ite('ITE-08', 'On a strict maximum (effective max = max - 0.01)', 'ITE.R4 BV; EMX', 'gte', 50, 'lt', 200, 200.00, False)
ite('ITE-09', 'One cent below a strict maximum', 'ITE.R3 BV; EMX', 'gte', 50, 'lt', 200, 199.99, True)
ite('ITE-10', 'One cent below the minimum with a maximum set', 'ITE.R4 BV; EMN', 'gte', 50, 'lte', 200, 49.99, False)
ite('ITE-11', 'Above the maximum', 'ITE.R4 RC; EMX', 'gte', 50, 'lte', 200, 250.00, False)
ite('ITE-12', 'One cent above a strict minimum, maximum set', 'ITE.R3 BV; EMN', 'gt', 50, 'lte', 200, 50.01, True)
ite('ITE-13', 'On a strict minimum, maximum set', 'ITE.R4 BV; EMN', 'gt', 50, 'lte', 200, 50.00, False)

# ------------------------------------------------------------------ TAV
TAV_ARR = 'Coupon promotion, no rules, flat 10%%; starts_at %s, expires_at %s.'
TAV_ACT = 'Guest cart, one item 50.00; POST discount_codes.'


def tav(tid, title, covers, starts, expires, status, feas='API', notes='', predicted='', starts_txt=None):
    applied = status == 'ACTIVE'
    exp = {'ACTIVE': 'ACTIVE: coupon accepted, discount 5.00.',
           'NOT_YET_STARTED': 'NOT_YET_STARTED: coupon refused, and the refusal says the promotion has not started.',
           'EXPIRED': 'EXPIRED: coupon refused as expired.'}[status]
    fmt = lambda m: 'not set' if m is None else (f'now {m:+d} min')
    case(tid, title, covers, TAV_ARR % (starts_txt or fmt(starts), fmt(expires)), TAV_ACT, exp,
         [{'decision': 'TAV', 'inputs': {'evaluationTime': 0, 'startsAt': starts,
                                         'expiresAtSet': expires is not None, 'expiresAt': expires}}],
         feas=feas, notes=notes, predicted=predicted)


NYS_NOTE = ('Spree answers 422 coupon_code_expired ("The coupon code is expired") for a promotion that has not '
            'started yet (Promotion#expired? is true before starts_at), so NOT_YET_STARTED and EXPIRED look the '
            'same from outside. Verdict PARTIAL if the coupon is refused with that message.')
tav('TAV-01', 'Promotion starts tomorrow', 'TAV.R1 RC', 1440, 14400, 'NOT_YET_STARTED', notes=NYS_NOTE,
    predicted='message does not distinguish NOT_YET_STARTED')
tav('TAV-02', 'Promotion expired yesterday', 'TAV.R2 RC', -14400, -1440, 'EXPIRED')
tav('TAV-03', 'Promotion running, expiry set', 'TAV.R3 RC', -1440, 14400, 'ACTIVE')
tav('TAV-04', 'Promotion running, no expiry, no start given', 'TAV.R3 RC', -1, None, 'ACTIVE',
    starts_txt='not sent (Spree sets it to the creation time)',
    notes='DMN startsAt = creation time, which is before the evaluation time.')
tav('TAV-05', 'Starts in 2 minutes', 'TAV.R1 BV', 2, None, 'NOT_YET_STARTED', feas='API-T', notes=NYS_NOTE,
    predicted='message does not distinguish NOT_YET_STARTED')
tav('TAV-06', 'Started 2 minutes ago, expires in 2 minutes', 'TAV.R3 BV', -2, 2, 'ACTIVE', feas='API-T',
    notes='Boundary resolution is 2 minutes: HTTP round trips make second-level boundaries uncontrollable.')
tav('TAV-07', 'Expired 2 minutes ago', 'TAV.R2 BV', -1440, -2, 'EXPIRED', feas='API-T')
tav('TAV-08', 'Starts tomorrow and expired yesterday', 'TAV.R1 HP', 1440, -1440, 'NOT_YET_STARTED', feas='NR',
    notes='Not reachable: Spree validates expires_at >= starts_at, so the promotion cannot be created. '
          'The test sends it and records the refusal.',
    predicted='precondition refused (422)')

# ------------------------------------------------------------------ ULE
ULE_ACT = 'Then a new guest cart, one item 50.00; POST discount_codes.'


def ule(tid, title, covers, limit, uses, exceeded, feas='API', notes='', predicted=''):
    lim = 'no usage_limit' if limit is None else f'usage_limit {limit}'
    arr = f'Coupon promotion, flat 10%, {lim}; {uses} guest checkout(s) completed with the coupon.'
    exp = ('Exceeded: coupon refused (coupon_code_max_usage).' if exceeded
           else 'Not exceeded: coupon accepted, discount 5.00.')
    case(tid, title, covers, arr, ULE_ACT, exp,
         [{'decision': 'ULE', 'inputs': {'usageLimitSet': limit is not None, 'usageLimit': limit,
                                         'adjustedCreditsCount': uses}}],
         feas=feas, notes=notes, predicted=predicted)


ule('ULE-01', 'No usage limit after one use', 'ULE.R1 RC', None, 1, False)
LIMIT0 = ('Not reachable: Spree validates usage_limit > 0 (Promotion validates numericality greater_than 0), '
          'so a limit of 0 or less cannot be configured. The DMN guard row has no Spree counterpart.')
ule('ULE-02', 'Usage limit 0', 'ULE.R2 BV', 0, 0, False, feas='NR', notes=LIMIT0,
    predicted='precondition refused (422)')
ule('ULE-03', 'Usage limit -1', 'ULE.R2 RC', -1, 0, False, feas='NR', notes=LIMIT0,
    predicted='precondition refused (422)')
ule('ULE-04', 'Limit 1 reached', 'ULE.R3 BV', 1, 1, True)
ule('ULE-05', 'Limit 2, one use', 'ULE.R4 BV', 2, 1, False)
ule('ULE-06', 'Limit 2 reached', 'ULE.R3 RC', 2, 2, True)
ule('ULE-07', 'Limit 1, unused', 'ULE.R4 BV', 1, 0, False)

# ------------------------------------------------------------------ TPD
TPD_ARR = ('Coupon promotion, no rules; action create_adjustment, calculator tiered_percent '
           '{base_percent 5, tiers {200: 10, 500: 20}}.')


def tpd(tid, title, covers, amount, pct):
    disc = round(amount * pct / 100 + 1e-9, 2)
    case(tid, title, covers, TPD_ARR, f'Guest cart, one item {amount:.2f}; POST discount_codes.',
         f'{pct}% selected: discount {disc:.2f}.',
         [{'decision': 'TPD', 'inputs': {'orderAmount': amount, 'basePercent': 5}}])


tpd('TPD-01', 'Order 600', 'TPD.R1 RC; TPD.R1 HP', 600.00, 20)
tpd('TPD-02', 'Order exactly 500', 'TPD.R1 BV; TPD.R1 HP', 500.00, 20)
tpd('TPD-03', 'Order 499.99', 'TPD.R2 BV', 499.99, 10)
tpd('TPD-04', 'Order 300', 'TPD.R2 RC', 300.00, 10)
tpd('TPD-05', 'Order exactly 200', 'TPD.R2 BV', 200.00, 10)
tpd('TPD-06', 'Order 199.99', 'TPD.R3 BV', 199.99, 5)
tpd('TPD-07', 'Order 100', 'TPD.R3 RC', 100.00, 5)

# ------------------------------------------------------------------ CGE
CG_ARR = ('Groups G1, G2, G3; customer A in G1, customer B in G1+G2, customer N in no group. '
          'Coupon promotion: rule customer_group {%s}; flat 10%%.')


def cge(tid, title, covers, who, targets, cust_groups, eligible, notes=''):
    present = who != 'guest'
    match = len(set(cust_groups) & set(targets))
    act = ('Guest cart' if not present else f'Customer {who} (logged in) cart') + ', one item 50.00; POST discount_codes.'
    exp = 'Eligible: discount 5.00.' if eligible else 'Not eligible: no discount (warning coupon_code_not_eligible).'
    case(tid, title, covers, CG_ARR % ('customer_group_ids ' + ('+'.join(targets) if targets else '[] (none)')),
         act, exp,
         [{'decision': 'CGE', 'inputs': {'customerIdPresent': present,
                                         'promotionTargetGroupsConfigured': bool(targets),
                                         'matchingCustomerGroupCount': match},
           'literal_inputs': {'customerGroupIds': cust_groups, 'promotionTargetGroupIds': targets}}],
         notes=notes)


cge('CGE-01', 'Guest cart, groups targeted', 'CGE.R1 RC', 'guest', ['G1'], [], False)
cge('CGE-02', 'Rule with no target groups', 'CGE.R2 RC', 'A', [], ['G1'], False)
cge('CGE-03', 'Customer in the targeted group', 'CGE.R3 RC; CGM', 'A', ['G1'], ['G1'], True)
cge('CGE-04', 'Partial overlap of groups', 'CGE.R3 RC; CGM', 'B', ['G2', 'G3'], ['G1', 'G2'], True)
cge('CGE-05', 'Customer in another group only', 'CGE.R4 RC; CGM', 'A', ['G2', 'G3'], ['G1'], False)
cge('CGE-06', 'Customer in no group', 'CGE.R4 RC; CGM', 'N', ['G1'], [], False)
cge('CGE-07', 'Guest cart, no target groups', 'CGE.R1 HP', 'guest', [], [], False,
    notes='Rows 1 and 2 both match; FIRST picks row 1. Same observable result.')

# ------------------------------------------------------------------ FOE
FO_ARR = 'Coupon promotion: rule first_order; flat 10%. '


def foe(tid, title, covers, arrange, act, present, prior, eligible, notes='', predicted=''):
    exp = 'Eligible: discount 5.00.' if eligible else 'Not eligible: no discount (warning coupon_code_not_eligible).'
    case(tid, title, covers, FO_ARR + arrange, act, exp,
         [{'decision': 'FOE', 'inputs': {'userOrEmailPresent': present, 'priorCompletedOrderCount': prior}}],
         notes=notes, predicted=predicted)


foe('FOE-01', 'Guest without email', 'FOE.R1 RC; FOE.R1 HP', 'Guest cart, no email.',
    'Item 50.00; POST discount_codes.', False, 0, False,
    notes='Rows 1 and 2 both match (no orders); FIRST picks row 1.')
foe('FOE-02', 'Guest with a new email', 'FOE.R2 RC; PCO', 'Guest cart; PATCH cart email (never ordered).',
    'Item 50.00; POST discount_codes.', True, 0, True)
foe('FOE-03', 'New customer, no orders', 'FOE.R2 BV; PCO', 'Registered customer with no orders.',
    'Logged-in cart, item 50.00; POST discount_codes.', True, 0, True)
foe('FOE-04', 'Customer with one completed order', 'FOE.R3 BV; PCO',
    'Registered customer completes one order (no coupon).',
    'New logged-in cart, item 50.00; POST discount_codes.', True, 1, False)
foe('FOE-05', 'Guest email with one completed guest order', 'FOE.R3 RC; PCO',
    'Guest checkout completed with email E (no coupon).',
    'New guest cart with email E, item 50.00; POST discount_codes.', True, 1, False)
foe('FOE-06', 'Customer whose email has a completed guest order', 'FOE.R3 RC; PCO',
    'Guest checkout completed with email E (no coupon); then a customer registers with email E.',
    'Logged-in cart for that customer, item 50.00; POST discount_codes.', True, 1, False,
    notes='DMN Prior Completed Order Count counts orders matching the customer OR the email. Spree\'s '
          'FirstOrder rule counts only the account\'s own orders when a customer is logged in '
          '(user.orders.complete), so the earlier guest order may be missed.',
    predicted='Spree may accept the coupon (counts only the account\'s orders)')

# ------------------------------------------------------------------ OUP
OU_ARR = 'Coupon promotion: rule one_use_per_user; flat 10%. '


def oup(tid, title, covers, arrange, act, present, uses, eligible, notes=''):
    exp = 'Eligible: discount 5.00.' if eligible else 'Not eligible: no discount (warning coupon_code_not_eligible).'
    case(tid, title, covers, OU_ARR + arrange, act, exp,
         [{'decision': 'OUP', 'inputs': {'customerPresent': present, 'priorPromotionUsageCount': uses}}],
         notes=notes)


oup('OUP-01', 'Guest cart', 'OUP.R1 RC; OUP.R1 HP', 'Guest cart, no email.', 'Item 50.00; POST discount_codes.',
    False, 0, False, notes='Rows 1 and 2 both match; FIRST picks row 1.')
oup('OUP-02', 'Customer who never used it', 'OUP.R2 RC; OUP.R2 BV', 'Registered customer C.',
    'Logged-in cart, item 50.00; POST discount_codes; then complete the checkout.', True, 0, True)
oup('OUP-03', 'Same customer after one use', 'OUP.R3 RC; OUP.R3 BV', 'Customer C completed OUP-02 with the coupon.',
    'New logged-in cart for C, item 50.00; POST discount_codes.', True, 1, False)
oup('OUP-04', 'Guest who gives an email', 'OUP.R1 RC', 'Guest cart with an email set.',
    'Item 50.00; POST discount_codes.', False, 0, False)

# ------------------------------------------------------------------ VTS
VT_ARR = ('Catalog assigned to group GV and active, owning a price list with price_adjustment_percentage -5 and '
          'tiers {50: -10, 100: -20}; product base price 10.00 in the catalog; customer V in GV, logged in.')


def vts(tid, title, covers, qty, pct, act=None, notes=''):
    price = round(10.0 * (1 + pct / 100.0) + 1e-9, 2)
    case(tid, title, covers, VT_ARR, act or f'New cart for V; add the product with quantity {qty}.',
         f'Adjustment {pct}%: line unit price {price:.2f}.',
         [{'decision': 'VTS', 'inputs': {'purchaseQuantity': qty, 'priceListBasePercentage': -5}}], notes=notes)


vts('VTS-01', 'Quantity exactly 100', 'VTS.R1 BV; VTS.R1 HP', 100, -20)
vts('VTS-02', 'Quantity 150', 'VTS.R1 RC; VTS.R1 HP', 150, -20)
vts('VTS-03', 'Quantity 99', 'VTS.R2 BV', 99, -10)
vts('VTS-04', 'Quantity exactly 50', 'VTS.R2 BV', 50, -10)
vts('VTS-05', 'Quantity 49', 'VTS.R3 BV', 49, -5)
vts('VTS-06', 'Quantity 1', 'VTS.R3 RC', 1, -5,
    notes='Spree applies tiers only from quantity 2 (band_for); below that the list percentage applies, '
          'which is also what DMN row 3 gives.')
vts('VTS-07', 'Quantity raised from 49 to 100 in the cart', 'VTS.R1 RC', 100, -20,
    act='New cart for V; add quantity 49, then PATCH the line to quantity 100.')

# ------------------------------------------------------------------ TVV
TV_ARR = 'Catalog (not activated) owning a price list; PATCH price_lists/:id with the complete tier list.'


def tvv(tid, title, covers, tiers, reasons, notes=''):
    exp = ('Valid: 200, tiers saved as sent.' if not reasons else
           '422 validation_error naming: ' + '; '.join(reasons) + '. Stored tiers unchanged.')
    tier_txt = ', '.join(f'{{min {t[0]}, pct {t[1]}}}' for t in tiers) if len(tiers) <= 3 else f'{len(tiers)} valid tiers'
    ins = [{'decision': 'TVV', 'inputs': {'minQuantity': t[0], 'percentage': t[1],
                                          'siblingTierCount': len(tiers) - 1}} for t in tiers[:1]]
    case(tid, title, covers, TV_ARR, f'Tiers: {tier_txt}.', exp, ins, notes=notes)


tvv('TVV-01', 'Minimum quantity 1', 'TVV.R1 BV; TVR', [(1, -10)], ['min_quantity must be greater than 1'])
tvv('TVV-02', 'Minimum quantity 2', 'TVR', [(2, -10)], [],
    notes='Boundary partner of TVV-01: no violation row fires, Tier Validity = true.')
tvv('TVV-03', 'Percentage -100', 'TVV.R2 BV; TVR', [(5, -100)], ['percentage must be greater than -100'])
tvv('TVV-04', 'Percentage -99.99', 'TVR', [(5, -99.99)], [], notes='Boundary partner of TVV-03.')
tvv('TVV-05', 'Percentage 1000', 'TVV.R3 BV; TVR', [(5, 1000)], ['percentage must be less than 1000'])
tvv('TVV-06', 'Percentage 999.99', 'TVR', [(5, 999.99)], [], notes='Boundary partner of TVV-05.')
tvv('TVV-07', 'Percentage 0', 'TVV.R4 RC; TVR', [(5, 0)], ['percentage must be other than 0'])
tvv('TVV-08', 'Eleven tiers', 'TVV.R5 BV; TVR', [(2 + i, -1 - i) for i in range(11)],
    ['at most 10 quantity tiers'], notes='Each tier has 10 siblings.')
tvv('TVV-09', 'Ten tiers', 'TVR', [(2 + i, -1 - i) for i in range(10)], [],
    notes='Boundary partner of TVV-08: each tier has 9 siblings.')
tvv('TVV-10', 'Minimum 1 and percentage 0 together', 'TVV.R1 RC; TVV.R4 RC; TVR', [(1, 0)],
    ['min_quantity must be greater than 1', 'percentage must be other than 0'],
    notes='COLLECT: both reasons must be reported.')
tvv('TVV-11', 'Minimum 0 and percentage -150 together', 'TVV.R1 RC; TVV.R2 RC; TVR', [(0, -150)],
    ['min_quantity must be greater than 1', 'percentage must be greater than -100'],
    notes='COLLECT: both reasons must be reported.')
tvv('TVV-12', 'Minimum 1 and percentage 1000 together', 'TVV.R1 RC; TVV.R3 RC; TVR', [(1, 1000)],
    ['min_quantity must be greater than 1', 'percentage must be less than 1000'],
    notes='COLLECT: both reasons must be reported.')

BY_ID = {c['test_id']: c for c in CASES}


def write_csv(path):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for c in CASES:
            row = {k: c[k] for k in FIELDS}
            row['dmn_inputs'] = json.dumps(c['dmn_inputs'])
            w.writerow(row)


if __name__ == '__main__':
    if '--write-csv' in sys.argv:
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'test_cases.csv')
        write_csv(os.path.normpath(out))
        print(f'wrote {len(CASES)} cases to {os.path.normpath(out)}')
    else:
        print(f'{len(CASES)} cases')
