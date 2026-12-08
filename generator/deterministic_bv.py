"""deterministic_bv.py -- Deterministic Boundary-Value generation (DBV), a
non-evolutionary baseline built for the BRIDGE paper's reviewer response
(R1, concern 2: "a deterministic boundary-value baseline using the same
grounded inputs would also help show when evolutionary search adds value").

What DBV shares with BRIDGE (Phase 1 outputs, unchanged):
  - the compiled, grounded objectives (`compiled_constraints.json`): every
    rule's own condition, its FIRST/UNIQUE hit-policy context (earlier
    rows that must NOT fire), upstream decision conditions inlined by DRD
    chaining (`substituted_decision` / `literal_via_upstream_branch`), and
    the variable-to-schema grounding (`variable_resolution`);
  - the same shared seed individual every algorithm starts from
    (`dynamosa._seed_shared_population`), so seed coverage is shared;
  - the same database-construction moves (`mutation.apply_mutation`, i.e.
    field writes, related-row construction for aggregates/exists/join
    counts, scenario bind parameters) with the same repair-by-construction,
    and the same domain-expert pins (`known_constants.json`) BRIDGE uses;
  - the same independent validator (done by the caller, not here).

What DBV does NOT use: no population, no selection, no crossover, no random
mutation, no random numbers at all, and no fitness values. The fitness
function is never consulted while choosing or applying values; the only
fitness calls DBV ever makes are in `score_databases`, an optional,
after-the-fact instrumentation pass (claimed coverage and an
evaluation-count trace for comparability with BRIDGE) whose result feeds
nothing back into generation.

Strategy (all of it a pure function of the compiled corpus and the seed):

1. Boundary domains, per leaf input of each rule (`_build_leaf_domains`).
   Every atomic comparison in the rule's own condition and in its earlier
   (hit-policy) rows is read statically:
     - `x op c` (ordering, c a constant): {c-d, c, c+d}, d = 1, or 0.01 for
       a non-integer literal -- classic boundary value analysis (on/off
       points);
     - `x = c`, `x != c`, `x in {...}`: the rule set's own literals
       (`mutation.enumerable_domain`) plus one value outside them
       (`mutation._domain_escape_value`) -- equivalence-class partitioning
       (for a derived CASE input, the outside value only when some
       comparison must be avoided, since it accepts only its CASE outputs);
     - `x op y` with both sides grounded inputs: boundaries RELATIVE to the
       other side, {y-d, y, y+d}, resolved when the database is built;
     - `E(x1..xn) op c`, E a derived (substituted) formula: the value of
       each xi that puts E on c-d / c / c+d, found by one linear
       (secant) step through the formula's own arithmetic;
     - boolean inputs (null checks, exists, ...): {True, False};
     - aggregate counts additionally get 0 (the domain's lower bound);
     - a pinned input (known_constants.json) gets only its pinned value.
   Each domain is ORDERED: values that satisfy more of the rule's own
   comparisons come first (then values that falsify more earlier-row
   comparisons), judged statically from the operators and literals -- the
   "in-point" of classic decision-table boundary testing. Index 0 of every
   domain is therefore that input's in-point for this rule.

2. Combinations, per rule (`enumerate_vectors`). The Cartesian product of
   the domains, enumerated in order of increasing deviation from the
   all-in-points vector: level 0 = every input at its in-point; level 1 =
   one input moved to each of its other boundary values (single-fault
   BVA); level 2 = every pair of inputs moved (pairwise multi-fault); and
   so on up to the full product (worst-case BVA). Truncated at
   `max_vectors` per rule; each vector is distinct by construction, so
   nothing is generated twice.

3. Databases (`build_databases`). Database 0 is the unmodified shared seed
   (scored by every algorithm). Database j >= 1 is the seed with every
   rule's own j-th vector applied to that rule's own dedicated rows (the
   same per-objective row ownership BRIDGE individuals use, so rules do
   not overwrite each other's rows); a rule with fewer than j vectors
   leaves its rows at the seed. Number of databases = 1 + the largest
   per-rule vector count.

Usage:
    base, plan = plan_vectors(records, case_study, max_vectors=None)   # exhaustive
    for index, individual in iter_databases(records, base, plan, new_stats()): ...
"""
import copy
import itertools
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from candidate import derive_genome, known_constant  # noqa: E402
from fitness import FitnessEvaluationError, evaluate_expression, evaluations_used  # noqa: E402
from mutation import (_leaf_variables, enumerable_domain, _collect_domain_facts,  # noqa: E402
                      _domain_escape_value, apply_mutation, BOOLEAN_LEAF_KINDS)
