"""Executable acts for every test in plan_tools/cases.py, grouped by suite.

Each suite builds its own fixtures through the REST API (names carry the run tag, so runs never
collide), then runs one act per test. An act returns (response, reads): the response of the
request whose outcome the test judges, and any values read back afterwards.
A fixture failure raises SetupError, which makes the test BLOCKED.
"""
from omrs import SetupError, day, date_only, iso, years_ago, months_ago, now


class Base:
    """Fixtures shared by every suite: metadata lookups and a plain identifier type."""

    def __init__(self, c, tag):
        self.c, self.tag = c, tag
        self.config_log = []  # configuration changes made for testing (reported)
        self.dt = {x['display']: x['uuid'] for x in c.must('GET', '/conceptdatatype?limit=100')['results']}
        self.cc = {x['display']: x['uuid'] for x in c.must('GET', '/conceptclass?limit=100')['results']}
        self.care = {x['display']: x['uuid'] for x in c.must('GET', '/caresetting?limit=100')['results']}
        self.ordertype = {x['display']: x['uuid'] for x in c.must('GET', '/ordertype?limit=100')['results']}
        self.reltype = {x['display']: x['uuid'] for x in c.must('GET', '/relationshiptype?limit=100')['results']}
        self.base_idtype = self.idtype('BASE', 'NOT_USED', 'UNIQUE')
        self._n = 0
        self.diagnostics = {}  # name -> callable returning a Resp; run once per suite, reported

    def seq(self):
        self._n += 1
        return f'{self.tag}-{self._n:03d}'

    # ---- metadata
    def idtype(self, label, location_behavior, uniqueness, fmt=None):
        p = {'name': f'AT {label} {self.tag}', 'description': f'acceptance test type {label}',
             'locationBehavior': location_behavior, 'uniquenessBehavior': uniqueness, 'required': False}
        if fmt:
            p['format'] = fmt
            p['formatDescription'] = fmt
        return self.c.must('POST', '/patientidentifiertype', p)['uuid']

    def location(self, label):
        return self.c.must('POST', '/location', {'name': f'AT {label} {self.tag}'})['uuid']

    def concept(self, label, datatype, cclass='Misc', names=None, **extra):
        if names is None:
            names = [{'name': f'AT {label} {self.tag}', 'locale': 'en', 'conceptNameType': 'FULLY_SPECIFIED',
                      'localePreferred': True}]
        p = {'names': names, 'datatype': self.dt[datatype], 'conceptClass': self.cc[cclass]}
        p.update(extra)
        return self.c.must('POST', '/concept', p)['uuid']

    # ---- people
    def person_payload(self, **kw):
        p = {'names': [{'givenName': 'Test', 'familyName': f'AT{self.seq()}'}], 'gender': 'F',
             'birthdate': date_only(years_ago(30))}
        p.update(kw)
        return p

    def new_person(self):
        return self.c.must('POST', '/person', self.person_payload())['uuid']

    def new_patient(self):
        p = {'person': self.person_payload(),
             'identifiers': [{'identifier': f'B{self.seq()}', 'identifierType': self.base_idtype, 'preferred': True}]}
        return self.c.must('POST', '/patient', p)['uuid']


# ====================================================================== PER
def suite_per(b):
    c = b.c
    cause = b.concept('CAUSE', 'N/A', 'Diagnosis')
    bd30 = years_ago(30)

    def person(**kw):
        return c.post('/person', b.person_payload(**kw)), {}

    dead = {'dead': True, 'causeOfDeath': cause}
    return {
        'PER-01': lambda: person(birthdate=date_only(day(1))),
        'PER-02': lambda: person(birthdate=date_only(day(0))),
        'PER-03': lambda: person(birthdate=date_only(years_ago(141))),
        'PER-04': lambda: person(birthdate=date_only(months_ago(140, 6))),
        'PER-05': lambda: person(birthdate=date_only(years_ago(140, plus_days=1))),
        'PER-06': lambda: person(birthdate=date_only(bd30), dead=False),
        'PER-07': lambda: person(dead=True, causeOfDeath=cause, causeOfDeathNonCoded='free text cause'),
        'PER-08': lambda: person(dead=True),
        'PER-09': lambda: person(birthdate=date_only(bd30), deathDate=date_only(day(-1)), **dead),
        'PER-10': lambda: person(dead=True, causeOfDeathNonCoded='free text cause'),
        'PER-11': lambda: person(birthdate=date_only(bd30), deathDate=date_only(day(1)), **dead),
        'PER-12': lambda: person(birthdate=date_only(bd30), deathDate=date_only(years_ago(30, plus_days=-1)), **dead),
        'PER-13': lambda: person(birthdate=date_only(bd30), deathDate=date_only(bd30), **dead),
        'PER-14': lambda: person(birthdate=date_only(day(2)), deathDate=date_only(day(1)), **dead),
    }


