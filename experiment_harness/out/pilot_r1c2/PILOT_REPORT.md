# Pilot report: BRIDGE-All (BA) and Deterministic Boundary Values (DBV)

Reviewer 1, concern 2: isolate the contribution of the evolutionary search.
Pilot run 2026-12-05, base budget 1B, all four case studies. BRIDGE and BA: seeds 1000, 1001, 1002 (reps 0–2 of the
stored thesis30 runs). DBV: one exhaustive, deterministic run. All coverage is in-scope rules verified by the
independent validator (`validation_oracle`), using the same disclosed `not_persisted` override files as the paper runs.
Nothing in the existing BRIDGE, GM, GS or SR code, rules, mappings or results was changed (`git status` shows only new
files).

**Update 2026-12-08: DBV rerun after the null-check fix.** The flaw found in the pilot (§6, OpenMRS Patient State Date
Validity Rule_2) was fixed in `generator/deterministic_bv.py`, and DBV was rerun on all four case studies, including
the determinism repeats. All DBV numbers below are post-fix. The pre-fix outputs are kept in `<CaseStudy>/dbv_prefix/`
and the pre-fix summaries in `pilot_*_prefix.csv`. Effect: OpenMRS 52 → 53 verified (Rule_2 now verified). Nothing else
changed. FLEX2's 1,801 databases are byte-identical before and after (its rules have no null-check inputs). On jBilling,
OpenMRS and Spree the database contents changed, but their verified rules did not, except the OpenMRS rule above.

## 1. Implementation changes

| File | Status | What |
|---|---|---|
| `generator/bridge_all.py` | new | `run_bridge_all` = `dynamosa.run_dynamosa(..., dynamic_gating=False)`. No BRIDGE code copied or changed. |
| `generator/deterministic_bv.py` | new | DBV: boundary domains, deviation-ordered enumeration, database construction, instrumentation-only scoring. |
| `experiment_harness/pilot_r1c2.py` | new | Pilot runner. Calls `harness.job_search`, `harness.job_validate` and the validator's own materialization helpers; adds the BA dispatch, a per-generation active-set log, the streaming DBV job, the determinism repeats, and the checks. |
| `experiment_harness/out/pilot_r1c2/` | new | All pilot outputs (separate from `thesis*` results). |

Commands (repo root):

```powershell
& ".venv/Scripts/python.exe" experiment_harness/pilot_r1c2.py run --workers 6
& ".venv/Scripts/python.exe" experiment_harness/pilot_r1c2.py summarize
```

## 2. How each technique works

### BRIDGE-All (BA)
BRIDGE already had a `dynamic_gating` switch in `run_dynamosa`. It is read in exactly one place
(`generator/dynamosa.py:1411`):

```python
active = records if not dynamic_gating else [r for r in records if is_active(r, covered_keys)]
```

BA sets it to `False`: every retained objective is active from generation 1 instead of waiting until every upstream
branch in its `grounded_upstream_branches` has been covered. Phase 1, the seed population, the fitness function
(grounded conditions, inlined upstream decision conditions, hit-policy suppression terms), crossover, mutation (AVM
value search, kicks, local bursts), repair, the archive, NSGA-II sorting and crowding, the budget and the stop rule are
the same code. Covered objectives stay active in BRIDGE (they are never removed), and the same is true in BA.

Two quantities are computed from the active set by unchanged rules, so they differ under BA. They are the mechanism
being ablated, not extra changes:
- which objectives NSGA-II ranks on and mutation targets are drawn from;
- `k`, the number of objectives mutated per child, = ceil(|active| / 60). On FLEX2: BRIDGE starts at 48 active, k = 1,
  and reaches all 77 (k = 2) at generation 6–10. BA has 77 active and k = 2 from generation 1.

A larger active set also costs more evaluations per generation (ranking scores every active objective), so at the
same budget BA completes 38 generations against BRIDGE's 39–40 on FLEX2.

