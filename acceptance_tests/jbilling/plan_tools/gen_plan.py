"""Generates TEST_PLAN.md and test_cases.csv from one list of test cases.

    python plan_tools/gen_plan.py            write both files next to plan_tools/
    python plan_tools/gen_plan.py --check    fail if the files on disk differ from a fresh render

Every test lists the DMN input values it produces (column dmn_inputs). Dates are day
offsets: from today for the ageing decisions (today() = 0), from a common origin elsewhere.
"""
import collections
import csv
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
TEMPLATE = os.path.join(HERE, 'plan_template.md')

# decision code -> (name, number of rules, hit policy, dmn file, input variables in table order)
DECISIONS = collections.OrderedDict([
    ('IAR', ('Is Ageing Required', 2, 'FIRST', 'Ageing_and_Dunning.dmn', ['expiryDate'])),
    ('IOC', ('Invoice Overdue Check', 2, 'FIRST', 'Ageing_and_Dunning.dmn', ['dueDatePlusGrace'])),
    ('ASA', ('Ageing Step Advancement', 4, 'FIRST', 'Ageing_and_Dunning.dmn',
             ['currentStatusIsActive', 'ageingStepConfigFound', 'ageingRequired'])),
    ('AOA', ('Ageing Status Change Order Action', 4, 'FIRST', 'Ageing_and_Dunning.dmn',
             ['newStatusIsDeleted', 'oldStatusCanLogin', 'newStatusCanLogin'])),
    ('ACV', ('Ageing Step Config Validation', 5, 'FIRST', 'Ageing_and_Dunning.dmn',
             ['statusIsActive', 'statusIsDeleted', 'isLastSelectedStep', 'inUse', 'welcomeMessagePresent', 'days'])),
    ('CER', ('Currency Exchange Rate Source', 3, 'FIRST', 'Currency_Exchange_Rules.dmn',
             ['hasEntitySpecificExchange', 'hasSystemDefaultExchange'])),
    ('CFE', ('Cancellation Fee Eligibility', 6, 'FIRST', 'Order_Cancellation_and_Validity.dmn',
             ['eventType', 'newActiveUntilProvided', 'oldActiveUntilProvided', 'newActiveUntil',
              'oldActiveUntil', 'newQuantity', 'oldQuantity'])),
    ('OPI', ('Order Period Already Invoiced', 4, 'FIRST', 'Order_Cancellation_and_Validity.dmn',
             ['candidateDateProvided', 'nextBillableDayProvided', 'candidateDate', 'nextBillableDay'])),
    ('ODR', ('Order Date Range Valid', 5, 'FIRST', 'Order_Cancellation_and_Validity.dmn',
             ['parseOrAccessError', 'startDateProvided', 'endDateProvided', 'startDate', 'endDate'])),
    ('POR', ('Payment Outcome Resolution', 2, 'FIRST', 'Payment_Authorization_and_Blacklist.dmn',
             ['processorUnavailable', 'paymentResultId'])),
    ('PBA', ('Payment Balance Assignment', 2, 'FIRST', 'Payment_Authorization_and_Blacklist.dmn',
             ['resultCode', 'paymentAmount'])),
    ('BFE', ('Blacklist Filter Enabled', 2, 'UNIQUE', 'Payment_Authorization_and_Blacklist.dmn', ['blacklistPluginId'])),
    ('CSS', ('Cycle Start Source', 3, 'FIRST', 'Proration_and_Tax.dmn', ['hasNextBillableDay', 'hasCycleStarts'])),
    ('DPR', ('Daily Pro-Rate Amount', 3, 'FIRST', 'Proration_and_Tax.dmn', ['daysInCycle', 'daysInPeriod', 'fullPrice'])),
    ('TCN', ('Tax Calculation Needed', 4, 'FIRST', 'Proration_and_Tax.dmn',
             ['customContactFieldConfigured', 'primaryContactFound', 'matchingFieldValue'])),
    ('TCM', ('Tax Calculation Mode', 2, 'UNIQUE', 'Proration_and_Tax.dmn', ['taxItemHasPercentage'])),
])

# feasibility classes, most black-box first
FEAS = collections.OrderedDict([
    ('UI',   'Normal UI only'),
    ('UI-R', 'Normal UI + a jBilling restart and a scheduled run (ageing has no UI trigger)'),
    ('UI-T', 'Normal UI + more than one day of real elapsed time (or clock / SQL back-dating)'),
    ('UI-X', 'UI endpoint called with a value its widgets cannot produce (crafted form field or script-set value)'),
    ('UI-F', 'Normal UI + a business-rules package placed in jBilling\'s runtime rules folder'),
    ('UI-S', 'Normal UI + one precondition created with SQL (grey-box)'),
    ('NR',   'Not reachable from the front end (reason given)'),
])

TECHNIQUES = ('RC', 'BV', 'HP', 'DRD')

