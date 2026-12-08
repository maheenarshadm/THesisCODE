"""AGE suite (product-free part): scheduled "Ageing process task" run (Is Ageing Required IAR, Ageing Step Advancement ASA).

Runnable without a product: AGE-07, AGE-09, AGE-10 (AGE-01..06 and AGE-08 need invoices/orders -> blocked).
  phase 'arrange' (before the restart):
    AGE-A: steps Overdue 30, Suspended 0; grace 0. G7: User Status = Overdue (UI).
           Control (not a plan test; replaces the blocked AGE-01 control): GA-ctl in "Overdue 2" (not in use) -> must be aged.
    AGE-D: steps Overdue 1, Suspended 0; grace 0. G9 and G10: User Status = Overdue (UI), then last status change
           back-dated with SQL (decision 4): G9 two days ago (expiry yesterday); G10 yesterday at a time of day later
           than the scheduled run (expiry today, later in the day).
    Each company: BillingProcessTask given a start_time parameter (sign-up creates it without its required parameter,
    which otherwise aborts the company's scheduling); AgeingProcessTask start_time = planned run time, interval 1 h.
  restart jBilling, wait for the run.
  phase 'assess': read statuses and the ageing log lines.
"""
import datetime
import json
import os
import sys

from common import OUT, RUN_TAG, create_customer, plugin_save, relogin, set_user_status, signup, status_name, status_of, tasks
from jbtest import log_since, log_size, psql
from results import Result, save_suite
from suite_cfg import in_use, read_back, save

ARR = os.path.join(OUT, 'age_arrange.json')


def configure(key, ticked, start):
    jb, rec = signup(key)
    cid = rec['company_id']
    msgs, _ = save(jb, ticked, grace=0)
    rb = read_back(jb)
    t = {tt: tid for tid, tt, _ in tasks(cid)}
    m_bill = plugin_save(jb, 82, 1, {'start_time': '20991231-0000'}, task_id=t[82])
    m_age = plugin_save(jb, 88, 2, {'start_time': start, 'interval': '1'}, task_id=t[88])
    params = psql(f'select t.type_id, p.name, p.str_value from pluggable_task_parameter p join pluggable_task t on t.id = p.task_id '
                  f'where t.entity_id = {cid} and t.type_id in (82, 88) order by 1, 2')
    return jb, cid, {'ageing config message': msgs, 'ageing config read back': {'in_use': in_use(rb), 'grace': rb['grace']},
                     'billing plug-in': m_bill, 'ageing plug-in': m_age, 'schedule params': params.splitlines()}


def customer_in(jb, key, status):
    uid, m = create_customer(jb, f'{key.lower().replace("-", "")}_{RUN_TAG}')
    sm, _ = set_user_status(jb, uid, status)
    return uid, {'created': m, 'status set': sm, 'status now': status_name(status_of(uid)),
                 'last_status_change': psql(f'select last_status_change from base_user where id = {uid}')}


def arrange(minutes_ahead):
    run_at = (datetime.datetime.now() + datetime.timedelta(minutes=minutes_ahead)).replace(second=0, microsecond=0)
    start = run_at.strftime('%Y%m%d-%H%M')
    arr = {'planned_run_at': run_at.isoformat(), 'start_time': start, 'companies': {}, 'customers': {}}

    jb, cid, info = configure('AGE-A', {'Overdue': 30, 'Suspended': 0}, start)
    arr['companies']['AGE-A'] = {'id': cid, **info}
    for key, st in (('G7', 2), ('GA-ctl', 3)):
        uid, inf = customer_in(jb, key, st)
        arr['customers'][key] = {'id': uid, 'company': 'AGE-A', **inf}

    jb, cid, info = configure('AGE-D', {'Overdue': 1, 'Suspended': 0}, start)
    arr['companies']['AGE-D'] = {'id': cid, **info}
    two_days = (datetime.datetime.now() - datetime.timedelta(days=2)).replace(microsecond=0)
    later_yesterday = (run_at - datetime.timedelta(days=1) + datetime.timedelta(hours=2))
    if later_yesterday.date() != (run_at - datetime.timedelta(days=1)).date():
        later_yesterday = datetime.datetime.combine((run_at - datetime.timedelta(days=1)).date(), datetime.time(23, 59))
    for key, when in (('G9', two_days), ('G10', later_yesterday)):
        uid, inf = customer_in(jb, key, 2)
        psql(f"update base_user set last_status_change = '{when:%Y-%m-%d %H:%M:%S}' where id = {uid}")   # decision 4 (SQL back-date)
        inf['back-dated last_status_change (SQL)'] = psql(f'select last_status_change from base_user where id = {uid}')
        arr['customers'][key] = {'id': uid, 'company': 'AGE-D', **inf}
    arr['log_offset_before_restart'] = log_size()
    json.dump(arr, open(ARR, 'w'), indent=1, default=str)
    print(json.dumps(arr, indent=1, default=str))


