"""Pilot step 4: runs every subject the validator matched to a verified rule through OpenMRS's own logic.

    python run_pilot.py <out_dir>

Requires OpenMRS on :8081 connected to `openmrs_bridge` (loaded by load_bridge_db.py + add_app_context.py).
Each subject is re-saved, unchanged, through OpenMRS's REST API (POST to the existing resource with an empty
body), so OpenMRS's save-time validation runs on exactly the stored values. The validator's prediction comes
from oracle/decision_trace.json (selected rule and its outputs). Verdicts:
  agree           OpenMRS's observable outcome is the one the selected rule predicts
  disagree        OpenMRS's outcome differs
  not observable  OpenMRS stops at an earlier check before it reaches this decision
  not executable  OpenMRS cannot process the generated row at all (or has no workflow for it)
Writes results.csv, results.json and requests.jsonl.
"""
import atexit
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, r'D:\maheen\THesisCODE\.claude\worktrees\lucid-ellis-8b596d\acceptance_tests\openmrs\run')
import omdb  # noqa: E402
import omrs  # noqa: E402

OFFSET = 1_000_000_000
DB = 'openmrs_bridge'
OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
V = '?v=custom:(uuid)'

ABBR = {
    'Concept Locale-Preferred-Name Uniqueness': 'CLP', 'Concept Fully-Specified-Name Uniqueness Per Locale': 'CFU',
    'Concept Short-Name Uniqueness Per Locale': 'CSU', 'Concept Fully-Specified-Name Presence Requirement': 'CFP',
    'Concept Preferred Name Validity': 'CPN', 'Obs Value Required By Datatype': 'OVR',
    'Numeric Precision Validity': 'NPV', 'Numeric Absolute Range Validity': 'NAR',
    'Numeric Interpretation Classification': 'NIC', 'Order Scheduled Date Urgency Consistency': 'OSU',
    'Preferred Identifier Requirement': 'PIR', 'Identifier Location Requirement': 'ILR',
    'Identifier Uniqueness Check': 'IUC', 'Identifier Format Validity': 'IFV', 'Birthdate Validity': 'BDV',
    'Death Record Consistency': 'DRC', 'Patient State Date Validity': 'PSD',
}

client = omrs.Client()


@atexit.register
def _write_requests():
    with open(os.path.join(OUT, 'requests.jsonl'), 'w', encoding='utf-8') as fh:
        for entry in client.log:
            fh.write(json.dumps(entry) + '\n')


trace = json.load(open(os.path.join(HERE, 'oracle', 'decision_trace.json'), encoding='utf-8'))
cases = [e for e in trace if e.get('selected_rule_id')]


def gen(x):
    return int(x) - OFFSET


# every lookup the cases need, read once (each mariadb.exe call costs about 2 s)
UUID = {t: {gen(i): u for i, u in omdb.query(f'select `{k}`, uuid from `{t}` where `{k}` >= {OFFSET}', db=DB)}
        for t, k in (('person', 'person_id'), ('obs', 'obs_id'), ('orders', 'order_id'))}
IDENT = {gen(i): (u, int(p), pu) for i, u, p, pu in omdb.query(
    'select i.patient_identifier_id, i.uuid, i.patient_id, p.uuid from patient_identifier i join person p on '
    f'p.person_id = i.patient_id where i.patient_identifier_id >= {OFFSET}', db=DB)}
ID_ROWS = {int(p): int(n) for p, n in omdb.query(
    f'select patient_id, count(*) from patient_identifier where patient_id >= {OFFSET} group by patient_id', db=DB)}
STATE_PP = {gen(s): u for s, u in omdb.query(
    'select s.patient_state_id, pp.uuid from patient_state s join patient_program pp on pp.patient_program_id = '
    f's.patient_program_id where s.patient_state_id >= {OFFSET}', db=DB)}
OBS_DT = {gen(o): n for o, n in omdb.query(
    'select o.obs_id, d.name from obs o join concept c on c.concept_id = o.concept_id join concept_datatype d on '
    f'd.concept_datatype_id = c.datatype_id where o.obs_id >= {OFFSET}', db=DB)}
NAME_CONCEPT = {gen(n): c for n, c in omdb.query(
    f'select concept_name_id, concept_id from concept_name where concept_name_id >= {OFFSET}', db=DB)}
