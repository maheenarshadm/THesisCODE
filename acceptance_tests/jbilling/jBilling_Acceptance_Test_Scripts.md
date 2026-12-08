# jBilling acceptance tests: test scripts

Test scripts used for the jBilling 3.0.1 acceptance run of 2026-12-08 (results: 21 PASS, 1 FAIL, 48 BLOCKED, 2 UNTESTABLE; see ACCEPTANCE_TEST_REPORT.md). Python 3 standard library only; the scripts drive jBilling's web pages over HTTP at http://localhost:8080/jbilling.

## How to run (PowerShell, from the run folder, with jBilling running)

```powershell
python suite_cfg.py
python suite_pay.py
python suite_blk.py
python suite_age.py arrange 7      # sets the ageing run 7 minutes ahead; then restart jBilling
python suite_age.py mark-restart
python suite_age.py assess         # after the scheduled run time
python build_report.py
node check_run.mjs ids              # likewise: status, evidence, ageing, report, backup, reset, selftest
```

## Test case to script

| Test | Script | Where |
|---|---|---|
| CFG-01 | `suite_cfg.py` | CFG-01 block |
| CFG-02 | `suite_cfg.py` | CFG-02 block |
| CFG-04 ... CFG-12 | `suite_cfg.py` | error_case / expect_done per test id |
| PAY-01, 02, 03, 06 | `suite_pay.py` | one() with card/cheque per test id |
| PAY-04, PAY-05 | `suite_pay.py` | filter chain block |
| BLK-01, BLK-02 | `suite_blk.py` | run() |
| AGE-07, 09, 10 | `suite_age.py` | arrange() then assess() |
| CFG-03, PAY-07 (UNTESTABLE); 48 BLOCKED | `build_report.py` | reasons table (not executed) |

## Files

- `jbtest.py`: HTTP client for the jBilling web UI: login, form parsing, posting forms, reading message boxes; psql and log helpers (supporting evidence only).
- `common.py`: Shared steps: company sign-up, re-login, create customer, set customer status, plug-in save.
- `results.py`: Result object: checks, evidence, observed text, verdict (PASS only if every check holds); writes results_<suite>.json.
- `suite_cfg.py`: CFG suite (Configuration > Ageing): CFG-01, 02, 04-12. Each test signs up its own company.
- `suite_pay.py`: PAY suite (Make Payment): PAY-01-06, fake payment processor test cards; PaymentFilterTask chain for PAY-04/05.
- `suite_blk.py`: BLK suite (Blacklist + Customer Inspector): BLK-01, BLK-02 via preference 43.
- `suite_age.py`: AGE suite (scheduled ageing run): arrange -> restart jBilling -> assess. AGE-07, AGE-09, AGE-10 (SQL back-date per decision 4).
- `build_report.py`: Merges suite results with the BLOCKED/UNTESTABLE reasons into out/results.json and writes ACCEPTANCE_TEST_REPORT.md.
- `check_run.mjs`: Independent checks of the run (ids, statuses, evidence, ageing run, report numbers, backup, reset, self-test).
- `GATES.md`: Completion gates and their recorded evidence.

## jbtest.py

HTTP client for the jBilling web UI: login, form parsing, posting forms, reading message boxes; psql and log helpers (supporting evidence only).

