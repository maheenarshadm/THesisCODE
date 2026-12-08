"""CFG suite: Configuration > Ageing > Save Changes (Ageing Step Config Validation, ACV.R1-R5).
Each test signs up its own company, so it starts from the sign-up default (only Active in use, grace 5).
Oracle: the Done/Error message box after saving, and the values read back by re-opening the screen."""
import sys

from common import signup
from jbtest import messages
from results import Result, save_suite

NAMES = {1: 'Active', 2: 'Overdue', 3: 'Overdue 2', 4: 'Overdue 3', 5: 'Suspended', 6: 'Suspended 2', 7: 'Suspended 3', 8: 'Deleted'}
ID = {v: k for k, v in NAMES.items()}
DONE = 'Ageing configuration steps updated successfully'
ZERO = 'Days cannot be zero for'
LAST = 'The days for the last selected step has to be 0'


def read_back(jb):
    _, page, _ = jb.get('config/aging')
    f = jb.form(page, 'saveAging')
    fields = dict()
    for k, v in f.fields:
        fields.setdefault(k, v)
    steps = {}
    for i in range(8):
        sid = int(fields[f'obj[{i}].statusId'])
        in_use = (f'obj[{i}].inUse' in fields) and fields[f'obj[{i}].inUse'] in ('true', 'on')
        steps[NAMES[sid]] = (in_use, fields.get(f'obj[{i}].days', '0'))
    return {'grace': fields.get('gracePeriod'), 'steps': steps}


def in_use(rb):
    return {n: d for n, (u, d) in rb['steps'].items() if u}


def save(jb, ticked, grace=None):
    """ticked: {step name: days} to tick with those days; every other non-Active row is left unticked with days 0.
    Days are put into the request as given (a value the widget's key filter would block, like -1, goes in the request)."""
    _, page, _ = jb.get('config/aging')
    f = jb.form(page, 'saveAging')
    over = {}
    for i in range(8):
        sid = int(dict(f.fields)[f'obj[{i}].statusId'])
        name = NAMES[sid]
        if sid == 1:
            continue
        if name in ticked:
            over[f'obj[{i}].inUse'] = 'on'
            over[f'obj[{i}].days'] = str(ticked[name])
        else:
            over[f'obj[{i}].inUse'] = None
            over[f'obj[{i}].days'] = '0'
    if grace is not None:
        over['gracePeriod'] = str(grace)
    url, out, code = jb.post(f.action, f.data(over))
    return messages(out), code


