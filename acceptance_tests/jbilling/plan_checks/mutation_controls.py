"""Negative controls: each check must FAIL on a deliberately broken copy of the plan.

    python plan_checks/mutation_controls.py

Writes the broken copies to a temporary folder next to this script and deletes it afterwards.
"""
import csv
import os
import shutil
import subprocess
import sys

from common import CASES_CSV, CSV_COLUMNS, HERE, PLAN_MD

TMP = os.path.join(HERE, '_mutants')


def load():
    with open(CASES_CSV, encoding='utf-8', newline='') as fh:
        return list(csv.DictReader(fh))


def write_csv(path, rows):
    with open(path, 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def edit(rows, tid, **changes):
    out = []
    for r in rows:
        r = dict(r)
        if r['test_id'] == tid:
            r.update(changes)
        out.append(r)
    return out


def run(script, csv_path=CASES_CSV, md_path=PLAN_MD, **extra_env):
    env = dict(os.environ, PLAN_CASES_CSV=csv_path, PLAN_MD=md_path, **extra_env)
    p = subprocess.run([sys.executable, os.path.join(HERE, script)], env=env, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


rows = load()
with open(PLAN_MD, encoding='utf-8') as fh:
    md = fh.read()

mutants = [
    ('vector selects a different rule than claimed', 'select R1', 'check_designs.py',
     edit(rows, 'AGE-03', dmn_inputs='[{"decision":"IOC","rule":2,"inputs":{"dueDatePlusGrace":-1}}]'), md),
    ('HP tag on a test without overlapping rules', 'HP but', 'check_designs.py',
     edit(rows, 'AST-03', covers='AOA.R4 HP'), md),
    ('BV tag on a vector away from the boundary', 'BV but', 'check_designs.py',
     edit(rows, 'PRO-03', dmn_inputs='[{"decision":"DPR","rule":3,"inputs":{"daysInCycle":30,"daysInPeriod":20,"fullPrice":30}}]'), md),
    ('covers omits a rule the inputs select', 'omits', 'check_designs.py',
     edit(rows, 'PAY-01', covers='POR.R1 RC'), md),
    ('only test of a rule removed', 'ACV.R2 (Ageing Step Config Validation) has no test', 'check_coverage.py',
     [r for r in rows if r['test_id'] != 'CFG-03'], md),
    ('reference to a rule that does not exist', 'BFE.R3 does not exist', 'check_coverage.py',
     edit(rows, 'BLK-01', covers='BFE.R3 RC'), md),
    ('unknown feasibility class', 'unknown feasibility', 'check_catalogue.py',
     edit(rows, 'ORD-01', feasibility='UI-Z'), md),
    ('runnable test with no steps', 'act is empty', 'check_catalogue.py',
     edit(rows, 'ORD-02', act='-'), md),
    ('summary count edited in the plan', 'summary UI: rules 32', 'check_plan_consistency.py',
     rows, md.replace('| UI | Normal UI only | 31 | 41 |', '| UI | Normal UI only | 32 | 41 |')),
    ('test row missing from the plan', 'ids differ', 'check_plan_consistency.py',
     rows, '\n'.join(l for l in md.splitlines() if not l.startswith('| CUR-03 |')) + '\n'),
    ('unverified quoted UI text', 'Payment approved by processor', 'check_oracle_text.py',
     edit(rows, 'PAY-02', expected='Result "Payment approved by processor"'), md),
]

os.makedirs(TMP, exist_ok=True)
failures = []
try:
    for i, (label, reason, script, mrows, mmd) in enumerate(mutants):
        cpath = os.path.join(TMP, f'm{i}.csv')
        mpath = os.path.join(TMP, f'm{i}.md')
        write_csv(cpath, mrows)
        with open(mpath, 'w', encoding='utf-8', newline='') as fh:
            fh.write(mmd)
        code, out = run(script, cpath, mpath)
        caught = code != 0 and 'verification passed' not in out and reason in out
        print(f'{"caught" if caught else "MISSED"}: {label} ({script})')
        if not caught:
            print('    output was:', out.strip()[:300])
        if not caught:
            failures.append(label)
    # premises against a source tree that is not jBilling must fail
    empty = os.path.join(TMP, 'not_jbilling')
    os.makedirs(empty, exist_ok=True)
    code, out = run('check_premises.py', JBILLING_SRC=empty)
    caught = code != 0 and 'file missing' in out
    print(f'{"caught" if caught else "MISSED"}: premises checked against an empty source tree (check_premises.py)')
    if not caught:
        failures.append('premises against empty tree')
    # positive control: the unmodified plan passes every check
    for script in sorted({m[2] for m in mutants} | {'check_premises.py'}):
        code, out = run(script)
        ok = code == 0 and 'verification passed' in out
        print(f'{"passes" if ok else "FAILS"}: unmodified plan ({script})')
        if not ok:
            failures.append(f'unmodified plan fails {script}')
finally:
    shutil.rmtree(TMP, ignore_errors=True)

if failures:
    print('mutation controls failed:', failures)
    sys.exit(1)
print(f'{len(mutants) + 1} mutants caught, each for its intended reason')
print('mutation control verification passed')