SUITES = collections.OrderedDict([
    ('CFG', ('Ageing configuration validation', 'Configuration > Ageing > Save Changes',
             'Company CFG. Each test starts from the sign-up default (only Active in use, grace 5). '
             'Oracle: the Done/Error message box and the values read back after re-opening the screen.')),
    ('AST', ('Customer status change: order action', 'Customers > Edit > User Status > Save',
             'Company AST; product W; customers A1-A4, each with two Active monthly orders; A1 also has one order set to Suspended by hand (control). '
             'Oracle: order status on each order page, Customers list, Logs (event "An order status was changed").')),
    ('AGE', ('Ageing run (scheduled)', 'Scheduled "Ageing process task" run',
             'Companies AGE-A (steps: Overdue 30 days, Suspended 0; grace 0), AGE-B (step: Suspended 0 only; grace 0), '
             'AGE-C (as AGE-A, grace 10), AGE-D (Overdue 1 day, Suspended 0; grace 0). Invoices with past due dates come from one back-dated billing run '
             '(Billing configuration: next run date Dp = T-10, review off, invoice date = process date; monthly pre-paid orders with Active Since Dp '
             'and an order-level due date of n days, so due = Dp + n). After the run set next run date to T+30 so the scheduled billing task stays idle. '
             'Set each company\'s "Ageing process task" start_time to just after the planned restart, restart jBilling, wait for the run. '
             'Oracle: customer status (list icon + detail "User Status"), order status, Logs.')),
    ('ORD', ('Order date range', 'Orders > order builder > Save / line update',
             'Company ORD; customer O1; product W. Oracle: the review-panel error containing '
             '"active until date is before the active since date" (jBilling prefixes it with "has an error in the", the object and the field name), '
             'or the "Created new order" message.')),
    ('INV', ('Order period already invoiced (credit on cancel)', 'Order builder: change Active Until > Save',
             'Company INV; plug-in RefundOnCancelTask (type 40, "Generic internal events listener") added via Configuration > Plug-ins; '
             'monthly pre-paid orders with Active Since M0, then Orders > Generate Invoice, so the order\'s "Next Invoice" is M1. '
             'Oracle: presence/absence of an auto-created credit order (notes "This order was automatically created as a credit for the cancellation of order").')),
    ('FEE', ('Cancellation fee', 'Order builder: change Active Until or a line quantity > Save',
             'Company FEE; products P (subscription) and F (fee); plug-in CancellationFeeRulesTask (type 41) with parameter file = a rules package whose '
             'one rule charges fee product F when a line of product P is cancelled (the shipped CancelFees rules name product ids 1 and 24, which a UI-created company cannot have). '
             'Monthly orders with line P x 2. Oracle: presence/absence of a fee order (notes "This order was automatically created as a cancellation fee for order:") and its quantity.')),
    ('PAY', ('Payment outcome and balance', 'Customers > Make Payment > Process Payment in Real-Time > Confirm > Save',
             'Company PAY; default PaymentFakeTask (outcome set by the card number\'s last digit: even = OK, odd = FAIL, 0 = unavailable); '
             'Visa test numbers 4000000000000002 / 4111111111111111 / 4000000000000010; amount 100.00; one customer per payment, no invoices. '
             'Oracle: payment detail "Payment Result" and "Remaining Balance", customer "Total Owed".')),
    ('BLK', ('Blacklist filter enabled', 'Customer Inspector page',
             'Company BLK; plug-in PaymentFilterTask (type 42) with enable_filter_user_id = true; customer B1 added via Customer Inspector > Add to Blacklist. '
             'Oracle: the "Blacklist Matches" box on the Customer Inspector page.')),
    ('PRO', ('Cycle start and daily pro-rating', 'Orders > Generate Invoice',
             'Company PRO; Configuration > Plug-ins: BasicOrderPeriodTask changed to ProRateOrderPeriodTask (type 37) and BasicCompositionTask changed to '
             'DailyProRateCompositionTask (type 38); product W priced D (days in the previous month) so prorated amounts are whole numbers; monthly post-paid orders. '
             'Oracle: invoice line text "Period from ... to ..." and line amount.')),
    ('TAX', ('Tax needed and tax mode', 'Orders > Generate Invoice',
             'Company TAX; products W 100.00, "VAT 10%" (percentage 10), "Flat tax" (price 5.00); custom contact field "Tax exempt" (Configuration > Custom Contact Fields); '
             'customers with that field = yes / TRUE / no / blank; one-time orders W x 1. Plug-in SimpleTaxCompositionTask (type 86, order 3) with tax_item_id '
             '[and custom_contact_field_id]: the Plug-ins form shows no parameter fields for this type, so the values are posted to the same save endpoint (UI-X). '
             'Oracle: invoice tax line text and amount, invoice total.')),
    ('CUR', ('Currency exchange rate source', 'Order builder: add line (pricing)',
             'Company CUR (base currency USD); Configuration > Currencies: CHF active; customer C1 with currency CHF; product W priced in USD only (100.00). '
             'Oracle: the order line price in CHF.')),
])

T = []


def tc(id, suite, title, covers, feas, arrange, act, expected, notes='', dmn=()):
    vectors = []
    for code, rule, values in dmn:
        keys = DECISIONS[code][4]
        assert len(values) == len(keys), (id, code, values)
        vectors.append({'decision': code, 'rule': rule, 'inputs': dict(zip(keys, values))})
    T.append(collections.OrderedDict([
        ('test_id', id), ('suite', suite), ('title', title), ('covers', covers), ('feasibility', feas),
        ('arrange', arrange), ('act', act), ('expected', expected), ('notes', notes),
        ('dmn_inputs', json.dumps(vectors, separators=(',', ':'))),
    ]))


Y, N = True, False
NAU, NQ = 'NEW_ACTIVE_UNTIL', 'NEW_QUANTITY'

# ---------------- CFG: Ageing Step Config Validation (one vector per ageing-screen row) ----------------
# row vector: statusIsActive, statusIsDeleted, isLastSelectedStep, inUse, welcomeMessagePresent, days
tc('CFG-01', 'CFG', 'No step in use except Active', 'ACV.R1 RC; ACV.R5 RC', 'UI',
   'Fresh company: only Active in use, grace 5.', 'Leave Overdue..Deleted unticked with days 0; Save Changes.',
   'Done: "Ageing configuration steps updated successfully"; read-back: only Active in use, grace 5.',
   dmn=[('ACV', 1, (N, N, N, N, Y, 0)), ('ACV', 5, (Y, N, Y, Y, Y, 0))])