def assess():
    arr = json.load(open(ARR))
    lines = log_since(arr['log_offset_before_restart'], r'AgeingProcessTask|BasicAgeingTask|Ageing|ageing|status has expired|is after today|Reviewing', 400)
    ids = {k: v['id'] for k, v in arr['customers'].items()}
    st = {k: status_name(status_of(v)) for k, v in ids.items()}
    lsc = {k: psql(f'select last_status_change from base_user where id = {v}') for k, v in ids.items()}
    restart_at = arr.get('restart_at')
    run_lines = [l for l in lines if any(str(v) in l for v in ids.values()) or 'AgeingProcessTask' in l or 'expired' in l]
    out = {'restart_at': restart_at, 'planned_run_at': arr['planned_run_at'], 'log_lines': run_lines[:120]}

    def user_lines(key):
        # lines naming the user id, plus the decision line that quotes this user's last status change (it has no id)
        c = arr['customers'][key]
        lsc_before = str(c.get('back-dated last_status_change (SQL)') or c['last_status_change'])
        return [l for l in lines if str(ids[key]) in l or ('last change ' + lsc_before) in l][:10]

    control_ok = st['GA-ctl'] == 'Suspended'
    recs = []
    for tid, key, want, comp, extra in (
            ('AGE-07', 'G7', 'Overdue', 'AGE-A', 'Step "Overdue" in use with 30 days; status set to Overdue on the run day, so not expired.'),
            ('AGE-09', 'G9', 'Suspended', 'AGE-D', 'Step "Overdue" with 1 day; last status change back-dated with SQL to two days before (expiry yesterday).'),
            ('AGE-10', 'G10', 'Suspended', 'AGE-D', 'Step "Overdue" with 1 day; last status change back-dated with SQL to yesterday, later in the day than the run (expiry = today, date level).')):
        r = Result(tid)
        r.r['company'] = arr['companies'][comp]['id']
        r.ev('arrange', {'company config': arr['companies'][comp], 'customer': arr['customers'][key]})
        r.ev('ageing run', {'planned start_time': arr['start_time'], 'restart_at': restart_at,
                            'control GA-ctl (AGE-A, Overdue 2 not in use) status after run': st['GA-ctl'],
                            'log lines for this customer': user_lines(key)})
        if comp == 'AGE-A':
            r.check('control: the scheduled run happened in AGE-A (GA-ctl moved from Overdue 2 to Suspended)', control_ok, st['GA-ctl'])
        else:
            r.check('the scheduled run happened in AGE-D (log lines mention this customer)', bool(user_lines(key)), str(user_lines(key)[:2]))
        r.check(f'status after the run = "{want}"', st[key] == want, st[key])
        r.observe(f'{extra} Status after the scheduled run: {st[key]}; last status change now {lsc[key]}; '
                  f'log: {user_lines(key)[:2]}.')
        if tid == 'AGE-10':
            r.deviation('Run on a separate customer G10 (the plan reuses G9 before its own run); the moment of expiry was '
                        'produced by back-dating with SQL (decision 4) instead of waiting a day.')
        if tid == 'AGE-09':
            r.deviation('Elapsed time produced by back-dating the last status change with SQL (decision 4).')
        recs.append(r.finish())
    save_suite('AGE', recs)
    json.dump(out, open(os.path.join(OUT, 'age_run.json'), 'w'), indent=1, default=str)
    for x in recs:
        print(x['test_id'], x['status'], x['observed'])
    print('control GA-ctl:', st['GA-ctl'])


if __name__ == '__main__':
    if sys.argv[1] == 'arrange':
        arrange(int(sys.argv[2]) if len(sys.argv) > 2 else 12)
    elif sys.argv[1] == 'mark-restart':
        a = json.load(open(ARR)); a['restart_at'] = datetime.datetime.now().isoformat(timespec='seconds')
        json.dump(a, open(ARR, 'w'), indent=1, default=str)
    else:
        assess()
