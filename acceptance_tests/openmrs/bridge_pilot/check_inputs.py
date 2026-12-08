"""Pilot step 3c: proves which generated values reached OpenMRS's database unchanged.

    python check_inputs.py <bridge.db> <context_log.csv> <out_dir>

Compares every generated row and column with what is stored in `openmrs_bridge`, after undoing only the format
conversions F1-F4 of load_bridge_db.py. Every difference must be explained by a logged context entry (C1-C6);
differences in a column that is a DMN rule input (any column the OpenMRS DMN variable resolution reads) are listed
separately with the subject rows they belong to. Writes input_check.csv and input_check.txt.
"""
import csv
import datetime
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import omdb  # noqa: E402

OFFSET = 1_000_000_000
DB, CTX_LOG, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
REPO = r'D:\maheen\THesisCODE\.claude\worktrees\lucid-ellis-8b596d'
TARGET = 'openmrs_bridge'
os.makedirs(OUT, exist_ok=True)

# DMN input columns: every column the OpenMRS variable resolutions read
compiled = json.load(open(os.path.join(REPO, 'generator', 'compiled_constraints.json'), encoding='utf-8'))
input_cols = set()
for rec in compiled:
    if rec.get('case_study') != 'OpenMRS':
        continue
    for res in (rec.get('variable_resolution') or {}).values():
        if res.get('table') and res.get('column'):
            input_cols.add((res['table'].lower(), res['column'].lower()))
        for cc in res.get('candidate_columns') or []:
            input_cols.add((cc['table'].lower(), cc['column'].lower()))
        for key in ('value_column', 'pattern_column'):
            if isinstance(res.get(key), dict):
                input_cols.add((res[key]['table'].lower(), res[key]['column'].lower()))
        if res.get('kind') == 'derived_aggregate' and res.get('filter_text'):
            for col in re.findall(r'\b([a-z_]+)\s*(?:=|<|>|IS)', res['filter_text']):
                input_cols.add((res['table'].lower(), col.lower()))

ctx = {}
for r in csv.DictReader(open(CTX_LOG, encoding='utf-8')):
    ctx[(r['table'], str(r['id']), r['column'])] = r['code']

src = sqlite3.connect(DB)
tables = [r[0] for r in src.execute("select name from sqlite_master where type='table'")]
pk = {}
for t, c in omdb.query("select table_name, column_name from information_schema.key_column_usage where "
                       f"table_schema='{TARGET}' and constraint_name='PRIMARY'"):
    pk.setdefault(t, []).append(c)
coltype = {}
for t, c, ct in omdb.query("select table_name, column_name, column_type from information_schema.columns where "
                           f"table_schema='{TARGET}'"):
    coltype.setdefault(t, {})[c] = ct
fk_target = {}
for t, c, rt in omdb.query("select table_name, column_name, referenced_table_name from information_schema."
                           f"key_column_usage where table_schema='{TARGET}' and referenced_table_name is not null"):
    fk_target[(t, c)] = rt
gen = {t.lower() for t in tables}
load_day0 = None
for line in open(os.path.join(os.path.dirname(CTX_LOG), 'load_summary.txt'), encoding='utf-8'):
    m = re.search(r'day 0 = (\d{4}-\d{2}-\d{2})', line)
    if m:
        load_day0 = datetime.date.fromisoformat(m.group(1))


def expected(t, c, v):
    """The value F1-F4 alone would store for generated value v."""
    if v is None:
        return None
    ct = coltype.get(t, {}).get(c, '')
    shifted = (c in pk.get(t, []) and len(pk.get(t, [])) == 1) or fk_target.get((t, c)) in gen
    if shifted and isinstance(v, (int, float)) and float(v).is_integer():
        return str(int(v) + OFFSET)
    if ct == 'tinyint(1)' and isinstance(v, str) and v.lower() in ('true', 'false'):
        return '1' if v.lower() == 'true' else '0'
    if (ct == 'date' or ct.startswith('datetime')) and isinstance(v, (int, float)):
        d = load_day0 + datetime.timedelta(days=int(v))
        return d.isoformat() if ct == 'date' else f'{d.isoformat()} 00:00:00'
    if isinstance(v, float):
        return v
    return str(v)


def same(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, str) and isinstance(b, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', a)             and b == a + ' 00:00:00':
        return True  # a text date stored in a datetime column
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)


rows, unexplained, input_diffs = [], 0, []
for T in tables:
    t = T.lower()
    cols = [r[1] for r in src.execute(f'pragma table_info("{T}")')]
    key = pk.get(t, [None])[0]
    names = [r[0] for r in omdb.query(f"select column_name from information_schema.columns where "
                                      f"table_schema='{TARGET}' and table_name='{t}' order by ordinal_position")]
    loaded = {r[names.index(key)]: dict(zip(names, r))
              for r in omdb.query(f'select * from `{t}` where `{key}` >= {OFFSET}', db=TARGET)}
    for row in src.execute(f'select * from "{T}"'):
        g = dict(zip([c.lower() for c in cols], row))
        rid = g.get(key)
        db_key = expected(t, key, rid)
        if not isinstance(db_key, str) or db_key not in loaded:
            continue  # rows not loaded (generated users, datatype names); listed in load_report.csv
        stored = loaded[db_key]
        for c, v in g.items():
            exp = expected(t, c, v)
            got = stored.get(c)
            if same(exp, got):
                continue
            code = ctx.get((t, str(rid), c), '')
            is_input = (t, c) in input_cols
            if not code:
                unexplained += 1
            rows.append({'table': t, 'generated_id': rid, 'column': c, 'generated_value': v, 'stored_value': got,
                         'explained_by': code or 'UNEXPLAINED', 'dmn_input_column': is_input})
            if is_input:
                input_diffs.append(rows[-1])

with open(os.path.join(OUT, 'input_check.csv'), 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=['table', 'generated_id', 'column', 'generated_value', 'stored_value',
                                       'explained_by', 'dmn_input_column'])
    w.writeheader()
    w.writerows(rows)
summary = {}
for r in rows:
    k = (r['explained_by'], r['table'], r['column'], str(r['generated_value']), str(r['stored_value']),
         r['dmn_input_column'])
    summary[k] = summary.get(k, 0) + 1
lines = [f'differences between generated and stored values (after undoing F1-F4): {len(rows)}',
         f'unexplained by the context log: {unexplained}', '',
         'count  context  table.column  generated -> stored  [DMN input column?]']
for k, n in sorted(summary.items()):
    lines.append(f'{n:5d}  {k[0]:7s}  {k[1]}.{k[2]}  {k[3]!r} -> {k[4]!r}  {"[DMN input]" if k[5] else ""}')
lines += ['', 'differences in DMN input columns, by row:']
for r in input_diffs:
    lines.append(f"  {r['table']} {r['generated_id']}: {r['column']} {r['generated_value']!r} -> "
                 f"{r['stored_value']!r} ({r['explained_by']})")
open(os.path.join(OUT, 'input_check.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('\n'.join(lines[:60]))