tc('CFG-02', 'CFG', 'Step taken out of use is skipped', 'ACV.R1 RC; ACV.R5 RC', 'UI',
   'Saved config: Overdue 3 (in use), Suspended 0 (in use).', 'Untick Overdue; Save Changes.',
   'Done; read-back: Overdue not in use, Suspended in use with 0.',
   dmn=[('ACV', 1, (N, N, N, N, Y, 3)), ('ACV', 5, (N, N, Y, Y, Y, 0))])
tc('CFG-03', 'CFG', 'In-use step without welcome message', 'ACV.R2 RC', 'NR',
   '-', '-', 'DMN: ERROR_NULL_WELCOME_MESSAGE.',
   'Not reachable: the form always posts a hidden welcome message "placeholder_text", and a request without it is rejected earlier by the API @NotNull check. Candidate for a code-level test (decision 6).',
   dmn=[('ACV', 2, (N, N, N, Y, N, 3))])
tc('CFG-04', 'CFG', 'Non-last in-use step with 0 days', 'ACV.R3 RC', 'UI',
   'Fresh company.', 'Tick Overdue with days 0 and Suspended with days 0; Save Changes.',
   'Error containing "Days cannot be zero for"; read-back: nothing saved.',
   dmn=[('ACV', 3, (N, N, N, Y, Y, 0))])
tc('CFG-05', 'CFG', 'Non-last step with 1 day (just valid)', 'ACV.R3 BV; ACV.R5 RC', 'UI',
   'Fresh company.', 'Tick Overdue with days 1 and Suspended with days 0; Save Changes.',
   'Done; read-back: Overdue 1, Suspended 0.',
   dmn=[('ACV', 5, (N, N, N, Y, Y, 1))])
tc('CFG-06', 'CFG', 'Non-last step with -1 days', 'ACV.R3 RC', 'UI-X',
   'Fresh company.', 'Overdue in use with days -1 (the field blocks the minus key, so the value is set by script / in the request); Suspended in use 0; Save.',
   'Error containing "Days cannot be zero for"; nothing saved.',
   dmn=[('ACV', 3, (N, N, N, Y, Y, -1))])
tc('CFG-07', 'CFG', 'Last in-use step with days > 0', 'ACV.R4 RC', 'UI',
   'Fresh company.', 'Tick Overdue 3 and Suspended 5; Save Changes.',
   'Error: "The days for the last selected step has to be 0"; nothing saved.',
   dmn=[('ACV', 4, (N, N, Y, Y, Y, 5))])
tc('CFG-08', 'CFG', 'Deleted step as last step with days > 0', 'ACV.R4 RC', 'UI',
   'Fresh company.', 'Tick Overdue 3 and Deleted 1; Save Changes.',
   'Error: "The days for the last selected step has to be 0"; nothing saved.',
   dmn=[('ACV', 4, (N, Y, Y, Y, Y, 1))])
tc('CFG-09', 'CFG', 'Valid multi-step configuration', 'ACV.R5 RC; ACV.R1 RC', 'UI',
   'Fresh company.', 'Overdue 3, Overdue 2 7, Suspended 0 (in use); others unticked; Grace Period 2; Save Changes.',
   'Done; read-back exactly these values and grace 2.',
   dmn=[('ACV', 5, (N, N, N, Y, Y, 3)), ('ACV', 5, (N, N, N, Y, Y, 7)), ('ACV', 5, (N, N, Y, Y, Y, 0)),
        ('ACV', 1, (N, N, N, N, Y, 0))])
tc('CFG-10', 'CFG', 'Last step with -1 days is normalised to 0', 'ACV.R5 RC', 'UI-X',
   'Fresh company.', 'Overdue 3, Suspended in use with days -1 (set by script / in the request); Save.',
   'Done; read-back: Suspended days 0.',
   dmn=[('ACV', 5, (N, N, Y, Y, Y, -1))])
tc('CFG-11', 'CFG', 'Rows are checked in screen order', 'ACV.R3 RC', 'UI',
   'Fresh company.', 'Tick Overdue with 0 and Deleted with 5 (the Overdue row breaks R3, the Deleted row would break R4); Save.',
   'Only the zero-days error ("Days cannot be zero for") is shown; nothing saved.',
   'jBilling stops at the first failing row, so the Deleted row (R4) is never evaluated; the test shows evaluation order, not DMN hit policy.',
   dmn=[('ACV', 3, (N, N, N, Y, Y, 0))])
tc('CFG-12', 'CFG', 'Which step is "last" decides R3 vs R5', 'ACV.R5 RC; ACV.R3 RC', 'UI',
   'Fresh company.', '(a) Overdue 3 + Overdue 2 with 0; Save. (b) Then also tick Overdue 3 with 0; Save.',
   '(a) Done (Overdue 2 is last, 0 allowed). (b) Error containing "Days cannot be zero for" (Overdue 2 is no longer last); (a) values still read back.',
   dmn=[('ACV', 5, (N, N, Y, Y, Y, 0)), ('ACV', 3, (N, N, N, Y, Y, 0))])

# ---------------- AST: Ageing Status Change Order Action (status edit) ----------------
# vector: newStatusIsDeleted, oldStatusCanLogin, newStatusCanLogin
tc('AST-01', 'AST', 'Can-login to cannot-login suspends active orders (R2 before R4)', 'AOA.R2 RC; AOA.R2 HP', 'UI',
   'Customer A1 Active with 2 Active orders and 1 order set to Suspended by hand.', 'Edit A1: User Status = Suspended; Save.',
   'Both Active orders show "Suspended (auto)"; the hand-suspended order still "Suspended"; Logs: two order-status-change events.',
   'The inputs also satisfy R4 (no order action); FIRST must pick R2.',
   dmn=[('AOA', 2, (N, Y, N))])