# ====================================================================== PID
def suite_pid(b):
    c = b.c
    L1, L2 = b.location('L1'), b.location('L2')
    PLAIN = b.idtype('PLAIN', 'NOT_USED', 'UNIQUE')
    FMT = b.idtype('FMT', 'NOT_USED', 'UNIQUE', fmt='[0-9]{4}')
    LOCREQ = b.idtype('LOCREQ', 'REQUIRED', 'UNIQUE')
    NONUNIQ = b.idtype('NONUNIQ', 'NOT_USED', 'NON_UNIQUE')
    LOCUNIQ = b.idtype('LOCUNIQ', 'REQUIRED', 'LOCATION')

    def ident(value, itype, location=None, preferred=False):
        d = {'identifier': value, 'identifierType': itype, 'preferred': preferred}
        if location:
            d['location'] = location
        return d

    def patient(*idents):
        return c.post('/patient', {'person': b.person_payload(), 'identifiers': list(idents)})

    def must_patient(*idents):
        r = patient(*idents)
        if not r.ok:
            raise SetupError(f'fixture patient: {r.status} {r.short(400)}')
        return r.json['uuid']

    def add_ident(puuid, d):
        return c.post(f'/patient/{puuid}/identifier', d)

    def read_preferred(r):
        if not r.ok:
            return {}
        ids = c.must('GET', f"/patient/{r.json['uuid']}/identifier?v=full")['results']
        return {'preferred_ids': sum(1 for i in ids if i.get('preferred'))}

    def pid02():
        r = patient(ident(f'P{b.seq()}', PLAIN))
        return r, read_preferred(r)

    def pid03():
        r = patient(ident(f'P{b.seq()}', PLAIN), ident('0003', FMT))
        return r, read_preferred(r)

    def two_patients_same(itype, value):
        must_patient(ident(value, itype, preferred=True))
        return patient(ident(value, itype, preferred=True)), {}

    def pid10():
        v = f'V{b.seq()}'
        p = must_patient(ident(v, LOCUNIQ, L1, True))
        return add_ident(p, ident(v, LOCUNIQ, L1)), {}

    def pid11():
        v = f'V{b.seq()}'
        p = must_patient(ident(v, LOCUNIQ, L1, True))
        return add_ident(p, ident(v, LOCUNIQ, L2)), {}

    def pid12():
        v = f'V{b.seq()}'
        p = must_patient(ident(v, LOCREQ, L1, True))
        return add_ident(p, ident(v, LOCREQ, L2)), {}

    return {
        'PID-01': lambda: (patient(ident(f'P{b.seq()}', PLAIN, preferred=True), ident('0001', FMT)), {}),
        'PID-02': pid02,
        'PID-03': pid03,
        'PID-04': lambda: (patient(), {}),
        'PID-05': lambda: (patient(ident(f'P{b.seq()}', LOCREQ, L1, True)), {}),
        'PID-06': lambda: (patient(ident(f'P{b.seq()}', LOCREQ, None, True)), {}),
        'PID-07': lambda: (patient(ident(f'P{b.seq()}', PLAIN, None, True)), {}),
        'PID-08': lambda: two_patients_same(NONUNIQ, f'N{b.seq()}'),
        'PID-09': lambda: two_patients_same(PLAIN, f'U{b.seq()}'),
        'PID-10': pid10,
        'PID-11': pid11,
        'PID-12': pid12,
        'PID-13': lambda: (patient(ident(f'P{b.seq()}', PLAIN, preferred=True)), {}),
        'PID-14': lambda: (patient(ident('   ', PLAIN, preferred=True)), {}),
        'PID-15': lambda: (patient(ident('12AB', FMT, preferred=True)), {}),
        'PID-16': lambda: (patient(ident('1616', FMT, preferred=True)), {}),
        'PID-17': lambda: (patient(ident('any-Value_1', PLAIN, preferred=True)), {}),
        'PID-18': lambda: (patient(ident('   ', FMT, preferred=True)), {}),
    }