from dynamosa import _seed_shared_population, _focal_for_mutate, evaluate_objective  # noqa: E402

DEFAULT_MAX_VECTORS = 64

_ORDER_OPS = ('<', '<=', '>', '>=')
_NEG = {'=': '!=', '!=': '=', '<': '>=', '>=': '<', '<=': '>', '>': '<=', 'in': 'notin', 'notin': 'in'}
_MIRROR = {'<': '>', '>': '<', '<=': '>=', '>=': '<=', '=': '=', '!=': '!='}
_NON_GENE_KINDS = ('literal', 'literal_via_upstream_branch', 'schema_gap', 'code_external',
                   'unresolved', 'chained_decision_output')
_COUNT_KINDS = ('derived_aggregate', 'derived_join_count')
_OWN_WEIGHT, _EARLIER_WEIGHT = 1000, 1


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _holds(x, op, y):
    try:
        if op == '=':
            return x == y
        if op == '!=':
            return x != y
        if not (_is_num(x) and _is_num(y)):
            return False
        return {'<': x < y, '<=': x <= y, '>': x > y, '>=': x >= y}[op]
    except TypeError:
        return False


# ---------------------------------------------------------------------------
# static reading of the condition trees
# ---------------------------------------------------------------------------

def _expr_leaves(expr, resmap):
    """Leaf genes an expression reads, and whether it also needs a dynamic
    scenario value (today()) or something structurally unresolvable."""
    leaves, dynamic = set(), False
    if not isinstance(expr, dict):
        return leaves, dynamic
    kind = expr.get('kind')
    if kind == 'variable':
        node = resmap.get(expr.get('ref'))
        if node is None:
            return leaves, True
        nk = node.get('kind')
        if nk == 'substituted_decision':
            return _expr_leaves(node.get('expression'), node.get('free_variable_resolutions', {}))
        if nk == 'literal_via_upstream_branch':
            return _expr_leaves(node.get('value'), {})
        if nk == 'literal':
            return leaves, False
        if nk in _NON_GENE_KINDS:
            return leaves, True
        return {expr['ref']}, False
    if kind == 'call':
        return leaves, True
    if kind in ('literal', None) and expr.get('op') is None:
        return leaves, False
    for key in ('left', 'right', 'cond', 'then', 'else', 'clause'):
        if key in expr:
            sub, dyn = _expr_leaves(expr[key], resmap)
            leaves |= sub
            dynamic = dynamic or dyn
    return leaves, dynamic


def _direct_leaf(expr, resmap):
    """The leaf gene name if `expr` IS a single leaf (possibly through a
    substituted decision whose formula is just that variable), else None."""
    if not isinstance(expr, dict) or expr.get('kind') != 'variable':
        return None
    node = resmap.get(expr.get('ref'))
    if node is None:
        return None
    nk = node.get('kind')
    if nk == 'substituted_decision':
        return _direct_leaf(node.get('expression'), node.get('free_variable_resolutions', {}))
    if nk in _NON_GENE_KINDS:
        return None
    return expr['ref']


def _atoms(node, negated, own, out):
    """Every atomic comparison under `node`, with the outcome the rule needs
    from it: own-condition atoms must hold (unless under `not`), earlier-row
    atoms must fail (hit-policy suppression)."""
    if not isinstance(node, dict):
        return
    op = node.get('op')
    if op == 'not':
        _atoms(node.get('clause'), not negated, own, out)
        return
    if op in ('and', 'or'):
        for c in node.get('clauses', []):
            _atoms(c, negated, own, out)
        return
    if op in _ORDER_OPS or op in ('=', '!=', 'in'):
        want_true = own != negated
        out.append({'op': op if want_true else _NEG[op], 'node': node, 'own': own})