tc('AST-02', 'AST', 'Cannot-login to can-login reactivates auto-suspended orders (R3 before R4)', 'AOA.R3 RC; AOA.R3 HP', 'UI',
   'A1 after AST-01.', 'Edit A1: User Status = Active; Save.',
   'The two "Suspended (auto)" orders are "Active" again; the hand-suspended order stays "Suspended".',
   'The inputs also satisfy R4 (no order action); FIRST must pick R3.',
   dmn=[('AOA', 3, (N, N, Y))])
tc('AST-03', 'AST', 'Can-login to can-login: no order action', 'AOA.R4 RC', 'UI',
   'Customer A2 Active with 2 Active orders.', 'Edit A2: User Status = Overdue; Save.',
   'Orders still "Active"; Logs: user status change only, no order-status event.',
   dmn=[('AOA', 4, (N, Y, Y))])
tc('AST-04', 'AST', 'Cannot-login to cannot-login: no order action', 'AOA.R4 RC; AOA.R2 RC', 'UI',
   'Customer A3 Active with 2 Active orders.', 'Edit A3: Suspended; Save. Then Suspended 2; Save.',
   'After step 1 orders "Suspended (auto)"; after step 2 unchanged, no new order-status events.',
   dmn=[('AOA', 2, (N, Y, N)), ('AOA', 4, (N, N, N))])
tc('AST-05', 'AST', 'Deleted status deletes the customer, orders not suspended', 'AOA.R1 RC', 'UI',
   'Customer A4 Active with 2 Active orders.', 'Edit A4: User Status = Deleted; Save.',
   'A4 no longer in the Customers list; its orders no longer in the Orders list; Logs show no "Suspended (auto)" order events for A4.',
   dmn=[('AOA', 1, (Y, Y, N))])

# ---------------- AGE: scheduled ageing run (day offsets from the run day, today() = 0) ----------------
tc('AGE-01', 'AGE', 'Active customer with overdue invoice moves to first step', 'IOC.R1 RC; ASA.R1 RC; AOA.R4 DRD', 'UI-R',
   'AGE-A: customer G1, invoice due Dp+1 = T-9, 1 Active order.', 'Scheduled ageing run.',
   'G1 status "Overdue"; G1\'s order still "Active"; Logs: user status changed. Also the control proving the run happened.',
   dmn=[('IOC', 1, (-9,)), ('ASA', 1, (Y, Y, None)), ('AOA', 4, (N, Y, Y))])
tc('AGE-02', 'AGE', 'Due + grace = yesterday', 'IOC.R1 BV', 'UI-R',
   'AGE-A: customer G2, due Dp+9 = T-1.', 'Scheduled ageing run.', 'G2 status "Overdue".',
   dmn=[('IOC', 1, (-1,))])
tc('AGE-03', 'AGE', 'Due + grace = today', 'IOC.R2 BV', 'UI-R',
   'AGE-A: customer G3, due Dp+10 = T.', 'Scheduled ageing run.', 'DMN: not overdue, G3 stays "Active".',
   'Predicted deviation: jBilling compares the midnight due date with the current date-time, so G3 is likely aged (expected FAIL).',
   dmn=[('IOC', 2, (0,))])
tc('AGE-04', 'AGE', 'Due + grace = tomorrow', 'IOC.R2 RC', 'UI-R',
   'AGE-A: customer G4, due Dp+11 = T+1.', 'Scheduled ageing run.', 'G4 stays "Active".',
   dmn=[('IOC', 2, (1,))])
tc('AGE-05', 'AGE', 'Grace period keeps a past-due invoice from being overdue', 'IOC.R2 RC', 'UI-R',
   'AGE-C (grace 10): customer G5, due T-9 (due + grace = T+1).', 'Scheduled ageing run.', 'G5 stays "Active".',
   dmn=[('IOC', 2, (1,))])
tc('AGE-06', 'AGE', 'Customer in a status with no step configured', 'ASA.R2 RC; AOA.R2 DRD', 'UI-R',
   'AGE-A: customer G6 (no invoice) with 2 Active orders; Edit: User Status = "Overdue 2" (not in use).', 'Scheduled ageing run.',
   'G6 status "Suspended" (advanced without waiting); its orders "Suspended (auto)".',
   dmn=[('ASA', 2, (N, N, None)), ('AOA', 2, (N, Y, N))])
tc('AGE-07', 'AGE', 'Step found, days not yet elapsed', 'ASA.R4 RC; IAR.R2 RC', 'UI-R',
   'AGE-A: customer G7 (no invoice); Edit: User Status = "Overdue" (in use, 30 days).', 'Scheduled ageing run.', 'G7 stays "Overdue".',
   dmn=[('IAR', 2, (30,)), ('ASA', 4, (N, Y, N))])
tc('AGE-08', 'AGE', 'Chain: overdue -> first step -> suspend orders', 'IOC.R1 DRD; ASA.R1 DRD; AOA.R2 DRD', 'UI-R',
   'AGE-B (only Suspended in use): customer G8, due T-9, 2 Active orders.', 'Scheduled ageing run.',
   'G8 status "Suspended"; both orders "Suspended (auto)".',
   dmn=[('IOC', 1, (-9,)), ('ASA', 1, (Y, Y, None)), ('AOA', 2, (N, Y, N))])
tc('AGE-09', 'AGE', 'Step expired after its days', 'IAR.R1 RC; ASA.R3 RC', 'UI-T',
   'AGE-D: customer G9 (no invoice); Edit: User Status = "Overdue" at time t0 on day D, so the step expires on D+1.',
   'Ageing run on day D+2 or later (expiry date yesterday).', 'G9 status "Suspended".',
   dmn=[('IAR', 1, (-1,)), ('ASA', 3, (N, Y, Y))])
