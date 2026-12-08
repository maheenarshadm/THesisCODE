"""PAY suite: Customers > Make Payment > (Process in Real-Time) > Confirm > Make Payment
(Payment Outcome Resolution POR, Payment Balance Assignment PBA).
Company PAY, default PaymentFakeTask (outcome by the card number's last digit: even OK, odd FAIL, 0 unavailable),
one new customer per payment, no invoices. Oracle: flash message, payment detail "Payment Result" and
"Remaining Balance", customer detail "Total Owed"."""
import re

from common import RUN_TAG, create_customer, plugin_save, signup, tasks
from jbtest import messages, psql, text
from results import Result, save_suite

OK, FAIL, UNAVAIL = '4000000000000002', '4111111111111111', '4000000000000010'


def pay(jb, uid, card=None, cheque=False, real_time=True):
    _, page, _ = jb.get('payment/edit', {'userId': uid})
    f = jb.form(page, 'payment/confirm')
    over = {'payment.amountAsDecimal': '100.00', 'processNow': 'on' if real_time else None}
    if card:
        over.update({'creditCard.name': 'Test Card', 'creditCard.number': card, 'expiryMonth': '12', 'expiryYear': '2030'})
    if cheque:
        over.update({'cheque.bank': 'Test Bank', 'cheque.number': '1001', 'cheque.date': dict(f.fields)['payment.paymentDate']})
    _, p2, c2 = jb.post(f.action, f.data(over))
    confirm_msgs = messages(p2)
    g = jb.form(p2, 'payment/save')
    _, p3, c3 = jb.post(g.action, g.data())
    flash = messages(p3)
    pid = psql(f'select max(id) from payment where user_id = {uid}')
    detail = {}
    if pid:
        _, p4, _ = jb.get(f'payment/show/{pid}')
        t = text(p4)
        m = re.search(r'Payment Result (.+?) Payment ID', t)
        detail['payment_result'] = m.group(1).strip() if m else None
        m = re.search(r'Remaining Balance (\S+)', t)
        detail['remaining_balance'] = m.group(1) if m else None
        detail['db (result_id|amount|balance)'] = psql(f'select result_id, amount, balance from payment where id = {pid}')
    _, p5, _ = jb.get(f'customer/show/{uid}')
    m = re.search(r'Total Owed (\S+)', text(p5))
    detail['total_owed'] = m.group(1) if m else None
    return {'confirm_messages': confirm_msgs, 'flash': flash, 'payment_id': pid, **detail}


def money(s):
    return None if s is None else s.replace('US$', '').replace(',', '')


def run():
    recs = []
    jb, rec = signup('PAY')
    cid = rec['company_id']

    def one(tid, card=None, cheque=False, real_time=True, flash=None, result=None, balance=None, owed=None, note=None):
        r = Result(tid)
        r.r['company'] = cid
        if note:
            r.deviation(note)
        uid, m = create_customer(jb, f'{tid.lower().replace("-", "")}_{RUN_TAG}')
        r.ev('arrange: customer created', {'user_id': uid, 'messages': m})
        o = pay(jb, uid, card=card, cheque=cheque, real_time=real_time)
        r.ev('payment pages', o)
        if flash:
            r.check(f'flash contains "{flash}"', any(flash in x for x in o['flash']), str(o['flash']))
        if result:
            r.check(f'Payment Result "{result}"', o.get('payment_result') == result, str(o.get('payment_result')))
        if balance is not None:
            r.check(f'Remaining Balance {balance}', money(o.get('remaining_balance')) == balance, str(o.get('remaining_balance')))
        if owed is not None:
            r.check(f'Total Owed {owed}', money(o.get('total_owed')) == owed, str(o.get('total_owed')))
        r.observe(f"Flash {o['flash']}; Payment Result {o.get('payment_result')}; Remaining Balance {o.get('remaining_balance')}; "
                  f"Total Owed {o.get('total_owed')}.")
        recs.append(r.finish())

    one('PAY-01', card=UNAVAIL, flash='Failed to process new payment', result='Processor unavailable', balance='0.00', owed='0.00')
    one('PAY-02', card=OK, flash='Successfully processed new credit card payment', result='Successful', balance='100.00', owed='-100.00')
    one('PAY-03', card=FAIL, result='Failed', balance='0.00', owed='0.00')
    one('PAY-06', cheque=True, real_time=False, result='Entered', balance='100.00', note='Paid by cheque (the plan allows cheque or card without real time).')

    # PAY-04/05 arrange: PaymentFilterTask at order 1 (no filters), PaymentFakeTask moved to order 2 (Configuration > Plug-ins)
    fake = [t for t in tasks(cid) if t[1] == 21][0][0]
    m2 = plugin_save(jb, 21, 2, {'all': 'yes'}, task_id=fake)   # free order 1 first (orders are unique per category)
    m1 = plugin_save(jb, 42, 1)
    chain = psql(f"select t.processing_order, tt.class_name from pluggable_task t join pluggable_task_type tt on tt.id = t.type_id "
                 f"where t.entity_id = {cid} and tt.category_id = (select category_id from pluggable_task_type where id = 21) order by 1")
    for tid, card, result, bal in (('PAY-04', UNAVAIL, 'Processor unavailable', '0.00'), ('PAY-05', OK, 'Successful', '100.00')):
        one(tid, card=card, result=result, balance=bal,
            note='PaymentFakeTask re-saved with its existing parameter all=yes (the edit form does not show existing values, plan section 8.4).')
        recs[-1]['evidence'].insert(0, {'kind': 'arrange: payment plug-in chain', 'value': {'filter_added': m1, 'fake_moved': m2, 'chain (order|class)': chain}})
        recs[-1]['checks'].insert(0, {'check': 'chain: PaymentFilterTask order 1, PaymentFakeTask order 2',
                                      'ok': chain.splitlines() == ['1|com.sapienter.jbilling.server.payment.tasks.PaymentFilterTask',
                                                                   '2|com.sapienter.jbilling.server.pluggableTask.PaymentFakeTask'],
                                      'detail': chain})
        recs[-1]['status'] = 'PASS' if all(c['ok'] for c in recs[-1]['checks']) else 'FAIL'

    save_suite('PAY', recs)
    for x in recs:
        print(x['test_id'], x['status'], x['observed'], [c['detail'] for c in x['checks'] if not c['ok']])


if __name__ == '__main__':
    run()
