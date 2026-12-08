"""Step 3 of the Spree pilot: add the context Spree's workflows need to reach the loaded rows.

Rule: no value BRIDGE generated as a DMN rule input is changed (customer presence, email, completion date,
item total, start/expiry dates, usage limit, line-item quantity, which discount rows exist and what they
point at). Every change is logged in completion/completion_log.csv with old value, new value and why.
Raw generated values that are not rule inputs but that Spree's database refuses are changed only where
unavoidable and flagged `raw_value_change`.

SQL is used where the Admin API would run Spree's model callbacks over the generated row (for example
Promotion's before_validation sets a NULL starts_at to "now", and its validation refuses usage_limit 0):
those callbacks would rewrite or refuse generated rule inputs. Everything else goes through the API.

Usage: python complete_context.py
"""
import csv
import json
import os
import sqlite3
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import spree_api  # noqa: E402

PSQL = r'D:\thesis_revision\case_study_4_spree\spree_env\pgsql\bin\psql.exe'
DB = ['-h', 'localhost', '-p', '5433', '-U', 'postgres', '-d', 'spree_development']
ENV = r'D:\thesis_revision\case_study_4_spree\spree_env'
OUT = os.path.join(HERE, 'completion')
LOG = []


def psql(sql):
    p = subprocess.run([PSQL, *DB, '-At', '-v', 'ON_ERROR_STOP=1', '-c', sql], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f'{sql[:200]} -> {p.stderr.strip()}')
    return p.stdout.strip()


def log(step, table, ids, column, old, new, kind, rule_input, reason):
    LOG.append({'step': step, 'table': table, 'ids': ids, 'column': column, 'old': old, 'new': new,
                'kind': kind, 'feeds_rule_input': rule_input, 'reason': reason})