# ====================================================================== OBS
def suite_obs(b):
    c = b.c
    # configuration the Boolean datatype needs: the built-in True/False concepts (ids 1 and 2 in
    # the core installation data) are not registered in concept.true / concept.false
    for prop, val in (('concept.true', '1'), ('concept.false', '2')):
        r = c.get(f'/systemsetting?q={prop}&v=full')
        existing = [x for x in (r.json or {}).get('results', []) if x['property'] == prop]
        if existing and existing[0].get('value') == val:
            b.config_log.append(f'system setting {prop} = {val} (already set by an earlier run)')
            continue
        if existing:
            c.must('POST', f"/systemsetting/{existing[0]['uuid']}", {'value': val})
        else:
            c.must('POST', '/systemsetting', {'property': prop, 'value': val})
        b.config_log.append(f'system setting {prop} = {val} (built-in {"True" if val == "1" else "False"} concept)')

    pat = b.new_patient()
    ranges = dict(hiAbsolute=200, hiCritical=150, hiNormal=100, lowNormal=50, lowCritical=20, lowAbsolute=0)
    NUMR = b.concept('NUM-R', 'Numeric', 'Test', allowDecimal=True, units='u', **ranges)
    NUMI = b.concept('NUM-I', 'Numeric', 'Test', allowDecimal=False, units='u')
    NUMN = b.concept('NUM-N', 'Numeric', 'Test', allowDecimal=True, units='u')
    TXT = b.concept('TXT', 'Text', 'Question')
    ANS = b.concept('ANS', 'N/A', 'Misc')
    COD = b.concept('COD', 'Coded', 'Question', answers=[ANS])
    BOOL = b.concept('BOOL', 'Boolean', 'Question')
    DATE = b.concept('DATE', 'Date', 'Question')
    DTM = b.concept('DATETIME', 'Datetime', 'Question')
    TIME = b.concept('TIME', 'Time', 'Question')
    GRP = b.concept('GRP', 'Text', 'ConvSet')
    t_obs = iso(day(-1 / 24))  # one hour ago

    def obs(concept, value=None, members=None, **kw):
        p = {'person': pat, 'concept': concept, 'obsDatetime': t_obs}
        if value is not None:
            p['value'] = value
        if members:
            p['groupMembers'] = members
        p.update(kw)
        return p

    def post(p, reads=()):
        r = c.post('/obs', p)
        out = {}
        if r.ok and reads:
            full = c.must('GET', f"/obs/{r.json['uuid']}?v=full")
            for k in reads:
                v = full.get(k)
                out[k] = v.get('display') if isinstance(v, dict) else v
        return r, out

    member = lambda: obs(NUMN, 5)
    acts = {
        'OBS-01': lambda: post(obs(GRP, members=[member()])),
        'OBS-02': lambda: post(obs(GRP, 'x', members=[member()])),
        'OBS-03': lambda: post(obs(NUMN)),
        'OBS-04': lambda: post(obs(NUMN, 5), ['value']),
        'OBS-05': lambda: post(obs(TXT)),
        'OBS-06': lambda: post(obs(TXT, 'abc'), ['value']),
        'OBS-07': lambda: post(obs(COD)),
        'OBS-08': lambda: post(obs(COD, ANS), ['value']),
        'OBS-09': lambda: post(obs(BOOL)),
        'OBS-10': lambda: post(obs(BOOL, True), ['value']),
        'OBS-11': lambda: post(obs(DATE)),
        'OBS-12': lambda: post(obs(DTM)),
        'OBS-13': lambda: post(obs(TIME)),
        'OBS-14': lambda: post(obs(DTM, iso(day(-1, hour=10)))),
        'OBS-15': lambda: post(obs(NUMN, 7.5)),
        'OBS-16': lambda: post(obs(NUMI, 7)),
        'OBS-17': lambda: post(obs(NUMI, 7.5)),
        'OBS-18': lambda: post(obs(NUMR, 201)),
        'OBS-19': lambda: post(obs(NUMR, 200)),
        'OBS-20': lambda: post(obs(NUMR, -1)),
        'OBS-21': lambda: post(obs(NUMR, 0)),
        'OBS-22': lambda: post(obs(NUMN, 1000000)),
        'OBS-31': lambda: post(obs(NUMN, 5), ['interpretation']),
    }
    for i, v in enumerate([160, 150, 149, 100, 20, 21, 50, 75]):
        acts[f'OBS-{23 + i}'] = (lambda v=v: post(obs(NUMR, v), ['interpretation']))
    b.fixture_note = {'ANS': f'AT ANS {b.tag}', 'TRUE': 'True'}
    return acts


