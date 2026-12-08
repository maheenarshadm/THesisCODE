"""Run every test in plan_tools/cases.py against the live OpenMRS SUT.

    python run_all.py              # all suites
    python run_all.py PER OBS      # selected suites

Writes run/out/results.json (one record per test) and run/out/requests.jsonl (every REST call).
Statuses: PASS, FAIL, BLOCKED (a fixture could not be built), UNTESTABLE (no act for the test).
"""
import json, os, sys, time, traceback
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'plan_tools'))

from omrs import Client, SetupError, message_regex, BASE  # noqa: E402
from cases import CASES  # noqa: E402
from suites import Base, SUITE_FUNCS  # noqa: E402

OUT = os.path.join(HERE, 'out')

# DMN reasons that are exception classes: the REST layer returns only the exception message, so
# the oracle looks for the message key used at the cited throw site
# (openmrs-core api/src/main/java/org/openmrs/validator/PatientIdentifierValidator.java).
EXCEPTION_KEYS = {
    'IdentifierNotUniqueException': 'PatientIdentifier.error.notUniqueWithParameter',
    'DuplicateIdentifierException': 'PatientIdentifier.error.notUniqueSamePatientWithParameter',
    'InvalidIdentifierFormatException': 'PatientIdentifier.error.invalidFormat',
}


def reason_found(reason, resp):
    """A DMN reason is found when the response carries it as a validator code, as the English
    message of that key, or (for exception reasons) as the message of the exception's key."""
    if reason in EXCEPTION_KEYS:
        found, how = reason_found(EXCEPTION_KEYS[reason], resp)
        return found, (f'{reason} via {how}' if found else None)
    codes = resp.error_codes()
    text = resp.error_text()
    if '@' in reason:
        code, field = reason.split('@', 1)
        if reason in codes:
            return True, f'{reason}'
        rx = message_regex(code)
        err = (resp.json or {}).get('error') or {}
        for e in (err.get('fieldErrors') or {}).get(field, []):
            if rx and rx.search(e.get('message') or ''):
                return True, f'message of {code} on {field}'
        return False, None
    if reason in codes:
        return True, reason
    if any(c.startswith(reason + '@') for c in codes):
        return True, reason
    rx = message_regex(reason)
    if rx and rx.search(text):
        return True, f'message of {reason}'
    if reason in text:
        return True, f'text {reason}'
    return False, None


def norm(v):
    if isinstance(v, bool):
        return str(v).upper()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip().upper() if v is not None else None


def judge(test, resp, reads, fixture_names):
    exp = test['expect']
    detail = []
    if exp['outcome'] == 'accepted':
        if not resp.ok:
            return 'FAIL', [f'expected accepted, got HTTP {resp.status}'], ''
        for k, want in (exp.get('read') or {}).items():
            got = reads.get(k)
            want_s = norm(fixture_names.get(want, want))
            if norm(got) != want_s and norm(got) != norm(want):
                detail.append(f'read {k}: expected {want_s}, got {got!r}')
        return ('FAIL' if detail else 'PASS'), detail, ''
    # rejected
    if resp.ok:
        return 'FAIL', [f'expected rejected, got HTTP {resp.status} (accepted)'], ''
    if resp.status >= 500 and not resp.error_text():
        detail.append(f'HTTP {resp.status} with no error body')
    for reason in exp.get('reasons', []):
        alts = reason.split('|')
        hit = [a for a in alts if reason_found(a, resp)[0]]
        if not hit:
            detail.append(f'missing reason {reason}')
    for reason in exp.get('absent', []):
        if reason_found(reason, resp)[0]:
            detail.append(f'unexpected reason {reason}')
    return ('FAIL' if detail else 'PASS'), detail, ''


def main(selected):
    os.makedirs(OUT, exist_ok=True)
    c = Client()
    tag = datetime.now().strftime('%m%d%H%M%S')
    started = datetime.now().astimezone().isoformat(timespec='seconds')
    about = c.get('/systeminformation')
    results, config_log, diagnostics = [], [], {}
    suites = [s for s in SUITE_FUNCS if not selected or s in selected]
    base = Base(c, tag)
    for s in suites:
        tests = [t for t in CASES if t['suite'] == s]
        print(f'== {s} ({len(tests)} tests)', flush=True)
        try:
            acts = SUITE_FUNCS[s](base)
            setup_err = None
        except SetupError as e:
            acts, setup_err = {}, f'suite fixture: {e}'
        except Exception as e:  # harness bug: report, do not hide
            acts, setup_err = {}, f'suite fixture harness error: {e!r}\n{traceback.format_exc()}'
        fixture_names = getattr(base, 'fixture_note', {}) if s == 'OBS' else {}
        for t in tests:
            rec = dict(id=t['id'], suite=s, title=t['title'], covers=t['covers'], feas=t['feas'],
                       expect=t['expect'])
            first_call = len(c.log)
            t0 = time.time()
            if setup_err:
                rec.update(status='BLOCKED', detail=[setup_err])
            elif t['id'] not in acts:
                rec.update(status='UNTESTABLE', detail=['no executable act for this test'])
            else:
                try:
                    resp, reads = acts[t['id']]()
                    status, detail, _ = judge(t, resp, reads, fixture_names)
                    rec.update(status=status, detail=detail, http=resp.status, codes=sorted(resp.error_codes()),
                               error_text=resp.error_text()[:1500], reads=reads,
                               response=resp.short(1500))
                except SetupError as e:
                    rec.update(status='BLOCKED', detail=[str(e)])
                except Exception as e:
                    rec.update(status='BLOCKED', detail=[f'harness error: {e!r}', traceback.format_exc()])
            rec['seconds'] = round(time.time() - t0, 2)
            rec['calls'] = [dict(method=x['method'], path=x['path'], status=x['status']) for x in c.log[first_call:]]
            results.append(rec)
            print(f"  {rec['id']:7s} {rec['status']:10s} {'; '.join(rec.get('detail') or [])[:160]}", flush=True)
        for name, fn in base.diagnostics.items():  # evidence for defects, not catalogue tests
            if name in diagnostics:
                continue
            try:
                d = fn()
                diagnostics[name] = dict(http=d.status, error_text=d.error_text()[:600], response=d.short(600))
            except Exception as e:
                diagnostics[name] = dict(error=repr(e))
            print(f"  diagnostic {name}: {diagnostics[name].get('http', diagnostics[name].get('error'))}", flush=True)
    config_log = base.config_log
    summary = {}
    for r in results:
        summary[r['status']] = summary.get(r['status'], 0) + 1
    out = dict(run_tag=tag, started=started, finished=datetime.now().astimezone().isoformat(timespec='seconds'),
               base_url=BASE, sut=(about.json if about.ok else {'status': about.status}),
               configuration_changes=config_log, summary=summary, diagnostics=diagnostics, results=results)
    name = 'results.json' if not selected else f"results_{'_'.join(selected)}.json"
    with open(os.path.join(OUT, name), 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1, default=str)
    with open(os.path.join(OUT, name.replace('results', 'requests').replace('.json', '.jsonl')), 'w',
              encoding='utf-8') as f:
        for x in c.log:
            f.write(json.dumps(x, default=str) + '\n')
    print('summary:', summary)


if __name__ == '__main__':
    main([a.upper() for a in sys.argv[1:]])