tc('AGE-10', 'AGE', 'Expiry date = today (date level)', 'IAR.R1 BV', 'UI-T',
   'G9 from AGE-09 before that run.', 'Ageing run on day D+1 at a time of day before t0.', 'DMN (expiry date <= today): G9 "Suspended".',
   'Predicted deviation: jBilling compares date-times, so G9 is likely still "Overdue" at this run (expected FAIL); exact equality to the millisecond is not producible.',
   dmn=[('IAR', 1, (0,))])

# ---------------- ORD: Order Date Range Valid ----------------
# vector: parseOrAccessError, startDateProvided, endDateProvided, startDate, endDate (offsets from T)
tc('ORD-01', 'ORD', 'No Active Until', 'ODR.R3 RC', 'UI',
   'Customer O1, product W.', 'New order: Active Since T, Active Until blank, line W; Save.', 'Order saved ("Created new order ...").',
   dmn=[('ODR', 3, (N, Y, N, 0, None))])
tc('ORD-02', 'ORD', 'Until one day after Since', 'ODR.R4 RC; ODR.R4 BV', 'UI',
   'O1.', 'New order: Since T, Until T+1; Save.', 'Order saved.',
   dmn=[('ODR', 4, (N, Y, Y, 0, 1))])
tc('ORD-03', 'ORD', 'Until equal to Since', 'ODR.R5 BV', 'UI',
   'O1.', 'New order: Since T, Until T; Save.', 'Error "active until date is before the active since date"; order not saved.',
   dmn=[('ODR', 5, (N, Y, Y, 0, 0))])
tc('ORD-04', 'ORD', 'Until before Since', 'ODR.R5 RC', 'UI',
   'O1.', 'New order: Since T, Until T-1; Save.', 'Same error; order not saved.',
   dmn=[('ODR', 5, (N, Y, Y, 0, -1))])
tc('ORD-05', 'ORD', 'No Active Since', 'ODR.R2 RC', 'UI',
   'O1.', 'New order: Active Since cleared, Until T+30; Save.',
   'No date-range error; the separate "must have an active since date" error is shown instead (the DMN outcome valid = true is seen as the absence of the date-range message).',
   dmn=[('ODR', 2, (N, N, Y, None, 30))])
tc('ORD-06', 'ORD', 'Dates that cannot be parsed', 'ODR.R1 RC; ODR.R4 RC', 'UI',
   'Saved order: Since T, Until T+30, line W x 1.',
   '(a) Edit the order and change only the line quantity. (b) Control: edit, first change a detail field (Notify), then the quantity.',
   '(a) Date-range error shown although Until > Since (dates reloaded from the database are not in the format the validator parses, so R1). (b) No error (R4).',
   'Prediction from code reading; typed garbage dates never reach the validator (the form drops them). Confirm in a smoke run.',
   dmn=[('ODR', 1, (Y, Y, Y, 0, 30)), ('ODR', 4, (N, Y, Y, 0, 30))])

# ---------------- INV: Order Period Already Invoiced (offsets from the order's next billable day M1) ----------------
# vector: candidateDateProvided, nextBillableDayProvided, candidateDate, nextBillableDay
tc('INV-01', 'INV', 'New Until one day before next billable day', 'OPI.R4 BV', 'UI',
   'Order invoiced, Next Invoice M1.', 'Edit: Active Until = M1-1; Save.',
   'A credit order appears for the customer (negated lines, Active Since = M1-1, Active Until = M1, credit notes text).',
   dmn=[('OPI', 4, (Y, Y, -1, 0))])
tc('INV-02', 'INV', 'New Until well before next billable day', 'OPI.R4 RC', 'UI',
   'Second invoiced order, Next Invoice M1.', 'Edit: Active Until = M0+14; Save.', 'Credit order appears.',
   dmn=[('OPI', 4, (Y, Y, -17, 0))])
tc('INV-03', 'INV', 'New Until equal to next billable day', 'OPI.R3 BV', 'UI',
   'Invoiced order, Next Invoice M1.', 'Edit: Active Until = M1; Save.', 'No credit order.',
   dmn=[('OPI', 3, (Y, Y, 0, 0))])
tc('INV-04', 'INV', 'New Until after next billable day', 'OPI.R3 RC', 'UI',
   'Invoiced order, Next Invoice M1.', 'Edit: Active Until = M1+14; Save.', 'No credit order.',
   dmn=[('OPI', 3, (Y, Y, 14, 0))])
tc('INV-05', 'INV', 'Active Until removed', 'OPI.R1 RC', 'UI',
   'Order from INV-04 (Until M1+14).', 'Edit: clear Active Until; Save.', 'No credit order.',
   dmn=[('OPI', 1, (N, Y, None, 0))])
tc('INV-06', 'INV', 'Order never invoiced', 'OPI.R2 RC', 'UI',
   'Monthly pre-paid order, Since M0, not invoiced.', 'Edit: Active Until = M0+14; Save.', 'No credit order.',
   'INV-03..06 use an absence oracle; INV-01/02 in the same company prove the plug-in is active.',
   dmn=[('OPI', 2, (Y, N, -17, None))])

# ---------------- FEE: Cancellation Fee Eligibility (day offsets from T) ----------------
# vector: eventType, newActiveUntilProvided, oldActiveUntilProvided, newActiveUntil, oldActiveUntil, newQuantity, oldQuantity
tc('FEE-01', 'FEE', 'Active Until removed', 'CFE.R1 RC', 'UI-F',
   'Order created with Until X = T+180 (creation fires no event).', 'Edit: clear Active Until; Save.', 'No fee order.',
   dmn=[('CFE', 1, (NAU, N, Y, None, 180, None, None))])
tc('FEE-02', 'FEE', 'Active Until extended', 'CFE.R2 RC', 'UI-F',
   'Order with Until X.', 'Edit: Until = X+30; Save.', 'No fee order.',
   dmn=[('CFE', 2, (NAU, Y, Y, 210, 180, None, None))])
