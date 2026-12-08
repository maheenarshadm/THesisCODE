"""experiment_harness/pilot_r1c2.py -- pilot runs for the reviewer response
(R1, concern 2): BRIDGE vs BRIDGE-All (BA) vs Deterministic Boundary Values
(DBV), at the base budget 1B. Kept separate from harness.py so the
existing BRIDGE / GM / GS / SR configurations and their results are not
touched; every search/validation step below calls harness.py's own
functions (job_search, job_validate, _verify_set's materialization steps),
it does not re-implement them.

Setups
  bridge      dynamosa.run_dynamosa, exactly as harness.py runs `dynamosa`
  bridge_all  the same call with dynamic_gating=False (generator/bridge_all.py)
  dbv         generator/deterministic_bv.py, exhaustive (every rule's full
              boundary product), validated database by database

Seeds: reps 0-2 at 1x, seed = 1000 + rep (harness.py's rule), budget B from
calibrations/thesis.json -- the same seeds as the stored thesis30 runs, so
the pilot's BRIDGE runs double as a reproduction check.

Commands (repo root, .venv python):
  pilot_r1c2.py run [--workers 6] [--case-studies ...] [--setups ...] [--reps 3]
  pilot_r1c2.py summarize
Output: experiment_harness/out/pilot_r1c2/
"""
import argparse
import concurrent.futures
import csv
import datetime
import hashlib
import json
import os
import pickle
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness  # noqa: E402  (also puts generator/ and validation_oracle/ on sys.path)

OUT = os.path.join(harness.OUT_ROOT, 'pilot_r1c2')
REFERENCE = os.path.join(harness.OUT_ROOT, 'thesis30')
CALIBRATION = 'thesis'
SEARCH_SETUPS = ('bridge', 'bridge_all')
ALL_SETUPS = SEARCH_SETUPS + ('dbv',)
DEFAULT_BUDGETS = (1,)


def _set_out(path):
    global OUT
    OUT = os.path.abspath(path)


def _run_dir(cs, setup, rep, k=1):
    return os.path.join(OUT, cs, setup, f'b{k}x', f'rep_{rep:02d}')


# ---------------------------------------------------------------------------
# BRIDGE / BA search: harness.job_search with the dispatch extended
# ---------------------------------------------------------------------------

def _install_search_setups(activation_log):
    import dynamosa
    original_k = dynamosa._mutations_per_child

    def logged_k(active, population_size, mutations_per_child):
        # instrumentation only: records the active-set size each generation
        # (called once per generation with the active list); same return value
        from fitness import evaluations_used
        k = original_k(active, population_size, mutations_per_child)
        activation_log.append((len(activation_log) + 1, len(active), k, evaluations_used()))
        return k

    dynamosa._mutations_per_child = logged_k

    def run_algorithm(setup, records, case_study, budget, seed, trace):
        random.seed(seed)
        rng = random.Random(seed)
        if setup == 'bridge':  # identical to harness._run_algorithm('dynamosa', ...)
            return dynamosa.run_dynamosa(records, case_study, population_size=harness.POPULATION_SIZE,
                                         generations=None, rng=rng, max_evaluations=budget, trace=trace)
        if setup == 'bridge_all':
            from bridge_all import run_bridge_all
            return run_bridge_all(records, case_study, population_size=harness.POPULATION_SIZE,
                                  generations=None, rng=rng, max_evaluations=budget, trace=trace)
        raise ValueError(setup)

    harness._run_algorithm = run_algorithm
    harness.POPULATION_SETUPS = SEARCH_SETUPS


def job_search(d, cs, setup, k, rep, seed, budget):
    log = []
    _install_search_setups(log)
    harness.job_search(d, cs, setup, k, rep, seed, budget)
    harness._write_csv(os.path.join(d, 'activation.csv'),
                       ['generation', 'active_objectives', 'mutations_per_child', 'evaluations_at_start'],
                       [dict(zip(('generation', 'active_objectives', 'mutations_per_child',
                                  'evaluations_at_start'), row)) for row in log])


