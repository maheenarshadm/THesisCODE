"""Pilot step 2: load a BRIDGE-generated OpenMRS database into a copy of OpenMRS's real MariaDB database.

    python load_bridge_db.py <bridge.db> <out_dir> --mode as_generated|with_context [--db openmrs_bridge]

Foreign keys and all MariaDB constraints stay ON. Every row is one INSERT; a failing row does not stop
the others, and rows that fail only because a parent row comes later are retried until nothing changes.

Conversions in BOTH modes (format only, nothing about a row's meaning changes):
  F1  surrogate ids: every primary key of a generated table, and every foreign key pointing at a generated
      table, is shifted by OFFSET, so generated ids cannot collide with OpenMRS's own rows (person 1, concept 1,
      obs 0 would otherwise hit built-ins or AUTO_INCREMENT's 0 rule). Relations between rows are unchanged.
  F2  day numbers in date/datetime columns: day n -> today + n days. Day 0 is the validator's evaluationTime
      (the repo's disclosed OpenMRS setting, validation_oracle/tests/openmrs_not_persisted.json), so every
      relation to "now" and between dates is kept. Text dates ('2000-01-01') are kept as they are.
  F3  the text 'true' / 'false' in boolean (tinyint(1)) columns -> 1 / 0.
  F4  a generated NULL is inserted as an explicit NULL (a column default must not replace it).

Additional context, ONLY with --mode with_context (logged in context_log.csv; none is a DMN rule input):
  C1  audit columns creator / changed_by / voided_by / retired_by -> OpenMRS's admin user (user 1);
      date_created (NOT NULL in OpenMRS, absent from the generated rows) -> load time. The generated USERS
      rows are referenced only as audit creators and are not loaded.
  C2  the placeholder 'X' in boolean columns -> 0. The validator reads 'X' as "not true" (e.g. preferred='X'
      is counted as not preferred), so this keeps every input the validator resolved for the tested subjects.
  C3  concept_datatype rows whose id is a datatype NAME ('Boolean', 'Coded', 'Date', 'Numeric', 'Text') cannot
      be stored in an integer key; concepts referring to them get OpenMRS's own datatype of that name.
  C4  obs.status 'X' (not an OpenMRS status) -> 'FINAL', OpenMRS's default status.
Writes load_report.csv (table, generated id, result, reason), load_summary.txt and context_log.csv.
"""
import csv
import datetime
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import omdb  # noqa: E402

OFFSET = 1_000_000_000
AUDIT_FKS = {'creator', 'changed_by', 'voided_by', 'retired_by'}
AUDIT_DATES = {'date_created'}

args = sys.argv[1:]
DB, OUT = args[0], args[1]
MODE = args[args.index('--mode') + 1]
TARGET = args[args.index('--db') + 1] if '--db' in args else 'openmrs_bridge'
assert MODE in ('as_generated', 'with_context')
assert TARGET != 'openmrs', 'never load into the acceptance-test database itself'
CTX = MODE == 'with_context'
os.makedirs(OUT, exist_ok=True)

TODAY = datetime.date.today()
LOAD_TIME = datetime.datetime.now().replace(microsecond=0)
src = sqlite3.connect(DB)
src_tables = [r[0] for r in src.execute("select name from sqlite_master where type='table'")]
gen = {t.lower(): t for t in src_tables}

# the SUT schema
coltype, nullable = {}, {}
for t, c, ct, nl in omdb.query("select table_name, column_name, column_type, is_nullable from "
                               f"information_schema.columns where table_schema='{TARGET}'"):
    coltype.setdefault(t, {})[c] = ct
    nullable[(t, c)] = nl == 'YES'
fk_target = {}
for t, c, rt in omdb.query("select table_name, column_name, referenced_table_name from "
                           "information_schema.key_column_usage where table_schema='" + TARGET +
                           "' and referenced_table_name is not null"):
    fk_target[(t, c)] = rt
pk_col = {}
for t, c in omdb.query("select table_name, column_name from information_schema.key_column_usage "
                       f"where table_schema='{TARGET}' and constraint_name='PRIMARY'"):
    pk_col.setdefault(t, []).append(c)