tc('FEE-03', 'FEE', 'Active Until shortened', 'CFE.R3 RC', 'UI-F',
   'Order with Until X.', 'Edit: Until = X-91; Save.', 'Fee order for product F with quantity 6 (2 x 3 periods of 30 days).',
   dmn=[('CFE', 3, (NAU, Y, Y, 89, 180, None, None))])
tc('FEE-04', 'FEE', 'Active Until set where none existed', 'CFE.R4 RC', 'UI-F',
   'Order without Until.', 'Edit: Until = T+60; Save.', 'Fee order F x 2 (1 period).',
   dmn=[('CFE', 4, (NAU, Y, N, 60, None, None, None))])
tc('FEE-05', 'FEE', 'Quantity increased', 'CFE.R5 RC', 'UI-F',
   'Order without Until, line P x 2.', 'Edit: quantity 3; Save.', 'No fee order.',
   dmn=[('CFE', 5, (NQ, None, None, None, None, 3, 2))])
tc('FEE-06', 'FEE', 'Quantity decreased', 'CFE.R6 RC', 'UI-F',
   'Order without Until, line P x 3.', 'Edit: quantity 1; Save.', 'Fee order F x 2.',
   dmn=[('CFE', 6, (NQ, None, None, None, None, 1, 3))])
tc('FEE-07', 'FEE', 'Active Until shortened by less than 30 days', 'CFE.R3 RC', 'UI-F',
   'Order with Until X.', 'Edit: Until = X-29; Save.', 'DMN: process fee = true.',
   'Observation only: jBilling turns 29 days into 0 fee periods and creates no fee order, so the DMN outcome is not observable. Old == new (R2/R6 boundary) is not reachable: no event fires when the value does not change.',
   dmn=[('CFE', 3, (NAU, Y, Y, 151, 180, None, None))])

# ---------------- PAY: Payment Outcome Resolution + Payment Balance Assignment ----------------
# POR vector: processorUnavailable, paymentResultId; PBA vector: resultCode, paymentAmount
tc('PAY-01', 'PAY', 'Processor unavailable', 'POR.R1 RC; PBA.R2 DRD', 'UI',
   'Customer C1, default plug-ins.', 'Pay 100.00 by Visa ...0010, real time.',
   'Flash "Failed to process new payment ..."; Payment Result "Processor unavailable"; Remaining Balance 0.00; Total Owed 0.00.',
   dmn=[('POR', 1, (Y, 3)), ('PBA', 2, (3, 100))])
tc('PAY-02', 'PAY', 'Processor approves', 'POR.R2 RC; PBA.R1 DRD', 'UI',
   'Customer C2.', 'Pay 100.00 by Visa ...0002, real time.',
   'Flash "Successfully processed new credit card payment ..."; Result "Successful"; Remaining Balance 100.00; Total Owed -100.00.',
   dmn=[('POR', 2, (N, 1)), ('PBA', 1, (1, 100))])
tc('PAY-03', 'PAY', 'Processor declines', 'POR.R2 RC; PBA.R2 DRD', 'UI',
   'Customer C3.', 'Pay 100.00 by Visa ...1111, real time.', 'Result "Failed"; Remaining Balance 0.00; Total Owed 0.00.',
   dmn=[('POR', 2, (N, 2)), ('PBA', 2, (2, 100))])
tc('PAY-04', 'PAY', 'Unavailable after all tasks in a chain', 'POR.R1 RC', 'UI',
   'Plug-ins: PaymentFilterTask order 1 (no filters), PaymentFakeTask moved to order 2; customer C4.', 'Pay 100.00 by Visa ...0010, real time.',
   'Result "Processor unavailable"; balance 0.00.',
   dmn=[('POR', 1, (Y, 3))])
tc('PAY-05', 'PAY', 'An earlier task\'s "unavailable" does not stick when a later task answers', 'POR.R2 RC', 'UI',
   'Chain from PAY-04; customer C5.', 'Pay 100.00 by Visa ...0002, real time.', 'Result "Successful"; balance 100.00.',
   dmn=[('POR', 2, (N, 1))])
tc('PAY-06', 'PAY', 'Entered payment keeps its amount as balance', 'PBA.R1 RC', 'UI',
   'Customer C6.', 'Pay 100.00 by cheque (or card without real time).', 'Result "Entered"; Remaining Balance 100.00.',
   'Analogue: jBilling produces "Entered" in a different code path (PaymentSessionBean.applyPayment), not the DMN\'s PaymentBL loop.',
   dmn=[('PBA', 1, (4, 100))])
tc('PAY-07', 'PAY', 'Pass-through of result 4 (Entered) from a processor', 'POR.R2 RC', 'NR',
   '-', '-', 'DMN: resultCode = 4 passed through.',
   'Not reachable: no payment plug-in returns Entered; it would need a tampered request plus a router plug-in the form cannot configure. POR.R2 itself is covered by PAY-02/03/05.',
   dmn=[('POR', 2, (N, 4))])

# ---------------- BLK: Blacklist Filter Enabled ----------------
tc('BLK-01', 'BLK', 'Blacklist preference 0: filtering off', 'BFE.R1 RC', 'UI',
   'Preference 43 left at default 0; B1 blacklisted.', 'Open Customer Inspector for B1.',
   'Blacklist screen lists B1, but the Inspector shows no "Blacklist Matches" box.',
   'Do not use payment rejection as the oracle: PaymentFilterTask rejects payments whenever it is configured, whatever preference 43 says.',
   dmn=[('BFE', 1, (0,))])
