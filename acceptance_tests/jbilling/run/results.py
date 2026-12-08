"""Test-result records: expected (from the plan), observed, assertion checks and evidence."""
import json
import os

from common import OUT, now

PLAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'test_cases.csv')


def plan_rows():
    import csv
    return {r['test_id']: r for r in csv.DictReader(open(PLAN, encoding='utf-8'))}


class Result:
    def __init__(self, test_id):
        row = plan_rows()[test_id]
        self.r = {'test_id': test_id, 'suite': row['suite'], 'title': row['title'], 'covers': row['covers'],
                  'expected': row['expected'], 'status': None, 'observed': '', 'checks': [], 'evidence': [],
                  'executed_at': now(), 'company': None, 'deviations_from_plan': []}

    def check(self, name, ok, detail=''):
        self.r['checks'].append({'check': name, 'ok': bool(ok), 'detail': detail})
        return ok

    def ev(self, kind, value):
        self.r['evidence'].append({'kind': kind, 'value': value})

    def observe(self, s):
        self.r['observed'] = (self.r['observed'] + ' ' + s).strip()

    def deviation(self, s):
        self.r['deviations_from_plan'].append(s)

    def finish(self):
        self.r['status'] = 'PASS' if self.r['checks'] and all(c['ok'] for c in self.r['checks']) else 'FAIL'
        return self.r


def save_suite(suite, records):
    os.makedirs(OUT, exist_ok=True)
    json.dump(records, open(os.path.join(OUT, f'results_{suite}.json'), 'w', encoding='utf-8'), indent=1, default=str)
