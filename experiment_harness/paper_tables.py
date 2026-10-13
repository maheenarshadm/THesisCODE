"""experiment_harness/paper_tables.py -- every number and LaTeX table of the
paper's Results section, computed from the real run files (no simulation).

Techniques: BRIDGE (dynamosa), GM (random_walk), GS (random_sample) from a
harness output folder, SR (schema_random) from schema_random output folders.
Any value that is not yet based on the full number of runs (--target-runs,
default 30) is wrapped in \\prov{...}, so provisional values are visible in the
PDF and can be replaced by rerunning this script once all runs are done.
With --final the runs are taken as complete: such values are marked with a
dagger instead, and the footnotes state how many runs they are based on.

Usage:
  paper_tables.py --name thesis30_prov --extra thesis_schemarandom__from_rep10
  paper_tables.py --name thesis30 --extra <all SR folders> --final
Writes experiment_harness/out/<name>/paper/: results.json, tab_*.tex, fig_coverage.tex
"""
import argparse
import csv
import glob
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stats as S                  # noqa: E402
import parametric_stats as P       # noqa: E402

OUT = os.path.join(HERE, 'out')
CS = ('FLEX2', 'jBilling', 'OpenMRS', 'Spree')           # paper order C01..C04
CID = {'FLEX2': 'C01', 'jBilling': 'C02', 'OpenMRS': 'C03', 'Spree': 'C04'}
TECH = ('dynamosa', 'random_walk', 'random_sample', 'schema_random')
NAME = {'dynamosa': 'BRIDGE', 'random_walk': 'GM', 'random_sample': 'GS', 'schema_random': 'SR'}
K = (1, 5, 10)
SHORT = {  # decision names shortened for the per-rule table
    'Decision_': '', 'Selection': 'Sel.', 'Classification': 'Class.', 'Eligibility': 'Elig.',
}


def read_csv(p):
    with open(p, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def load(name, extras):
    """runs[(cs, tech, k)] = {rep: {'verified': set, 'in_scope': set,
    'suite': {variant: int}, 'verified_v': {variant: set}, 'trace': [(ev, rule)]}}"""
    runs = {}
    base = os.path.join(OUT, name)
    for cs in CS:
        for tech in TECH[:3]:
            for k in K:
                for d in sorted(glob.glob(os.path.join(base, cs, tech, f'b{k}x', 'rep_*'))):
                    if not os.path.exists(os.path.join(d, 'VALIDATED')):
                        continue
                    pr = read_csv(os.path.join(d, 'per_rule.csv'))
                    meta = json.load(open(os.path.join(d, 'meta.json'), encoding='utf-8'))
                    ins = {p['rule_id'] for p in pr if p['in_scope'] == 'True'}
                    vv = {v: {p['rule_id'] for p in pr if p['in_scope'] == 'True' and p[f'verified_{v}'] == 'True'}
                          for v in ('archive', 'final', 'union') if pr[0][f'verified_{v}'] != ''}
                    rule_of = {r['record_id']: r['rule_id'] for r in read_csv(os.path.join(d, 'per_record.csv'))}
                    tr = [(int(t['evaluations']), rule_of.get(t['record_id'])) for t in read_csv(os.path.join(d, 'trace.csv'))]
                    suite = {v: s['min'] for v, s in (meta.get('suite_size') or {}).items() if 'min' in s}
                    runs.setdefault((cs, tech, k), {})[int(d[-2:])] = {
                        'verified': vv['union'], 'verified_v': vv, 'in_scope': ins, 'suite': suite, 'trace': tr,
                        'pool': _pool(d)}
    for extra in extras:
        for cs in CS:
            for k in K:
                for d in sorted(glob.glob(os.path.join(OUT, extra, cs, 'schema_random', f'b{k}x', 'rep_*'))):
                    if not os.path.exists(os.path.join(d, 'VALIDATED')):
                        continue
                    pr = read_csv(os.path.join(d, 'per_rule.csv'))
                    meta = json.load(open(os.path.join(d, 'meta.json'), encoding='utf-8'))
                    ins = {p['rule_id'] for p in pr if p['in_scope'] == 'True'}
                    ver = {p['rule_id'] for p in pr if p['in_scope'] == 'True' and p['verified_union'] == 'True'}
                    tr = [(int(t['evaluations']), t['rule_id']) for t in read_csv(os.path.join(d, 'trace.csv'))]
                    runs.setdefault((cs, 'schema_random', k), {})[int(d[-2:])] = {
                        'verified': ver, 'verified_v': {'union': ver}, 'in_scope': ins,
                        'suite': {'union': meta['suite_size']['union']['min']}, 'trace': tr, 'pool': _pool(d)}
    return runs


def _pool(run_dir):
    """The validated databases of a run (its union pool), each as the set of
    rules it verifies, from the run's matrix.csv (full validation)."""
    p = os.path.join(run_dir, 'matrix.csv')
    if not os.path.exists(p):
        return None
    return [set(x for x in r['rules_verified'].split('; ') if x) for r in read_csv(p)]


def same_target_size(target, pool):
    """Minimum number of databases of `pool` that together verify `target`."""
    if not target:
        return 0
    _greedy, minimum, _optimal = S_harness().minimum_cover(target, {i: s & target for i, s in enumerate(pool)})
    return len(minimum)


def S_harness():
    import harness
    return harness


class Fmt:
    def __init__(self, target, final=False):
        self.target = target
        self.final = final

    def cell(self, value, n, nd=2, bold=False, mark=True):
        s = f'{float(value):.{nd}f}' if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)
        if bold:
            s = r'\textbf{' + s + '}'
        if n >= self.target or not mark:
            return s
        return s + r'$^{\dagger}$' if self.final else r'\prov{' + s + '}'