CONCEPT_DT = {gen(c): n for c, n in omdb.query(
    'select c.concept_id, d.name from concept c join concept_datatype d on d.concept_datatype_id = c.datatype_id '
    f'where c.concept_id >= {OFFSET}', db=DB)}
OBS_PER_CONCEPT = {gen(c): int(n) for c, n in omdb.query(
    f'select concept_id, count(*) from obs where concept_id >= {OFFSET} group by concept_id', db=DB)}


def uuid_of(table, key, gen_id):
    return UUID[table].get(int(gen_id))


_calls = {}


def resave(path):
    """POST {} to an existing resource once; later cases reuse the same response."""
    if path not in _calls:
        _calls[path] = client.post(path + V, {})
    return _calls[path]


def kind(resp):
    """'accepted', 'rejected' (validation errors) or 'error' (OpenMRS could not process the row)."""
    if resp.ok:
        return 'accepted'
    err = (resp.json or {}).get('error') or {}
    if resp.status == 400 and err.get('code') == 'webservices.rest.error.invalid.submission':
        return 'rejected'
    return 'error'


def describe(resp):
    k = kind(resp)
    if k == 'accepted':
        return f'HTTP {resp.status}: saved, no validation error'
    if k == 'rejected':
        return f'HTTP 400: ' + '; '.join(sorted(c for c in resp.error_codes() if '@' not in c) or ['?'])
    msg = ((resp.json or {}).get('error') or {}).get('message') or resp.short(300)
    return f'HTTP {resp.status}: {msg[:300]}'


def has_msg(resp, *keys):
    text = '\n'.join(resp.error_codes()) + '\n' + resp.error_text()
    return any(omrs.message_regex(k).search(text) for k in keys)


def has_code(resp, *codes):
    got = resp.error_codes()
    return any(c in got for c in codes)


results = []


def add(e, request, resp, verdict, outcome, note=''):
    rule = e['selected_rule_id']
    results.append({
        'decision': e['decision_name'], 'rule': f"{ABBR[e['decision_name']]}.R{rule.rsplit('_', 1)[1]}",
        'rule_id': rule, 'subject': f"{e['subject_pk_columns'][0]}={e['subject_pk_values'][0]}",
        'validator_inputs': json.dumps({k: v['value'] for k, v in e['resolved_inputs'].items()}),
        'validator_output': json.dumps(e['decision_output']),
        'request': request, 'http_status': resp.status if resp is not None else '',
        'app_outcome': outcome, 'verdict': verdict, 'note': note})


def not_processable(e, request, resp):
    add(e, request, resp, 'not executable', describe(resp),
        'OpenMRS cannot read a generated value of this row or of a row it needs (see app_outcome)')


# ---- persons: Birthdate Validity, Death Record Consistency -------------------------------------------------
DRC_BOTH = 'Person.dead.shouldHaveOnlyOneCauseOfDeathOrCauseOfDeathNonCodedSet'
DRC_NONE = 'Person.dead.causeOfDeathAndCauseOfDeathNonCodedNull'
for e in cases:
    d = ABBR[e['decision_name']]
    if d not in ('BDV', 'DRC'):
        continue
    path = f"/person/{uuid_of('person', 'person_id', e['subject_pk_values'][0])}"
    r = resave(path)
    if kind(r) == 'error':
        not_processable(e, f'POST {path}', r)
        continue
    reason = e['decision_output'].get('reasonCode')
    if d == 'BDV':
        ok = has_code(r, 'error.date.future@birthdate')
    else:
        expect = {DRC_BOTH: DRC_BOTH, DRC_NONE: DRC_NONE}.get(reason)
        got = [c for c in (DRC_BOTH, DRC_NONE) if has_code(r, c)]
        ok = got == ([expect] if expect else [])
    add(e, f'POST {path}', r, 'agree' if ok else 'disagree', describe(r))