# ====================================================================== CPT
def suite_cpt(b):
    c = b.c

    def nm(label, typ='FULLY_SPECIFIED', pref=False, locale='en'):
        d = {'name': f'AT {label} {b.seq()}', 'locale': locale, 'localePreferred': pref}
        if typ:
            d['conceptNameType'] = typ
        return d

    def create(names):
        return c.post('/concept', {'names': names, 'datatype': b.dt['N/A'], 'conceptClass': b.cc['Misc']})

    def must_create(names):
        r = create(names)
        if not r.ok:
            raise SetupError(f'fixture concept: {r.status} {r.short(400)}')
        return r.json['uuid']

    def name_uuid(cu, name):
        full = c.must('GET', f'/concept/{cu}?v=full')
        for n in full['names']:
            if n['name'] == name:
                return n['uuid']
        raise SetupError(f'name {name} not found on concept')

    def update_name(names, target_index, change):
        cu = must_create(names)
        nu = name_uuid(cu, names[target_index]['name'])
        return c.post(f'/concept/{cu}/name/{nu}', change), {}

    def cpt04():
        names = [nm('FSN'), nm('SYN', typ=None, pref=True)]
        names_sent = [n['name'] for n in names]
        cu = must_create(names)
        nu = name_uuid(cu, names[1]['name'])
        r = c.delete(f'/concept/{cu}/name/{nu}?reason=acceptance+test')
        reads = {}
        if r.ok:  # diagnostic: what the app made of the concept's names
            names = c.must('GET', f'/concept/{cu}?v=full')['names']
            reads['preferred_names'] = [f"{n['conceptNameType']}:{'deleted synonym' if n['name'] == names_sent[1] else 'FSN' if n['name'] == names_sent[0] else n['name']}"
                                        for n in names if n.get('localePreferred')]
        return r, reads

    return {
        'CPT-01': lambda: (create([nm('FSN', pref=True), nm('SYN', typ=None), nm('SH', typ='SHORT')]), {}),
        'CPT-02': lambda: (create([nm('FSN'), nm('IDX', typ='INDEX_TERM', pref=True)]), {}),
        'CPT-03': lambda: (create([nm('FSN'), nm('SH', typ='SHORT', pref=True)]), {}),
        'CPT-04': cpt04,
        'CPT-05': lambda: update_name([nm('FSN', pref=True), nm('SYN', typ=None)], 1, {'conceptNameType': 'FULLY_SPECIFIED'}),
        'CPT-06': lambda: (create([nm('FSN-EN', pref=True), nm('FSN-FR', pref=True, locale='fr')]), {}),
        'CPT-07': lambda: update_name([nm('FSN', pref=True), nm('SH1', typ='SHORT'), nm('SYN', typ=None)], 2, {'conceptNameType': 'SHORT'}),
        'CPT-08': lambda: update_name([nm('FSN', pref=True), nm('SYN', typ=None)], 1, {'localePreferred': True}),
        'CPT-09': lambda: update_name([nm('FSN'), nm('SYN', typ=None, pref=True)], 0, {'conceptNameType': None}),
        'CPT-10': lambda: (create([nm('FSN-FR', pref=True, locale='fr'), nm('SYN-EN', typ=None, pref=True)]), {}),
    }