sut_datatype = {name: int(i) for i, name in omdb.query('select concept_datatype_id, name from concept_datatype',
                                                        db=TARGET)}

context_log = []


def log_ctx(code, table, rid, column, before, after):
    context_log.append({'code': code, 'table': table, 'id': rid, 'column': column,
                        'generated_value': before, 'loaded_value': after})


def is_bool(t, c):
    return coltype.get(t, {}).get(c) in ('tinyint(1)', 'bit(1)')


def is_date(t, c):
    ct = coltype.get(t, {}).get(c, '')
    return ct == 'date' or ct.startswith('datetime') or ct.startswith('timestamp')


def shifted(t, c):
    """True when column c of table t holds a surrogate id of a generated table (F1)."""
    if c in pk_col.get(t, []) and t in gen and len(pk_col[t]) == 1:
        return True
    rt = fk_target.get((t, c))
    return rt is not None and rt in gen


def convert(t, rid, c, v):
    """Returns (value, skip_column). Applies F1-F3 and, with context, C1-C4."""
    if v is None:
        # a generated NULL is written as an explicit NULL, so a column default (patient_identifier.location_id
        # defaults to 0) cannot replace it; only a NOT NULL column falls back to its default
        return None, not nullable.get((t, c), True)
    if CTX and c in AUDIT_FKS and fk_target.get((t, c)) == 'users':
        log_ctx('C1', t, rid, c, v, 1)
        return 1, False
    if t == 'concept' and c == 'datatype_id' and isinstance(v, str) and not v.lstrip('-').isdigit():
        if CTX and v in sut_datatype:
            log_ctx('C3', t, rid, c, v, sut_datatype[v])
            return sut_datatype[v], False
        return v, False  # as generated: an integer key cannot hold a name; MariaDB rejects it
    if shifted(t, c) and isinstance(v, (int, float)) and float(v).is_integer():
        return int(v) + OFFSET, False
    if is_bool(t, c) and isinstance(v, str):
        if v.lower() in ('true', 'false'):
            return (1 if v.lower() == 'true' else 0), False
        if CTX and v == 'X':
            log_ctx('C2', t, rid, c, v, 0)
            return 0, False
        return v, False
    if is_date(t, c) and isinstance(v, (int, float)):
        d = TODAY + datetime.timedelta(days=int(v))
        return (d.isoformat() if coltype[t][c] == 'date' else f'{d.isoformat()} 00:00:00'), False
    if CTX and t == 'obs' and c == 'status' and v == 'X':
        log_ctx('C4', t, rid, c, v, 'FINAL')
        return 'FINAL', False
    return v, False


def literal(v):
    if v is None:
        return 'NULL'
    if isinstance(v, bool):
        return '1' if v else '0'
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


# parents before children (FK order among the generated tables); retries handle the rest
ORDER = ['concept_datatype', 'concept_class', 'users', 'person', 'concept', 'concept_name', 'concept_numeric',
         'drug', 'location', 'care_setting', 'encounter_type', 'order_type', 'patient_identifier_type',
         'program', 'program_workflow', 'program_workflow_state', 'patient', 'provider', 'encounter',
         'patient_program', 'patient_state', 'patient_identifier', 'orders', 'obs']
assert sorted(ORDER) == sorted(gen), sorted(set(gen) ^ set(ORDER))

