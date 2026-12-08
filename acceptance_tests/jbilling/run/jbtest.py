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