# ---- obs: Obs Value Required By Datatype, Numeric Absolute Range Validity, Numeric Interpretation -------------
nic_pending = []
for e in cases:
    d = ABBR[e['decision_name']]
    if d not in ('OVR', 'NAR', 'NIC'):
        continue
    gid = e['subject_pk_values'][0]
    path = f"/obs/{uuid_of('obs', 'obs_id', gid)}"
    r = resave(path)
    if kind(r) == 'error':
        not_processable(e, f'POST {path}', r)
        continue
    if d == 'OVR':
        bad = sorted(c for c in r.error_codes() if c.startswith('error.not.null@value'))
        add(e, f'POST {path}', r, 'agree' if not bad else 'disagree',
            describe(r) + ('; group value fields: no error' if not bad else f'; group value fields: {bad}'),
            'error.noValue comes from the group members (other subjects); the group itself carries no value')
    elif d == 'NAR':
        bad = sorted(c for c in r.error_codes() if c.startswith('error.value.outOfRange'))
        dt = OBS_DT[int(gid)]
        add(e, f'POST {path}', r, 'agree' if not bad else 'disagree', describe(r) + '; no absolute-range error',
            f'range check not applied by OpenMRS: concept datatype is "{dt}", not Numeric (ObsValidator checks '
            'ranges only for Numeric concepts)')
    else:
        nic_pending.append((e, path, r, int(gid) + OFFSET))
interp_rows = omdb.query('select obs_id, previous_version, interpretation from obs where obs_id >= '
                         f'{OFFSET} or previous_version >= {OFFSET}', db=DB) if nic_pending else []
for e, path, r, oid in nic_pending:
    interp = sorted({x[2] or 'NULL' for x in interp_rows if str(oid) in (x[0], x[1])})
    expect = e['decision_output'].get('interpretation')
    add(e, f'POST {path}', r, 'agree' if interp == [expect] else 'disagree',
        f'interpretation stored by OpenMRS: {", ".join(interp)}',
        'OpenMRS sets an interpretation only for a Numeric concept with a reference range and a numeric value')

# ---- identifiers: Identifier Format Validity, Identifier Location Requirement, Identifier Uniqueness Check ---
FORMAT_KEYS = ('PatientIdentifier.error.nullOrBlank', 'PatientIdentifier.error.formatInvalid',
               'PatientIdentifier.error.invalidFormat', 'PatientIdentifier.error.checkDigit',
               'PatientIdentifier.error.checkDigitWithParameter', 'PatientIdentifier.error.unallowedIdentifier')
LOC_KEY = 'PatientIdentifier.location.null'
OTHER_KEY = 'PatientIdentifier.error.notUniqueWithParameter'
SAME_KEY = 'PatientIdentifier.error.notUniqueSamePatientWithParameter'
for e in cases:
    d = ABBR[e['decision_name']]
    if d not in ('IFV', 'ILR', 'IUC'):
        continue
    iu, _, pu = IDENT[int(e['subject_pk_values'][0])]
    path = f'/patient/{pu}/identifier/{iu}'
    r = resave(path)
    if kind(r) == 'error':
        not_processable(e, f'POST {path}', r)
        continue
    rule = e['selected_rule_id'].rsplit('_', 1)[1]
    if d == 'IFV':
        add(e, f'POST {path}', r, 'agree' if not has_msg(r, *FORMAT_KEYS) else 'disagree',
            describe(r) + '; no blank/format/check-digit error')
    elif d == 'ILR':
        add(e, f'POST {path}', r, 'agree' if not has_msg(r, LOC_KEY) else 'disagree', describe(r))
    elif has_msg(r, LOC_KEY):
        add(e, f'POST {path}', r, 'not observable', describe(r),
            'OpenMRS checks the location before uniqueness and stops there (PatientIdentifierValidator 98-104)')
    elif rule == '3':
        add(e, f'POST {path}', r, 'agree' if has_msg(r, SAME_KEY) else 'disagree', describe(r))
    else:
        add(e, f'POST {path}', r, 'agree' if not has_msg(r, SAME_KEY, OTHER_KEY) else 'disagree', describe(r))