```python
"""Black-box client for the jBilling 3.0.1 web front end (standard library only).

Forms are submitted the way a browser does: the page is fetched, every field of the form is read with its
current value (inputs, checked boxes, selected options, textareas), only the fields the test changes are
overridden, and the result is posted to the form's own action URL.
"""
import html
import http.cookiejar
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

BASE = 'http://localhost:8080/jbilling'
ENV = r'D:\thesis_revision\case_study_2_jbilling\jbilling_env'
PSQL = os.path.join(ENV, 'pgsql', 'bin', 'psql.exe')
LOG = os.path.join(ENV, 'jBilling', 'logs', 'jbilling.log')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Form:
    def __init__(self, attrs):
        self.action = attrs.get('action', '')
        self.method = (attrs.get('method') or 'get').lower()
        self.id = attrs.get('id') or attrs.get('name') or ''
        self.fields = []          # (name, value) in document order, only "successful" controls
        self.controls = {}        # name -> list of control descriptions (for inspection)

    def data(self, overrides=None, drop=()):
        """Field list for submission: overrides replace every value of that name (None removes it)."""
        overrides = dict(overrides or {})
        out, done = [], set()
        for k, v in self.fields:
            if k in drop:
                continue
            if k in overrides:
                if k not in done:
                    val = overrides[k]
                    if val is not None:
                        out.extend((k, x) for x in (val if isinstance(val, list) else [val]))
                    done.add(k)
                continue
            out.append((k, v))
        for k, val in overrides.items():
            if k not in done and val is not None:
                out.extend((k, x) for x in (val if isinstance(val, list) else [val]))
        return out


class FormParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms, self.cur, self.select, self.sel_opts, self.textarea = [], None, None, [], None

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else '') for k, v in attrs}
        if tag == 'form':
            self.cur = Form(a)
            self.forms.append(self.cur)
            return
        if self.cur is None:
            return
        name = a.get('name')
        if tag == 'input' and name:
            typ = a.get('type', 'text').lower()
            self.cur.controls.setdefault(name, []).append(dict(a, tag='input'))
            if typ in ('submit', 'button', 'image', 'reset', 'file'):
                return
            if typ in ('checkbox', 'radio'):
                if 'checked' in a:
                    self.cur.fields.append((name, a.get('value', 'on')))
                return
            self.cur.fields.append((name, a.get('value', '')))
        elif tag == 'select' and name:
            self.select, self.sel_opts = (name, 'multiple' in a), []
            self.cur.controls.setdefault(name, []).append(dict(a, tag='select'))
        elif tag == 'option' and self.select:
            self.sel_opts.append((a.get('value'), 'selected' in a, []))
            self._opt_text = self.sel_opts[-1][2]
        elif tag == 'textarea' and name:
            self.textarea = (name, [])
            self.cur.controls.setdefault(name, []).append(dict(a, tag='textarea'))

    def handle_data(self, data):
        if self.textarea:
            self.textarea[1].append(data)
        elif self.select and self.sel_opts:
            self.sel_opts[-1][2].append(data)

    def handle_endtag(self, tag):
        if tag == 'select' and self.select and self.cur is not None:
            name, multiple = self.select
            opts = [(v if v is not None else ''.join(t).strip(), s, ''.join(t).strip()) for v, s, t in self.sel_opts]
            self.cur.controls[name][-1]['options'] = [(v, t) for v, _, t in opts]
            chosen = [v for v, s, _ in opts if s]
            if not chosen and opts and not multiple:
                chosen = [opts[0][0]]
            self.cur.fields.extend((name, v) for v in chosen)
            self.select = None
        elif tag == 'textarea' and self.textarea and self.cur is not None:
            self.cur.fields.append((self.textarea[0], ''.join(self.textarea[1])))
            self.textarea = None
        elif tag == 'form':
            self.cur = None


def forms(page):
    p = FormParser()
    p.feed(page)
    return p.forms


def text(page):
    page = re.sub(r'<(script|style)\b.*?</\1>', ' ', page, flags=re.S | re.I)
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', page)).split())


def messages(page):
    """Flash / error message boxes on a jBilling page (msg-box divs)."""
    out = []
    for m in re.finditer(r'(<div[^>]*class="msg-box[^"]*"[^>]*>)(.*?)</div>', page, re.S):
        if re.search(r'display:\s*none', m.group(1)):
            continue  # hidden template box used by client-side validation, not a shown message
        t = ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', m.group(2))).split())
        if t:
            out.append(t)
    return out


class JB:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.follow = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.nofollow = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), NoRedirect)

    @staticmethod
    def url(path):
        if path.startswith('http'):
            return path
        if path.startswith('/jbilling'):
            return 'http://localhost:8080' + path
        return BASE + '/' + path.lstrip('/')

    def get(self, path, params=None):
        u = self.url(path) + ('?' + urllib.parse.urlencode(params, doseq=True) if params else '')
        try:
            with self.follow.open(u, timeout=300) as r:
                return r.geturl(), r.read().decode('utf-8', 'replace'), 200
        except urllib.error.HTTPError as e:
            return u, e.read().decode('utf-8', 'replace'), e.code

    def post(self, path, data, follow=True):
        body = urllib.parse.urlencode(data, doseq=True).encode()
        req = urllib.request.Request(self.url(path), data=body)
        opener = self.follow if follow else self.nofollow
        try:
            with opener.open(req, timeout=300) as r:
                return r.geturl(), r.read().decode('utf-8', 'replace'), 200
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303):
                return e.headers.get('Location', ''), '', e.code
            return self.url(path), e.read().decode('utf-8', 'replace'), e.code

    def form(self, page, pick=None):
        fs = forms(page)
        if pick is None:
            return fs[0]
        for f in fs:
            if pick in (f.action or '') or pick == f.id:
                return f
        raise LookupError(f'no form matching {pick!r}; forms: {[(f.id, f.action) for f in fs]}')

    def submit(self, path, pick=None, overrides=None, drop=(), extra=None, follow=True):
        """GET path, take the form, apply overrides, POST it to its action. Returns (url, page, code, form)."""
        _, page, code = self.get(path)
        if code != 200:
            raise RuntimeError(f'GET {path} -> HTTP {code}')
        f = self.form(page, pick)
        data = f.data(overrides, drop) + list((extra or {}).items())
        url, out, code = self.post(f.action or path, data, follow=follow)
        return url, out, code, f

    def login(self, user, password, company_id):
        self.get('login/auth')
        url, _, _ = self.post('j_spring_security_check',
                              {'j_username': user, 'j_password': password, 'j_client_id': str(company_id)}, follow=False)
        if 'login/auth' in url or 'authfail' in url:
            raise RuntimeError('login failed')
        return url


def psql(sql):
    r = subprocess.run([PSQL, '-h', 'localhost', '-U', 'jbilling', '-d', 'jbilling_test', '-t', '-A', '-F', '|', '-c', sql],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr)
    return r.stdout.strip()


def log_size():
    return os.path.getsize(LOG)


def log_since(offset, pattern=None, limit=40):
    with open(LOG, encoding='utf-8', errors='replace') as fh:
        fh.seek(offset)
        lines = [l.rstrip() for l in fh]
    if pattern:
        lines = [l for l in lines if re.search(pattern, l)]
    return [l[:400] for l in lines[:limit]]


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, indent=1, default=str)
```

## common.py

Shared steps: company sign-up, re-login, create customer, set customer status, plug-in save.

```python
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
```

## results.py

Result object: checks, evidence, observed text, verdict (PASS only if every check holds); writes results_<suite>.json.