# ---------------------------------------------------------------------------
# DBV: plan, then build -> instrument -> validate one database at a time
# ---------------------------------------------------------------------------

def _validator_context(cs):
    import per_individual_archive_coverage as pia
    from mutation import _schema_for
    from phase1_utility import records_by_decision
    records = harness._load_records(cs)
    decisions = records_by_decision(cs)
    overrides = {}
    for fname in harness.NOT_PERSISTED_FILES[cs]:
        with open(os.path.join(harness.ORACLE_TESTS_DIR, fname), encoding='utf-8') as f:
            overrides[fname] = json.load(f)
    return {'pia': pia, 'schema': _schema_for(cs), 'records_index': {r['record_id']: i for i, r in enumerate(records)},
            'records_by_id': {r['record_id']: r for r in records}, 'decisions': decisions,
            'rules_of': {dn: {r['rule_id'] for r in recs} for dn, recs in decisions.items()},
            'overrides': overrides}


def _verify_individual(cs, ctx, individual, remaining, db_path):
    """harness._verify_set's per-individual body (same materialization
    steps, same `_verify_decision_subset`, every override file), for one
    individual. Returns {rule_id: override_file} newly verified."""
    from mutation import repair_candidate
    pia = ctx['pia']
    work_c, work_fm, work_sm = pia._deep_copy_individual(individual)
    pia._offset_rows_by_owner(work_c, ctx['schema'], ctx['records_index'], cs)
    pia._apply_cross_table_placeholder_correlations_for_individual(
        work_c, work_fm, work_sm, ctx['records_by_id'], ctx['records_index'], ctx['schema'])
    pia._build_decision_subject_rows_for_individual(work_c, work_fm, ctx['records_by_id'], ctx['schema'])
    repair_candidate(work_c, cs)
    pia._materialize(work_c, cs, db_path)
    found = {}
    try:
        for fname, overrides in ctx['overrides'].items():
            todo = {dn for dn, rids in ctx['rules_of'].items() if rids & (remaining - set(found))}
            if not todo:
                break
            conn = sqlite3.connect(db_path)
            try:
                result = pia._verify_decision_subset(conn, cs, ctx['decisions'], todo, overrides)
            finally:
                conn.close()
            for rule_id, ok in result.items():
                if ok and rule_id in remaining and rule_id not in found:
                    found[rule_id] = fname
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)
    return found


def _content_hash(individual):
    return hashlib.sha1(pickle.dumps(individual, protocol=4)).hexdigest()