def main():
    os.makedirs(OUT, exist_ok=True)
    gen = sqlite3.connect(os.path.join(HERE, 'spree_merged.db'))
    store_id = psql("SELECT id FROM spree_stores ORDER BY id LIMIT 1")
    order_ids = [r[0] for r in gen.execute('SELECT id FROM SPREE_ORDERS ORDER BY id')]
    promo_ids = [r[0] for r in gen.execute('SELECT id FROM SPREE_PROMOTIONS ORDER BY id')]
    completed = [r[0] for r in gen.execute('SELECT id FROM SPREE_ORDERS WHERE completed_at IS NOT NULL')]
    customer_ids = [r[0] for r in gen.execute('SELECT DISTINCT user_id FROM SPREE_ORDERS WHERE user_id IS NOT NULL')]

    # C1 customers the generated orders point at
    for cid in customer_ids:
        psql(f"INSERT INTO spree_customers (id, email, accepts_email_marketing, created_at, updated_at) VALUES "
             f"({cid}, 'bridge-customer-{cid}@example.test', false, now(), now()) ON CONFLICT (id) DO NOTHING")
    psql("SELECT setval('spree_customers_id_seq', GREATEST((SELECT MAX(id) FROM spree_customers), "
         "(SELECT last_value FROM spree_customers_id_seq)))")
    log('C1', 'spree_customers', ','.join(map(str, customer_ids)), '(new rows)', '-', 'email, timestamps',
        'context', 'no (the input is the order\'s customer reference, unchanged)',
        'The generated orders reference customers 1 and 10000001, but the generated database has no customer '
        'table. Spree resolves order.customer from this row; without it a customer id is a dangling number.')

    # C2 orders: store, currency, number; Spree's status for completed orders
    psql(f"UPDATE spree_orders SET store_id={store_id}, currency='USD', number='B'||id "
         f"WHERE id IN ({','.join(map(str, order_ids))})")
    log('C2', 'spree_orders', 'all 25', 'store_id, currency, number', 'NULL', f'{store_id}, USD, B<id>', 'context',
        'no', 'Spree scopes orders to a store (the Admin API and the first-order rule read store.orders); '
              'money needs a currency; the admin finds orders by number.')
    psql(f"UPDATE spree_orders SET status='placed' WHERE id IN ({','.join(map(str, completed))})")
    log('C2b', 'spree_orders', ','.join(map(str, completed)), 'status', 'draft (column default)', 'placed',
        'context', 'no (completion is read from completed_at, unchanged)',
        'Generated status was NULL, so the column default "draft" applied to orders that have a completion '
        'date. "placed" is the status Spree gives a completed order.')

    # C3 promotions: store link, name, code (coupon path); SQL so Promotion callbacks do not run
    for pid in promo_ids:
        psql(f"UPDATE spree_promotions SET store_id={store_id}, name='BRIDGE promotion {pid}', code='bridge{pid}' "
             f"WHERE id={pid}")
        psql(f"INSERT INTO spree_promotions_stores (promotion_id, store_id, created_at, updated_at) "
             f"SELECT {pid}, {store_id}, now(), now() WHERE NOT EXISTS (SELECT 1 FROM spree_promotions_stores "
             f"WHERE promotion_id={pid} AND store_id={store_id})")
    log('C3', 'spree_promotions', 'all 8', 'store link, name, code', 'NULL', f'store {store_id}, BRIDGE promotion <id>, bridge<id>',
        'context', 'no (starts_at, expires_at, usage_limit unchanged)',
        'Spree looks coupons up in store.promotions by code, lower-cased (Promotion#downcase_code runs before save; SQL bypasses it, so the code is written lower-case). Done in SQL: an Admin API update would run '
        'Promotion callbacks that set a NULL starts_at to "now" and refuse usage_limit 0, i.e. rewrite or reject '
        'generated rule inputs.')

    # C4 actions: generated actions have type NULL; promotions without actions get one
    acts = {r[0]: r[1] for r in gen.execute('SELECT id, promotion_id FROM SPREE_PROMOTION_ACTIONS')}
    yaml = "---\n:flat_percent: 10\n"
    for aid in acts:
        psql(f"UPDATE spree_promotion_actions SET type='Spree::Promotion::Actions::CreateAdjustment', "
             f"created_at=COALESCE(created_at, now()), updated_at=COALESCE(updated_at, now()) WHERE id={aid}")
    added = []
    for pid in promo_ids:
        if pid not in acts.values():
            aid = psql(f"INSERT INTO spree_promotion_actions (promotion_id, type, created_at, updated_at) VALUES "
                       f"({pid}, 'Spree::Promotion::Actions::CreateAdjustment', now(), now()) RETURNING id").split()[0]
            added.append(aid)
    all_actions = list(acts) + [int(a) for a in added]
    for aid in all_actions:
        psql(f"INSERT INTO spree_calculators (type, calculable_type, calculable_id, preferences, created_at, updated_at) "
             f"SELECT 'Spree::Calculator::FlatPercentItemTotal', 'Spree::PromotionAction', {aid}, $${yaml}$$, now(), now() "
             f"WHERE NOT EXISTS (SELECT 1 FROM spree_calculators WHERE calculable_type='Spree::PromotionAction' "
             f"AND calculable_id={aid})")
    log('C4', 'spree_promotion_actions', ','.join(map(str, acts)), 'type', 'NULL',
        'Spree::Promotion::Actions::CreateAdjustment', 'context',
        'no (the usage count reads which discount rows point at these actions, unchanged)',
        'An action with no type cannot be instantiated; the coupon handler needs an action to apply.')
    log('C4b', 'spree_promotion_actions + spree_calculators', 'new: ' + ','.join(added) + '; calculators for all',
        '(new rows)', '-', 'one CreateAdjustment action per action-less promotion; flat 10% calculator',
        'context', 'no (new actions carry no discount rows, so no usage count changes)',
        'Spree treats a code whose promotion has no actions as unknown; the calculator makes an applied coupon '
        'visible as a 10% discount.')

    # C5 discount rows: refused by Spree's CHECK (amount <= 0); load with the sign flipped
    rows = gen.execute('SELECT * FROM SPREE_DISCOUNTS ORDER BY id')
    names = [d[0] for d in rows.description]
    for r in rows.fetchall():
        d = dict(zip(names, r))
        cols = {k: v for k, v in d.items() if v is not None}
        cols['amount'] = -abs(cols['amount'])
        vals = ', '.join(str(v) if isinstance(v, (int, float)) else "'" + str(v) + "'" for v in cols.values())
        psql(f"INSERT INTO spree_discounts ({', '.join(cols)}, created_at, updated_at) VALUES ({vals}, now(), now()) "
             f"ON CONFLICT (id) DO NOTHING")
    log('C5', 'spree_discounts', 'all 15', 'amount', '1', '-1', 'raw_value_change',
        'no (the counts read only which rows exist and their order/action links, unchanged)',
        'Spree refuses every generated discount row: CHECK chk_spree_discounts_amount_nonpositive (amount <= 0), '
        'a constraint also declared in the thesis schema snapshot. kind "X" and label "X" kept as generated.')
    log('C5b', 'spree_discounts', 'all 15', 'created_at, updated_at', 'NULL', 'run time', 'context', 'no',
        'NOT NULL timestamps the generator left empty.')

    with open(os.path.join(OUT, 'completion_log.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(LOG[0]))
        w.writeheader()
        w.writerows(LOG)
    print(f'{len(LOG)} completion entries written')


if __name__ == '__main__':
    main()