### Deterministic Boundary Values (DBV)
Uses the same Phase 1 outputs (compiled objectives, grounding, hit-policy context, inlined upstream decisions), the
same shared seed, the same database-construction moves and repair (`mutation.apply_mutation`) and the same
domain-expert pin (`known_constants.json`) as BRIDGE. No population, selection, crossover, random numbers or fitness
values. The fitness function is called only in an after-the-fact instrumentation pass (claimed coverage, effort in
BRIDGE's units); nothing reads its result back.

1. **Boundary domains, per input of each rule**, read statically from the rule's own condition and its earlier
   (hit-policy) rows:
   - `x op c` (ordering): {c−d, c, c+d}, d = 1, or 0.01 for a non-integer literal;
   - `x = c`, `x != c`, `x in {…}`: the rule set's literals plus one value outside them (equivalence classes);
   - `x op y` between two grounded inputs: {y−d, y, y+d}, resolved when the database is built;
   - `E(x₁…xₙ) op c`, E a derived (substituted) formula: the xᵢ putting E on c−d / c / c+d, by one linear step
     through the formula's arithmetic;
   - boolean inputs (null checks, exists): {True, False}; aggregate counts also get 0; a pinned input gets its pin.

   Each domain is ordered with the values that satisfy the most of the rule's own comparisons first (then those that
   falsify the most earlier-row comparisons). Index 0 is the input's in-point for that rule.
2. **Combinations**: the Cartesian product of the domains, enumerated in order of increasing deviation from the
   all-in-points vector: level 0 = all in-points, level 1 = one input moved to each other boundary (single-fault BVA),
   level 2 = every pair moved, …, up to the full product (worst-case BVA). Each vector is distinct by construction.
   The pilot ran **exhaustively**: every rule's full product (cap available via `--dbv-max-vectors`).
3. **Databases**: database 0 is the shared seed. Database j applies every rule's j-th vector to that rule's own
   dedicated rows (the same per-objective row ownership BRIDGE individuals use); rules with fewer vectors stay at the
   seed. Number of databases = 1 + the largest per-rule product. Databases are built, validated and discarded one at
   a time; every one is validated.

Decision dependencies need no special handling: upstream conditions are already inlined into each compiled condition,
so their inputs are enumerated like any other. Related rows and aggregates are built by the same row-construction moves
BRIDGE uses.