```python
"""Test-result records: expected (from the plan), observed, assertion checks and evidence."""
import json
import os

from common import OUT, now

PLAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'test_cases.csv')


def plan_rows():
    import csv
    return {r['test_id']: r for r in csv.DictReader(open(PLAN, encoding='utf-8'))}


class Result:
    def __init__(self, test_id):
        row = plan_rows()[test_id]
        self.r = {'test_id': test_id, 'suite': row['suite'], 'title': row['title'], 'covers': row['covers'],
                  'expected': row['expected'], 'status': None, 'observed': '', 'checks': [], 'evidence': [],
                  'executed_at': now(), 'company': None, 'deviations_from_plan': []}

    def check(self, name, ok, detail=''):
        self.r['checks'].append({'check': name, 'ok': bool(ok), 'detail': detail})
        return ok

    def ev(self, kind, value):
        self.r['evidence'].append({'kind': kind, 'value': value})

    def observe(self, s):
        self.r['observed'] = (self.r['observed'] + ' ' + s).strip()

    def deviation(self, s):
        self.r['deviations_from_plan'].append(s)

    def finish(self):
        self.r['status'] = 'PASS' if self.r['checks'] and all(c['ok'] for c in self.r['checks']) else 'FAIL'
        return self.r


def save_suite(suite, records):
    os.makedirs(OUT, exist_ok=True)
    json.dump(records, open(os.path.join(OUT, f'results_{suite}.json'), 'w', encoding='utf-8'), indent=1, default=str)
```

## suite_cfg.py

CFG suite (Configuration > Ageing): CFG-01, 02, 04-12. Each test signs up its own company.

```python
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
```

## suite_pay.py

PAY suite (Make Payment): PAY-01-06, fake payment processor test cards; PaymentFilterTask chain for PAY-04/05.

```python
"""PAY suite: Customers > Make Payment > (Process in Real-Time) > Confirm > Make Payment
(Payment Outcome Resolution POR, Payment Balance Assignment PBA).
Company PAY, default PaymentFakeTask (outcome by the card number's last digit: even OK, odd FAIL, 0 unavailable),
one new customer per payment, no invoices. Oracle: flash message, payment detail "Payment Result" and
"Remaining Balance", customer detail "Total Owed"."""
import re

from common import RUN_TAG, create_customer, plugin_save, signup, tasks
from jbtest import messages, psql, text
from results import Result, save_suite

OK, FAIL, UNAVAIL = '4000000000000002', '4111111111111111', '4000000000000010'


def pay(jb, uid, card=None, cheque=False, real_time=True):
    _, page, _ = jb.get('payment/edit', {'userId': uid})
    f = jb.form(page, 'payment/confirm')
    over = {'payment.amountAsDecimal': '100.00', 'processNow': 'on' if real_time else None}
    if card:
        over.update({'creditCard.name': 'Test Card', 'creditCard.number': card, 'expiryMonth': '12', 'expiryYear': '2030'})
    if cheque:
        over.update({'cheque.bank': 'Test Bank', 'cheque.number': '1001', 'cheque.date': dict(f.fields)['payment.paymentDate']})
    _, p2, c2 = jb.post(f.action, f.data(over))
    confirm_msgs = messages(p2)
    g = jb.form(p2, 'payment/save')
    _, p3, c3 = jb.post(g.action, g.data())
    flash = messages(p3)
    pid = psql(f'select max(id) from payment where user_id = {uid}')
    detail = {}
    if pid:
        _, p4, _ = jb.get(f'payment/show/{pid}')
        t = text(p4)
        m = re.search(r'Payment Result (.+?) Payment ID', t)
        detail['payment_result'] = m.group(1).strip() if m else None
        m = re.search(r'Remaining Balance (\S+)', t)
        detail['remaining_balance'] = m.group(1) if m else None
        detail['db (result_id|amount|balance)'] = psql(f'select result_id, amount, balance from payment where id = {pid}')
    _, p5, _ = jb.get(f'customer/show/{uid}')
    m = re.search(r'Total Owed (\S+)', text(p5))
    detail['total_owed'] = m.group(1) if m else None
    return {'confirm_messages': confirm_msgs, 'flash': flash, 'payment_id': pid, **detail}


def money(s):
    return None if s is None else s.replace('US$', '').replace(',', '')


def run():
    recs = []
    jb, rec = signup('PAY')
    cid = rec['company_id']

    def one(tid, card=None, cheque=False, real_time=True, flash=None, result=None, balance=None, owed=None, note=None):
        r = Result(tid)
        r.r['company'] = cid
        if note:
            r.deviation(note)
        uid, m = create_customer(jb, f'{tid.lower().replace("-", "")}_{RUN_TAG}')
        r.ev('arrange: customer created', {'user_id': uid, 'messages': m})
        o = pay(jb, uid, card=card, cheque=cheque, real_time=real_time)
        r.ev('payment pages', o)
        if flash:
            r.check(f'flash contains "{flash}"', any(flash in x for x in o['flash']), str(o['flash']))
        if result:
            r.check(f'Payment Result "{result}"', o.get('payment_result') == result, str(o.get('payment_result')))
        if balance is not None:
            r.check(f'Remaining Balance {balance}', money(o.get('remaining_balance')) == balance, str(o.get('remaining_balance')))
        if owed is not None:
            r.check(f'Total Owed {owed}', money(o.get('total_owed')) == owed, str(o.get('total_owed')))
        r.observe(f"Flash {o['flash']}; Payment Result {o.get('payment_result')}; Remaining Balance {o.get('remaining_balance')}; "
                  f"Total Owed {o.get('total_owed')}.")
        recs.append(r.finish())

    one('PAY-01', card=UNAVAIL, flash='Failed to process new payment', result='Processor unavailable', balance='0.00', owed='0.00')
    one('PAY-02', card=OK, flash='Successfully processed new credit card payment', result='Successful', balance='100.00', owed='-100.00')
    one('PAY-03', card=FAIL, result='Failed', balance='0.00', owed='0.00')
    one('PAY-06', cheque=True, real_time=False, result='Entered', balance='100.00', note='Paid by cheque (the plan allows cheque or card without real time).')

    # PAY-04/05 arrange: PaymentFilterTask at order 1 (no filters), PaymentFakeTask moved to order 2 (Configuration > Plug-ins)
    fake = [t for t in tasks(cid) if t[1] == 21][0][0]
    m2 = plugin_save(jb, 21, 2, {'all': 'yes'}, task_id=fake)   # free order 1 first (orders are unique per category)
    m1 = plugin_save(jb, 42, 1)
    chain = psql(f"select t.processing_order, tt.class_name from pluggable_task t join pluggable_task_type tt on tt.id = t.type_id "
                 f"where t.entity_id = {cid} and tt.category_id = (select category_id from pluggable_task_type where id = 21) order by 1")
    for tid, card, result, bal in (('PAY-04', UNAVAIL, 'Processor unavailable', '0.00'), ('PAY-05', OK, 'Successful', '100.00')):
        one(tid, card=card, result=result, balance=bal,
            note='PaymentFakeTask re-saved with its existing parameter all=yes (the edit form does not show existing values, plan section 8.4).')
        recs[-1]['evidence'].insert(0, {'kind': 'arrange: payment plug-in chain', 'value': {'filter_added': m1, 'fake_moved': m2, 'chain (order|class)': chain}})
        recs[-1]['checks'].insert(0, {'check': 'chain: PaymentFilterTask order 1, PaymentFakeTask order 2',
                                      'ok': chain.splitlines() == ['1|com.sapienter.jbilling.server.payment.tasks.PaymentFilterTask',
                                                                   '2|com.sapienter.jbilling.server.pluggableTask.PaymentFakeTask'],
                                      'detail': chain})
        recs[-1]['status'] = 'PASS' if all(c['ok'] for c in recs[-1]['checks']) else 'FAIL'

    save_suite('PAY', recs)
    for x in recs:
        print(x['test_id'], x['status'], x['observed'], [c['detail'] for c in x['checks'] if not c['ok']])


if __name__ == '__main__':
    run()
```

