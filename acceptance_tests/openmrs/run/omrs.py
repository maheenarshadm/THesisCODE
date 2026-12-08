"""Minimal REST client for the OpenMRS SUT (standard library only).

Base URL and the local admin test account come from the environment folder
(D:\\thesis_revision\\case_study_3_openmrs\\openmrs_env\\test-credentials.properties); nothing is
hard-coded here.
"""
import base64, json, os, re, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

ENV_DIR = os.environ.get('OM_ENV', r'D:\thesis_revision\case_study_3_openmrs\openmrs_env')
BASE = os.environ.get('OM_BASE', 'http://localhost:8081/openmrs/ws/rest/v1')


def _creds():
    props = {}
    with open(os.path.join(ENV_DIR, 'test-credentials.properties'), encoding='utf-8-sig') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                k, v = line.strip().split('=', 1)
                props[k] = v
    return props['openmrs_admin_user'], props['openmrs_admin_password']


class Resp:
    def __init__(self, status, body):
        self.status, self.body = status, body
        try:
            self.json = json.loads(body) if body else None
        except ValueError:
            self.json = None

    @property
    def ok(self):
        return 200 <= self.status < 300

    def error_codes(self):
        """All validator codes in an error response, as 'code' and 'code@field'."""
        out = set()
        err = (self.json or {}).get('error') or {}
        for g in err.get('globalErrors') or []:
            out.add(g.get('code'))
        for field, lst in (err.get('fieldErrors') or {}).items():
            for e in lst:
                out.add(e.get('code'))
                out.add(f"{e.get('code')}@{field}")
        return {c for c in out if c}

    def error_text(self):
        err = (self.json or {}).get('error') or {}
        parts = [err.get('message') or '', err.get('code') or '', err.get('detail') or '']
        for g in err.get('globalErrors') or []:
            parts.append(g.get('message') or '')
        for lst in (err.get('fieldErrors') or {}).values():
            for e in lst:
                parts.append(e.get('message') or '')
        return '\n'.join(p for p in parts if p)

    def short(self, n=600):
        return self.body[:n] if self.body else ''


class Client:
    def __init__(self):
        user, pw = _creds()
        self.auth = 'Basic ' + base64.b64encode(f'{user}:{pw}'.encode()).decode()
        self.log = []  # (method, path, payload, status, body excerpt)

    def call(self, method, path, payload=None):
        url = path if path.startswith('http') else BASE + path
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header('Authorization', self.auth)
        req.add_header('Accept', 'application/json')
        if data is not None:
            req.add_header('Content-Type', 'application/json')
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                resp = Resp(r.status, r.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            resp = Resp(e.code, e.read().decode('utf-8', 'replace'))
        self.log.append(dict(method=method, path=path, payload=payload, status=resp.status, body=resp.short(2000)))
        return resp

    def get(self, path):
        return self.call('GET', path)

    def post(self, path, payload):
        return self.call('POST', path, payload)

    def delete(self, path):
        return self.call('DELETE', path)

    def must(self, method, path, payload=None):
        r = self.call(method, path, payload)
        if not r.ok:
            raise SetupError(f'{method} {path} -> {r.status}: {r.short(800)}')
        return r.json

    def find(self, resource, **match):
        """First non-retired item of a list resource whose fields equal `match` (case-insensitive)."""
        r = self.must('GET', f'/{resource}?v=full&limit=100')
        for item in r.get('results', []):
            if all(str(item.get(k, '')).lower() == str(v).lower() for k, v in match.items()):
                return item
        return None


class SetupError(Exception):
    """A fixture could not be created: the test is BLOCKED, not failed."""


# ---------------------------------------------------------------- time helpers
LOCAL_TZ = datetime.now().astimezone().tzinfo


def now():
    return datetime.now(LOCAL_TZ)


def iso(dt):
    """OpenMRS REST datetime format, e.g. 2026-12-08T09:30:00.000+0500"""
    return dt.strftime('%Y-%m-%dT%H:%M:%S.000%z')


def day(offset_days=0, hour=None):
    d = now() + timedelta(days=offset_days)
    if hour is not None:
        d = d.replace(hour=hour, minute=0, second=0, microsecond=0)
    return d


def date_only(dt):
    return dt.strftime('%Y-%m-%d')


def years_ago(years, plus_days=0):
    t = now()
    try:
        d = t.replace(year=t.year - years)
    except ValueError:  # 29 Feb
        d = t.replace(year=t.year - years, day=28)
    return d + timedelta(days=plus_days)


def months_ago(years, months):
    t = now()
    y, m = t.year - years, t.month - months
    while m <= 0:
        m += 12
        y -= 1
    return t.replace(year=y, month=m, day=min(t.day, 28))


# ---------------------------------------------------------------- message keys
_MESSAGES = None


def message_text(key):
    """English text of an OpenMRS message key, from the SUT's own messages.properties (data only)."""
    global _MESSAGES
    if _MESSAGES is None:
        _MESSAGES = {}
        path = os.path.join(ENV_DIR, 'openmrs-core', 'api', 'src', 'main', 'resources', 'messages.properties')
        with open(path, encoding='utf-8') as f:
            for line in f:
                if '=' in line and not line.lstrip().startswith('#'):
                    k, v = line.split('=', 1)
                    v = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), v.strip())
                    _MESSAGES[k.strip()] = re.sub(r'\\(.)', r'\1', v)  # .properties escapes
    return _MESSAGES.get(key)


def message_regex(key):
    t = message_text(key)
    if not t:
        return None
    pat = re.escape(t.replace("''", "'"))
    pat = re.sub(r'\\\{\d+\\\}', '.*', pat)
    return re.compile(pat, re.I | re.S)
