"""Load BRIDGE's generated Spree database (SQLite) into the real Spree's PostgreSQL.

Step 2 of the Spree pilot (same method as the jBilling pilot):
  pass A  "as generated": every row inserted with exactly its generated values, each in its own
          transaction that is rolled back; records which rows Spree's schema accepts.
  pass B  load: the same values, plus a value only for NOT NULL columns without a default that
          the generator left empty (logged per row); committed.

Only conversions (both passes):
  - column names follow Spree @835e1ed where the thesis schema snapshot used an older name
    (spree_orders.user_id -> customer_id); a non-null generated value in a column Spree no
    longer has is reported, not silently dropped;
  - day numbers in timestamp columns become dates: generator day 100 (the validator's
    evaluationTime override) = the run date, so every date keeps its position relative to "now";
  - NULL generated values are not inserted, so Spree's column defaults apply.

Usage:  python -I load_bridge_db.py spree_merged.db load
"""
import csv
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys

PSQL = r'D:\thesis_revision\case_study_4_spree\spree_env\pgsql\bin\psql.exe'
DB = ['-h', 'localhost', '-p', '5433', '-U', 'postgres', '-d', 'spree_development']
TODAY_DAY = 100                      # validator not_persisted override evaluationTime = 100
RUN_DATE = dt.datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
ORDER = ['SPREE_PROMOTIONS', 'SPREE_PROMOTION_ACTIONS', 'SPREE_ORDERS', 'SPREE_LINE_ITEMS',
         'SPREE_ORDER_PROMOTIONS', 'SPREE_DISCOUNTS']
RENAME = {  # thesis snapshot column -> Spree @835e1ed column
    ('spree_orders', 'user_id'): 'customer_id',
    ('spree_orders', 'promo_total'): 'discount_total',
    ('spree_orders', 'shipment_total'): 'delivery_total',
    ('spree_orders', 'item_count'): 'total_quantity',
    ('spree_orders', 'state_lock_version'): 'lock_version',
    ('spree_orders', 'special_instructions'): 'customer_note',
    ('spree_orders', 'shipment_state'): 'fulfillment_status',
    ('spree_orders', 'payment_state'): 'payment_status',
    ('spree_line_items', 'promo_total'): 'discount_total',
}


def psql(sql):
    p = subprocess.run([PSQL, *DB, '-At', '-v', 'ON_ERROR_STOP=1', '-c', sql], capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    if p.returncode:
        err = [l for l in out.splitlines() if l.startswith('ERROR')]
        out = (err[0] if err else out).replace('ERROR:  ', '')
    return p.returncode, out


def pg_columns(table):
    _, out = psql(f"select column_name, data_type, is_nullable, coalesce(column_default,'') "
                  f"from information_schema.columns where table_name='{table}'")
    cols = {}
    for line in out.splitlines():
        name, dtype, nullable, default = line.split('|')
        cols[name] = {'type': dtype, 'nullable': nullable == 'YES', 'default': default}
    return cols


def day_to_ts(day):
    """SQL expression: run date + (day - 100) days. Computed by PostgreSQL, whose timestamps reach
    year 294276 (BRIDGE generates days such as 16777216, beyond Python's year 9999)."""
    return f"(TIMESTAMP '{RUN_DATE:%Y-%m-%d %H:%M:%S}' + INTERVAL '{int(day) - TODAY_DAY} days')"


def lit(v):
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def build(table, row, cols, fill):
    """Return (column->literal, conversions, dropped, fills)."""
    values, conv, dropped, fills = {}, [], [], []
    for k in row.keys():
        v = row[k]
        if v is None:
            continue
        col = RENAME.get((table, k), k)
        if col not in cols:
            dropped.append(f'{k}={v!r}')
            continue
        if col != k:
            conv.append(f'{k}->{col}')
        if cols[col]['type'].startswith('timestamp') and isinstance(v, (int, float)):
            values[col] = day_to_ts(v)
            conv.append(f'{col}: day {v} -> run date {int(v) - TODAY_DAY:+d} days')
        else:
            values[col] = lit(v)
    if fill:
        for col, meta in cols.items():
            if col in values or meta['nullable'] or meta['default']:
                continue
            if col == 'updated_at' and 'created_at' in values:
                values[col] = values['created_at']
                fills.append(f'{col} := created_at ({values[col]})')
            elif col in ('created_at', 'updated_at'):
                values[col] = day_to_ts(TODAY_DAY)
                fills.append(f'{col} := run date')
    return values, conv, dropped, fills


def insert_sql(table, values):
    return f'INSERT INTO {table} ({", ".join(values)}) VALUES ({", ".join(values.values())})'


def main(src, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    con = sqlite3.connect(src)
    con.row_factory = sqlite3.Row
    report = []
    # re-runnable: remove rows an earlier load of this database left behind (generated ids only)
    for upper in reversed(ORDER):
        ids = [r[0] for r in con.execute(f'SELECT id FROM {upper}')]
        if ids:
            psql(f'DELETE FROM {upper.lower()} WHERE id IN ({", ".join(map(str, ids))})')
    for upper in ORDER:
        table = upper.lower()
        cols = pg_columns(table)
        for row in con.execute(f'SELECT * FROM {upper} ORDER BY id'):
            a_vals, conv, dropped, _ = build(table, row, cols, fill=False)
            rc_a, msg_a = psql(f'BEGIN; {insert_sql(table, a_vals)}; ROLLBACK;')
            b_vals, _, _, fills = build(table, row, cols, fill=True)
            rc_b, msg_b = psql(insert_sql(table, b_vals))
            report.append({'table': table, 'id': row['id'],
                           'as_generated': 'ok' if rc_a == 0 else 'rejected: ' + msg_a,
                           'loaded': 'ok' if rc_b == 0 else 'rejected: ' + msg_b,
                           'conversions': '; '.join(conv), 'not_null_fills': '; '.join(fills),
                           'dropped_non_null': '; '.join(dropped)})
    # sequences above the generated ids, so rows Spree creates later cannot collide
    seq = []
    for upper in ORDER:
        t = upper.lower()
        rc, msg = psql(f"SELECT setval(pg_get_serial_sequence('{t}','id'), GREATEST((SELECT COALESCE(MAX(id),1) FROM {t}), "
                       f"(SELECT last_value FROM {t}_id_seq)))")
        seq.append(f'{t}: {msg}')
    with open(os.path.join(out_dir, 'load_report.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(report[0]))
        w.writeheader()
        w.writerows(report)
    n_a = sum(r['as_generated'] == 'ok' for r in report)
    n_b = sum(r['loaded'] == 'ok' for r in report)
    summary = {'source': os.path.abspath(src), 'run_date_for_day_100': RUN_DATE.isoformat(),
               'rows': len(report), 'accepted_as_generated': n_a, 'loaded_after_not_null_fills': n_b,
               'rows_with_fills': sum(bool(r['not_null_fills']) for r in report),
               'rows_with_dropped_values': sum(bool(r['dropped_non_null']) for r in report),
               'sequences_after_load': seq}
    with open(os.path.join(out_dir, 'load_summary.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