## suite_blk.py

BLK suite (Blacklist + Customer Inspector): BLK-01, BLK-02 via preference 43.

```python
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
```

## suite_age.py

AGE suite (scheduled ageing run): arrange -> restart jBilling -> assess. AGE-07, AGE-09, AGE-10 (SQL back-date per decision 4).

```python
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
```

## build_report.py

Merges suite results with the BLOCKED/UNTESTABLE reasons into out/results.json and writes ACCEPTANCE_TEST_REPORT.md.

```python
"""Merge the suite results with the non-executed tests (BLOCKED / UNTESTABLE, with reasons) into out/results.json,
then write ../ACCEPTANCE_TEST_REPORT.md. Every number in the report is computed here from results.json."""
import collections
import json
import os
import re

from common import OUT
from results import plan_rows

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.join(HERE, '..', 'ACCEPTANCE_TEST_REPORT.md')

CATEGORY_DEFECT = ('needs a product (product, order or invoice). jBilling cannot create a product category through its UI on this '
                   'database: the shipped 3.0.1 schema has item_type.internal NOT NULL without a default and the 3.0.1 code never '
                   'sets it. The user chose to report these tests as blocked rather than insert a category with SQL (2026-12-08).')
SQL_REFUSED = ('the precondition needs one row the UI cannot create ({what}); the user chose not to use SQL for it (decision 1, '
               '2026-12-08).')
NR = {'CFG-03': 'Not reachable from the front end: the form always posts a hidden welcome message ("placeholder_text"), and a '
                'request without it is rejected earlier by the API @NotNull check. Recorded as untestable at UI level (decision 6).',
      'PAY-07': 'Not reachable from the front end: no payment plug-in returns "Entered"; it would need a tampered request plus a '
                'router plug-in the form cannot configure. Recorded as untestable at UI level (decision 6).'}


def merge():
    rows = plan_rows()
    executed = {}
    for suite in ('CFG', 'PAY', 'BLK', 'AGE'):
        p = os.path.join(OUT, f'results_{suite}.json')
        for r in json.load(open(p, encoding='utf-8')):
            executed[r['test_id']] = r
    tests = []
    for tid, row in rows.items():
        if tid in executed:
            tests.append(executed[tid])
            continue
        base = {'test_id': tid, 'suite': row['suite'], 'title': row['title'], 'covers': row['covers'], 'expected': row['expected']}
        if tid in NR:
            tests.append({**base, 'status': 'UNTESTABLE', 'reason': NR[tid]})
        elif tid == 'TAX-07':
            tests.append({**base, 'status': 'BLOCKED', 'reason': 'SQL precondition refused: ' + SQL_REFUSED.format(what='a customer without a primary contact')
                          + ' It also needs a product: ' + CATEGORY_DEFECT})
        elif tid == 'CUR-03':
            tests.append({**base, 'status': 'BLOCKED', 'reason': 'SQL precondition refused: ' + SQL_REFUSED.format(what='a currency with no exchange rate at all')
                          + ' It also needs a product: ' + CATEGORY_DEFECT})
        else:
            tests.append({**base, 'status': 'BLOCKED', 'reason': 'Blocked by a jBilling defect: the test ' + CATEGORY_DEFECT})
    res = {'preflight': json.load(open(os.path.join(OUT, 'preflight.json'))),
           'ageing_run': json.load(open(os.path.join(OUT, 'age_run.json'))),
           'tests': tests}
    json.dump(res, open(os.path.join(OUT, 'results.json'), 'w', encoding='utf-8'), indent=1, default=str)
    return res


def rules(covers):
    return [m.group(1) + '.' + m.group(2) for m in re.finditer(r'([A-Z]{3})\.(R\d)', covers)]


def esc(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def write(res):
    T = res['tests']
    c = collections.Counter(t['status'] for t in T)
    ex = [t for t in T if t['status'] in ('PASS', 'FAIL')]
    by_suite = collections.OrderedDict()
    for t in T:
        by_suite.setdefault(t['suite'], collections.Counter())[t['status']] += 1
    all_rules = sorted({r for t in T for r in rules(t['covers'])})
    exec_rules = sorted({r for t in ex for r in rules(t['covers'])})
    pass_rules = sorted({r for t in ex if t['status'] == 'PASS' for r in rules(t['covers'])})
    fail_rules = sorted({r for t in ex if t['status'] == 'FAIL' for r in rules(t['covers'])})
    pre, age = res['preflight'], res['ageing_run']

    L = []
    L.append('# jBilling acceptance test report')
    L.append('')
    L.append(f'Run date: {pre["server_date"]}. System under test: jBilling 3.0.1 at commit 748ed1d (the commit the C02 DMN rules '
             'were mined from), run from `D:\\thesis_revision\\case_study_2_jbilling\\jbilling_env`. Test basis: '
             '`TEST_PLAN.md` / `test_cases.csv` (72 tests tracing all 16 decisions / 53 rules of the C02 DMN model). '
             'Raw results: `run/out/results.json`; test code: `run/`.')
    L.append('')
    L.append('## Summary')
    L.append('')
    L.append('| Status | Tests |')
    L.append('|---|---|')
    for k in ('PASS', 'FAIL', 'BLOCKED', 'UNTESTABLE'):
        L.append(f'| {k} | {c.get(k, 0)} |')
    L.append(f'| Total | {len(T)} |')
    L.append('')
    L.append(f'- **Executed: {len(ex)} of {len(T)} tests. Passed: {c.get("PASS", 0)} of {len(ex)} executed.**')
    L.append(f'- DMN rules exercised by executed tests: {len(exec_rules)} of {len(all_rules)} rules referenced by the plan '
             f'({", ".join(exec_rules)}); all executed tests of {len(pass_rules)} of them passed'
             + (f'; rules with a failing test: {", ".join(fail_rules)}.' if fail_rules else '.'))
    L.append(f'- {c.get("BLOCKED", 0)} tests were not run because they need a product, and jBilling cannot create a product '
             'category through its UI on this database (defect J1 below); 2 of them would also have needed one SQL row, which '
             'the user declined.')
    L.append(f'- {c.get("UNTESTABLE", 0)} tests are not reachable from the front end (as the plan already stated).')
    L.append('')
    L.append('| Suite | PASS | FAIL | BLOCKED | UNTESTABLE |')
    L.append('|---|---|---|---|---|')
    for s, cc in by_suite.items():
        L.append(f'| {s} | {cc.get("PASS", 0)} | {cc.get("FAIL", 0)} | {cc.get("BLOCKED", 0)} | {cc.get("UNTESTABLE", 0)} |')
    L.append('')
    L.append('## How the tests were run')
    L.append('')
    L.append(f'- **Starting state:** jBilling\'s built-in system data only (`load-system-data.ps1`); before the first sign-up the '
             f'database held {pre["companies_before"]} companies and {pre["users_before"]} users. The previous database state '
             '(BRIDGE pilot) was backed up first (`backups\\jbilling_test_after_bridge_pilot_2026-12-08.dump`).')
    L.append('- **Black box through the front end:** test scripts (Python, standard library) drive jBilling\'s web pages over HTTP. '
             'Each form is fetched, all its fields are read with their current values, only the test\'s values are changed, and '
             'the form is posted to its own action URL, as a browser would. Outcomes are read from the pages (message boxes, '
             'detail pages, values read back after re-opening a screen); the database and jBilling\'s log are used only as '
             'supporting evidence.')
    L.append('- **Fresh data per test:** each CFG test signs up its own company (so it starts from the sign-up default); PAY, BLK '
             'and AGE use one company per suite (AGE: two), with a new customer per test.')
    L.append(f'- **Scheduled ageing (decision 5):** ageing has no UI trigger. The ageing plug-in\'s start time was set to '
             f'{age.get("planned_run_at")}, jBilling was restarted at {age.get("restart_at")}, and the suite waited for the run.')
    L.append('- **Decisions taken by the user before the run** (plan section 6): values a widget cannot produce are sent in the '
             'form request (CFG-06, CFG-10); elapsed time for AGE-09/AGE-10 is produced by back-dating the last status change '
             'with SQL; tests needing a SQL-created precondition (TAX-07, CUR-03) are reported BLOCKED; CFG-03 and PAY-07 are '
             'recorded as untestable; product-dependent tests are reported BLOCKED (defect J1). The cancellation-fee rules-file '
             'decision became moot, since the FEE suite needs products.')
    L.append('')
    L.append('## Results of the executed tests')
    L.append('')
    L.append('| Test | Title | DMN rules | Status | Observed |')
    L.append('|---|---|---|---|---|')
    for t in ex:
        L.append(f'| {t["test_id"]} | {esc(t["title"])} | {esc(t["covers"])} | **{t["status"]}** | {esc(t["observed"])[:420]} |')
    L.append('')
    fails = [t for t in ex if t['status'] == 'FAIL']
    if fails:
        L.append('### Failed tests')
        L.append('')
        for t in fails:
            L.append(f'- **{t["test_id"]} {esc(t["title"])}** ({esc(t["covers"])}). Expected: {esc(t["expected"])}')
            for ch in t['checks']:
                if not ch['ok']:
                    L.append(f'  - Failed check: {esc(ch["check"])} (observed: {esc(ch["detail"])[:200]})')
            L.append(f'  - Observed: {esc(t["observed"])[:500]}')
            note = plan_rows()[t['test_id']].get('notes', '')
            if note:
                L.append(f'  - Plan note (written before the run): {esc(note)}')
        L.append('')
    devs = [(t['test_id'], d) for t in ex for d in t.get('deviations_from_plan', [])]
    if devs:
        L.append('### Deviations from the plan in executed tests')
        L.append('')
        for tid, d in devs:
            L.append(f'- {tid}: {esc(d)}')
        L.append('- AGE suite: the plan\'s control for "the scheduled run happened" is AGE-01, which is blocked. A control customer '
                 'that is not a plan test was added to company AGE-A (status "Overdue 2", not in use, so it must be aged); '
                 'AGE-07 counts only if that control was aged. In AGE-D, AGE-09 and AGE-10 cite their own log lines.')
        L.append('- AGE suite: each company\'s billing-process plug-in was given a start time in 2099 through Configuration > '
                 'Plug-ins. Sign-up creates it without its required parameter, which otherwise aborts scheduling for the company '
                 '(defect J2); without this workaround no ageing run happens.')
        L.append('')
    L.append('## Tests not executed')
    L.append('')
    L.append('| Test | Title | DMN rules | Status | Reason |')
    L.append('|---|---|---|---|---|')
    short = {'CAT': 'needs a product; category cannot be created in the UI (J1)'}
    for t in T:
        if t['status'] in ('PASS', 'FAIL'):
            continue
        reason = t['reason']
        if reason.startswith('Blocked by a jBilling defect'):
            reason = short['CAT']
        elif reason.startswith('SQL precondition refused'):
            reason = 'needs a SQL-created row (declined by the user, decision 1); also needs a product (J1)'
        L.append(f'| {t["test_id"]} | {esc(t["title"])} | {esc(t["covers"])} | {t["status"]} | {esc(reason)} |')
    L.append('')
    L.append('## jBilling defects relevant to this run')
    L.append('')
    L.append('- **J1. Product categories cannot be created through the UI** on the shipped 3.0.1 schema: `item_type.internal` is '
             'NOT NULL without a default, and the 3.0.1 code never sets it. Every product needs a category, so no product, order '
             f'or invoice can be created through the front end. This blocks {c.get("BLOCKED", 0)} of the {len(T)} tests.')
    L.append('- **J2. Companies created by sign-up never run scheduled ageing or billing:** sign-up creates the billing-process '
             'plug-in without its required parameter, and the resulting start-up failure aborts scheduling for that company. '
             'Worked around through Configuration > Plug-ins (see deviations).')
    L.append('')
    L.append('## Limitations')
    L.append('')
    L.append(f'- Only {len(ex)} of {len(T)} tests could be executed; the blocked suites (AST, ORD, INV, FEE, PRO, TAX, CUR and most '
             'of AGE) are untested, so their DMN rules have no application-level result in this run.')
    L.append('- AGE-09 and AGE-10 rely on a SQL back-date of the customer\'s last status change instead of real elapsed time '
             '(decision 4); CFG-06 and CFG-10 send a value the widget blocks.')
    L.append('- One run on one day; each test was executed once.')
    L.append('')
    with open(REPORT, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(L))
    print('report written:', REPORT)
    print(dict(c), f'executed {len(ex)}', f'rules exec {len(exec_rules)}/{len(all_rules)}')


if __name__ == '__main__':
    write(merge())
```

