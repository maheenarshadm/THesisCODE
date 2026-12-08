"""experiment_harness/smoke_test_ba.py -- quick end-to-end check of the
BRIDGE-All (BA) pipeline before the 30-run FLEX2 campaign (1B, 5B, 10B).

Runs pilot_r1c2.py on FLEX2 with a tiny fixed budget (--budget-override)
into a throw-away folder (out/_smoke_ba), for k = 1 and k = 10 (so both
the seed rule and the b<k>x folders are exercised), BRIDGE and BA side by
side, full validation (as thesis30), then summarize. Checks:

  1. every run finished: SEARCH_DONE, VALIDATED, meta.json, per_rule.csv,
     activation.csv present; no validation errors
  2. seeds follow thesis30's rule (1000*k + rep) and the budget was respected
  3. BA has every objective active from generation 1; BRIDGE starts with
     fewer (FLEX2 has gated objectives) -- i.e. only the gating differs
  4. BRIDGE and BA used the same seed but produced different activation logs
  5. summarize wrote pilot_runs.csv with a budget_multiplier column

Nothing in out/thesis30 or out/pilot_r1c2 is touched. Takes ~10-20 min.
Usage (repo root):  .venv\\Scripts\\python.exe experiment_harness\\smoke_test_ba.py
"""
import csv
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out', '_smoke_ba')
PILOT = os.path.join(HERE, 'pilot_r1c2.py')
BUDGET = 3000
KS = (1, 10)
fails = []


def check(cond, msg):
    print(('  PASS  ' if cond else '  FAIL  ') + msg, flush=True)
    if not cond:
        fails.append(msg)


def main():
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    env = dict(os.environ, PYTHONHASHSEED='0', PYTHONIOENCODING='utf-8')
    cmd = [sys.executable, PILOT, 'run', '--case-studies', 'FLEX2', '--setups', 'bridge', 'bridge_all',
           '--reps', '1', '--budgets', *map(str, KS), '--validation', 'full', '--workers', '4',
           '--budget-override', str(BUDGET), '--out', OUT]
    print('running:', ' '.join(cmd), flush=True)
    rc = subprocess.run(cmd, env=env).returncode
    check(rc == 0, f'pilot run exit code 0 (got {rc})')

    act = {}
    for k in KS:
        for setup in ('bridge', 'bridge_all'):
            d = os.path.join(OUT, 'FLEX2', setup, f'b{k}x', 'rep_00')
            tag = f'{setup} k={k}'
            files = ('SEARCH_DONE', 'VALIDATED', 'meta.json', 'per_rule.csv', 'activation.csv', 'claims.json')
            missing = [f for f in files if not os.path.exists(os.path.join(d, f))]
            check(not missing, f'{tag}: outputs present' + (f' (missing {missing}; see {d}\\log.txt)' if missing else ''))
            if missing:
                continue
            meta = json.load(open(os.path.join(d, 'meta.json'), encoding='utf-8'))
            check(meta['seed'] == 1000 * k, f"{tag}: seed {meta['seed']} == {1000 * k}")
            check(meta['evaluations_used'] <= BUDGET + 2000,
                  f"{tag}: evaluations {meta['evaluations_used']} within budget {BUDGET} (+1 generation)")
            check(not meta.get('validation_errors'), f"{tag}: no validation errors")
            check(meta.get('validation_mode') == 'full', f"{tag}: validation_mode full")
            rows = list(csv.DictReader(open(os.path.join(d, 'per_rule.csv'), encoding='utf-8')))
            ver = sum(1 for r in rows if r['in_scope'] == 'True' and r['verified_union'] == 'True')
            print(f'        {tag}: {meta["iterations"]} generations, verified (union, in-scope) {ver}')
            act[(setup, k)] = [int(r['active_objectives'])
                               for r in csv.DictReader(open(os.path.join(d, 'activation.csv'), encoding='utf-8'))]

    for k in KS:
        if ('bridge', k) in act and ('bridge_all', k) in act:
            a_b, a_a = act[('bridge', k)], act[('bridge_all', k)]
            check(bool(a_a) and min(a_a) == max(a_a) == 77,
                  f'k={k}: BA has all 77 objectives active every generation (got {a_a[:3]}...)')
            check(bool(a_b) and a_b[0] < 77, f'k={k}: BRIDGE starts gated (gen-1 active {a_b[:1]})')
            check(a_b != a_a, f'k={k}: BRIDGE and BA activation logs differ')

    rc = subprocess.run([sys.executable, PILOT, 'summarize', '--out', OUT], env=env,
                        stdout=subprocess.DEVNULL).returncode
    runs = os.path.join(OUT, 'pilot_runs.csv')
    ok = rc == 0 and os.path.exists(runs)
    check(ok, 'summarize ran and wrote pilot_runs.csv')
    if ok:
        rows = list(csv.DictReader(open(runs, encoding='utf-8')))
        check(len(rows) == 2 * len(KS) and {r['budget_multiplier'] for r in rows} == {str(k) for k in KS},
              f'pilot_runs.csv has {len(rows)} rows with budget_multiplier {sorted({r["budget_multiplier"] for r in rows})}')

    print()
    if fails:
        print(f'SMOKE TEST FAILED ({len(fails)} check(s)); outputs kept in {OUT}')
        sys.exit(1)
    shutil.rmtree(OUT, ignore_errors=True)
    print('SMOKE TEST PASSED -- safe to start the 30-run campaign (smoke outputs deleted)')


if __name__ == '__main__':
    main()