def run():
    recs = []

    def start(tid):
        r = Result(tid)
        jb, rec = signup(tid)
        r.r['company'] = rec['company_id']
        base = read_back(jb)
        r.ev('read-back before test', base)
        r.check('starts from sign-up default (only Active in use, grace 5)', in_use(base) == {'Active': '0'} and base['grace'] == '5', str(base))
        return r, jb

    def expect_done(r, msgs):
        r.ev('message box', msgs)
        return r.check('Done message', any(DONE in m for m in msgs), str(msgs))

    def expect_error(r, msgs, token, only=None):
        r.ev('message box', msgs)
        ok = any(token in m for m in msgs)
        if only:
            ok = ok and not any(only in m for m in msgs)
        return r.check(f'error containing "{token}"' + (f' and not "{only}"' if only else ''), ok, str(msgs))

    # CFG-01
    r, jb = start('CFG-01')
    msgs, _ = save(jb, {})
    expect_done(r, msgs)
    rb = read_back(jb); r.ev('read-back after save', rb)
    r.check('read-back: only Active in use, grace 5', in_use(rb) == {'Active': '0'} and rb['grace'] == '5', str(rb))
    r.observe(f'Messages {msgs}; in use after save: {in_use(rb)}, grace {rb["grace"]}.')
    recs.append(r.finish())

    # CFG-02
    r, jb = start('CFG-02')
    m0, _ = save(jb, {'Overdue': 3, 'Suspended': 0})
    r.ev('arrange: save Overdue 3 + Suspended 0', m0)
    rb0 = read_back(jb)
    r.check('arrange saved (Overdue 3, Suspended 0 in use)', in_use(rb0) == {'Active': '0', 'Overdue': '3', 'Suspended': '0'}, str(in_use(rb0)))
    msgs, _ = save(jb, {'Suspended': 0})
    expect_done(r, msgs)
    rb = read_back(jb); r.ev('read-back after save', rb)
    r.check('read-back: Overdue not in use, Suspended in use with 0', in_use(rb) == {'Active': '0', 'Suspended': '0'}, str(in_use(rb)))
    r.observe(f'Messages {msgs}; in use after save: {in_use(rb)}.')
    recs.append(r.finish())

    def error_case(tid, ticked, token, only=None, note=None):
        r, jb = start(tid)
        if note:
            r.deviation(note)
        msgs, _ = save(jb, ticked)
        expect_error(r, msgs, token, only)
        rb = read_back(jb); r.ev('read-back after save', rb)
        r.check('nothing saved (still only Active in use)', in_use(rb) == {'Active': '0'}, str(in_use(rb)))
        r.observe(f'Sent {ticked}; messages {msgs}; in use after save: {in_use(rb)}.')
        recs.append(r.finish())

    error_case('CFG-04', {'Overdue': 0, 'Suspended': 0}, ZERO)

    # CFG-05
    r, jb = start('CFG-05')
    msgs, _ = save(jb, {'Overdue': 1, 'Suspended': 0})
    expect_done(r, msgs)
    rb = read_back(jb); r.ev('read-back after save', rb)
    r.check('read-back: Overdue 1, Suspended 0', in_use(rb) == {'Active': '0', 'Overdue': '1', 'Suspended': '0'}, str(in_use(rb)))
    r.observe(f'Messages {msgs}; in use after save: {in_use(rb)}.')
    recs.append(r.finish())

    error_case('CFG-06', {'Overdue': -1, 'Suspended': 0}, ZERO,
               note='Days -1 sent in the form request (the field\'s key filter blocks the minus key), per decision 2.')
    error_case('CFG-07', {'Overdue': 3, 'Suspended': 5}, LAST)
    error_case('CFG-08', {'Overdue': 3, 'Deleted': 1}, LAST)

    # CFG-09
    r, jb = start('CFG-09')
    msgs, _ = save(jb, {'Overdue': 3, 'Overdue 2': 7, 'Suspended': 0}, grace=2)
    expect_done(r, msgs)
    rb = read_back(jb); r.ev('read-back after save', rb)
    r.check('read-back exactly Overdue 3, Overdue 2 7, Suspended 0, grace 2',
            in_use(rb) == {'Active': '0', 'Overdue': '3', 'Overdue 2': '7', 'Suspended': '0'} and rb['grace'] == '2', str(rb))
    r.observe(f'Messages {msgs}; in use after save: {in_use(rb)}, grace {rb["grace"]}.')
    recs.append(r.finish())

    # CFG-10
    r, jb = start('CFG-10')
    r.deviation('Days -1 sent in the form request (the field\'s key filter blocks the minus key), per decision 2.')
    msgs, _ = save(jb, {'Overdue': 3, 'Suspended': -1})
    expect_done(r, msgs)
    rb = read_back(jb); r.ev('read-back after save', rb)
    r.check('read-back: Suspended days 0 (normalised), Overdue 3', in_use(rb) == {'Active': '0', 'Overdue': '3', 'Suspended': '0'}, str(in_use(rb)))
    r.observe(f'Messages {msgs}; in use after save: {in_use(rb)}.')
    recs.append(r.finish())

    error_case('CFG-11', {'Overdue': 0, 'Deleted': 5}, ZERO, only=LAST)

    # CFG-12
    r, jb = start('CFG-12')
    msgs_a, _ = save(jb, {'Overdue': 3, 'Overdue 2': 0})
    r.ev('(a) message box', msgs_a)
    r.check('(a) Done (Overdue 2 is last, 0 allowed)', any(DONE in m for m in msgs_a), str(msgs_a))
    rb_a = read_back(jb); r.ev('(a) read-back', rb_a)
    msgs_b, _ = save(jb, {'Overdue': 3, 'Overdue 2': 0, 'Overdue 3': 0})
    r.ev('(b) message box', msgs_b)
    r.check('(b) error containing "Days cannot be zero for" (Overdue 2 no longer last)', any(ZERO in m for m in msgs_b), str(msgs_b))
    rb_b = read_back(jb); r.ev('(b) read-back', rb_b)
    r.check('(a) values still read back after (b)', in_use(rb_b) == {'Active': '0', 'Overdue': '3', 'Overdue 2': '0'}, str(in_use(rb_b)))
    r.observe(f'(a) messages {msgs_a}, in use {in_use(rb_a)}; (b) messages {msgs_b}, in use after (b) {in_use(rb_b)}.')
    recs.append(r.finish())

    save_suite('CFG', recs)
    for x in recs:
        print(x['test_id'], x['status'], [c['check'] for c in x['checks'] if not c['ok']])


if __name__ == '__main__':
    run()
    sys.exit(0)