def _static_value(expr, resmap):
    leaves, dynamic = _expr_leaves(expr, resmap)
    if leaves or dynamic:
        return None, False
    try:
        return evaluate_expression(expr, resmap, {}), True
    except (FitnessEvaluationError, TypeError, ZeroDivisionError, KeyError):
        return None, False


def _delta_for(value):
    if isinstance(value, float) and not float(value).is_integer():
        return 0.01
    return 1


# ---------------------------------------------------------------------------
# 1. boundary domains per leaf
# ---------------------------------------------------------------------------

class _Anchor:
    """One candidate value for one leaf. kind: 'const' (a fixed value),
    'rel' (other-side expression + offset, resolved at build time),
    'solve' (value of this leaf putting a derived formula on target+offset).
    `score` orders the domain (in-points first); `label` is for the plan."""
    __slots__ = ('kind', 'value', 'other', 'offset', 'formula', 'score', 'order', 'label')

    def __init__(self, kind, value=None, other=None, offset=0, formula=None, score=0, order=0, label=''):
        self.kind, self.value, self.other, self.offset, self.formula = kind, value, other, offset, formula
        self.score, self.order, self.label = score, order, label


def _build_leaf_domains(record, seed_genome):
    resmap = record.get('variable_resolution', {})
    leaves = _leaf_variables(record)
    leaf_names = [v for v, _n in leaves]
    atoms = []
    _atoms(record['condition'], False, True, atoms)
    for row in record.get('hit_policy_context', {}).get('earlier_rows', []):
        _atoms(row['condition'], False, False, atoms)

    # per-leaf: static comparison facts (op, constant, weight) for scoring,
    # and dynamic anchors
    static_facts = {v: [] for v in leaf_names}
    dynamic_anchors = {v: [] for v in leaf_names}
    static_points = {v: [] for v in leaf_names}
    for a in atoms:
        node, op = a['node'], a['op']
        weight = _OWN_WEIGHT if a['own'] else _EARLIER_WEIGHT
        if node['op'] == 'in':
            v = _direct_leaf(node.get('left'), resmap)
            if v in static_facts:
                vals = [x['value'] for x in node.get('values', [])
                        if isinstance(x, dict) and x.get('kind') == 'literal']
                static_facts[v].append(('in' if op == 'in' else 'notin', vals, weight))
            continue
        left, right = node.get('left'), node.get('right')
        ll, ldyn = _expr_leaves(left, resmap)
        rl, rdyn = _expr_leaves(right, resmap)
        dl, dr = _direct_leaf(left, resmap), _direct_leaf(right, resmap)
        if ll and not rl:
            target, other, top = left, right, op
        elif rl and not ll:
            target, other, top = right, left, _MIRROR[op]
        elif ll and rl:
            if dr is not None:
                target, other, top = right, left, _MIRROR[op]
            else:
                target, other, top = left, right, op
        else:
            continue
        tleaf = _direct_leaf(target, resmap)
        cval, is_static = _static_value(other, resmap)
        if tleaf is not None and tleaf in static_facts:
            if is_static:
                static_facts[tleaf].append((top, cval, weight))
                if _is_num(cval):
                    d = _delta_for(cval)
                    static_points[tleaf].extend([cval - d, cval, cval + d] if top in _ORDER_OPS
                                                or top in ('=', '!=') else [cval])
            else:
                for off in (-1, 0, 1):
                    sat = _holds(off, top, 0) if top in _ORDER_OPS or top in ('=', '!=') else False
                    dynamic_anchors[tleaf].append(_Anchor(
                        'rel', other=other, offset=off, score=weight * sat,
                        label=f"rel({tleaf} {top} other{off:+d})"))
        else:
            # derived formula on the target side: solve for each leaf in it
            tleaves, _ = _expr_leaves(target, resmap)
            for u in sorted(tleaves):
                if u not in dynamic_anchors:
                    continue
                for off in (-1, 0, 1):
                    sat = _holds(off, top, 0) if top in _ORDER_OPS or top in ('=', '!=') else False
                    dynamic_anchors[u].append(_Anchor(
                        'solve', other=other, offset=off, formula=target, score=weight * sat,
                        label=f"solve({u}: formula {top} other{off:+d})"))

    def score_const(v, x):
        s = 0
        for op, c, w in static_facts[v]:
            if op == 'in':
                s += w * (x in c)
            elif op == 'notin':
                s += w * (x not in c)
            else:
                s += w * _holds(x, op, c)
        return s

    domains = []
    for v, node in leaves:
        kind = node.get('kind')
        current = seed_genome.get(v) if seed_genome else None
        pinned = known_constant(record['case_study'], v)
        anchors = []
        if pinned is not None:
            anchors = [_Anchor('const', value=pinned, score=score_const(v, pinned), label='pinned')]
        else:
            consts = []
            if kind in BOOLEAN_LEAF_KINDS:
                consts = [True, False]
            else:
                dom = enumerable_domain(record, v)
                if dom:
                    consts.extend(dom)
                    hit, avoid = set(), set()
                    _collect_domain_facts(record['condition'], v, False, hit, avoid)
                    for row in record.get('hit_policy_context', {}).get('earlier_rows', []):
                        _collect_domain_facts(row['condition'], v, True, hit, avoid)
                    # one value outside the literal set = the complementary
                    # equivalence class. A derived_case only accepts its own
                    # CASE outputs, so there it is added only when some
                    # comparison must be avoided (mutation.candidate_values'
                    # own rule).
                    if avoid or kind != 'derived_case':
                        consts.append(_domain_escape_value(hit | avoid, current))
                consts.extend(static_points[v])
                if kind in _COUNT_KINDS:
                    consts = [max(0, int(math.ceil(c))) if _is_num(c) else c for c in consts] + [0]
            seen = []
            for c in consts:
                if not any(type(c) is type(s) and c == s for s in seen):
                    seen.append(c)
            anchors = [_Anchor('const', value=c, score=score_const(v, c), label=f'const({c!r})')
                       for c in seen]
            anchors.extend(dynamic_anchors[v])
        for i, a in enumerate(anchors):
            a.order = i
        anchors.sort(key=lambda a: (-a.score, a.order))
        if not anchors:
            anchors = [_Anchor('keep', label='keep(seed value)')]
        domains.append((v, node, anchors))
    return domains