## check_run.mjs

Independent checks of the run (ids, statuses, evidence, ageing run, report numbers, backup, reset, self-test).

```javascript
// Verifies the acceptance-test run artifacts against the plan and the user's decisions (2026-12-08).
// Usage: node check_run.mjs <gate>   gates: ids | status | evidence | report | ageing | backup | reset | selftest
// Prints "OK <gate>" and exits 0 only when the gate holds.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PLAN_CSV = path.join(HERE, '..', 'test_cases.csv');
const RESULTS = path.join(HERE, 'out', 'results.json');
const REPORT = path.join(HERE, '..', 'ACCEPTANCE_TEST_REPORT.md');
const BACKUP = 'D:/thesis_revision/case_study_2_jbilling/backups/jbilling_test_after_bridge_pilot_2026-12-08.dump';

// Decisions: product-free tests run; TAX-07/CUR-03 blocked (SQL precondition refused); CFG-03/PAY-07 untestable (NR);
// every product-dependent test blocked by the item_type.internal defect.
const RUNNABLE = ['CFG-01','CFG-02','CFG-04','CFG-05','CFG-06','CFG-07','CFG-08','CFG-09','CFG-10','CFG-11','CFG-12',
  'AGE-07','AGE-09','AGE-10','PAY-01','PAY-02','PAY-03','PAY-04','PAY-05','PAY-06','BLK-01','BLK-02'];
const UNTESTABLE = ['CFG-03', 'PAY-07'];
const USER_BLOCKED = ['TAX-07', 'CUR-03'];

function planIds() {
  const lines = fs.readFileSync(PLAN_CSV, 'utf8').split(/\r?\n/);
  const ids = [];
  for (const l of lines.slice(1)) { const m = l.match(/^([A-Z]{3}-\d{2}),/); if (m) ids.push(m[1]); }
  return ids;
}

function fail(msg) { console.log('FAIL ' + msg); process.exit(1); }

function checkIds(res, ids) {
  const got = res.tests.map(t => t.test_id);
  if (ids.length !== 72) return `plan has ${ids.length} ids, expected 72`;
  if (new Set(got).size !== got.length) return 'duplicate test ids in results';
  const missing = ids.filter(i => !got.includes(i)), extra = got.filter(i => !ids.includes(i));
  if (missing.length || extra.length) return `missing ${missing} extra ${extra}`;
  return null;
}

function checkStatus(res, ids) {
  for (const t of res.tests) {
    const id = t.test_id;
    if (RUNNABLE.includes(id)) { if (!['PASS', 'FAIL'].includes(t.status)) return `${id} runnable but status ${t.status}`; }
    else if (UNTESTABLE.includes(id)) { if (t.status !== 'UNTESTABLE' || !t.reason) return `${id} should be UNTESTABLE with reason`; }
    else if (USER_BLOCKED.includes(id)) { if (t.status !== 'BLOCKED' || !/SQL/i.test(t.reason || '')) return `${id} should be BLOCKED (SQL precondition)`; }
    else if (t.status !== 'BLOCKED' || !/item_type\.internal/.test(t.reason || '')) return `${id} should be BLOCKED by the category defect`;
  }
  return null;
}

function checkEvidence(res) {
  for (const t of res.tests.filter(t => RUNNABLE.includes(t.test_id))) {
    if (!t.expected || !t.observed || !String(t.observed).trim()) return `${t.test_id} lacks expected/observed`;
    if (!Array.isArray(t.evidence) || t.evidence.length === 0) return `${t.test_id} has no evidence`;
    if (!t.executed_at) return `${t.test_id} has no executed_at`;
    if (t.status === 'PASS' && t.checks && t.checks.some(c => !c.ok)) return `${t.test_id} PASS with a failed check`;
    if (t.status === 'FAIL' && t.checks && t.checks.every(c => c.ok)) return `${t.test_id} FAIL with all checks ok`;
    if (!Array.isArray(t.checks) || t.checks.length === 0) return `${t.test_id} has no assertion checks`;
  }
  return null;
}

function counts(res) {
  const c = { PASS: 0, FAIL: 0, BLOCKED: 0, UNTESTABLE: 0 };
  for (const t of res.tests) c[t.status]++;
  return c;
}

function checkReport(res) {
  if (!fs.existsSync(REPORT)) return 'report missing';
  const md = fs.readFileSync(REPORT, 'utf8');
  const c = counts(res);
  for (const [k, v] of Object.entries(c)) {
    const m = md.match(new RegExp(`\\|\\s*${k}\\s*\\|\\s*(\\d+)\\s*\\|`));
    if (!m || Number(m[1]) !== v) return `report count for ${k} is ${m ? m[1] : 'absent'}, results say ${v}`;
  }
  for (const t of res.tests) if (!md.includes(t.test_id)) return `report does not list ${t.test_id}`;
  const exec = c.PASS + c.FAIL;
  if (!md.includes(`${c.PASS} of ${exec}`)) return `report lacks pass rate "${c.PASS} of ${exec}"`;
  return null;
}

function checkAgeing(res) {
  const r = res.ageing_run || {};
  if (!r.restart_at || !Array.isArray(r.log_lines) || r.log_lines.length === 0) return 'no ageing run evidence';
  if (!r.log_lines.some(l => /AgeingProcessTask|ageing|Ageing/.test(l))) return 'ageing log lines do not mention ageing';
  for (const id of ['AGE-07', 'AGE-09', 'AGE-10']) {
    const t = res.tests.find(x => x.test_id === id);
    if (!t || !(t.evidence || []).some(e => /ageing run/i.test(JSON.stringify(e)))) return `${id} does not cite the ageing run`;
  }
  return null;
}

function checkReset(res) {
  const p = res.preflight || {};
  if (p.companies_before !== 0 || p.users_before !== 0) return `database not in system-data state before the run: ${JSON.stringify(p)}`;
  return null;
}

const gate = process.argv[2];
if (gate === 'backup') {
  if (!fs.existsSync(BACKUP) || fs.statSync(BACKUP).size < 100000) fail('pilot backup missing or too small');
  console.log('OK backup'); process.exit(0);
}
if (!fs.existsSync(RESULTS)) fail('results.json missing');
const res = JSON.parse(fs.readFileSync(RESULTS, 'utf8'));
const ids = planIds();

if (gate === 'selftest') {
  // positive controls: each checker must reject a corrupted copy
  const clone = () => JSON.parse(JSON.stringify(res));
  const a = clone(); a.tests.pop(); if (!checkIds(a, ids)) fail('ids checker accepted a missing test');
  const b = clone(); b.tests.find(t => t.test_id === 'CFG-01').status = 'BLOCKED'; if (!checkStatus(b, ids)) fail('status checker accepted a blocked runnable test');
  const c = clone(); c.tests.find(t => t.test_id === 'PAY-02').evidence = []; if (!checkEvidence(c)) fail('evidence checker accepted empty evidence');
  const d = clone(); d.tests.find(t => t.test_id === 'BLK-01').status = d.tests.find(t => t.test_id === 'BLK-01').status === 'PASS' ? 'FAIL' : 'PASS';
  if (!checkReport(d)) fail('report checker accepted changed counts');
  const e = clone(); e.ageing_run = {}; if (!checkAgeing(e)) fail('ageing checker accepted no evidence');
  const f = clone(); f.preflight = { companies_before: 1, users_before: 3 }; if (!checkReset(f)) fail('reset checker accepted a dirty database');
  console.log('OK selftest'); process.exit(0);
}
const fns = { ids: () => checkIds(res, ids), status: () => checkStatus(res, ids), evidence: () => checkEvidence(res),
  report: () => checkReport(res), ageing: () => checkAgeing(res), reset: () => checkReset(res) };
if (!fns[gate]) fail('unknown gate ' + gate);
const err = fns[gate]();
if (err) fail(err);
console.log('OK ' + gate);
```