**Fair effort comparison.** BRIDGE's unit is one fitness evaluation (one objective scored on one candidate). DBV
reports, in the same unit, databases × objectives (what scoring every database against every objective costs, which is
what BRIDGE's archive update does), plus test vectors generated, databases validated and wall-clock time. For a fair
formal comparison I recommend reporting DBV at its natural stopping point (exhaustive enumeration) together with its
effort as a fraction of B, rather than forcing it to spend B.

## 3. Checks

| Check | Result |
|---|---|
| Pilot BRIDGE reproduces the stored thesis30 runs (claims, coverage trace, evaluations, generations, verified rules), 12 runs | **All identical** |
| BA = BRIDGE from the same seed where no objective is gated (jBilling, Spree, OpenMRS have 0 gated objectives), 9 runs | **All identical** (claims, trace, active-set log) |
| BA ≠ BRIDGE on FLEX2 (34/77 gated objectives), 3 runs | Activation differs from generation 1, as intended |
| Static: `dynamic_gating` read anywhere else on BRIDGE's path | No (passed through, read once at `dynamosa.py:1411`) |
| DBV repeat, same hash seed (PYTHONHASHSEED=0, the protocol) | **Byte-identical** databases, plan, trace (all 4 case studies) |
| DBV repeat, different hash seed (1) | Plan and trace identical. Databases identical on jBilling/Spree/OpenMRS. On FLEX2 the pickle bytes differ, but the content (tables, rows, row order, values) is identical: only the key order inside row dicts changes. Already present in database 0, the shared seed built by BRIDGE's existing `_seed_shared_population`, so it is not DBV behaviour. |
| Budget | BRIDGE and BA used exactly B in every run |
| Database construction and validation | 0 validation errors in all 34 jobs, and in the 12 post-fix DBV jobs |

## 4. Preliminary verified coverage (in-scope rules; BRIDGE/BA = union of archive and final population)

| Case study (in-scope rules) | BRIDGE, 3 seeds | BA, 3 seeds | DBV |
|---|---|---|---|
| C01 FLEX2 (50) | 49 / 49 / 49 | 49 / 49 / 49 | 47 |
| C02 jBilling (20) | 18 / 18 / 18 | 18 / 18 / 18 | 18 |
| C03 OpenMRS (55) | 53 / 53 / 53 | 53 / 53 / 53 | 53 |
| C04 Spree (21) | 21 / 21 / 21 | 21 / 21 / 21 | 21 |

Archive-only coverage is the same, except Spree seed 1002 (archive 20, union 21) for both BRIDGE and BA.

## 5. Coverage progression and computational effort

Claimed in-scope rules by fraction of B (BRIDGE/BA: three seeds; DBV: evaluation-equivalents):

| Case study | Setup | 1% B | 5% B | ~10% B | 25% B | 50% B | 100% B |
|---|---|---|---|---|---|---|---|
| FLEX2 | BRIDGE | 13 / 11 / 10 | 35 / 32 / 37 | 45 / 46 / 42 | 49 / 48 / 49 | 49 | 49 |
| FLEX2 | BA | 8 / 8 / 8 | 37 / 33 / 36 | 45 / 38 / 44 | 49 | 49 | 49 |
| FLEX2 | DBV | 47 | 47 | 47 | 47 | 47 | 47 |
| jBilling | BRIDGE = BA | 9 | 16 | 18 | 18 | 19 | 19 |
| jBilling | DBV | 18 | 18 | 18 | 18 | 18 | 18 |
| OpenMRS | BRIDGE = BA | 17 | 35 | 44 | 51 | 53 | 53 |
| OpenMRS | DBV | 52 | 52 | 52 | 52 | 52 | 52 |
| Spree | BRIDGE = BA | 6 | 18 | 20 | 21 | 21 | 21 |
| Spree | DBV | 21 | 21 | 21 | 21 | 21 | 21 |

(BRIDGE = BA rows show seed 1000; the other seeds are in `pilot_claimed_progression.csv`.)

Effort:

| Case study | BRIDGE / BA | DBV: test vectors | DBV: databases | DBV: evaluation-equivalents (% of B) | DBV: last new verified rule at database | DBV time (generate / validate) |
|---|---|---|---|---|---|---|
| FLEX2 | B = 301,532; 38–40 gens; ~6.4 min search | 28,893 | 1,801 | 138,677 (46%) | 23 (≈0.6% of B) | 3.3 min / 46.4 min |
| jBilling | B = 78,970; 39–40 gens; ~13 s | 122 | 33 | 660 (0.8%) | 1 | <1 s / 6 s |
| OpenMRS | B = 207,920; 39–40 gens; ~40 s | 603 | 82 | 4,510 (2.2%) | 1 | <1 s / 62 s |
| Spree | B = 86,297; 39–40 gens; ~16 s | 131 | 19 | 418 (0.5%) | 1 | <1 s / 2 s |

DBV's first-fit suite is 2 databases (jBilling, Spree, OpenMRS) and 5 (FLEX2). Its cost is dominated by validation,
not generation.

## 6. Rules reached by one technique but not another

| Case study | Rule | BRIDGE | BA | DBV | Note |
|---|---|---|---|---|---|
| FLEX2 | Attendance Eligibility For Final Exam :: Rule_1 | 3/3 | 3/3 | 0/1 | DBV never claims it. Cause confirmed: DBV pins lectures held = 30, computes 24 attended lectures for 80%, but building the 24 attendance rows also adds lecture rows (held becomes 54, attendance 44%). A one-pass generator cannot see this coupling; BRIDGE corrects it through fitness feedback. |
| FLEX2 | Course Replacement Eligibility :: Rule_3 | 3/3 | 3/3 | 0/1 | DBV never claims it. Needs `creditsEarned < degreeTotalCredits` (an aggregate SUM). BRIDGE's solution drives `creditsEarned` to −2 with the total at 0. DBV holds `creditsEarned` at the seed value and sets the SUM relative to it. Cause not yet confirmed; likely the same kind of coupled related-row construction. |
| OpenMRS | Patient State Date Validity :: Rule_2 | 3/3 | 3/3 | 1/1 (pre-fix 0/1) | **Was a DBV implementation flaw, now fixed**: the rule needs `startDate` null. DBV set the null check to False, then wrote a relative boundary value into `startDate` (same column), undoing it. Fix: skip a column value when its own null check asks for an empty value in the same vector. After the rerun DBV verifies it. Only null-check inputs are affected, and FLEX2 has none. |
| FLEX2 | Summer Semester Registration :: Rule_2 | 0/3 | 0/3 | 0/1 | Unreachable for all (raw-SQL input; known threat in EXPERIMENT_DESIGN.md §9) |
| jBilling | Ageing Step Config Validation :: Rule_2, Rule_5 | 0/3 | 0/3 | 0/1 | Unreached by all |
| OpenMRS | Identifier Format Validity :: Rule_1; Identifier Uniqueness Check :: Rule_2 | 0/3 | 0/3 | 0/1 | Unreached by all |

No rule is reached by DBV but not by BRIDGE. BA and BRIDGE reach exactly the same rules on every seed.

## 7. Issues and unexpected behaviour
1. **BA is only a real ablation on FLEX2.** jBilling, OpenMRS and Spree have no dependency-gated objectives, so BA is
   provably identical to BRIDGE there. Their formal BA runs would only repeat BRIDGE's numbers.
2. **On FLEX2, gating gives a small early-speed advantage and no final-coverage advantage at 1B**: both reach 49/50 on
   every seed. BA claims fewer rules at 1% B (8 vs 10–13), and with all 77 objectives active it gets fewer generations
   per budget. The difference is small with n = 3.
3. **DBV is a strong baseline.** With exhaustive grounded boundary values it matches BRIDGE on jBilling, OpenMRS and
   Spree (after the null-check fix), and is two rules short on FLEX2 (coupled related rows/aggregates), at well under B.
   Almost all of its coverage comes from the first two databases (seed + all-in-points vectors).
4. **The DBV null-check flaw** (OpenMRS Rule_2, above) is fixed and rerun; DBV now verifies that rule.
5. **Hash-seed sensitivity of row key order** in the existing seed construction (§3). It is harmless for coverage, but
   determinism should be stated as "under the fixed protocol (PYTHONHASHSEED=0)".
6. Several in-scope rules are unreachable by every technique (§6), which caps the maximum for all alike.

## 8. Recommendations for the formal evaluation
1. ~~Fix the DBV null-check coupling, re-check OpenMRS Rule_2, then freeze DBV.~~ Done 2026-12-08 (OpenMRS 53/55).
   DBV is now frozen.
2. **Run BA only where it can differ**: FLEX2, 30 seeds, 1B (and 5B/10B if the budget RQ needs it). Report for the
   other three that BA is identical by construction (no gated objectives), backed by the identity check above.
3. **Run DBV once per case study** (it is deterministic), exhaustively, and report its effort in evaluation-equivalents,
   databases validated and wall-clock time beside BRIDGE's B. Report its coverage-by-database curve as well.
4. **Compare at the rule level**, not only by totals: report the rules only BRIDGE reaches (here FLEX2 Attendance
   Rule_1 and Course Replacement Rule_3) and explain why. The concrete coupled-aggregate case is direct evidence of
   when search adds value.
5. **Add early-budget checkpoints** (1%, 5%, 10% of B) or AUC for BRIDGE vs BA. At 1B the final coverage is the same,
   so any benefit of dependency-aware activation shows in speed, not in the endpoint.
6. **Keep the pilot's checks in the formal run**: reproduction of BRIDGE against the stored runs, BA = BRIDGE where
   nothing is gated, DBV hash repeat.

## 9. DBV in Table 4 terms (post-fix)

DBV is deterministic and stops well under B (at most 46% of B, on FLEX2), so 5B and 10B give exactly the same result
as 1B, and 30 runs would repeat one result 30 times. It enters Table 4 as one value per case study, the same in the
1B, 5B and 10B columns.

| Case study | In-scope rules | DBV verified | DBV % |
|---|---|---|---|
| C01 FLEX2 | 50 | 47 | 94.00 |
| C02 jBilling | 20 | 18 | 90.00 |
| C03 OpenMRS | 55 | 53 | 96.36 |
| C04 Spree | 21 | 21 | 100.00 |
| **Aggregated (pooled)** | 146 | 139 | **95.21** (pre-fix 94.52) |
| **Non-trivial rules** (thesis30 definition, 15 rules) | 15 | 14 | **93.33** (unchanged) |

- The one non-trivial rule DBV misses is FLEX2 Attendance Eligibility Rule_1, the coupling case in §6.
- FLEX2 Course Replacement Eligibility Rule_3 counts as *trivial* under the thesis30 definition: every BRIDGE, GM and
  GS run verifies it. DBV is the only technique that misses it, so it lowers DBV's aggregate but not its non-trivial
  score.
- If DBV is added as a technique, the trivial / non-trivial split can be recomputed over all techniques. Rule_3 would
  then become non-trivial (16 rules), giving DBV 14/16 = 87.50%. This is a reporting choice for the paper.

## Files
- `pilot_runs.csv`: one row per run (coverage, evaluations, generations/databases, time, active-set sizes).
- `pilot_per_rule.csv`: per rule, verified in x of n runs per setup.
- `pilot_checks.csv`: every check above.
- `pilot_claimed_progression.csv`: claimed coverage at fractions of B.
- `<CaseStudy>/<setup>/b1x/rep_NN/`: per-run outputs (harness format; BRIDGE/BA also `activation.csv`; DBV also
  `plan.json`, `progression.csv`, `db_hashes.txt`, `suite.pkl`).
- `<CaseStudy>/dbv/determinism/`: the two DBV repeat runs.
- `<CaseStudy>/dbv_prefix/` and `pilot_*_prefix.csv`: DBV outputs and summaries from before the null-check fix.
