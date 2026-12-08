"""BLK suite: Customer Inspector (Blacklist Filter Enabled, BFE.R1/R2).
Company BLK; plug-in PaymentFilterTask (type 42) with enable_filter_user_id = true; customer B1 added through
Customer Inspector > Add to Blacklist. Oracle: the "Blacklist Matches" box on the Customer Inspector page."""
from common import RUN_TAG, create_customer, plugin_save, signup, tasks
from jbtest import messages, psql, text
from results import Result, save_suite


def run():
    recs = []
    jb, rec = signup('BLK')
    cid = rec['company_id']
    filt_msgs = plugin_save(jb, 42, 2, {'enable_filter_user_id': 'true'})  # order 1 is PaymentFakeTask's (unique per category)
    filt_id = max(t[0] for t in tasks(cid) if t[1] == 42)
    login = f'blk_b1_{RUN_TAG}'
    uid, m = create_customer(jb, login)
    _, page, _ = jb.get(f'blacklist/user/{uid}')          # the Inspector's "Add to Blacklist" button (a link)
    bl_msgs = messages(page)
    _, lpage, _ = jb.get('blacklist/list')
    listed = login in text(lpage) or f'Cust {login}' in text(lpage)
    arrange = {'filter plug-in': filt_msgs, 'filter plug-in id': filt_id,
               'filter parameter': psql(f'select name, str_value from pluggable_task_parameter where task_id = {filt_id}'),
               'customer': uid, 'add to blacklist': bl_msgs, 'blacklist screen lists B1': listed}

    # BLK-01: preference 43 left at its default 0
    r = Result('BLK-01')
    r.r['company'] = cid
    r.ev('arrange', arrange)
    _, ppage, _ = jb.get('config/show/43')
    pref = dict(jb.form(ppage, 'config/save').fields).get('preference.value')
    r.ev('preference 43 as shown on Configuration > All', pref)
    r.check('preference 43 = 0 (default)', pref == '0', str(pref))
    r.check('Blacklist screen lists B1', listed, '')
    _, ipage, _ = jb.get(f'customerInspector/inspect/{uid}')
    t = text(ipage)
    r.ev('Customer Inspector text (blacklist part)', t[t.find('Blacklist') - 100:t.find('Blacklist') + 300] if 'Blacklist' in t else '(no "Blacklist" text)')
    r.check('Inspector shows no "Blacklist Matches" box', 'Blacklist Matches' not in t and 'id="blacklist"' not in ipage, '')
    r.observe(f'Preference 43 = {pref}; B1 on Blacklist screen: {listed}; "Blacklist Matches" box shown: {"Blacklist Matches" in t}.')
    recs.append(r.finish())

    # BLK-02: preference 43 = the filter plug-in's id
    r = Result('BLK-02')
    r.r['company'] = cid
    url, out, code, f = jb.submit('config/show/43', 'config/save', {'preference.value': str(filt_id)})
    r.ev('Configuration > All: set preference 43', {'value': filt_id, 'messages': messages(out)})
    _, ppage, _ = jb.get('config/show/43')
    pref = dict(jb.form(ppage, 'config/save').fields).get('preference.value')
    r.check('preference 43 read back = filter plug-in id', pref == str(filt_id), str(pref))
    _, ipage, _ = jb.get(f'customerInspector/inspect/{uid}')
    t = text(ipage)
    i = t.find('Blacklist Matches')
    r.ev('Customer Inspector text (blacklist box)', t[i:i + 300] if i >= 0 else '(no "Blacklist Matches" text)')
    r.check('"Blacklist Matches" box shown', i >= 0, '')
    r.check('box says "User id is blacklisted."', i >= 0 and 'User id is blacklisted' in t[i:i + 600], t[i:i + 300] if i >= 0 else '')
    r.observe(f'Preference 43 = {pref}; box: {t[i:i + 160] if i >= 0 else "not shown"}.')
    recs.append(r.finish())

    save_suite('BLK', recs)
    for x in recs:
        print(x['test_id'], x['status'], x['observed'], [c['detail'] for c in x['checks'] if not c['ok']])


if __name__ == '__main__':
    run()