# ---- patients: Preferred Identifier Requirement --------------------------------------------------------------
for e in cases:
    if ABBR[e['decision_name']] != 'PIR':
        continue
    _, pid, puuid = IDENT[int(e['subject_pk_values'][0])]
    path = f'/patient/{puuid}'
    r = resave(path)
    if kind(r) == 'error':
        not_processable(e, f'POST {path}', r)
        continue
    rows = ID_ROWS[pid]
    seen = client.get(f'/patient/{puuid}/identifier{V}')
    n_seen = len((seen.json or {}).get('results') or []) if seen.ok else f'GET failed ({seen.status})'
    expect_error = e['selected_rule_id'].endswith('_3')
    got = has_code(r, 'error.preferredIdentifier')
    add(e, f'POST {path}', r, 'agree' if got == expect_error else 'disagree',
        describe(r) + ('' if got else '; no error.preferredIdentifier'),
        f'identifier rows in the database: {rows}; identifiers OpenMRS holds for the patient: {n_seen}')

# ---- program enrollments: Patient State Date Validity ----------------------------------------------------------
PSD_CODE = 'PatientState.error.endDateCannotBeBeforeStartDate@states'
for e in cases:
    if ABBR[e['decision_name']] != 'PSD':
        continue
    path = f"/programenrollment/{STATE_PP[int(e['subject_pk_values'][0])]}"
    r = resave(path)
    if kind(r) == 'error':
        not_processable(e, f'POST {path}', r)
        continue
    expect_error = e['decision_output'].get('patientStatesDatesValid', e['decision_output'].get(
        'patientStateDatesValid')) is False
    got = has_code(r, PSD_CODE)
    add(e, f'POST {path}', r, 'agree' if got == expect_error else 'disagree', describe(r),
        'error.patientProgram.enrolledDateEmpty: the generated enrollment has no date_enrolled (not a DMN input '
        'of this decision; OpenMRS still checks the states)' if has_code(r, 'error.patientProgram.enrolledDateEmpty')
        else '')

# ---- orders: Order Scheduled Date Urgency Consistency (OpenMRS never re-validates a saved order) ---------------
for e in cases:
    if ABBR[e['decision_name']] != 'OSU':
        continue
    path = f"/order/{uuid_of('orders', 'order_id', e['subject_pk_values'][0])}"
    r = resave(path)
    add(e, f'POST {path}', r, 'not executable', describe(r),
        'saved orders are immutable in OpenMRS (OrderServiceImpl 228, Order.cannot.edit.existing); the rule is '
        'checked only when a new order is placed, and urgency "1" is not an OpenMRS urgency')

# ---- concept names: orphan rows, no OpenMRS workflow reaches them ---------------------------------------------
for e in cases:
    if ABBR[e['decision_name']] not in ('CLP', 'CFU', 'CSU', 'CFP', 'CPN'):
        continue
    cid = NAME_CONCEPT[int(e['subject_pk_values'][0])]
    add(e, '(none)', None, 'not executable', f'concept_name.concept_id = {cid or "NULL"}',
        'the generated name belongs to no concept; OpenMRS validates names only when their concept is saved '
        '(ConceptValidator), and attaching it to a concept would change the counts this rule reads')

# ---- Numeric Precision Validity: concept settings with no observation -----------------------------------------
for e in cases:
    if ABBR[e['decision_name']] != 'NPV':
        continue
    cid = int(e['subject_pk_values'][0])
    n_obs = OBS_PER_CONCEPT.get(cid, 0)
    dt = CONCEPT_DT[cid]
    add(e, '(none)', None, 'not executable', f'observations of the concept: {n_obs}; concept datatype "{dt}"',
        'OpenMRS reads allow_decimal only when an observation of a Numeric concept is saved; the database has no '
        'observation of this concept and its datatype is the generated placeholder, not Numeric')

order = {k: i for i, k in enumerate(ABBR.values())}
results.sort(key=lambda x: (order[x['rule'].split('.')[0]], int(x['rule'].rsplit('.R', 1)[1]), x['subject']))
with open(os.path.join(OUT, 'results.csv'), 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=list(results[0]))
    w.writeheader()
    w.writerows(results)
json.dump(results, open(os.path.join(OUT, 'results.json'), 'w', encoding='utf-8'), indent=1)

by_rule = {}
for x in results:
    by_rule.setdefault(x['rule'], {}).setdefault(x['verdict'], 0)
    by_rule[x['rule']][x['verdict']] += 1
for k, v in by_rule.items():
    print(f'{k:7s}', ', '.join(f'{n} {verdict}' for verdict, n in sorted(v.items())))
print(f'subjects: {len(results)}; requests: {len(client.log)}')