tc('BLK-02', 'BLK', 'Blacklist preference = filter plug-in id: filtering on', 'BFE.R2 RC', 'UI',
   'After BLK-01: Configuration > All > preference 43 ("Use payment blacklist") = PaymentFilterTask\'s plug-in id.', 'Open Customer Inspector for B1.',
   '"Blacklist Matches" box with "User id is blacklisted."',
   dmn=[('BFE', 2, (1,))])

# ---------------- PRO: Cycle Start Source + Daily Pro-Rate Amount (D = 30 in the vectors) ----------------
tc('PRO-01', 'PRO', 'No next billable day, no cycle start: full period', 'CSS.R3 RC; DPR.R2 RC', 'UI',
   'Order: monthly post-paid, Active Since P, no Cycle Start.', 'Generate Invoice.',
   'Line "Period from <P> to <last day of P\'s month>"; amount = D (full price).',
   dmn=[('CSS', 3, (N, N)), ('DPR', 2, (30, 30, 30))])
tc('PRO-02', 'PRO', 'Cycle start used, partial first period', 'CSS.R2 RC; DPR.R3 RC', 'UI',
   'Order: Cycle Start P, Active Since P+10.', 'Generate Invoice.', 'Line from P+10 to end of P\'s month; amount D-10.',
   dmn=[('CSS', 2, (N, Y)), ('DPR', 3, (30, 20, 30))])
tc('PRO-03', 'PRO', 'One day short of a full period', 'DPR.R3 BV', 'UI',
   'Order: Cycle Start P, Active Since P+1.', 'Generate Invoice.', 'Amount D-1.',
   dmn=[('DPR', 3, (30, 29, 30))])
tc('PRO-04', 'PRO', 'Next billable day used although a cycle start is also set', 'CSS.R1 RC', 'UI',
   'Order: Active Since P2, no Cycle Start; Generate Invoice #1 (order shows Next Invoice = P); then edit Cycle Start = 15th of P2\'s month.', 'Generate Invoice #2.',
   'Invoice #2 line from P to end of P\'s month at full price (with cycle start it would end on the 14th and be prorated).',
   dmn=[('CSS', 1, (Y, Y))])
tc('PRO-05', 'PRO', 'One-time order is not prorated', 'DPR.R1 RC', 'UI',
   'One-time order, product priced 100.00.', 'Generate Invoice.', 'Amount 100.00, no "Period from" text; order becomes Finished.',
   dmn=[('DPR', 1, (0, None, 100))])

# ---------------- TAX: Tax Calculation Needed + Tax Calculation Mode ----------------
# TCN vector: customContactFieldConfigured, primaryContactFound, matchingFieldValue ("EXEMPT_VALUE" = yes/true in any case)
EX, OT = 'EXEMPT_VALUE', 'OTHER'
tc('TAX-01', 'TAX', 'Percentage tax, no exemption field configured', 'TCM.R1 RC; TCN.R1 RC', 'UI-X',
   'Plug-in: tax_item_id = VAT 10%; customer "no".', 'One-time order W; Generate Invoice.',
   'Line "Tax line for percentage tax item <id>" 10.00; total 110.00.',
   dmn=[('TCN', 1, (N, Y, OT)), ('TCM', 1, (Y,))])
tc('TAX-02', 'TAX', 'Exempt value has no effect when no field is configured', 'TCN.R1 RC; TCM.R1 RC', 'UI-X',
   'Same plug-in; customer "yes".', 'One-time order W; Generate Invoice.', 'Tax line 10.00 still present.',
   dmn=[('TCN', 1, (N, Y, EX)), ('TCM', 1, (Y,))])
tc('TAX-03', 'TAX', 'Exempt customer', 'TCN.R3 RC', 'UI-X',
   'Plug-in re-created with tax_item_id = VAT 10% and custom_contact_field_id = "Tax exempt"; customer "yes".', 'Order W; Generate Invoice.',
   'No tax line; total 100.00.',
   dmn=[('TCN', 3, (Y, Y, EX))])
tc('TAX-04', 'TAX', 'Exempt value in other case', 'TCN.R3 RC', 'UI-X',
   'Same; customer "TRUE".', 'Order W; Generate Invoice.', 'No tax line.',
   dmn=[('TCN', 3, (Y, Y, EX))])
tc('TAX-05', 'TAX', 'Non-exempt value', 'TCN.R4 RC; TCM.R1 RC', 'UI-X',
   'Same; customer "no".', 'Order W; Generate Invoice.', 'Tax line 10.00.',
   dmn=[('TCN', 4, (Y, Y, OT)), ('TCM', 1, (Y,))])
tc('TAX-06', 'TAX', 'Field left blank', 'TCN.R4 RC; TCM.R1 RC', 'UI-X',
   'Same; customer with field blank.', 'Order W; Generate Invoice.', 'Tax line 10.00.',
   dmn=[('TCN', 4, (Y, Y, OT)), ('TCM', 1, (Y,))])
tc('TAX-07', 'TAX', 'Customer without a primary contact', 'TCN.R2 RC; TCM.R1 RC', 'UI-S',
   'Same plug-in; customer whose primary contact link is removed with SQL (the UI always creates one).', 'Order W; Generate Invoice.', 'Tax line 10.00.',
   dmn=[('TCN', 2, (Y, N, None)), ('TCM', 1, (Y,))])
tc('TAX-08', 'TAX', 'Flat tax', 'TCM.R2 RC; TCN.R4 RC', 'UI-X',
   'Plug-in re-created with tax_item_id = Flat tax (5.00) and the exemption field; customer "no".', 'Order W; Generate Invoice.',
   'Line "Tax line with flat price for tax item <id>" 5.00; total 105.00.',
   dmn=[('TCN', 4, (Y, Y, OT)), ('TCM', 2, (N,))])
