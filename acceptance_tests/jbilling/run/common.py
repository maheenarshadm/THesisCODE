"""Common steps shared by the suites: sign up a company, log in, create a customer, change a customer's status,
add / edit a plug-in. All through jBilling's front end (forms submitted as a browser would)."""
import datetime
import json
import os
import re
import secrets

from jbtest import JB, messages, psql, text

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
CRED = os.path.join(OUT, 'credentials.json')
RUN_TAG = datetime.datetime.now().strftime('%m%d%H%M')


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def _creds():
    return json.load(open(CRED)) if os.path.exists(CRED) else {}


def _save_creds(c):
    os.makedirs(OUT, exist_ok=True)
    json.dump(c, open(CRED, 'w'), indent=1)


def signup(key):
    """Create company <key> through /signup (generated admin login); return a logged-in JB and its record."""
    creds = _creds()
    user = f'{key.lower().replace("-", "")}_{RUN_TAG}'
    pw = secrets.token_urlsafe(10)
    jb = JB()
    _, page, _ = jb.get('signup')
    f = jb.form(page)
    data = f.data({
        'user.userName': user, 'user.password': pw, 'verifiedPassword': pw,
        'contact.firstName': 'Test', 'contact.lastName': key, 'contact.phoneCountryCode': '1', 'contact.phoneAreaCode': '555',
        'contact.phoneNumber': '0100', 'contact.email': f'{user}@example.test', 'languageId': '1', 'currencyId': '1',
        'contact.organizationName': f'AT {key} {RUN_TAG}', 'contact.address1': '1 Test Street', 'contact.city': 'Test',
        'contact.stateProvince': 'TS', 'contact.countryCode': 'US', 'contact.postalCode': '00000'})
    loc, _, _ = jb.post(f.action, data, follow=False)
    m = re.search(r'companyId=(\d+)', loc or '')
    if not m:
        raise RuntimeError(f'sign-up for {key} did not return a company id: {loc!r}')
    rec = {'company_id': int(m.group(1)), 'admin_user': user, 'admin_password': pw}
    if key in creds:   # never overwrite an earlier company's login (re-runs keep every company reachable)
        creds[f'{key}#{creds[key]["company_id"]}'] = creds[key]
    creds[key] = rec
    _save_creds(creds)
    jb.login(user, pw, rec['company_id'])
    return jb, rec


def relogin(key):
    rec = _creds()[key]
    jb = JB()
    jb.login(rec['admin_user'], rec['admin_password'], rec['company_id'])
    return jb, rec


def create_customer(jb, login):
    """Customers > Add New: login name, password, contact; returns the new user id."""
    pw = secrets.token_urlsafe(10) + 'A1'
    _, page, code = jb.get('customer/edit')
    f = jb.form(page, 'customer/save')
    over = {'user.userName': login, 'newPassword': pw, 'verifiedPassword': pw,
            'contact-2.firstName': 'Cust', 'contact-2.lastName': login, 'contact-2.email': f'{login}@example.test'}
    # the primary contact's field prefix depends on the company's contact type id: find it from the form
    pref = [k.split('.')[0] for k, _ in f.fields if k.endswith('.email') and k.startswith('contact-')]
    if pref:
        p = pref[0]
        over = {k.replace('contact-2', p): v for k, v in over.items()}
    url, out, code = jb.post(f.action, f.data(over))
    uid = psql(f"select id from base_user where user_name = '{login}'")
    if not uid:
        raise RuntimeError(f'customer {login} not created: {messages(out)} {code}')
    return int(uid), messages(out)


def set_user_status(jb, uid, status_id):
    """Customer edit form: change User Status, Save."""
    url, out, code, f = jb.submit(f'customer/edit/{uid}', 'customer/save', {'user.statusId': str(status_id)})
    return messages(out), code


def status_of(uid):
    return psql(f'select status_id from base_user where id = {uid}')


def status_name(status_id, lang=1):
    return psql("select content from international_description where table_id = (select id from jbilling_table where name='user_status') "
                f"and foreign_id = {status_id} and psudo_column = 'description' and language_id = {lang}")


def plugin_save(jb, type_id, order, params=None, task_id=None, notes='acceptance test'):
    """Configuration > Plug-ins > add/edit: post the plug-in form (parameters as plg-parm-<name>, the names the form posts)."""
    path = f'plugin/edit/{task_id}' if task_id else 'plugin/edit'
    data = {'typeId': str(type_id), 'processingOrder': str(order), 'notes': notes}
    if task_id:
        data['id'] = str(task_id)
        data['versionNumber'] = psql(f'select optlock from pluggable_task where id = {task_id}')
    else:
        data['id'] = ''
    for k, v in (params or {}).items():
        data['plg-parm-' + k] = v
    url, out, code = jb.post('plugin/save', data)
    return messages(out), code


def tasks(company_id):
    rows = psql(f'select id, type_id, processing_order from pluggable_task where entity_id = {company_id} order by id')
    return [tuple(int(x) for x in r.split('|')) for r in rows.splitlines() if r]
