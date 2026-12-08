"""Shared helpers for the plan checks. Standard library only.

The checks read the test basis (the .dmn files) and the jBilling source directly; they
never import plan_tools/gen_plan.py, so they cannot inherit its mistakes.
"""
import csv
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
PLAN_DIR = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(PLAN_DIR))
DMN_DIR = os.path.join(REPO, 'jbillingandflex', 'jbilling_dmn', 'jbilling_dmn', 'dmn')
# overridable so mutation controls can point a check at a deliberately broken copy
PLAN_MD = os.environ.get('PLAN_MD', os.path.join(PLAN_DIR, 'TEST_PLAN.md'))
CASES_CSV = os.environ.get('PLAN_CASES_CSV', os.path.join(PLAN_DIR, 'test_cases.csv'))
JBILLING_SRC = os.environ.get('JBILLING_SRC', r'D:\thesis_revision\case_study_2_jbilling\jbilling_env\jBilling')

CSV_COLUMNS = ['test_id', 'suite', 'title', 'covers', 'feasibility', 'arrange', 'act', 'expected', 'notes', 'dmn_inputs']
FEASIBILITY = ['UI', 'UI-R', 'UI-T', 'UI-X', 'UI-F', 'UI-S', 'NR']
TECHNIQUES = ['RC', 'BV', 'HP', 'DRD']


class Checker:
    """Collects failures; prints the success marker only when there are none."""

    def __init__(self, name):
        self.name = name
        self.errors = []

    def require(self, condition, message):
        if not condition:
            self.errors.append(message)
        return bool(condition)

    def finish(self, marker, summary=''):
        if self.errors:
            print(f'{self.name}: {len(self.errors)} problem(s)')
            for e in self.errors[:60]:
                print('  -', e)
            if len(self.errors) > 60:
                print(f'  ... {len(self.errors) - 60} more')
            sys.exit(1)
        if summary:
            print(summary)
        print(marker)


def read_text(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        return fh.read()


def load_cases():
    with open(CASES_CSV, encoding='utf-8', newline='') as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        return reader.fieldnames, rows


def parse_covers(text):
    """'IOC.R1 RC; ASA.R1 RC' -> [('IOC', 1, 'RC'), ('ASA', 1, 'RC')]; raises ValueError on bad syntax."""
    out = []
    for part in text.split(';'):
        m = re.fullmatch(r'\s*([A-Z]{3})\.R(\d+)\s+([A-Z]+)\s*', part)
        if not m:
            raise ValueError(f'bad covers item {part!r}')
        out.append((m.group(1), int(m.group(2)), m.group(3)))
    return out


def plan_decision_codes():
    """Code -> decision name, from the decision table in section 1 of TEST_PLAN.md."""
    codes = {}
    for line in read_text(PLAN_MD).splitlines():
        m = re.match(r'^\| ([A-Z]{3}) \| ([^|]+?) \| (FIRST|UNIQUE) \| (\d+) \| `([^`]+)` \|$', line)
        if m:
            codes[m.group(1)] = {'name': m.group(2), 'hit_policy': m.group(3), 'rules': int(m.group(4)), 'file': m.group(5)}
    return codes


# ---------------- DMN ----------------

def load_dmn():
    """name -> {'id', 'file', 'hit_policy', 'inputs': [expr], 'rules': [[entry text per input]]}"""
    decisions = {}
    for fname in sorted(os.listdir(DMN_DIR)):
        if not fname.endswith('.dmn'):
            continue
        root = ET.parse(os.path.join(DMN_DIR, fname)).getroot()
        ns = {'d': root.tag.split('}')[0][1:]}
        for dec in root.findall('d:decision', ns):
            table = dec.find('d:decisionTable', ns)
            if table is None:
                continue
            inputs = [i.find('d:inputExpression/d:text', ns).text.strip() for i in table.findall('d:input', ns)]
            rules = []
            for rule in table.findall('d:rule', ns):
                rules.append([(e.find('d:text', ns).text or '').strip() for e in rule.findall('d:inputEntry', ns)])
            decisions[dec.get('name')] = {'id': dec.get('id'), 'file': fname,
                                          'hit_policy': table.get('hitPolicy', 'UNIQUE'),
                                          'inputs': inputs, 'rules': rules}
    return decisions


_IDENT = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_NUMBER = re.compile(r'^-?\d+(\.\d+)?$')


def _split_top(text):
    parts, cur, quoted = [], '', False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        if ch == ',' and not quoted:
            parts.append(cur)
            cur = ''
        else:
            cur += ch
    parts.append(cur)
    return [p.strip() for p in parts]


def _operand(tok, values):
    tok = tok.strip()
    if tok == 'today()':
        return 0
    if tok == 'true':
        return True
    if tok == 'false':
        return False
    if len(tok) >= 2 and tok[0] == tok[-1] == '"':
        return tok[1:-1]
    if _NUMBER.match(tok):
        return float(tok) if '.' in tok else int(tok)
    if _IDENT.match(tok):
        if tok not in values:
            raise KeyError(f'entry references unknown variable {tok}')
        return values[tok]
    raise ValueError(f'unsupported FEEL operand {tok!r}')


def _same_kind(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if isinstance(a, str) or isinstance(b, str):
        return isinstance(a, str) and isinstance(b, str)
    return isinstance(a, (int, float)) and isinstance(b, (int, float))


def entry_matches(entry, value, values):
    """FEEL unary test: '-', literal, list 'a,b', comparison '<= x', or a bare variable (equality)."""
    entry = entry.strip()
    if entry in ('-', ''):
        return True
    for part in _split_top(entry):
        m = re.match(r'^(<=|>=|!=|<|>|=)\s*(.+)$', part)
        op, rhs_text = (m.group(1), m.group(2)) if m else ('=', part)
        rhs = _operand(rhs_text, values)
        if value is None or rhs is None or not _same_kind(value, rhs):
            continue
        if ((op == '=' and value == rhs) or (op == '!=' and value != rhs) or (op == '<' and value < rhs)
                or (op == '<=' and value <= rhs) or (op == '>' and value > rhs) or (op == '>=' and value >= rhs)):
            return True
    return False


def matching_rules(decision, values):
    """1-based indexes of every rule whose entries all match."""
    hits = []
    for idx, entries in enumerate(decision['rules'], 1):
        if all(entry_matches(e, values.get(var), values) for e, var in zip(entries, decision['inputs'])):
            hits.append(idx)
    return hits


def is_catch_all(decision, rule):
    return all(e.strip() in ('-', '') for e in decision['rules'][rule - 1])


def parse_vectors(text):
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError('dmn_inputs is not a list')
    return data