# ---------------------------------------------------------------------------
# 2. combinations: increasing deviation from the in-point vector
# ---------------------------------------------------------------------------

def enumerate_vectors(sizes, max_vectors):
    """Index vectors over domains of the given sizes, level by level (number
    of inputs away from index 0), lexicographic within a level, truncated at
    `max_vectors`. Covers the whole Cartesian product if it fits."""
    n = len(sizes)
    out = []
    for level in range(n + 1):
        for positions in itertools.combinations(range(n), level):
            if any(sizes[p] < 2 for p in positions):
                continue
            for idxs in itertools.product(*[range(1, sizes[p]) for p in positions]):
                vec = [0] * n
                for p, i in zip(positions, idxs):
                    vec[p] = i
                out.append(tuple(vec))
                if len(out) >= max_vectors:
                    return out
    return out


def product_size(sizes):
    return math.prod(sizes) if sizes else 1


# ---------------------------------------------------------------------------
# 3. applying one vector to one rule's own rows
# ---------------------------------------------------------------------------

def _coerce(value, node, current):
    if node.get('kind') in _COUNT_KINDS and _is_num(value):
        return max(0, int(round(value)))
    if _is_num(value) and isinstance(current, int) and not isinstance(current, bool) \
            and float(value).is_integer():
        return int(value)
    if isinstance(value, float):
        return round(value, 6)
    return value


def _resolve(anchor, var, node, genome, resmap):
    if anchor.kind == 'const':
        return anchor.value
    if anchor.kind == 'keep':
        return None
    try:
        other = evaluate_expression(anchor.other, resmap, genome)
    except (FitnessEvaluationError, TypeError, ZeroDivisionError, KeyError):
        return None
    if anchor.kind == 'rel':
        if _is_num(other):
            return other + anchor.offset * _delta_for(other)
        if anchor.offset == 0:
            return other
        return None
    # 'solve': one secant step on the formula through this leaf
    x0 = genome.get(var)
    if not _is_num(x0) or not _is_num(other):
        return None
    target = other + anchor.offset * _delta_for(other)
    try:
        g1 = dict(genome)
        g1[var] = x0 + 1
        e0 = evaluate_expression(anchor.formula, resmap, genome)
        e1 = evaluate_expression(anchor.formula, resmap, g1)
    except (FitnessEvaluationError, TypeError, ZeroDivisionError, KeyError):
        return None
    if not (_is_num(e0) and _is_num(e1)) or e1 == e0:
        return None
    return x0 + (target - e0) / (e1 - e0)