tc('TAX-09', 'TAX', 'Exempt customer gets no flat tax either', 'TCN.R3 DRD; TCM.R2 DRD', 'UI-X',
   'Flat-tax plug-in; customer "yes".', 'Order W; Generate Invoice.', 'No tax line; total 100.00.',
   'Tax Calculation Mode (R2, flat) applies only when Tax Calculation Needed says yes; here R3 says no, so no tax line at all.',
   dmn=[('TCN', 3, (Y, Y, EX)), ('TCM', 2, (N,))])

# ---------------- CUR: Currency Exchange Rate Source ----------------
tc('CUR-01', 'CUR', 'System default rate', 'CER.R2 RC', 'UI',
   'Currencies: CHF active, company Exchange Rate blank (system rate 1.23).', 'Order for C1: add W.', 'Line price CHF 123.00.',
   dmn=[('CER', 2, (N, Y))])
tc('CUR-02', 'CUR', 'Company rate used while a system rate also exists', 'CER.R1 RC', 'UI',
   'Currencies: CHF company Exchange Rate 2.00; new product W2 (USD 100.00) to avoid the 1-hour price cache.', 'Order for C1: add W2.', 'Line price CHF 200.00.',
   dmn=[('CER', 1, (Y, Y))])
tc('CUR-03', 'CUR', 'No rate at all', 'CER.R3 RC', 'UI-S',
   'CHF\'s system-default rate row removed with SQL (no UI path removes it).', 'Open the order builder for C1 by URL; add W.',
   'Error "There has been an internal server error ..."; line not priced.',
   'Partly observable: most other screens then fail with HTTP 500.',
   dmn=[('CER', 3, (N, N))])


# ---------------- rendering ----------------
def rule_refs():
    refs = collections.OrderedDict()
    for code, d in DECISIONS.items():
        for r in range(1, d[1] + 1):
            refs[f'{code}.R{r}'] = []
    for t in T:
        for part in t['covers'].split(';'):
            ref, tech = part.split()
            refs[ref].append((t['test_id'], tech, t['feasibility']))
    return refs


def best(entries):
    order = list(FEAS)
    return min((e[2] for e in entries), key=order.index)


def esc(s):
    return s.replace('|', '\\|').replace('\n', ' ')


def render():
    refs = rule_refs()
    missing = [r for r, v in refs.items() if not v]
    if missing:
        raise SystemExit(f'rules without a test: {missing}')

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(T[0].keys()), lineterminator='\n')
    w.writeheader()
    for t in T:
        w.writerow(t)
    csv_text = buf.getvalue()

    dec = ['| Code | Decision | Hit policy | Rules | DMN file |', '|---|---|---|---|---|']
    for code, (name, n, hp, f, _) in DECISIONS.items():
        dec.append(f'| {code} | {name} | {hp} | {n} | `{f}` |')

    by_best = collections.Counter(best(v) for v in refs.values())
    by_test = collections.Counter(t['feasibility'] for t in T)
    sm = ['| Feasibility | Meaning | Rules (best test) | Test cases |', '|---|---|---|---|']
    for k, d in FEAS.items():
        sm.append(f'| {k} | {d} | {by_best.get(k, 0)} | {by_test.get(k, 0)} |')
    sm.append(f'| **Total** | | **{sum(by_best.values())}** | **{len(T)}** |')

    cases = []
    for code, (title, ui, setup) in SUITES.items():
        cases.append(f'### {code}: {title}\n')
        cases.append(f'**Action:** {ui}. **Setup:** {setup}\n')
        cases.append('| ID | Test | Covers | Arrange | Act | Expected (DMN) | Feas. |')
        cases.append('|---|---|---|---|---|---|---|')
        for t in (t for t in T if t['suite'] == code):
            exp = t['expected'] + (f' *Note: {t["notes"]}*' if t['notes'] else '')
            cases.append(f"| {t['test_id']} | {esc(t['title'])} | {esc(t['covers'])} | {esc(t['arrange'])} | "
                         f"{esc(t['act'])} | {esc(exp)} | {t['feasibility']} |")
        cases.append('')

    tr = ['| Rule | Decision | Tests (technique) | Best feasibility |', '|---|---|---|---|']
    for ref, v in refs.items():
        tr.append(f"| {ref} | {DECISIONS[ref.split('.')[0]][0]} | "
                  f"{', '.join(f'{i} ({tech})' for i, tech, _ in v)} | {best(v)} |")

    ui_only = by_best.get('UI', 0) + by_best.get('UI-R', 0)
    md = open(TEMPLATE, encoding='utf-8').read()
    for key, value in [('{DECISIONS}', '\n'.join(dec)), ('{SUMMARY}', '\n'.join(sm)),
                       ('{CASES}', '\n'.join(cases).rstrip()), ('{TRACE}', '\n'.join(tr)),
                       ('{UI_ONLY}', str(ui_only)), ('{N_RULES}', str(len(refs))), ('{N_TESTS}', str(len(T))),
                       ('{N_DECISIONS}', str(len(DECISIONS)))]:
        md = md.replace(key, value)
    return md, csv_text


def main():
    md, csv_text = render()
    targets = {os.path.join(OUT, 'TEST_PLAN.md'): md, os.path.join(OUT, 'test_cases.csv'): csv_text}
    if '--check' in sys.argv[1:]:
        bad = []
        for path, text in targets.items():
            try:
                with open(path, encoding='utf-8', newline='') as fh:
                    on_disk = fh.read()
            except FileNotFoundError:
                on_disk = None
            if on_disk != text:
                bad.append(os.path.basename(path))
        if bad:
            print('regeneration differs from disk:', ', '.join(bad))
            sys.exit(1)
        print('regeneration verification passed')
        return
    for path, text in targets.items():
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
    print(f'wrote TEST_PLAN.md and test_cases.csv: {len(T)} tests')


if __name__ == '__main__':
    main()
