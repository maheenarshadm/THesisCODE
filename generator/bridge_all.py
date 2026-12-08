"""bridge_all.py -- BRIDGE with All objectives active (BA), the ablation for
the BRIDGE paper's reviewer response (R1, concern 2: "keep the fitness
function and search operators fixed and activate all objectives from the
start").

BA is BRIDGE (`dynamosa.run_dynamosa`) called with `dynamic_gating=False`,
nothing else. That switch already exists in run_dynamosa and is read in
exactly one place (`_dynamosa_generations`):

    active = records if not dynamic_gating else [r for r in records if is_active(r, covered_keys)]

so every retained objective is eligible from generation 1 instead of only
once every upstream branch named in its `grounded_upstream_branches` has
been covered. Everything else is the same code path, byte for byte:
Phase 1 outputs, the seed population, fitness (`branch_fitness`, including
the grounded rule conditions, the inlined upstream decision conditions and
the hit-policy suppression terms -- none of these are touched by gating),
crossover, mutation (AVM value search, kicks, local bursts), schema
repair, the archive (strict-improvement, every record from the start),
NSGA-II sorting and crowding, the evaluation budget and the stop rule.

Already-covered objectives: BRIDGE never removes a covered objective from
the active set (it stays active and keeps its archive entry); BA does the
same, since the gating switch is the only change.

Two quantities are computed FROM the active set by unchanged rules and
therefore take different values under BA -- these are the mechanism being
ablated, not extra changes:
  - which objectives the non-dominated sorting ranks on
    (`fitness_vectors` over `active`), and which objectives mutation picks
    from (`rng.sample(active, k)`);
  - k, the number of objectives each child mutates
    (`_mutations_per_child('auto')` = ceil(|active| / (2 * population))).
A larger active set also costs more fitness evaluations per generation
(ranking evaluates every active objective), so under the same evaluation
budget BA completes fewer generations.

In the corpus only FLEX2 has dependency-gated objectives (34 of 77); for
jBilling, OpenMRS and Spree `is_active` is always true, so BA and BRIDGE
must produce identical runs from the same seed (used as an isolation check
in experiment_harness/pilot_r1c2.py).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from dynamosa import run_dynamosa  # noqa: E402


def run_bridge_all(records, case_study, **kwargs):
    """Same signature and return value as `dynamosa.run_dynamosa`;
    `dynamic_gating` is forced to False."""
    if kwargs.get('dynamic_gating', False):
        raise ValueError('run_bridge_all always runs with dynamic_gating=False')
    kwargs['dynamic_gating'] = False
    return run_dynamosa(records, case_study, **kwargs)