# ====================================================================== ORD
def suite_ord(b):
    c = b.c
    enctype = c.must('POST', '/encountertype', {'name': f'AT ORD ENC {b.tag}', 'description': 'acceptance test'})['uuid']
    prov_person = b.new_person()
    orderer = c.must('POST', '/provider', {'person': prov_person, 'identifier': f'PRV{b.tag}'})['uuid']
    concept = b.concept('TESTORDER', 'N/A', 'Test')
    care, otype = b.care['Outpatient'], b.ordertype['Test Order']

    # POST /order fails for every order on this SUT (report, defect D1: OrderValidator -> Encounter.toString()
    # loads the encounter's order collection with a join over more than 61 tables). The REST API also takes
    # orders inline in POST /encounter; that encounter's order collection is in memory, so the same
    # OrderValidator runs without the failing query.
    def encounter_with_order(pat, when, order):
        o = {'type': 'testorder', 'action': 'NEW', 'patient': pat, 'concept': concept, 'orderer': orderer,
             'careSetting': care, 'orderType': otype, 'urgency': 'ROUTINE'}
        o.update(order)
        return c.post('/encounter', {'patient': pat, 'encounterType': enctype, 'encounterDatetime': iso(when),
                                     'orders': [o]})

    def saved_orders(pat):
        # read back through the order search: reading the encounter itself loads Encounter.orders (D1)
        return c.must('GET', f'/order?patient={pat}&careSetting={care}&status=any').get('results') or []

    def order(enc_offset=-1.0, **kw):
        pat = b.new_patient()
        enc_time = day(enc_offset)
        kw = {k: (iso(enc_time) if v == 'ENC' else v) for k, v in kw.items()}
        r = encounter_with_order(pat, enc_time, kw)
        return r, ({'orders_saved': len(saved_orders(pat))} if r.ok else {})

    def ord12():
        pat = b.new_patient()
        r = encounter_with_order(pat, day(-3), {'dateActivated': iso(day(-1))})
        orders = saved_orders(pat) if r.ok else []
        if not r.ok or len(orders) != 1:
            raise SetupError(f'order to discontinue: {r.status} {r.short(400)}')
        return encounter_with_order(pat, day(-3), {'action': 'DISCONTINUE', 'previousOrder': orders[0]['uuid'],
                                                   'dateActivated': iso(day(-2))}), {}

    def post_order_route():
        """Diagnostic for defect D1: one valid order through POST /order (not a catalogue test)."""
        pat = b.new_patient()
        e = c.post('/encounter', {'patient': pat, 'encounterType': enctype, 'encounterDatetime': iso(day(-1))})
        if not e.ok:
            raise SetupError(f'fixture encounter: {e.status} {e.short(400)}')
        return c.post('/order', {'type': 'testorder', 'action': 'NEW', 'patient': pat, 'concept': concept,
                                 'encounter': e.json['uuid'], 'orderer': orderer, 'careSetting': care,
                                 'orderType': otype, 'urgency': 'ROUTINE'})

    b.diagnostics['ORD: valid order through POST /order'] = post_order_route

    return {
        'ORD-01': lambda: order(-1, urgency='ON_SCHEDULED_DATE', scheduledDate=iso(day(2)), dateActivated=iso(day(-1 / 24))),
        'ORD-02': lambda: order(-1, urgency='ROUTINE', scheduledDate=iso(day(2))),
        'ORD-03': lambda: order(-1, urgency='ON_SCHEDULED_DATE'),
        'ORD-04': lambda: order(-1, urgency='ROUTINE'),
        'ORD-05': lambda: order(-1, urgency='STAT'),
        'ORD-06': lambda: order(-1, dateActivated=iso(day(1))),
        'ORD-07': lambda: order(-3, dateActivated=iso(day(-1)), autoExpireDate=iso(day(-2))),
        'ORD-08': lambda: order(-1, dateActivated=iso(day(-2))),
        'ORD-09': lambda: order(-1, dateActivated=iso(day(-2)), autoExpireDate=iso(day(-3))),
        'ORD-10': lambda: order(-1, dateActivated='ENC'),
        'ORD-11': lambda: order(-2, dateActivated=iso(day(1)), autoExpireDate=iso(day(-1))),
        'ORD-12': ord12,
    }


