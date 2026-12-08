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
