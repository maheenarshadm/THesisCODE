"""Pilot step 3b: workflow context OpenMRS needs before it will process the loaded rows at all.

    python add_app_context.py <out_dir>

C5  every generated person gets one person name (given 'Bridge', family 'P<generated id>'): PersonValidator
    rejects any person without a non-voided name. No OpenMRS DMN rule reads names.
C6  every generated patient gets gender 'U' (unknown): PatientValidator requires a gender. No OpenMRS DMN rule
    reads gender.
Only new person_name rows and the empty gender column are written; no generated value is changed.
Appends to <out_dir>/context_log.csv.
"""
import csv
import datetime
import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import omdb  # noqa: E402

OFFSET = 1_000_000_000
OUT = sys.argv[1]
DB = 'openmrs_bridge'
now = datetime.datetime.now().replace(microsecond=0).isoformat(sep=' ')

persons = [int(r[0]) for r in omdb.query(f'select person_id from person where person_id >= {OFFSET}', db=DB)]
patients = [int(r[0]) for r in omdb.query(f'select patient_id from patient where patient_id >= {OFFSET}', db=DB)]
named = {int(r[0]) for r in omdb.query(f'select person_id from person_name where person_id >= {OFFSET}', db=DB)}
gendered = {int(r[0]) for r in omdb.query(f"select person_id from person where person_id >= {OFFSET} "
                                          "and gender is not null and gender <> ''", db=DB)}

sql, log = [], []
for p in persons:
    if p in named:
        continue
    sql.append('INSERT INTO person_name (preferred, person_id, given_name, family_name, creator, date_created, '
               f"voided, uuid) VALUES (1, {p}, 'Bridge', 'P{p - OFFSET}', 1, '{now}', 0, '{uuid.uuid4()}');")
    log.append({'code': 'C5', 'table': 'person_name', 'id': p - OFFSET, 'column': '(new row)',
                'generated_value': '', 'loaded_value': f'Bridge P{p - OFFSET}'})
for p in patients:
    if p in gendered:
        continue
    sql.append(f"UPDATE person SET gender = 'U' WHERE person_id = {p} AND gender IS NULL;")
    log.append({'code': 'C6', 'table': 'person', 'id': p - OFFSET, 'column': 'gender',
                'generated_value': '', 'loaded_value': 'U'})
if sql:
    code, out, err = omdb.script('\n'.join(sql) + '\n', db=DB, force=False)
    if code:
        sys.exit(err)
path = os.path.join(OUT, 'context_log.csv')
with open(path, 'a', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=['code', 'table', 'id', 'column', 'generated_value', 'loaded_value'])
    w.writerows(log)
print(f'C5 names added: {sum(r["code"] == "C5" for r in log)}, C6 genders set: {sum(r["code"] == "C6" for r in log)}')