# ====================================================================== PRG
def suite_prg(b):
    c = b.c
    pc = b.concept('PROGRAM', 'N/A', 'Misc')
    wc = b.concept('WORKFLOW', 'N/A', 'Misc')
    s1c = b.concept('STATE-1', 'N/A', 'Misc')
    s2c = b.concept('STATE-2', 'N/A', 'Misc')
    prog = c.must('POST', '/program', {'name': f'AT PROGRAM {b.tag}', 'description': 'acceptance test', 'concept': pc})['uuid']
    wf = c.post('/workflow', {'program': prog, 'concept': wc})
    if not wf.ok:  # older shape: workflows are created inside the program
        c.must('POST', f'/program/{prog}', {'allWorkflows': [{'concept': wc}]})
        wf_uuid = c.must('GET', f'/program/{prog}?v=full')['allWorkflows'][0]['uuid']
    else:
        wf_uuid = wf.json['uuid']
    S1 = c.must('POST', f'/workflow/{wf_uuid}/state', {'concept': s1c, 'initial': True, 'terminal': False})['uuid']
    c.must('POST', f'/workflow/{wf_uuid}/state', {'concept': s2c, 'initial': False, 'terminal': True})

    def enroll(enrolled, completed=None):
        p = {'patient': b.new_patient(), 'program': prog, 'dateEnrolled': iso(day(enrolled, hour=9))}
        if completed is not None:
            p['dateCompleted'] = iso(day(completed, hour=9))
        return c.post('/programenrollment', p), {}

    def state(start, end):
        r, _ = enroll(-5)
        if not r.ok:
            raise SetupError(f'enrollment: {r.status} {r.short(400)}')
        p = {'state': S1}
        if start is not None:
            p['startDate'] = iso(day(start, hour=9))
        if end is not None:
            p['endDate'] = iso(day(end, hour=9))
        return c.post(f"/programenrollment/{r.json['uuid']}/state", p), {}

    return {
        'PRG-01': lambda: enroll(-1),
        'PRG-02': lambda: enroll(1),
        'PRG-03': lambda: enroll(-2, 1),
        'PRG-04': lambda: enroll(-1, -2),
        'PRG-05': lambda: enroll(1, 2),
        'PRG-06': lambda: enroll(2, 1),
        'PRG-07': lambda: enroll(-2, -2),
        'PRG-08': lambda: state(-3, -2),
        'PRG-09': lambda: state(-2, -3),
        'PRG-10': lambda: state(None, -2),
        'PRG-11': lambda: state(-2, None),
        'PRG-12': lambda: state(-2, -2),
    }


# ====================================================================== REL
def suite_rel(b):
    c = b.c
    A, B = b.new_person(), b.new_person()
    rt = b.reltype['Sibling/Sibling']

    def rel(start=None, end=None):
        p = {'personA': A, 'relationshipType': rt, 'personB': B}
        if start is not None:
            p['startDate'] = iso(day(start, hour=9))
        if end is not None:
            p['endDate'] = iso(day(end, hour=9))
        return c.post('/relationship', p), {}

    return {
        'REL-01': lambda: rel(-10, -5),
        'REL-02': lambda: rel(-5, -10),
        'REL-03': lambda: rel(1),
        'REL-04': lambda: rel(2, 1),
        'REL-05': lambda: rel(-5, -5),
        'REL-06': lambda: rel(),
    }


# ====================================================================== ENC
def suite_enc(b):
    c = b.c
    vt = c.must('POST', '/visittype', {'name': f'AT VISIT {b.tag}', 'description': 'acceptance test'})['uuid']
    et = c.must('POST', '/encountertype', {'name': f'AT ENC {b.tag}', 'description': 'acceptance test'})['uuid']

    def visit(pat):
        r = c.post('/visit', {'patient': pat, 'visitType': vt, 'startDatetime': iso(day(-3, hour=9)),
                              'stopDatetime': iso(day(-1, hour=9))})
        if not r.ok:
            raise SetupError(f'fixture visit: {r.status} {r.short(400)}')
        return r.json['uuid']

    def enc(when, visit_owner='self'):
        p1 = b.new_patient()
        p = {'patient': p1, 'encounterType': et, 'encounterDatetime': iso(when)}
        if visit_owner == 'self':
            p['visit'] = visit(p1)
        elif visit_owner == 'other':
            p['visit'] = visit(b.new_patient())
        return c.post('/encounter', p), {}

    return {
        'ENC-01': lambda: enc(day(-2, hour=9)),
        'ENC-02': lambda: enc(day(-2, hour=9), 'other'),
        'ENC-03': lambda: enc(day(1), None),
        'ENC-04': lambda: enc(day(-4, hour=9)),
        'ENC-05': lambda: enc(day(-0.5)),
        'ENC-06': lambda: enc(day(-1), None),
        'ENC-07': lambda: enc(day(-3, hour=9)),
        'ENC-08': lambda: enc(day(-0.5), 'other'),
    }


SUITE_FUNCS = {'PER': suite_per, 'PID': suite_pid, 'OBS': suite_obs, 'CPT': suite_cpt,
               'ORD': suite_ord, 'PRG': suite_prg, 'REL': suite_rel, 'ENC': suite_enc}