def _apply_vector(record, domains, vector, candidate, focal_maps, scenario_maps, table_cache, stats):
    rid = record['record_id']
    resmap = record.get('variable_resolution', {})
    scenario = scenario_maps.setdefault(rid, {})
    # constants first, values relative to other inputs last (they read the
    # other inputs' already-applied values)
    order = sorted(range(len(domains)), key=lambda i: (domains[i][2][vector[i]].kind != 'const', i))
    # A null check this vector sets to "empty" owns its column: a value input
    # on the same (table, column) must not write a value back into it, or it
    # would undo the null (found in the pilot: OpenMRS Patient State Date
    # Validity Rule_2 needs startDate null; its relative startDate boundary
    # refilled the column after startDateSet=False had emptied it).
    nulled = set()
    for i, (_var, node, anchors) in enumerate(domains):
        anchor = anchors[vector[i]]
        if node.get('kind') == 'null_check' and anchor.kind == 'const' and isinstance(anchor.value, bool):
            wants_set = (not anchor.value) if node.get('negate') else anchor.value
            if not wants_set:
                nulled.add((str(node.get('table')).upper(), str(node.get('column')).upper()))
    for i in order:
        var, node, anchors = domains[i]
        anchor = anchors[vector[i]]
        if anchor.kind == 'keep':
            continue
        if node.get('kind') == 'schema_column' and \
                (str(node.get('table')).upper(), str(node.get('column')).upper()) in nulled:
            stats['skipped_column_nulled_by_vector'] += 1
            continue
        focal = _focal_for_mutate(record, candidate, focal_maps, table_cache)
        try:
            genome = derive_genome(record, candidate, focal, scenario, owner_id=rid)
        except FitnessEvaluationError:
            stats['skipped_not_derivable'] += 1
            continue
        if var not in genome:
            stats['skipped_not_derivable'] += 1
            continue
        current = genome.get(var)
        value = _resolve(anchor, var, node, genome, resmap)
        if value is None:
            stats['skipped_unresolved'] += 1
            continue
        value = _coerce(value, node, current)
        if type(value) is type(current) and value == current:
            stats['already_at_value'] += 1
            continue
        try:
            apply_mutation(record, candidate, focal_maps[rid], scenario, var, node, value, current,
                           owner_id=rid)
            stats['applied'] += 1
        except FitnessEvaluationError:
            stats['skipped_not_applicable'] += 1


# ---------------------------------------------------------------------------
# public entry points
# ---------------------------------------------------------------------------

def plan_vectors(records, case_study, max_vectors=DEFAULT_MAX_VECTORS, base=None):
    """Per record: its ordered boundary domains and its enumerated vectors.
    Pure function of the corpus and the seed. `max_vectors=None` enumerates
    each record's full boundary product (exhaustive DBV)."""
    if base is None:
        base = _seed_shared_population(records, case_study, 1)[0]
    seed_c, seed_fm, seed_sm = copy.deepcopy(base)
    table_cache = {}
    plan = {}
    for r in records:
        rid = r['record_id']
        focal = _focal_for_mutate(r, seed_c, seed_fm, table_cache)
        try:
            genome = derive_genome(r, seed_c, focal, seed_sm.get(rid, {}), owner_id=rid)
        except FitnessEvaluationError:
            genome = None
        domains = _build_leaf_domains(r, genome)
        sizes = [len(a) for _v, _n, a in domains]
        prod = product_size(sizes)
        plan[rid] = {'domains': domains, 'sizes': sizes, 'product': prod,
                     'vectors': enumerate_vectors(sizes, prod if max_vectors is None else max_vectors)}
    return base, plan