## GATES.md

Completion gates and their recorded evidence.

```markdown
# Gates: jBilling acceptance-test run (2026-12-08)

OWNS: acceptance_tests/jbilling/run/**, acceptance_tests/jbilling/ACCEPTANCE_TEST_REPORT.md

Scope: run the 22 product-free tests of TEST_PLAN.md against the real jBilling 3.0.1 through its front end, classify
the other 50 per the user's decisions (category defect, SQL precondition refused, not reachable), and write a Markdown
report whose numbers are recomputed from the results.

- [x] G1: The pilot database state was backed up before the reset.
  CHECK: node check_run.mjs backup
  EXPECT: OK backup
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=a001013835979cde9445f8cfeb4dfcdfb46d7ec9e38aefa41ba550e10875295f; exit=0; EXPECT=matched; output-sha256=8ba70056a26bdab488e7bf06abbcf0b8bcea7a373fbe768069875a28bd9adaf5; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G2: The run started from the system-data-only state (no company, no user before sign-up).
  CHECK: node check_run.mjs reset
  EXPECT: OK reset
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=644ca8eb93e24427ad1e70af5a37f8176d81f5b190ddddd44e04d2a33c5ce5a0; exit=0; EXPECT=matched; output-sha256=4f5ad6b761430e7330bf6228eaee767d89e16df7bb1d69db0e01a416423d8363; output-bytes=9; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G3: Results contain each of the plan's 72 test ids exactly once.
  CHECK: node check_run.mjs ids
  EXPECT: OK ids
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=abc14cc1208918c4bc4864427cb4e24836ceb701d4e0abe75c531534ccdb9eae; exit=0; EXPECT=matched; output-sha256=cb701dcd1e9859dd14f4d9eb2ca2dd34564d2bc9c3498498ce0ce3be5ecbcb53; output-bytes=7; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G4: Every test has the status the decisions require: 22 runnable PASS/FAIL, TAX-07/CUR-03 BLOCKED (SQL), CFG-03/PAY-07 UNTESTABLE, the rest BLOCKED by the item_type.internal defect.
  CHECK: node check_run.mjs status
  EXPECT: OK status
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=74255abc3c2283c41c101d62082a1d3a91780c994aeb2df24ce175739e964c8e; exit=0; EXPECT=matched; output-sha256=4b72e75629f8183432453f42014d87aa480ce51296e7a827a2852342bd232935; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G5: Every executed test records expected, observed, assertion checks consistent with its verdict, evidence and execution time.
  CHECK: node check_run.mjs evidence
  EXPECT: OK evidence
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=31e4a7e0c38e9c9962716552bc627208ba32662ef0d2a93eae2fd3b8cd742043; exit=0; EXPECT=matched; output-sha256=1f0dbc67c89cf85f5a9adf56a3734a117025387bae601f57d483d57f0231c430; output-bytes=12; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G6: The scheduled ageing run really happened after the restart and the AGE tests cite it.
  CHECK: node check_run.mjs ageing
  EXPECT: OK ageing
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=6dec597b40daa84aa9c314393f504a42772e5f04f156c697a74755f83c3e11dc; exit=0; EXPECT=matched; output-sha256=4089db30e968485ed6827675954ea71a259403fa8db0b696c0aa61733dd7a310; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G7: The Markdown report lists every test and its status counts and pass rate equal the results.
  CHECK: node check_run.mjs report
  EXPECT: OK report
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=6a52a7f5a5ded55429c1b9896f55a12c871bb4d3b9a00e061981828003f1d238; exit=0; EXPECT=matched; output-sha256=ee8137dc7a86cf2af6656457d61eabcfcc00e40079842270f5b97cb3e8f30903; output-bytes=10; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G8: Each checker rejects a corrupted copy of the results (positive controls for G2-G7).
  CHECK: node check_run.mjs selftest
  EXPECT: OK selftest
  CWD: .
  EVIDENCE: automatic-evidence=v1; definition-sha256=20812eafdb2688452ef8a85cd9d1dba278b82b42fe3bd85d78616ed7446aac49; exit=0; EXPECT=matched; output-sha256=cd2802e98f46ebec82467ec6ac41364558f939feaaf6a25d6b6a7979ba0f64c4; output-bytes=12; shell=C:\WINDOWS\system32\cmd.exe; cwd=D:\maheen\THesisCODE\.claude\worktrees\dreamy-gagarin-9ddb3b\acceptance_tests\jbilling\run; path=d8ea106a4ab1/27 entries

- [x] G9: Every verdict was reviewed against the page/log evidence (not only the script's own assertion), and any FAIL was checked for a test-harness cause before being reported as a jBilling deviation.
  EVIDENCE: manual review 2026-12-08 of out/results.json and ACCEPTANCE_TEST_REPORT.md. CFG: each verdict backed by the page message plus the config read back after re-opening the screen. PAY: flash message + payment/show Payment Result + Remaining Balance + customer Total Owed agree for each of PAY-01..06. BLK: pref 43 value, blacklist screen and Inspector text agree. AGE-07/09/10: each cites its own BasicAgeingTask log line at 08:49:00 (07: '+ 30 days is after today'; 09: 'status has expired'; 10: '+ 1 days is after today'); AGE-A control GA-ctl moved Overdue 2 -> Suspended. AGE-10 FAIL harness check: back-date really applied (log shows last change 2026-12-07 10:49:00.0), step config read back Overdue=1, run happened for this customer; jBilling compares date-times (10:49 next day > 08:49), so the FAIL is the deviation predicted in plan section 7, not a harness fault.
```
