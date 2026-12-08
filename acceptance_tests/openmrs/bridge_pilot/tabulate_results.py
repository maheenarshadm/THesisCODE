"""Turns out/results.csv into the per-rule and per-subject tables of PILOT_REPORT.md (written to out/tables.md).

    python tabulate_results.py out
"""
import collections
import csv
import json
import os
import sys

OUT = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(OUT, 'results.csv'), encoding='utf-8')))
ORDER = ['agree', 'disagree', 'not observable', 'not executable']


def short_output(js):
    d = json.loads(js)
    return ', '.join(f'{k} = {v}' for k, v in d.items())


per_rule = collections.OrderedDict()
for r in rows:
    per_rule.setdefault((r['rule'], r['decision']), []).append(r)

lines = ['| Rule | Decision | Validator-predicted outcome | Subjects | Agree | Disagree | Not observable | '
         'Not executable | Rule verdict |', '|---|---|---|---|---|---|---|---|---|']
for (rule, dec), rs in per_rule.items():
    c = collections.Counter(r['verdict'] for r in rs)
    if c['disagree']:
        verdict = 'disagree' if not c['agree'] else 'mixed'
    elif c['agree']:
        verdict = 'agree'
    elif c['not observable']:
        verdict = 'not observable'
    else:
        verdict = 'not executable'
    lines.append(f"| {rule} | {dec} | {short_output(rs[0]['validator_output'])} | {len(rs)} | {c['agree']} | "
                 f"{c['disagree']} | {c['not observable']} | {c['not executable']} | {verdict} |")
tot = collections.Counter(r['verdict'] for r in rows)
lines.append(f"| **all** | | | **{len(rows)}** | **{tot['agree']}** | **{tot['disagree']}** | "
             f"**{tot['not observable']}** | **{tot['not executable']}** | |")
lines += ['', '| Rule | Subject | Validator inputs | Request | OpenMRS outcome | Verdict | Note |',
          '|---|---|---|---|---|---|---|']
for (rule, dec), rs in per_rule.items():
    for r in rs:
        cell = lambda s: s.replace('|', '\\|').replace('\n', ' ')
        lines.append(f"| {rule} | {r['subject']} | {cell(r['validator_inputs'])} | {cell(r['request'])} | "
                     f"{cell(r['app_outcome'])} | {r['verdict']} | {cell(r['note'])} |")
open(os.path.join(OUT, 'tables.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('\n'.join(lines[:len(per_rule) + 3]))