def new_stats():
    return {'applied': 0, 'already_at_value': 0, 'skipped_not_derivable': 0,
            'skipped_unresolved': 0, 'skipped_not_applicable': 0, 'skipped_column_nulled_by_vector': 0}


def iter_databases(records, base, plan, stats):
    """Yields (index, individual) lazily -- index 0 is the shared seed,
    index j >= 1 applies every record's (j-1)-th vector (its j-th test
    vector, counting from 1). Each individual is `(candidate, focal_maps,
    scenario_maps)`, exactly the shape BRIDGE individuals have, so the same
    validation pipeline reads it. Lazy so that thousands of databases never
    sit in memory at once."""
    rounds = max((len(p['vectors']) for p in plan.values()), default=0)
    table_cache = {}
    yield 0, copy.deepcopy(base)
    for j in range(rounds):
        candidate, focal_maps, scenario_maps = copy.deepcopy(base)
        for r in records:
            p = plan[r['record_id']]
            if j < len(p['vectors']):
                _apply_vector(r, p['domains'], p['vectors'][j], candidate, focal_maps,
                              scenario_maps, table_cache, stats)
        yield j + 1, (candidate, focal_maps, scenario_maps)


def build_databases(records, case_study, max_vectors=DEFAULT_MAX_VECTORS):
    """-> (databases, plan, stats), all databases in a list (small runs and
    tests only; experiments use `iter_databases`)."""
    base, plan = plan_vectors(records, case_study, max_vectors)
    stats = new_stats()
    databases = [ind for _j, ind in iter_databases(records, base, plan, stats)]
    return databases, plan, stats


def score_databases(records, databases, trace=None):
    """INSTRUMENTATION ONLY -- never feeds back into generation. Scores every
    database against every record with the unchanged fitness function, so
    DBV reports claimed coverage and an evaluation-count trace in the same
    units as BRIDGE. Returns {record_id: (best_fitness, first_db_index_at_0)}."""
    table_cache = {}
    best = {r['record_id']: (float('inf'), None) for r in records}
    for idx, (c, fm, sm) in enumerate(databases):
        for r in records:
            rid = r['record_id']
            f = evaluate_objective(r, c, fm, sm, table_cache)
            if f < best[rid][0]:
                best[rid] = (f, idx if f == 0.0 else None)
                if f == 0.0 and trace is not None:
                    trace.append((evaluations_used(), rid))
    return best


def describe_plan(plan):
    """JSON-friendly view of the plan (domains as labels, vectors as index tuples)."""
    out = {}
    for rid, p in plan.items():
        out[rid] = {
            'inputs': [{'variable': v, 'kind': n.get('kind'),
                        'domain': [a.label for a in anchors],
                        'domain_scores': [a.score for a in anchors]}
                       for v, n, anchors in p['domains']],
            'domain_sizes': p['sizes'], 'full_product': p['product'],
            'vectors_enumerated': len(p['vectors']),
            'exhaustive': len(p['vectors']) >= p['product'],
            'vectors': [list(v) for v in p['vectors']],
        }
    return out


if __name__ == '__main__':
    import json
    import time
    compiled = json.load(open(os.path.join(HERE, 'compiled_constraints.json'), encoding='utf-8'))
    for cs in ('jBilling', 'Spree', 'OpenMRS', 'FLEX2'):
        records = [r for r in compiled if r['case_study'] == cs]
        t0 = time.time()
        _base, plan = plan_vectors(records, cs, max_vectors=1)
        prods = sorted(p['product'] for p in plan.values())
        print(f"{cs}: {len(records)} records; boundary-product sizes min {prods[0]} median "
              f"{prods[len(prods) // 2]} max {prods[-1]}; total {sum(prods)} ({time.time() - t0:.1f}s)")
        # enumeration sanity: exhaustive order covers the product exactly once
        sizes = max((p['sizes'] for p in plan.values()), key=product_size)
        vecs = enumerate_vectors(sizes, product_size(sizes))
        assert len(vecs) == len(set(vecs)) == product_size(sizes), (cs, sizes)
        assert vecs[0] == tuple([0] * len(sizes))
    print("enumeration self-checks passed")