statements = []  # (table, generated id, sql) or (table, id, None, reason) for rows not attempted
for t in ORDER:
    cols = [r[1] for r in src.execute(f'pragma table_info("{gen[t]}")')]
    for row in src.execute(f'select * from "{gen[t]}"'):
        values = dict(zip([c.lower() for c in cols], row))
        rid = values.get(pk_col.get(t, [None])[0]) if t in pk_col else None
        if CTX and t == 'users':
            statements.append((t, rid, None, 'not loaded (C1: generated users are only audit creators)'))
            continue
        if CTX and t == 'concept_datatype' and isinstance(rid, str) and not rid.lstrip('-').isdigit():
            statements.append((t, rid, None, f'not loaded (C3: concepts use OpenMRS\'s own "{rid}" datatype)'))
            continue
        names, lits = [], []
        for c, v in values.items():
            nv, skip = convert(t, rid, c, v)
            if not skip:
                names.append(c)
                lits.append(literal(nv))
        if CTX:
            for c in AUDIT_DATES:
                if c in coltype.get(t, {}) and c not in names:
                    names.append(c)
                    lits.append(literal(LOAD_TIME.isoformat(sep=' ')))
                    log_ctx('C1', t, rid, c, None, LOAD_TIME.isoformat(sep=' '))
        statements.append((t, rid, f'INSERT INTO `{t}` ({", ".join(names)}) VALUES ({", ".join(lits)});'))

pending = [i for i, s in enumerate(statements) if s[2] is not None]
last_error = {}
passes = 0
while pending:
    passes += 1
    sql = 'SET SESSION sql_mode = @@GLOBAL.sql_mode;\n' + '\n'.join(statements[i][2] for i in pending) + '\n'
    code, out, err = omdb.script(sql, db=TARGET)
    failed_lines = {}
    for m in re.finditer(r'ERROR (\d+) \(\w+\) at line (\d+): (.*)', err):
        failed_lines[int(m.group(2))] = f'ERROR {m.group(1)}: {m.group(3).strip()}'
    still = []
    for k, i in enumerate(pending):
        line = k + 2  # line 1 is the SET
        if line in failed_lines:
            last_error[i] = failed_lines[line]
            still.append(i)
        else:
            last_error.pop(i, None)
    if len(still) == len(pending):
        break
    pending = still

rows, by_table = [], {}
for i, s in enumerate(statements):
    t, rid = s[0], s[1]
    if s[2] is None:
        result, reason = 'not loaded', s[3]
    elif i in last_error:
        result, reason = 'rejected', last_error[i]
    else:
        result, reason = 'loaded', ''
    rows.append({'table': t, 'generated_id': rid, 'result': result, 'reason': reason})
    b = by_table.setdefault(t, {'loaded': 0, 'rejected': 0, 'not loaded': 0})
    b[result] += 1

with open(os.path.join(OUT, 'load_report.csv'), 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=['table', 'generated_id', 'result', 'reason'])
    w.writeheader()
    w.writerows(rows)
with open(os.path.join(OUT, 'context_log.csv'), 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=['code', 'table', 'id', 'column', 'generated_value', 'loaded_value'])
    w.writeheader()
    w.writerows(context_log)
with open(os.path.join(OUT, 'load.sql'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(s[2] for s in statements if s[2]) + '\n')

reasons = {}
for r in rows:
    if r['result'] == 'rejected':
        key = re.sub(r' at row \d+', '', r['reason'])[:170]
        reasons.setdefault(key, []).append(f"{r['table']}:{r['generated_id']}")
lines = [f'source: {DB}', f'target database: {TARGET}', f'mode: {MODE}',
         f'id offset: {OFFSET}; day 0 = {TODAY} (evaluationTime 0)', f'insert passes: {passes}',
         f'rows: {len(rows)}, loaded: {sum(r["result"] == "loaded" for r in rows)}, '
         f'rejected: {sum(r["result"] == "rejected" for r in rows)}, '
         f'not loaded: {sum(r["result"] == "not loaded" for r in rows)}', '']
for t in ORDER:
    b = by_table.get(t)
    if b:
        lines.append(f'{t:24s} loaded {b["loaded"]:3d}  rejected {b["rejected"]:3d}  not loaded {b["not loaded"]:3d}')
lines += ['', 'rejection reasons (count, reason, rows):']
for k, v in sorted(reasons.items(), key=lambda kv: -len(kv[1])):
    lines.append(f'  {len(v):3d}  {k}')
    lines.append(f'       {", ".join(v[:12])}{" ..." if len(v) > 12 else ""}')
with open(os.path.join(OUT, 'load_summary.txt'), 'w', encoding='utf-8') as fh:
    fh.write('\n'.join(lines) + '\n')
print('\n'.join(lines))
