"""HTTP client and fixtures for the Spree acceptance tests (C04).

Black box: everything goes through Spree's own HTTP APIs (Store API
/api/v3/store and Admin API /api/v3/admin). The only non-HTTP step is
Spree's documented first-run command `bin/rails spree:setup:token`, which
prints the one-time setup token needed to create the first admin; it runs
only when the database has no admin yet.

Standard library only.
"""
import json
import os
import re
import secrets
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

SECRET_HEADERS = {'x-spree-api-key', 'authorization', 'x-spree-token'}
SECRET_FIELDS = {'token', 'refresh_token', 'plaintext_token', 'setup_token',
                 'password', 'password_confirmation', 'secret_key'}


def _redact(obj):
    if isinstance(obj, dict):
        return {k: ('REDACTED' if k in SECRET_FIELDS and v else _redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


def iso(dt):
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def now_utc():
    return datetime.now(timezone.utc)


class Throttle:
    """At most `limit` calls per `window` seconds (Spree's fixed per-IP limits)."""

    def __init__(self, limit, window=62.0):
        self.limit, self.window, self.stamps = limit, window, []

    def wait_time(self):
        t = time.monotonic()
        self.stamps = [s for s in self.stamps if t - s < self.window]
        if len(self.stamps) < self.limit:
            return 0.0
        return self.window - (t - self.stamps[0]) + 0.5

    def take(self):
        w = self.wait_time()
        if w > 0:
            time.sleep(w)
            self.wait_time()
        self.stamps.append(time.monotonic())


class ApiError(Exception):
    def __init__(self, status, body, method, path):
        self.status, self.body, self.method, self.path = status, body, method, path
        super().__init__(f'{method} {path} -> {status}: {json.dumps(body)[:400]}')


class Http:
    def __init__(self, base_url, log_path):
        self.base = base_url.rstrip('/')
        self.log = open(log_path, 'a', encoding='utf-8')
        self.current_test = 'setup'

    def call(self, method, path, body=None, headers=None, expect=None):
        """Return (status, json). Raises ApiError if `expect` is given and not met."""
        hdrs = {'Accept': 'application/json'}
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            hdrs['Content-Type'] = 'application/json'
        hdrs.update(headers or {})
        for attempt in range(4):
            req = urllib.request.Request(self.base + path, data=data, method=method, headers=hdrs)
            t0 = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    status, raw = resp.status, resp.read()
                    retry_after = None
            except urllib.error.HTTPError as e:
                status, raw = e.code, e.read()
                retry_after = e.headers.get('Retry-After')
            try:
                payload = json.loads(raw.decode('utf-8')) if raw else None
            except ValueError:
                payload = {'_raw': raw.decode('utf-8', 'replace')[:2000]}
            self.log.write(json.dumps({
                'test': self.current_test, 'method': method, 'path': path, 'status': status,
                'ms': int((time.monotonic() - t0) * 1000),
                'request': _redact(body), 'response': _redact(payload),
                'headers': {k: ('REDACTED' if k.lower() in SECRET_HEADERS else v) for k, v in hdrs.items()},
            }) + '\n')
            self.log.flush()
            if status == 429 and attempt < 3:
                time.sleep(float(retry_after or 60) + 1)
                continue
            break
        if expect is not None:
            ok = status in expect if isinstance(expect, (tuple, list, set)) else status == expect
            if not ok:
                raise ApiError(status, payload, method, path)
        return status, payload


def error_code(payload):
    if isinstance(payload, dict) and isinstance(payload.get('error'), dict):
        return payload['error'].get('code')
    return None


def error_message(payload):
    if isinstance(payload, dict) and isinstance(payload.get('error'), dict):
        return payload['error'].get('message')
    return None


def money(v):
    return None if v is None else round(float(v), 2)


class Spree:
    """Fixtures built through the Admin and Store APIs."""

    def __init__(self, base_url, env_dir, out_dir, run_id):
        self.http = Http(base_url, os.path.join(out_dir, 'http_log.jsonl'))
        self.env_dir = env_dir
        self.run_id = run_id
        self.cred_path = os.path.join(env_dir, 'test-admin.json')
        self.login_throttle = Throttle(4)      # Store login: 5/min per IP
        self.register_throttle = Throttle(2)   # Store registration: 3/min per IP
        self.sk = None
        self.pk = None
        self._products = {}
        self._seq = 0

    # ---------------------------------------------------------------- basics
    def uid(self, prefix):
        self._seq += 1
        return f'{prefix}{self.run_id}{self._seq:03d}'

    def admin(self, method, path, body=None, expect=None):
        return self.http.call(method, '/api/v3/admin' + path, body,
                              {'X-Spree-Api-Key': self.sk}, expect)

    def store(self, method, path, body=None, cart=None, bearer=None, expect=None):
        h = {'X-Spree-Api-Key': self.pk}
        if bearer:
            h['Authorization'] = 'Bearer ' + bearer
        elif cart is not None and cart.get('token'):
            h['x-spree-token'] = cart['token']
        return self.http.call(method, '/api/v3/store' + path, body, h, expect)

    # ------------------------------------------------------------- bootstrap
    def _setup_token(self):
        """Spree's documented first-run step (operator CLI, not test logic)."""
        script = (f". '{self.env_dir}\\spree-env.ps1'; Set-Location '{self.env_dir}\\server'; "
                  f"ruby bin/rails spree:setup:token")
        out = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script],
                             capture_output=True, text=True, timeout=300)
        m = re.search(r'token=([A-Za-z0-9_\-]+)', out.stdout)
        if not m:
            raise RuntimeError('could not read setup token: ' + (out.stdout + out.stderr)[-800:])
        return m.group(1)

    def _mint_secret_key(self, jwt):
        st, body = self.http.call('POST', '/api/v3/admin/api_keys',
                                  {'name': f'acceptance-tests {self.run_id}', 'key_type': 'secret',
                                   'scopes': ['write_all']},
                                  {'Authorization': 'Bearer ' + jwt}, expect=(200, 201))
        key = body.get('plaintext_token') or (body.get('data') or {}).get('plaintext_token')
        if not key:
            raise RuntimeError('secret key response had no plaintext_token')
        return key

    def bootstrap(self):
        _, s = self.http.call('GET', '/api/v3/admin/auth/setup', expect=200)
        cred = None
        if os.path.exists(self.cred_path):
            with open(self.cred_path, encoding='utf-8') as f:
                cred = json.load(f)
        if s.get('setup_required'):
            token = self._setup_token()
            cred = {'email': f'at-admin-{self.run_id}@example.test',
                    'password': secrets.token_urlsafe(18) + 'aA1!'}
            _, body = self.http.call('POST', '/api/v3/admin/auth/setup', {
                'setup_token': token, 'email': cred['email'], 'password': cred['password'],
                'password_confirmation': cred['password'], 'first_name': 'Acceptance',
                'last_name': 'Tester', 'store_name': 'Shop', 'country_code': 'US', 'currency': 'USD',
            }, expect=(200, 201))
            cred['secret_key'] = self._mint_secret_key(body['token'])
            cred['note'] = 'Generated test admin for the local Spree acceptance-test instance only.'
            with open(self.cred_path, 'w', encoding='utf-8') as f:
                json.dump(cred, f, indent=2)
        elif cred is None:
            raise RuntimeError(f'an admin exists but {self.cred_path} is missing; reset the DB '
                               f'(reset-spree-db.ps1) so the runner can create its own admin')
        self.sk = cred['secret_key']
        st, _ = self.admin('GET', '/api_keys')
        if st == 401:
            _, body = self.http.call('POST', '/api/v3/admin/auth/login',
                                     {'email': cred['email'], 'password': cred['password']}, expect=200)
            cred['secret_key'] = self._mint_secret_key(body['token'])
            with open(self.cred_path, 'w', encoding='utf-8') as f:
                json.dump(cred, f, indent=2)
            self.sk = cred['secret_key']
        # publishable key not bound to a channel (the "Default" seed key)
        _, keys = self.admin('GET', '/api_keys?per_page=100', expect=200)
        pubs = [k for k in keys['data'] if k.get('key_type') == 'publishable' and not k.get('channel_id')]
        if not pubs or not pubs[0].get('plaintext_token'):
            raise RuntimeError('no channel-less publishable key found')
        self.pk = pubs[0]['plaintext_token']
        _, locs = self.admin('GET', '/stock_locations', expect=200)
        self.stock_location_id = locs['data'][0]['id']
        _, chans = self.admin('GET', '/channels', expect=200)
        online = [c for c in chans['data'] if c.get('code') == 'online'] or chans['data']
        self.channel_id = online[0]['id']
        _, pms = self.admin('GET', '/payment_methods?per_page=100', expect=200)
        checks = [p for p in pms['data'] if 'check' in str(p.get('type', '')).lower() and p.get('active', True)]
        if checks:
            self.check_pm_id = checks[0]['id']
        else:
            _, pm = self.admin('POST', '/payment_methods', {'type': 'check', 'name': 'Check (acceptance tests)',
                                                            'active': True, 'storefront_visible': True},
                               expect=(200, 201))
            self.check_pm_id = pm['id']

    # -------------------------------------------------------------- catalog
    def product(self, price, stock=100000):
        """A purchasable one-variant product at `price` USD (cached per price)."""
        key = f'{float(price):.2f}'
        if key in self._products:
            return self._products[key]
        sku = self.uid('AT-') + '-' + key.replace('.', '_')
        _, p = self.admin('POST', '/products?expand=variants', {
            'name': f'AT product {key} {self.run_id}', 'status': 'active',
            'product_publications': [{'channel_id': self.channel_id}],
            'variants': [{'sku': sku, 'prices': [{'currency': 'USD', 'amount': key}],
                          'stock_levels': [{'stock_location_id': self.stock_location_id,
                                            'count_on_hand': stock}]}],
        }, expect=(200, 201))
        self._products[key] = {'product_id': p['id'], 'variant_id': p['default_variant_id']}
        return self._products[key]

    # ------------------------------------------------------------ customers
    def customer(self, label, email=None):
        """A registered customer with a Store JWT. Uses whichever per-IP limit is free."""
        email = email or f'at-{label}-{self.run_id}-{secrets.token_hex(3)}@example.test'.lower()
        pw = secrets.token_urlsafe(12) + 'aA1!'
        if self.register_throttle.wait_time() <= self.login_throttle.wait_time():
            self.register_throttle.take()
            _, body = self.store('POST', '/customers', {'email': email, 'password': pw,
                                                        'password_confirmation': pw,
                                                        'first_name': 'AT', 'last_name': label},
                                 expect=(200, 201))
        else:
            self.admin('POST', '/customers', {'email': email, 'password': pw, 'first_name': 'AT',
                                              'last_name': label}, expect=(200, 201))
            self.login_throttle.take()
            _, body = self.store('POST', '/auth/login', {'email': email, 'password': pw}, expect=200)
        return {'id': body['user']['id'], 'email': email, 'token': body['token']}

    def customer_group(self, label, customer_ids):
        _, g = self.admin('POST', '/customer_groups', {'name': self.uid(f'AT {label} '),
                                                       'customer_ids': customer_ids}, expect=(200, 201))
        return g['id']

    # ----------------------------------------------------------- promotions
    def promotion(self, rules=(), calculator=None, starts_at=None, expires_at=None,
                  usage_limit=None, code=None, raw_response=False):
        code = code or self.uid('AT')
        body = {'name': f'Acceptance {code}', 'code': code, 'kind': 'coupon_code', 'match_policy': 'all',
                'rules': list(rules),
                'actions': [{'type': 'create_adjustment',
                             'calculator': calculator or {'type': 'flat_percent_item_total',
                                                          'preferences': {'flat_percent': 10}}}]}
        if starts_at is not None:
            body['starts_at'] = iso(starts_at)
        if expires_at is not None:
            body['expires_at'] = iso(expires_at)
        if usage_limit is not None:
            body['usage_limit'] = usage_limit
        st, p = self.admin('POST', '/promotions', body)
        if raw_response:
            return st, p, code
        if st not in (200, 201):
            raise ApiError(st, p, 'POST', '/promotions')
        if len(p.get('rule_ids') or []) != len(body['rules']) or len(p.get('action_ids') or []) != 1:
            raise RuntimeError(f'promotion {code} stored rule_ids={p.get("rule_ids")} '
                               f'action_ids={p.get("action_ids")} (a rule/action type was dropped)')
        return code

    # ---------------------------------------------------------------- carts
    def cart(self, customer=None):
        bearer = customer['token'] if customer else None
        _, c = self.store('POST', '/carts', {}, bearer=bearer, expect=(200, 201))
        c['_bearer'] = bearer
        return c

    def _cs(self, method, cart, path, body=None, expect=None):
        return self.store(method, f'/carts/{cart["id"]}{path}', body, cart=cart,
                          bearer=cart.get('_bearer'), expect=expect)

    def add_item(self, cart, variant_id, qty=1):
        _, c = self._cs('POST', cart, '/items', {'variant_id': variant_id, 'quantity': qty}, expect=(200, 201))
        return c

    def set_qty(self, cart, line_item_id, qty):
        _, c = self._cs('PATCH', cart, f'/items/{line_item_id}', {'quantity': qty}, expect=200)
        return c

    def set_email(self, cart, email):
        _, c = self._cs('PATCH', cart, '', {'email': email}, expect=200)
        return c

    def apply_code(self, cart, code):
        return self._cs('POST', cart, '/discount_codes', {'code': code})

    def get_cart(self, cart):
        _, c = self._cs('GET', cart, '', expect=200)
        return c

    def checkout(self, cart, email):
        addr = {'first_name': 'Acceptance', 'last_name': 'Tester', 'address1': '1 Main St',
                'city': 'New York', 'postal_code': '10001', 'country_code': 'US', 'state_code': 'NY'}
        body = {'shipping_address': addr, 'billing_address': addr, 'use_shipping': True}
        if not cart.get('_bearer'):
            body['email'] = email
        self._cs('PATCH', cart, '', body, expect=200)
        self._cs('POST', cart, '/payments', {'payment_method_id': self.check_pm_id}, expect=(200, 201))
        _, order = self._cs('POST', cart, '/complete', {}, expect=(200, 201))
        if not order.get('completed_at'):
            raise RuntimeError(f'cart {cart["id"]} did not complete: {json.dumps(order)[:300]}')
        return order

    # --------------------------------------------------------- price lists
    def catalog(self, label, group_id=None, base_pct=None, tiers=None, activate=False):
        body = {'name': self.uid(f'AT {label} '), 'price_list': {}}
        if group_id:
            body['assignments'] = [{'assignable_type': 'customer_group', 'assignable_id': group_id}]
        if base_pct is not None:
            body['price_list']['price_adjustment_percentage'] = str(base_pct)
        if tiers is not None:
            body['price_list']['price_adjustment_tiers'] = tiers
        _, cat = self.admin('POST', '/catalogs?expand=price_list', body, expect=(200, 201))
        if activate:
            self.admin('PATCH', f'/catalogs/{cat["id"]}/activate', {}, expect=200)
        return cat


def cart_discount(cart):
    """Total promotion discount on a cart, as a positive number."""
    return abs(money(cart.get('discount_total')) or 0.0)


def cart_codes(cart):
    return {str(d.get('code') or '').upper() for d in (cart.get('discounts') or [])}


def warning_codes(cart):
    return [w.get('code') for w in (cart.get('warnings') or []) if isinstance(w, dict)]