def mean(xs):
    return st.mean(xs) if xs else float('nan')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--extra', nargs='*', default=[])
    ap.add_argument('--target-runs', type=int, default=30)
    ap.add_argument('--alpha', type=float, default=0.05)
    ap.add_argument('--template', help='results text with %%%%table%%%% markers (results_template.tex)')
    ap.add_argument('--out', help='assembled .tex file (with --template)')
    ap.add_argument('--final', action='store_true',
                    help='take the runs as complete: mark values with fewer than --target-runs runs '
                         'with a dagger and state their run counts, instead of \\prov')
    a = ap.parse_args()
    runs = load(a.name, a.extra)
    F = Fmt(a.target_runs, a.final)

    # cells with fewer than --target-runs runs: {(technique, runs): case studies}
    short = {}
    for (cs, tech, _k), rr in runs.items():
        if len(rr) < a.target_runs:
            short.setdefault((NAME[tech], len(rr)), set()).add(cs)

    def note(prov_text):
        """Footnote text for the values with fewer than --target-runs runs."""
        if not a.final:
            return prov_text
        if not short:
            return ''
        parts = [f'{n} runs for {t} in ' + ' and '.join(c for c in CS if c in css)
                 for (t, n), css in sorted(short.items())]
        return r'$^{\dagger}$ Based on ' + ', '.join(parts) + '.'
    outdir = os.path.join(OUT, a.name, 'paper')
    os.makedirs(outdir, exist_ok=True)
    res = {'n_runs': {}, 'verified': {}, 'suite': {}}

    def cellruns(cs, tech, k):
        return runs.get((cs, tech, k), {})

    in_scope = {cs: next(iter(cellruns(cs, 'dynamosa', 1).values()))['in_scope'] for cs in CS}

    # -- trivial / non-trivial / unreached (over BRIDGE, GM, GS, all budgets)
    groups = {}
    for cs in CS:
        allruns = [r for t in TECH[:3] for k in K for r in cellruns(cs, t, k).values()]
        triv = {x for x in in_scope[cs] if all(x in r['verified'] for r in allruns)}
        unr = {x for x in in_scope[cs] if not any(x in r['verified'] for r in allruns)}
        groups[cs] = {'trivial': triv, 'unreached': unr, 'nontrivial': in_scope[cs] - triv - unr}
    res['groups'] = {cs: {g: sorted(v) for g, v in d.items()} for cs, d in groups.items()}

    # -- Table: verified coverage (%), columns grouped by budget
    lines = []
    tot = {(t, k): 0.0 for t in TECH for k in K}
    totn = {(t, k): a.target_runs for t in TECH for k in K}
    nt = {(t, k): 0.0 for t in TECH for k in K}
    for cs in CS:
        row = [f'{CID[cs]} {cs}']
        pct = {}
        for k in K:
            for t in TECH:
                rr = cellruns(cs, t, k)
                v = [len(r['verified']) for r in rr.values()]
                m = mean(v)
                res['verified'][f'{cs}|{NAME[t]}|{k}B'] = {
                    'mean': m, 'pct': 100 * m / len(in_scope[cs]), 'min': min(v) if v else None,
                    'max': max(v) if v else None, 'n': len(v)}
                res['n_runs'][f'{cs}|{NAME[t]}|{k}B'] = len(v)
                tot[(t, k)] += m
                totn[(t, k)] = min(totn[(t, k)], len(v))
                nt[(t, k)] += mean([len(groups[cs]['nontrivial'] & r['verified']) for r in rr.values()])
                pct[(t, k)] = (100 * m / len(in_scope[cs]), len(v))
        for k in K:
            best = max(pct[(t, k)][0] for t in TECH)
            for t in TECH:
                val, n = pct[(t, k)]
                row.append(F.cell(val, n, bold=abs(val - best) < 1e-9))
        lines.append(' & '.join(row) + ' \\\\')
    n_in = sum(len(in_scope[cs]) for cs in CS)
    n_nt = sum(len(groups[cs]['nontrivial']) for cs in CS)
    arow = [r'\textbf{Aggregated}']
    ntrow = [r'\textbf{Non-trivial rules}']
    for k in K:
        best_a = max(100 * tot[(t, k)] / n_in for t in TECH)
        best_n = max(100 * nt[(t, k)] / n_nt for t in TECH) if n_nt else 0.0
        for t in TECH:
            va = 100 * tot[(t, k)] / n_in
            vn = 100 * nt[(t, k)] / n_nt if n_nt else 0.0
            arow.append(F.cell(va, totn[(t, k)], bold=abs(va - best_a) < 1e-9))
            ntrow.append(F.cell(vn, totn[(t, k)], bold=abs(vn - best_n) < 1e-9))
            res['verified'][f'ALL|{NAME[t]}|{k}B'] = {'mean': tot[(t, k)], 'pct': va,
                                                      'nontrivial': nt[(t, k)], 'nontrivial_pct': vn}
    body = ('\n'.join(lines) + '\n\\hline\n' + ' & '.join(arow) + ' \\\\\n\\hline\n'
            + ' & '.join(ntrow) + ' \\\\')
    head = ('\\multirow{2}{*}{\\textbf{Case study}} & '
            + ' & '.join('\\multicolumn{4}{c|}{\\textbf{Budget $' + str(k) + 'B$}}' for k in K) + ' \\\\\n'
            + '\\cline{2-13}\n & ' + ' & '.join([' & '.join(NAME[t] for t in TECH)] * 3) + ' \\\\')
    with open(os.path.join(outdir, 'tab_rq1_coverage.tex'), 'w', encoding='utf-8') as f:
        f.write('\\begin{table*}[t]\n\\centering\n'
                '\\caption{Mean Verified Rule Coverage (\\%) over 30 Runs - RQ1, RQ2}\n'
                '\\label{tab:rq1}\n\\resizebox{\\textwidth}{!}{%\n'
                '\\begin{tabular}{|l|cccc|cccc|cccc|}\n\\hline\n' + head + '\n\\hline\n' + body +
                '\n\\hline\n\\end{tabular}}\n\\\\[2pt]\n\\footnotesize{Aggregated: verified rules of all four '
                'case studies. Non-trivial rules: coverage of the rules that BRIDGE, GM and GS do not all verify '
                'in every run, excluding the rules none of them verifies. Best value per case study and budget '
                'in bold. ' + note('\\prov{Marked} values are based on fewer than ' + str(a.target_runs) +
                                   ' runs.') + '}\n'
                '\\end{table*}\n')

    # -- Table: statistical comparison of verified coverage (normality-first)
    comp = {}
    for cs in CS:
        block = []
        for k in K:
            x = [len(r['verified']) for r in cellruns(cs, 'dynamosa', k).values()]
            for t in TECH[1:]:
                y = [len(r['verified']) for r in cellruns(cs, t, k).values()]
                if len(y) < 2:
                    continue
                c = P.compare_independent(x, y, a.alpha)
                block.append(((cs, t, k, min(len(x), len(y))), c))
        for (key, c), ph in zip(block, S.holm([c['p'] for _, c in block])):
            c['p_holm'] = ph
            comp[key] = c
    lines = []
    for cs in CS:
        row = [f'{CID[cs]} {cs}']
        for k in K:
            for t in TECH[1:]:
                key = next((kk for kk in comp if kk[:3] == (cs, t, k)), None)
                if key is None:
                    row.append('--')
                    continue
                c = comp[key]
                s = f"{c['A12']:.2f}" + ('*' if c['p_holm'] < a.alpha else '')
                row.append(F.cell(s, key[3]))
                res.setdefault('tests_verified', {})[f'{cs}|{NAME[t]}|{k}B'] = {
                    'test': c['test'], 'A12': c['A12'], 'p_holm': c['p_holm']}
        lines.append(' & '.join(row) + r' \\')
    tests_used = sorted({c['test'] for c in comp.values()})
    with open(os.path.join(outdir, 'tab_rq1_stats.tex'), 'w', encoding='utf-8') as f:
        f.write('\\begin{table}[t]\n\\centering\n'
                '\\caption{$\\hat{A}_{12}$ of BRIDGE Against Each Baseline on Verified Coverage - RQ1, RQ2}\n'
                '\\label{tab:rq1stats}\n\\resizebox{\\columnwidth}{!}{%\n'
                '\\begin{tabular}{|l|c|c|c|c|c|c|c|c|c|}\n\\hline\n'
                '\\multirow{2}{*}{\\textbf{Case study}} & '
                + ' & '.join('\\multicolumn{3}{c|}{\\textbf{Budget $' + str(k) + 'B$}}' for k in K) + ' \\\\\n'
                '\\cline{2-10}\n & ' + ' & '.join(['vs.\\ GM & vs.\\ GS & vs.\\ SR'] * 3) + ' \\\\\n\\hline\n'
                + '\n'.join(lines) + '\n\\hline\n\\end{tabular}}\n\\\\[2pt]\n'
                '\\footnotesize{* Significant after Holm correction ($p < 0.05$). Test used: '
                + ', '.join(tests_used) + ', chosen by the Shapiro-Wilk test (Section~\\ref{sec:metrics}). '
                + note('') + '}\n'
                '\\end{table}\n')

    # -- Table: non-trivial rules, runs verifying
    lines = []
    for cs in CS:
        for rule in sorted(groups[cs]['nontrivial']) + sorted(groups[cs]['unreached']):
            dec, _, num = rule.replace('Decision_', '').rpartition('_')
            dec = dec.rsplit('_', 1)[0] if dec.lower().endswith('_rule') else dec
            words = __import__('re').sub(r'(?<!^)(?=[A-Z])', ' ', dec)
            for x, y in SHORT.items():
                words = words.replace(x, y)
            nm = f'{words}, R{num}'
            row = [CID[cs], nm + (' $^{u}$' if rule in groups[cs]['unreached'] else '')]
            for k in (1, 10):
                for t in TECH:
                    rr = cellruns(cs, t, k)
                    c = sum(rule in r['verified'] for r in rr.values())
                    row.append(F.cell(f'{c}/{len(rr)}' if len(rr) != a.target_runs else str(c), len(rr),
                                      mark=not a.final))
            lines.append(' & '.join(row) + r' \\')
        lines.append(r'\hline')
    with open(os.path.join(outdir, 'tab_rq1_rules.tex'), 'w', encoding='utf-8') as f:
        f.write('\\begin{table*}[t]\n\\centering\n'
                '\\caption{Non-Trivial and Unreached Business Rules (Runs Out of 30 That Verify the Rule) - RQ1}\n'
                '\\label{tab:rq1rules}\n\\resizebox{0.9\\textwidth}{!}{%\n'
                '\\begin{tabular}{|l|l|c|c|c|c|c|c|c|c|}\n\\hline\n'
                '\\multirow{2}{*}{\\textbf{CS}} & \\multirow{2}{*}{\\textbf{Decision, rule}} & '
                + ' & '.join('\\multicolumn{4}{c|}{\\textbf{Budget $' + str(k) + 'B$}}' for k in (1, 10)) + ' \\\\\n'
                '\\cline{3-10}\n & & ' + ' & '.join([' & '.join(NAME[t] for t in TECH)] * 2) + ' \\\\\n\\hline\n'
                + '\n'.join(lines) + '\n\\end{tabular}}\n\\\\[2pt]\n'
                '\\footnotesize{$^{u}$ Unreached by BRIDGE, GM and GS. All other in-scope rules are trivial '
                '(verified by BRIDGE, GM and GS in every run). '
                + ('Counts shown as $x/n$ are out of $n$ runs.' if a.final else
                   '\\prov{Marked} counts are out of the runs finished so far.') + '}\n\\end{table*}\n')

    # SR on the groups
    res['sr_groups'] = {}
    for cs in CS:
        for k in (1, 10):
            rr = cellruns(cs, 'schema_random', k).values()
            if rr:
                res['sr_groups'][f'{cs}|{k}B'] = {g: mean([len(groups[cs][g] & r['verified']) for r in rr])
                                                 for g in ('trivial', 'nontrivial', 'unreached')}
    res['sr_beyond_bridge'] = sorted(
        f'{cs}|{x}' for cs in CS for x in in_scope[cs]
        if any(x in r['verified'] for k in K for r in cellruns(cs, 'schema_random', k).values())
        and not any(x in r['verified'] for k in K for r in cellruns(cs, 'dynamosa', k).values()))

    # -- RQ2: budget effect 1B vs 10B (normality-first), per technique
    res['budget_effect'] = {}
    for cs in CS:
        block = []
        for t in TECH:
            x = [len(r['verified']) for r in cellruns(cs, t, 10).values()]
            y = [len(r['verified']) for r in cellruns(cs, t, 1).values()]
            if len(x) < 2 or len(y) < 2:
                continue
            block.append((t, mean(y), mean(x), P.compare_independent(x, y, a.alpha)))
        for (t, m1, m10, c), ph in zip(block, S.holm([c['p'] for *_, c in block])):
            res['budget_effect'][f'{cs}|{NAME[t]}'] = {'mean_1B': m1, 'mean_10B': m10, 'test': c['test'],
                                                       'A12_10B_gt_1B': c['A12'], 'p_holm': ph}

    # -- RQ2: coverage curve over the first B (BRIDGE/GM/GS search-reported, SR validated), 1B runs
    X = [0, 1, 2, 5, 10, 15, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    curves = {}
    for cs in CS:
        n = len(in_scope[cs])
        B = None
        for t in TECH:
            rr = cellruns(cs, t, 1)
            if not rr:
                continue
            if B is None:
                B = json.load(open(glob.glob(os.path.join(OUT, a.name, cs, 'dynamosa', 'b1x', 'rep_*', 'meta.json'))[0],
                                   encoding='utf-8'))['budget_evaluations']
            cs_curves = []
            for r in rr.values():
                seen, pts = set(), []
                for ev, rule in r['trace']:
                    if rule in in_scope[cs] and rule not in seen:
                        seen.add(rule)
                        pts.append((ev, len(seen)))
                cs_curves.append([max([y for e, y in pts if e <= p * B / 100] or [0]) for p in X])
            curves[f'{cs}|{NAME[t]}'] = [100 * mean([c[i] for c in cs_curves]) / n for i in range(len(X))]
    res['curves'] = {'x_percent_of_B': X, **curves}
    style = {'BRIDGE': 'blue', 'GM': 'red, dashed', 'GS': 'black!60, dotted', 'SR': 'orange, dashdotted'}
    fig = ['\\begin{figure}[t]', '\\centering', '\\begin{tikzpicture}', '\\begin{groupplot}[',
           '  group style={group size=2 by 2, horizontal sep=0.9cm, vertical sep=1.3cm},',
           '  width=0.53\\columnwidth, height=3.6cm, xmin=0, xmax=100, ymin=0, ymax=100,',
           '  xtick={0,50,100}, ytick={0,50,100}, tick label style={font=\\scriptsize},',
           '  title style={font=\\footnotesize, yshift=-4pt}, xlabel style={font=\\scriptsize},',
           '  ylabel style={font=\\scriptsize}, every axis plot/.append style={thick, mark=none}]']
    for i, cs in enumerate(CS):
        opts = [f'title={{{CID[cs]} {cs}}}']
        if i % 2 == 0:
            opts.append('ylabel={Coverage (\\%)}')
        if i >= 2:
            opts.append('xlabel={Budget used (\\% of $B$)}')
        if i == 3:
            opts.append('legend style={font=\\scriptsize, at={(1.0,0.03)}, anchor=south east, draw=none, '
                        'fill=white, fill opacity=0.8}')
        fig.append('\\nextgroupplot[' + ', '.join(opts) + ']')
        for t in TECH:
            key = f'{cs}|{NAME[t]}'
            if key in curves:
                pts = ' '.join(f'({x},{y:.1f})' for x, y in zip(X, curves[key]))
                fig.append(f'\\addplot[{style[NAME[t]]}] coordinates {{{pts}}};')
        if i == 3:
            fig.append('\\legend{' + ', '.join(NAME[t] for t in TECH) + '}')
    fig += ['\\end{groupplot}', '\\end{tikzpicture}',
            '\\caption{Mean rule coverage during the base budget $B$ (budget $1B$). BRIDGE, GM and GS: rules '
            'whose objective is fulfilled during the search. SR: rules confirmed by the validator. '
            + ('' if a.final else '\\prov{SR curves are based on the runs finished so far.} ') + '- RQ2}',
            '\\label{fig:coverage}', '\\end{figure}']
    with open(os.path.join(outdir, 'fig_coverage.tex'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(fig) + '\n')

    # -- RQ3 (a): BRIDGE only. Per output (archive, final population, union): the
    #    minimal suite for the rules that output verifies, and that output's
    #    verified coverage (%). Suite sizes of the baselines are kept in
    #    results.json but not tabulated: each covers a different set of rules.
    for cs in CS:
        for t in TECH:
            for k in K:
                rr = cellruns(cs, t, k)
                for v in ('archive', 'final', 'union'):
                    s = [r['suite'].get(v) for r in rr.values() if r['suite'].get(v) is not None]
                    if s:
                        res['suite'][f'{cs}|{NAME[t]}|{k}B|{v}'] = {'mean': mean(s), 'n': len(s)}
    lines = []
    for cs in CS:
        first = True
        for k in K:
            rr = cellruns(cs, 'dynamosa', k)
            row = [f'\\multirow{{3}}{{*}}{{{CID[cs]} {cs}}}' if first else '', f'${k}B$']
            first = False
            sizes = {v: mean([r['suite'][v] for r in rr.values()]) for v in ('archive', 'final', 'union')}
            covs = {v: mean([100.0 * len(r['verified_v'][v]) / len(in_scope[cs]) for r in rr.values()])
                    for v in ('archive', 'final', 'union')}
            best_s = min(sizes.values())
            best_c = max(covs.values())
            row += [F.cell(sizes[v], len(rr), bold=abs(sizes[v] - best_s) < 1e-9) for v in ('archive', 'final', 'union')]
            row += [F.cell(covs[v], len(rr), bold=abs(covs[v] - best_c) < 1e-9) for v in ('archive', 'final', 'union')]
            lines.append(' & '.join(row) + ' \\\\')
        lines.append('\\hline')
    with open(os.path.join(outdir, 'tab_rq3_suite.tex'), 'w', encoding='utf-8') as f:
        f.write('\\begin{table}[t]\n\\centering\n'
                '\\caption{Minimal Test Suite Size and Verified Coverage per Output of BRIDGE (Mean of 30 Runs) - RQ3}\n'
                '\\label{tab:rq3}\n\\resizebox{\\columnwidth}{!}{%\n'
                '\\begin{tabular}{|l|c|ccc|ccc|}\n\\hline\n'
                '\\multirow{2}{*}{\\textbf{Case study}} & \\multirow{2}{*}{\\textbf{Budget}} & '
                '\\multicolumn{3}{c|}{\\textbf{Suite size (databases)}} & '
                '\\multicolumn{3}{c|}{\\textbf{Verified coverage (\\%)}} \\\\\n\\cline{3-8}\n'
                ' & & \\textbf{A} & \\textbf{F} & \\textbf{U} & \\textbf{A} & \\textbf{F} & \\textbf{U} \\\\\n'
                '\\hline\n' + '\n'.join(lines) +
                '\n\\end{tabular}}\n\\\\[2pt]\n\\footnotesize{A: archive. F: final population. U: union of both. '
                'Suite size: the smallest set of the output\'s databases that verifies all rules the output '
                'verifies. Smallest suite and highest coverage per row in bold.}\n\\end{table}\n')

    # -- RQ3 (b): same-target comparison with the baselines. For each run, the
    #    target is the set of rules verified by BRIDGE and by the baseline alike,
    #    and each technique's minimal number of databases covering that target
    #    is computed from its own validated databases (union pool).
    res['same_target'] = {}
    same = {}
    for cs in CS:
        block = []
        for k in K:
            for t in TECH[1:]:
                b_runs, o_runs = cellruns(cs, 'dynamosa', k), cellruns(cs, t, k)
                xb, xo, tg = [], [], []
                for rep in sorted(set(b_runs) & set(o_runs)):
                    pb, po = b_runs[rep]['pool'], o_runs[rep]['pool']
                    if pb is None or po is None:
                        continue
                    target = b_runs[rep]['verified'] & o_runs[rep]['verified']
                    xb.append(same_target_size(target, pb))
                    xo.append(same_target_size(target, po))
                    tg.append(100.0 * len(target) / len(in_scope[cs]))
                if len(xb) < 2:
                    continue
                c = P.compare_paired(xb, xo, a.alpha)
                block.append(((cs, k, t), xb, xo, tg, c))
        for (key, xb, xo, tg, c), ph in zip(block, S.holm([c['p'] for *_, c in block])):
            c['p_holm'] = ph
            same[key] = (xb, xo, tg, c)
            res['same_target'][f'{key[0]}|{key[1]}B|{NAME[key[2]]}'] = {
                'bridge': mean(xb), 'baseline': mean(xo), 'target_coverage_pct': mean(tg), 'n': len(xb),
                'test': c['test'], 'p_holm': ph}
    lines = []
    for cs in CS:
        row = [f'{CID[cs]} {cs}']
        for k in K:
            for t in TECH[1:]:
                if (cs, k, t) not in same:
                    row.append('--')
                    continue
                xb, xo, tg, c = same[(cs, k, t)]
                mb, mo = mean(xb), mean(xo)
                sb = f'{mb:.2f}' if mb >= mo - 1e-9 else r'\textbf{' + f'{mb:.2f}' + '}'
                so = f'{mo:.2f}' if mo >= mb - 1e-9 else r'\textbf{' + f'{mo:.2f}' + '}'
                cell = f'{sb} / {so}' + ('*' if c['p_holm'] < a.alpha else '')
                row.append(F.cell(cell, len(xb)))
        lines.append(' & '.join(row) + ' \\\\')
    tests = sorted({v[3]['test'] for v in same.values()})
    with open(os.path.join(outdir, 'tab_rq3_same.tex'), 'w', encoding='utf-8') as f:
        f.write('\\begin{table*}[t]\n\\centering\n'
                '\\caption{Minimal Number of Databases Needed by BRIDGE and Each Baseline for the Same Rules '
                '(BRIDGE / Baseline, Mean of 30 Runs) - RQ3}\n'
                '\\label{tab:rq3same}\n\\resizebox{\\textwidth}{!}{%\n'
                '\\begin{tabular}{|l|ccc|ccc|ccc|}\n\\hline\n'
                '\\multirow{2}{*}{\\textbf{Case study}} & '
                + ' & '.join('\\multicolumn{3}{c|}{\\textbf{Budget $' + str(k) + 'B$}}' for k in K) + ' \\\\\n'
                '\\cline{2-10}\n & ' + ' & '.join(['vs.\\ GM & vs.\\ GS & vs.\\ SR'] * 3) + ' \\\\\n\\hline\n'
                + '\n'.join(lines) + '\n\\hline\n\\end{tabular}}\n\\\\[2pt]\n'
                '\\footnotesize{For each run, the target is the set of rules verified by both BRIDGE and the '
                'baseline, and each value is the smallest number of the technique\'s own databases that verify '
                'all of them. The smaller value is in bold. * Significant after Holm correction ($p < 0.05$), '
                'test chosen by the Shapiro-Wilk test on the paired differences (' + ', '.join(tests) + '). '
                + note('\\prov{Marked} values are based on fewer than ' + str(a.target_runs) + ' runs.') +
                '}\n\\end{table*}\n')

    # verified coverage per output (BRIDGE, GM) + paired tests
    res['per_output'] = {}
    for cs in CS:
        for t in ('dynamosa', 'random_walk'):
            for k in K:
                rr = cellruns(cs, t, k)
                d = {v: mean([len(r['verified_v'][v]) for r in rr.values()]) for v in ('archive', 'final', 'union')}
                res['per_output'][f'{cs}|{NAME[t]}|{k}B'] = d
    par = read_csv(os.path.join(OUT, a.name, 'stats_parametric', 'paired.csv')) \
        if os.path.exists(os.path.join(OUT, a.name, 'stats_parametric', 'paired.csv')) else []
    res['paired'] = par
    norm = read_csv(os.path.join(OUT, a.name, 'stats_parametric', 'normality.csv')) \
        if os.path.exists(os.path.join(OUT, a.name, 'stats_parametric', 'normality.csv')) else []
    summary = {}
    for r in norm:
        if r['variant'] == 'union':
            summary.setdefault(r['technique'], {}).setdefault(r['normality'], 0)
            summary[r['technique']][r['normality']] += 1
    res['normality_summary'] = summary

    # -- per-run table (like MERLIN's Table 5): verified coverage (%) of every
    #    run, per case study and aggregated, with Avg / Min / Max rows
    for k in K:
        reps = list(range(a.target_runs))
        cols = [(cs, t) for cs in CS + ('ALL',) for t in TECH]
        per = {}
        for cs in CS:
            for t in TECH:
                for rep, r in cellruns(cs, t, k).items():
                    per[(cs, t, rep)] = 100.0 * len(r['verified']) / len(in_scope[cs])
        for t in TECH:
            for rep in reps:
                if all((cs, t, rep) in per for cs in CS):
                    per[('ALL', t, rep)] = 100.0 * sum(len(cellruns(cs, t, k)[rep]['verified']) for cs in CS) / n_in
        body = []
        for rep in reps:
            row = [str(rep + 1)]
            for cs, t in cols:
                v = per.get((cs, t, rep))
                n = len([1 for rr in reps if (cs, t, rr) in per])
                if v is None:
                    row.append('--' if a.final else r'\prov{--}')
                else:
                    row.append(F.cell(v, n, mark=not a.final))
            body.append(' & '.join(row) + r' \\')
        foot = []
        for label, fn in (('Avg', st.mean), ('Min', min), ('Max', max)):
            row = [r'\textbf{' + label + '}']
            for cs, t in cols:
                vals = [per[(cs, t, rep)] for rep in reps if (cs, t, rep) in per]
                row.append(F.cell(fn(vals), len(vals), bold=True) if vals else
                           ('--' if a.final else r'\prov{--}'))
            foot.append(' & '.join(row) + r' \\')
        ncol = len(cols)
        head1 = r'\multirow{2}{*}{\textbf{Run}} & ' + ' & '.join(
            r'\multicolumn{4}{c|}{\textbf{' + (f'{CID[cs]} {cs}' if cs != 'ALL' else 'Aggregated') + '}}'
            for cs in CS + ('ALL',)) + r' \\'
        head2 = r'\cline{2-' + str(ncol + 1) + '}\n & ' + ' & '.join(NAME[t] for _cs, t in cols) + r' \\'
        with open(os.path.join(outdir, f'tab_runs_{k}B.tex'), 'w', encoding='utf-8') as f:
            f.write('\\begin{sidewaystable*}\n\\centering\n'
                    f'\\caption{{Verified Rule Coverage (\\%) of Each Case Study for {a.target_runs} Runs with '
                    f'Budget ${k}B$ - RQ1}}\n\\label{{tab:runs{k}B}}\n\\resizebox{{\\textheight}}{{!}}{{%\n'
                    '\\begin{tabular}{|c|' + '|'.join(['cccc'] * 5) + '|}\n\\hline\n' + head1 + '\n' + head2 +
                    '\n\\hline\n' + '\n'.join(body) + '\n\\hline\n' + '\n'.join(foot) +
                    '\n\\hline\n\\end{tabular}}\n\\\\[2pt]\n\\footnotesize{Aggregated: verified rules of all four '
                    'case studies in the same run, out of 146 in-scope rules. '
                    + ('--: run not available. ' + note('') if a.final else
                       '\\prov{Marked} values: runs not yet finished (--) or columns with fewer than '
                       + str(a.target_runs) + ' runs.') + '}\n'
                    '\\end{sidewaystable*}\n')

    with open(os.path.join(outdir, 'results.json'), 'w', encoding='utf-8') as f:
        json.dump(res, f, indent=1, default=str)
    if a.template:
        text = open(a.template, encoding='utf-8').read()
        for part in ('tab_rq1_coverage', 'tab_rq1_stats', 'tab_rq1_rules', 'tab_rq3_suite', 'fig_coverage',
                     'tab_runs_1B', 'tab_rq3_same'):
            text = text.replace(f'%%{part}%%', open(os.path.join(outdir, f'{part}.tex'), encoding='utf-8').read().rstrip())
        with open(a.out, 'w', encoding='utf-8') as f:
            f.write(text)
        print(f'Assembled {a.out} from {a.template}')
    print(f'Wrote {outdir}: results.json, tab_rq1_coverage.tex, tab_rq1_stats.tex, tab_rq1_rules.tex, '
          f'tab_rq3_suite.tex, fig_coverage.tex')


if __name__ == '__main__':
    main()