def job_dbv(d, cs, max_vectors, validate=True):
    import deterministic_bv as dbv
    from dynamosa import evaluate_objective
    from fitness import reset_evaluation_counter, evaluations_used
    os.makedirs(d, exist_ok=True)
    records = harness._load_records(cs)
    by_rule, out_of_scope = harness._scope(cs, records)
    in_scope = set(by_rule) - out_of_scope
    rule_of = {r['record_id']: r['rule_id'] for r in records}
    random.seed(0)  # DBV draws no random numbers; seeded only so that a hidden use would still repeat
    reset_evaluation_counter(None)

    t0 = time.time()
    base, plan = dbv.plan_vectors(records, cs, max_vectors)
    t_plan = time.time() - t0
    with open(os.path.join(d, 'plan.json'), 'w', encoding='utf-8') as f:
        json.dump(dbv.describe_plan(plan), f, indent=1, default=str)

    ctx = _validator_context(cs) if validate else None
    remaining = set(by_rule)
    verified, claimed_first, trace, progression, suite, hashes, errors = {}, {}, [], [], [], [], []
    stats = dbv.new_stats()
    table_cache = {}
    t_gen = t_score = t_val = 0.0
    tick = time.time()
    for idx, ind in dbv.iter_databases(records, base, plan, stats):
        t_gen += time.time() - tick
        hashes.append(_content_hash(ind))
        # --- instrumentation (claimed coverage); never feeds back ---------
        ts = time.time()
        c, fm, sm = ind
        # every record scored on every database (like BRIDGE's archive
        # update), so evaluation_equivalents = databases x records
        for r in records:
            rid = r['record_id']
            if evaluate_objective(r, c, fm, sm, table_cache) == 0.0 and rid not in claimed_first:
                claimed_first[rid] = idx
                trace.append((evaluations_used(), rid))
        t_score += time.time() - ts
        # --- independent validation --------------------------------------
        new = {}
        if validate and remaining:
            tv = time.time()
            try:
                new = _verify_individual(cs, ctx, ind, remaining, os.path.join(d, f'_db_{idx:05d}.db'))
            except Exception as e:  # noqa: BLE001 -- one bad database must not abort the run
                errors.append(f'db {idx}: {type(e).__name__}: {e}')
                traceback.print_exc()
            for rule_id, fname in new.items():
                remaining.discard(rule_id)
                verified[rule_id] = (idx, fname)
            t_val += time.time() - tv
        if new:
            suite.append((idx, ind))
        claimed_rules = {rule_of[rid] for rid in claimed_first} & in_scope
        progression.append({
            'database': idx,
            'records_with_vector': sum(1 for p in plan.values() if idx >= 1 and idx - 1 < len(p['vectors'])),
            'evaluation_equivalents': evaluations_used(),
            'claimed_rules_in_scope': len(claimed_rules),
            'verified_rules_in_scope': len(set(verified) & in_scope),
            'new_verified': '; '.join(sorted(new)),
        })
        if idx % 50 == 0:
            print(f"db {idx}: claimed {len(claimed_rules)}, verified {len(set(verified) & in_scope)} in-scope "
                  f"rules ({time.time() - t0:.0f}s)", flush=True)
        tick = time.time()
    total = time.time() - t0

    with open(os.path.join(d, 'db_hashes.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(hashes) + '\n')
    harness._write_csv(os.path.join(d, 'trace.csv'), ['evaluations', 'record_id'],
                       [{'evaluations': e, 'record_id': rid} for e, rid in trace])
    meta = {'case_study': cs, 'setup': 'dbv', 'max_vectors_per_rule': max_vectors,
            'databases': len(hashes), 'vectors_total': sum(len(p['vectors']) for p in plan.values()),
            'boundary_product_total': sum(p['product'] for p in plan.values()),
            'exhaustive_rules': sum(1 for p in plan.values() if len(p['vectors']) >= p['product']),
            'records': len(records), 'max_vectors_of_a_rule': max(len(p['vectors']) for p in plan.values()),
            'evaluation_equivalents': evaluations_used(), 'leaf_assignments': stats,
            'seconds_plan': round(t_plan, 2), 'seconds_generate': round(t_gen, 2),
            'seconds_score_instrumentation': round(t_score, 2), 'seconds_validate': round(t_val, 2),
            'seconds_total': round(total, 2), 'validated': validate,
            'claimed_records': len(claimed_first), 'validation_errors': errors,
            'suite_size_firstfit': len(suite), 'git_commit': harness._git_commit(),
            'compiled_constraints_sha256': harness.corpus_hash(),
            'pythonhashseed': os.environ.get('PYTHONHASHSEED'),
            'finished_at': datetime.datetime.now().isoformat(timespec='seconds')}
    if validate:
        harness._write_csv(os.path.join(d, 'progression.csv'), list(progression[0]), progression)
        harness._write_csv(os.path.join(d, 'verification.csv'),
                           ['rule_id', 'verified', 'first_database', 'override_file'],
                           [{'rule_id': rid, 'verified': rid in verified,
                             'first_database': verified.get(rid, ('', ''))[0],
                             'override_file': verified.get(rid, ('', ''))[1]} for rid in sorted(by_rule)])
        per_rule = []
        for rule, recs in sorted(by_rule.items()):
            ca = any(r['record_id'] in claimed_first for r in recs)
            per_rule.append({'rule_id': rule, 'decision': recs[0]['decision_name'],
                             'in_scope': str(rule not in out_of_scope), 'num_records': len(recs),
                             'claimed_archive': str(ca), 'claimed_final': '', 'claimed_union': str(ca),
                             'verified_archive': str(rule in verified), 'verified_final': '',
                             'verified_union': str(rule in verified),
                             'first_claimed_database': min((claimed_first[r['record_id']] for r in recs
                                                            if r['record_id'] in claimed_first), default=''),
                             'first_verified_database': verified.get(rule, ('', ''))[0]})
        harness._write_csv(os.path.join(d, 'per_rule.csv'), list(per_rule[0]), per_rule)
        with open(os.path.join(d, 'suite.pkl'), 'wb') as f:
            pickle.dump({'database_indices': [i for i, _ in suite], 'individuals': [x for _, x in suite]}, f)
        meta['verified_rules_in_scope'] = len(set(verified) & in_scope)
        meta['in_scope_rules'] = len(in_scope)
    with open(os.path.join(d, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2)
    open(os.path.join(d, 'DONE'), 'w').close()
    print(f"DBV {cs}: {len(hashes)} databases, {meta['evaluation_equivalents']} evaluation-equivalents, "
          f"claimed {len(claimed_first)}/{len(records)} records"
          + (f", verified {meta['verified_rules_in_scope']}/{len(in_scope)} in-scope rules" if validate else '')
          + f", {total:.0f}s")


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

def _spawn(args, log_path, hashseed='0'):
    env = dict(os.environ, PYTHONHASHSEED=hashseed, PYTHONIOENCODING='utf-8')
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, 'a', encoding='utf-8') as log:
        log.write(f"\n=== {datetime.datetime.now().isoformat(timespec='seconds')} PYTHONHASHSEED={hashseed} "
                  f"{' '.join(args)}\n")
        log.flush()
        return subprocess.run([sys.executable, os.path.abspath(__file__)] + args, stdout=log,
                              stderr=subprocess.STDOUT, env=env, cwd=harness.ROOT).returncode


def cmd_run(a):
    calib = harness._load_calibration(CALIBRATION)
    cfg_path = os.path.join(OUT, 'config.json')
    history = []
    if not a.dry_run:
        os.makedirs(OUT, exist_ok=True)
        if os.path.exists(cfg_path):
            old = _read_json(cfg_path)
            history = old.pop('history', []) + [old]
    with open(os.devnull if a.dry_run else cfg_path, 'w', encoding='utf-8') as f:
        json.dump({'purpose': 'R1 concern 2: BRIDGE vs BRIDGE-All vs DBV',
                   'reps': a.reps, 'seed_rule': 'seed = 1000 * k + rep', 'budget_multipliers': a.budgets,
                   'budget_override': a.budget_override, 'setups': a.setups, 'case_studies': a.case_studies,
                   'budget_1x': {cs: calib[cs]['budget_1x'] for cs in a.case_studies},
                   'population_size': harness.POPULATION_SIZE, 'validation': a.validation,
                   'dbv_max_vectors_per_rule': a.dbv_max_vectors,
                   'not_persisted_files': {cs: harness.NOT_PERSISTED_FILES[cs] for cs in a.case_studies},
                   'compiled_constraints_sha256': harness.corpus_hash(), 'git_commit': harness._git_commit(),
                   'reference_runs': os.path.relpath(REFERENCE, harness.ROOT),
                   'written_at': datetime.datetime.now().isoformat(timespec='seconds'),
                   'history': history}, f, indent=2)
    jobs = []
    # FLEX2 first: its runs are the longest
    for cs in sorted(a.case_studies, key=lambda c: -harness.CASE_STUDIES.index(c)):
        if 'dbv' in a.setups:
            d = _run_dir(cs, 'dbv', 0)
            if not os.path.exists(os.path.join(d, 'DONE')):
                jobs.append(('dbv', cs, d, ['_dbv', d, cs, str(a.dbv_max_vectors)], '0'))
            for tag, hs in (('repeat_hashseed0', '0'), ('repeat_hashseed1', '1')):
                d2 = os.path.join(OUT, cs, 'dbv', 'determinism', tag)
                if not os.path.exists(os.path.join(d2, 'DONE')):
                    jobs.append(('dbv-repeat', cs, d2, ['_dbv_generate_only', d2, cs, str(a.dbv_max_vectors)], hs))
        # largest budget first: those runs are the longest
        for k in sorted(a.budgets, reverse=True):
            for rep in range(a.reps):
                for setup in [s for s in a.setups if s in SEARCH_SETUPS]:
                    d = _run_dir(cs, setup, rep, k)
                    need_s = not os.path.exists(os.path.join(d, 'SEARCH_DONE'))
                    need_v = not os.path.exists(os.path.join(d, 'VALIDATED'))
                    if need_s or need_v:
                        budget = a.budget_override or k * calib[cs]['budget_1x']
                        jobs.append((setup, cs, d, (k, rep, 1000 * k + rep, budget, need_s, need_v), '0'))
    print(f"{len(jobs)} job(s), {a.workers} worker(s); output {OUT}")
    if a.dry_run:
        for j in jobs:
            print('  ', j[0], j[1], os.path.relpath(j[2], OUT), j[3] if j[0] in SEARCH_SETUPS else '')
        return
    t0 = time.time()

    def fn(job):
        kind, cs, d, args, hs = job
        log = os.path.join(d, 'log.txt')
        if kind in SEARCH_SETUPS:
            k, rep, seed, budget, need_s, need_v = args
            rc = 0
            if need_s:
                rc = _spawn(['_search', d, cs, kind, str(k), str(rep), str(seed), str(budget)], log)
            if rc == 0 and need_v:
                rc = _spawn(['_validate', d, cs, a.validation], log)
        else:
            rc = _spawn(args, log, hs)
        print(f"{kind} {cs} {os.path.relpath(d, OUT)} -> {'ok' if rc == 0 else f'FAILED ({rc})'} "
              f"({(time.time() - t0) / 60:.1f} min)", flush=True)
        return rc

    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        rcs = list(pool.map(fn, jobs))
    print(f"{sum(1 for r in rcs if r == 0)}/{len(rcs)} succeeded")


# ---------------------------------------------------------------------------
# summary + checks
# ---------------------------------------------------------------------------

def _read_json(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def _same_file(p, q):
    if not (os.path.exists(p) and os.path.exists(q)):
        return None
    with open(p, 'rb') as f1, open(q, 'rb') as f2:
        return f1.read().replace(b'\r\n', b'\n') == f2.read().replace(b'\r\n', b'\n')


def _claims_equal(p, q):
    if not (os.path.exists(p) and os.path.exists(q)):
        return None
    a, b = _read_json(p), _read_json(q)
    return all(a[k]['archive_fitness'] == b[k]['archive_fitness']
               and a[k]['final_best_fitness'] == b[k]['final_best_fitness']
               and a[k]['inputs'] == b[k]['inputs'] for k in a) and set(a) == set(b)


def _rule_sets(per_rule_path, variant):
    rows = harness._read_csv(per_rule_path)
    ins = [r for r in rows if r['in_scope'] == 'True']
    return ({r['rule_id'] for r in ins if r[f'claimed_{variant}'] == 'True'},
            {r['rule_id'] for r in ins if r[f'verified_{variant}'] == 'True'},
            {r['rule_id'] for r in ins})


def _claimed_curve(trace_path, rule_of, in_scope, checkpoints):
    seen, first = set(), []
    for row in harness._read_csv(trace_path):
        rule = rule_of.get(row['record_id'])
        if rule in in_scope and rule not in seen:
            seen.add(rule)
            first.append(int(row['evaluations']))
    return [sum(1 for e in first if e <= c) for c in checkpoints]


def _budget_dirs(cs, setup):
    root = os.path.join(OUT, cs, setup)
    if not os.path.isdir(root):
        return []
    ks = sorted(int(x[1:-1]) for x in os.listdir(root) if re.fullmatch(r'b[0-9]+x', x))
    return [(k, os.path.join(root, f'b{k}x')) for k in ks]


def cmd_summarize(_a):
    calib = harness._load_calibration(CALIBRATION)
    runs, rule_rows, checks, curves = [], [], [], []
    for cs in harness.CASE_STUDIES:
        if not os.path.isdir(os.path.join(OUT, cs)):
            continue
        records = harness._load_records(cs)
        by_rule, oos = harness._scope(cs, records)
        in_scope = set(by_rule) - oos
        rule_of = {r['record_id']: r['rule_id'] for r in records}
        B = calib[cs]['budget_1x']
        cps = [int(B * f) for f in (0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 1.0)]
        per_setup_rules = {}
        for setup, (k, base) in [(s_, kb) for s_ in ALL_SETUPS for kb in _budget_dirs(cs, s_)]:
            for rdir in sorted(x for x in os.listdir(base) if x.startswith('rep_')):
                d = os.path.join(base, rdir)
                done = os.path.exists(os.path.join(d, 'VALIDATED' if setup != 'dbv' else 'DONE'))
                if not done:
                    continue
                meta = _read_json(os.path.join(d, 'meta.json'))
                row = {'case_study': cs, 'setup': setup, 'budget_multiplier': k, 'rep': int(rdir[4:]),
                       'in_scope_rules': len(in_scope), 'budget_B': B}
                for v in ('archive', 'union'):
                    cl, ve, _ = _rule_sets(os.path.join(d, 'per_rule.csv'), v)
                    row[f'claimed_{v}'], row[f'verified_{v}'] = len(cl), len(ve)
                    per_setup_rules.setdefault((setup, k, v), []).append(ve)
                if setup == 'dbv':
                    row.update(seed='-', evaluations=meta['evaluation_equivalents'],
                               evaluations_pct_of_B=round(100 * meta['evaluation_equivalents'] / B, 2),
                               generations_or_databases=meta['databases'],
                               search_seconds=round(meta['seconds_plan'] + meta['seconds_generate'], 1),
                               validation_seconds=meta['seconds_validate'],
                               individuals_validated=meta['databases'],
                               suite_size_firstfit=meta['suite_size_firstfit'],
                               dbv_test_vectors=meta['vectors_total'],
                               dbv_exhaustive_rules=f"{meta['exhaustive_rules']}/{meta['records']}")
                else:
                    act = harness._read_csv(os.path.join(d, 'activation.csv'))
                    row.update(seed=meta['seed'], evaluations=meta['evaluations_used'],
                               evaluations_pct_of_B=round(100 * meta['evaluations_used'] / B, 2),
                               generations_or_databases=meta['iterations'],
                               search_seconds=meta['runtime_seconds'],
                               validation_seconds=meta.get('validation_seconds'),
                               individuals_validated=(meta.get('archive_individuals_validated') or 0)
                               + (meta.get('final_individuals_validated') or 0),
                               suite_size_firstfit=meta.get('suite_size', {}).get('union', {}).get('firstfit'),
                               active_gen1=act[0]['active_objectives'] if act else '',
                               active_last=act[-1]['active_objectives'] if act else '',
                               k_gen1=act[0]['mutations_per_child'] if act else '',
                               k_last=act[-1]['mutations_per_child'] if act else '')
                    curve = _claimed_curve(os.path.join(d, 'trace.csv'), rule_of, in_scope, cps)
                    curves.append({'case_study': cs, 'setup': setup, 'budget_multiplier': k, 'rep': row['rep'],
                                   **{f'claimed_at_{int(100 * c / B) if c >= B * 0.05 else round(100 * c / B, 1)}pctB': n
                                      for c, n in zip(cps, curve)}})
                runs.append(row)
            # DBV verified progression at fractions of B (evaluation-equivalents)
        dprog = os.path.join(OUT, cs, 'dbv', 'b1x', 'rep_00', 'progression.csv')
        if os.path.exists(dprog):
            prog = harness._read_csv(dprog)
            curves.append({'case_study': cs, 'setup': 'dbv(claimed)', 'rep': 0,
                           **{f'claimed_at_{int(100 * c / B) if c >= B * 0.05 else round(100 * c / B, 1)}pctB':
                              max([int(p['claimed_rules_in_scope']) for p in prog
                                   if int(p['evaluation_equivalents']) <= c] or [0]) for c in cps}})

        # per-rule matrix
        for rule in sorted(in_scope):
            r = {'case_study': cs, 'rule_id': rule, 'decision': by_rule[rule][0]['decision_name']}
            for (setup, k, v), sets in sorted(per_setup_rules.items()):
                r[f'{setup}_{k}B_{v}_verified_reps'] = f"{sum(rule in s for s in sets)}/{len(sets)}"
            rule_rows.append(r)

        # --- checks ---------------------------------------------------------
        for k, rep in [(k, rep) for k in (1, 5, 10) for rep in range(30)]:
            pb, pa = _run_dir(cs, 'bridge', rep, k), _run_dir(cs, 'bridge_all', rep, k)
            ref = os.path.join(REFERENCE, cs, 'dynamosa', f'b{k}x', f'rep_{rep:02d}')
            if os.path.exists(os.path.join(pb, 'VALIDATED')) and os.path.isdir(ref):
                mb, mr = _read_json(os.path.join(pb, 'meta.json')), _read_json(os.path.join(ref, 'meta.json'))
                _, vb, _ = _rule_sets(os.path.join(pb, 'per_rule.csv'), 'union')
                _, vr, _ = _rule_sets(os.path.join(ref, 'per_rule.csv'), 'union')
                checks.append({'check': 'BRIDGE pilot reproduces stored thesis30 run', 'case_study': cs,
                               'budget_multiplier': k, 'rep': rep,
                               'claims_identical': _claims_equal(os.path.join(pb, 'claims.json'),
                                                                 os.path.join(ref, 'claims.json')),
                               'trace_identical': _same_file(os.path.join(pb, 'trace.csv'), os.path.join(ref, 'trace.csv')),
                               'evaluations_and_generations_identical':
                                   (mb['evaluations_used'], mb['iterations']) == (mr['evaluations_used'], mr['iterations']),
                               'verified_union_identical': vb == vr,
                               'detail': '' if vb == vr else f'pilot-only {sorted(vb - vr)}; stored-only {sorted(vr - vb)}'})
            if os.path.exists(os.path.join(pb, 'VALIDATED')) and os.path.exists(os.path.join(pa, 'VALIDATED')):
                gated = sum(1 for r in records if r.get('grounded_upstream_branches'))
                ident = (_claims_equal(os.path.join(pb, 'claims.json'), os.path.join(pa, 'claims.json')),
                         _same_file(os.path.join(pb, 'trace.csv'), os.path.join(pa, 'trace.csv')),
                         _same_file(os.path.join(pb, 'activation.csv'), os.path.join(pa, 'activation.csv')))
                checks.append({'check': 'BA vs BRIDGE same seed (identical expected iff no gated objectives)',
                               'case_study': cs, 'budget_multiplier': k, 'rep': rep, 'gated_objectives': gated,
                               'claims_identical': ident[0], 'trace_identical': ident[1],
                               'activation_identical': ident[2],
                               'as_expected': all(ident) if gated == 0 else not ident[2]})
        dmain = os.path.join(OUT, cs, 'dbv', 'b1x', 'rep_00')
        for tag in ('repeat_hashseed0', 'repeat_hashseed1'):
            drep = os.path.join(OUT, cs, 'dbv', 'determinism', tag)
            if os.path.exists(os.path.join(dmain, 'DONE')) and os.path.exists(os.path.join(drep, 'DONE')):
                checks.append({'check': f'DBV determinism ({tag} vs main run)', 'case_study': cs, 'rep': 0,
                               'database_hashes_identical': _same_file(os.path.join(dmain, 'db_hashes.txt'),
                                                                       os.path.join(drep, 'db_hashes.txt')),
                               'plan_identical': _same_file(os.path.join(dmain, 'plan.json'),
                                                            os.path.join(drep, 'plan.json')),
                               'trace_identical': _same_file(os.path.join(dmain, 'trace.csv'),
                                                             os.path.join(drep, 'trace.csv'))})

    def dump(name, rows):
        if rows:
            keys = []
            for r in rows:
                keys += [k for k in r if k not in keys]
            harness._write_csv(os.path.join(OUT, name), keys, rows)
            print(f"wrote {name} ({len(rows)} rows)")
    dump('pilot_runs.csv', runs)
    dump('pilot_per_rule.csv', rule_rows)
    dump('pilot_checks.csv', checks)
    dump('pilot_claimed_progression.csv', curves)
    print(f"\n{'Case':<9}{'Setup':<12}{'k':>3}{'rep':>4}{'verU':>6}{'verA':>6}{'clmU':>6}{'evals':>9}{'%B':>7}{'gen/db':>8}{'s':>8}")
    for r in runs:
        print(f"{r['case_study']:<9}{r['setup']:<12}{r['budget_multiplier']:>3}{r['rep']:>4}{r['verified_union']:>6}{r['verified_archive']:>6}"
              f"{r['claimed_union']:>6}{r['evaluations']:>9}{r['evaluations_pct_of_B']:>7}"
              f"{r['generations_or_databases']:>8}{r['search_seconds']:>8}")
    for c in checks:
        print(c)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('run')
    p.add_argument('--workers', type=int, default=6)
    p.add_argument('--reps', type=int, default=3)
    p.add_argument('--case-studies', nargs='+', default=list(harness.CASE_STUDIES), choices=harness.CASE_STUDIES)
    p.add_argument('--setups', nargs='+', default=list(ALL_SETUPS), choices=ALL_SETUPS)
    p.add_argument('--dbv-max-vectors', default='none',
                   help="per-rule vector cap for DBV; 'none' (default) = exhaustive boundary product")
    p.add_argument('--budgets', nargs='+', type=int, default=list(DEFAULT_BUDGETS),
                   help='budget multipliers k (budget = k*B, seed = 1000*k + rep), e.g. 1 5 10')
    p.add_argument('--validation', choices=['optimized', 'full'], default='optimized',
                   help="'full' = as in thesis30 (also gives RQ3 minimum suite sizes)")
    p.add_argument('--out', default=None, help='output folder (default out/pilot_r1c2)')
    p.add_argument('--dry-run', action='store_true', help='list the jobs, run nothing')
    p.add_argument('--budget-override', type=int, default=None,
                   help='SMOKE TEST ONLY: fixed evaluation budget instead of k*B')
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser('summarize')
    p.add_argument('--out', default=None)
    p.set_defaults(fn=cmd_summarize)
    a = ap.parse_args()
    if a.out:
        _set_out(a.out)
    a.fn(a)


def _maxv(s):
    return None if s.lower() == 'none' else int(s)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '_search':
        d, cs, setup, k, rep, seed, budget = sys.argv[2:9]
        job_search(d, cs, setup, int(k), int(rep), int(seed), int(budget))
    elif len(sys.argv) > 1 and sys.argv[1] == '_validate':
        harness.job_validate(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else 'optimized', False)
    elif len(sys.argv) > 1 and sys.argv[1] == '_dbv':
        job_dbv(sys.argv[2], sys.argv[3], _maxv(sys.argv[4]), validate=True)
    elif len(sys.argv) > 1 and sys.argv[1] == '_dbv_generate_only':
        job_dbv(sys.argv[2], sys.argv[3], _maxv(sys.argv[4]), validate=False)
    else:
        main()
