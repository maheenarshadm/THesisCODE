"""G6: every technical premise the plan relies on holds in the jBilling 3.0.1 source and shipped data.

Each premise names the tests that depend on it. A premise is a regular expression that must match
a jBilling source file, or a fact read from jBilling's own sql/jbilling_test.sql.
"""
import os
import re
import subprocess

from common import JBILLING_SRC, Checker, read_text

c = Checker('premises')
S = 'src/java/com/sapienter/jbilling/server/'
_cache = {}


def src(rel):
    if rel not in _cache:
        path = os.path.join(JBILLING_SRC, rel)
        _cache[rel] = read_text(path) if os.path.isfile(path) else None
    return _cache[rel]


def has(pid, tests, rel, *patterns, absent=False, checker=None):
    chk = checker or c
    text = src(rel)
    if not chk.require(text is not None, f'{pid} ({tests}): file missing {rel}'):
        return
    for p in patterns:
        hit = re.search(p, text, re.S) is not None
        chk.require(hit != absent, f'{pid} ({tests}): {rel} {"unexpectedly matches" if absent else "does not match"} /{p}/')


# controls: the matcher must reject a pattern that is not in a file, and a forbidden pattern that is
_probe = Checker('probe')
has('C1', '-', 'grails-app/i18n/messages.properties', r'zz pattern that is not in jBilling', checker=_probe)
has('C2', '-', 'grails-app/i18n/messages.properties', r'Remaining Balance', absent=True, checker=_probe)
has('C3', '-', 'grails-app/i18n/messages.properties', r'Remaining Balance', checker=_probe)
c.require(len(_probe.errors) == 2, f'matcher controls: expected exactly 2 rejections, got {_probe.errors}')


def copy_rows(table):
    dump = src('sql/jbilling_test.sql') or ''
    m = re.search(rf'^COPY {table} \(([^)]*)\) FROM stdin;\n(.*?)^\\\.$', dump, re.S | re.M)
    if not m:
        return []
    cols = [x.strip() for x in m.group(1).split(',')]
    return [dict(zip(cols, line.split('\t'))) for line in m.group(2).splitlines()]


# P01 the jBilling checkout is the mined commit, tracked files unmodified
try:
    head = subprocess.run(['git', '-C', JBILLING_SRC, 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(['git', '-C', JBILLING_SRC, 'status', '--porcelain', '--untracked-files=no'],
                           capture_output=True, text=True).stdout.strip()
    c.require(head.startswith('748ed1d'), f'P01: jBilling checkout is at {head[:10]}, expected 748ed1d')
    c.require(dirty == '', f'P01: tracked jBilling files are modified: {dirty[:200]}')
except OSError as e:
    c.require(False, f'P01: cannot run git: {e}')

# P02 plug-in type ids, categories and classes (all suites that add or change plug-ins)
types = {r['id']: r for r in copy_rows('pluggable_task_type')}
for tid, cat, cls in [('21', '6', 'PaymentFakeTask'), ('37', '5', 'ProRateOrderPeriodTask'),
                      ('38', '4', 'DailyProRateCompositionTask'), ('40', '17', 'RefundOnCancelTask'),
                      ('41', '17', 'CancellationFeeRulesTask'), ('42', '6', 'PaymentFilterTask'),
                      ('86', '4', 'SimpleTaxCompositionTask'), ('87', '24', 'BasicAgeingTask'), ('88', '22', 'AgeingProcessTask')]:
    r = types.get(tid)
    c.require(r is not None and r['category_id'] == cat and r['class_name'].endswith('.' + cls),
              f'P02: plug-in type {tid} is not {cls} in category {cat}: {r}')

# P03 user statuses 1-4 can log in, 5-8 cannot (AST, AGE)
for r in copy_rows('generic_status'):
    if r['dtype'] == 'user_status':
        want = '1' if int(r['status_value']) <= 4 else '0'
        c.require(r['can_login'] == want, f'P03: user status {r["status_value"]} can_login {r["can_login"]}, expected {want}')

# P04 labels the oracles read (AST, AGE, PAY)
tables = {r['name']: r['id'] for r in copy_rows('jbilling_table')}
labels = {(r['table_id'], r['foreign_id']): r['content'] for r in copy_rows('international_description')
          if r['psudo_column'] == 'description' and r['language_id'] == '1'}
for table, fid, text in [('order_status', '4', 'Suspended (auto)'), ('order_status', '3', 'Suspended'),
                         ('user_status', '2', 'Overdue'), ('user_status', '3', 'Overdue 2'), ('user_status', '5', 'Suspended'),
                         ('user_status', '8', 'Deleted'), ('payment_result', '1', 'Successful'), ('payment_result', '2', 'Failed'),
                         ('payment_result', '3', 'Processor unavailable'), ('payment_result', '4', 'Entered')]:
    c.require(labels.get((tables.get(table), fid)) == text, f'P04: label {table} {fid} is not "{text}"')

# P05 CHF (7) has a 1.23 system-default rate; USD (1) has none and is the pivot (CUR)
rates = copy_rows('currency_exchange')
c.require(any(r['entity_id'] == '0' and r['currency_id'] == '7' and float(r['rate']) == 1.23 for r in rates),
          'P05: no system-default CHF rate of 1.23')
c.require(not any(r['entity_id'] == '0' and r['currency_id'] == '1' for r in rates), 'P05: USD unexpectedly has a system rate row')
has('P05', 'CUR', S + 'item/CurrencyBL.java', r'if \(currencyId\.equals\(1\)\)', r'exchangeDas\.findExchange\(0, currencyId\)',
    r'if \(dto\.getRate\(\) != null\)', r'sysRate\.setEntityId\(SYSTEM_RATE_ENTITY_ID\)')

# P06 preference defaults: pro-rating on, blacklist off (PRO, BLK)
prefs = {r['id']: r['def_value'] for r in copy_rows('preference_type')}
c.require(prefs.get('42') == '1', f'P06: preference 42 default is {prefs.get("42")}, expected 1')
c.require(prefs.get('43') == '0', f'P06: preference 43 default is {prefs.get("43")}, expected 0')

# P07 what sign-up gives a new company (section 3 baseline, all suites)
ED = 'src/groovy/com/sapienter/jbilling/client/EntityDefaults.groovy'
has('P07', 'all', ED, r'new OrderPeriodDTO\(company: company, value: 1, periodUnit: new PeriodUnitDTO\(Constants\.PERIOD_UNIT_MONTH\)\)',
    r'new AgeingEntityStepDTO\(company: company, userStatus: new UserStatusDAS\(\)\.find\(UserDTOEx\.STATUS_ACTIVE\), days: 0\)',
    r'PluggableTaskTypeDTO\(21\)[^\n]*\n[^\n]*name: \'all\', strValue: \'yes\'',
    r'PREFERENCE_GRACE_PERIOD\), value: 5', r'generateReport: 1', r'maximumPeriods: 1',
    r'PAYMENT_METHOD_CHEQUE', r'PAYMENT_METHOD_VISA', r'PAYMENT_METHOD_MASTERCARD',
    r'PluggableTaskTypeDTO\(87\)', r'PluggableTaskTypeDTO\(88\)', r'PluggableTaskTypeDTO\(7\)', r'PluggableTaskTypeDTO\(4\)')
has('P07', 'all', ED, r'PluggableTaskTypeDTO\((37|38|40|41|42|86)\)', absent=True)
c.require(len(re.findall(r'new AgeingEntityStepDTO', src(ED) or '')) == 1, 'P07: sign-up creates more than one ageing step')

# P08 fake processor outcome by last card digit (PAY)
has('P08', 'PAY', S + 'pluggableTask/PaymentFakeTask.java',
    r"case '2':\s*case '4':\s*case '6':\s*case '8':\s*return Constants\.RESULT_OK;",
    r"case '1':\s*case '3':\s*case '5':\s*case '7':\s*case '9':\s*return Constants\.RESULT_FAIL;",
    r'default:\s*return Constants\.RESULT_UNAVAILABLE;')
has('P08', 'PAY', S + 'payment/PaymentBL.java', r'if \(processorUnavailable\) \{\s*retValue = Constants\.RESULT_UNAVAILABLE;',
    r'retValue\.equals\(Constants\.RESULT_OK\) \|\| retValue\.equals\(Constants\.RESULT_ENTERED\)\) \{\s*payment\.setBalance\(payment\.getAmount\(\)\);')

# P09 shipped cancellation-fee rules only know product ids 1 and 24 (FEE, decision 3)
has('P09', 'FEE', 'descriptors/rules/CancelFees.drl', r'OrderLineDTO\( itemId == 1, \$quantity : quantity \)', r'order\.applyFee\(24, \$quantity\)')

# P10 ageing screen: hidden fixed welcome message, grace field, digits-only days (CFG)
has('P10', 'CFG', 'grails-app/views/config/aging/_form.gsp', r'value="placeholder_text" name="obj\[\$\{iter\}\]\.welcomeMessage"',
    r'name="gracePeriod"', r'48')
has('P10', 'CFG', S + 'process/AgeingBL.java', r'for \(int f = 1; f < steps\.length; f\+\+\)', r'steps\[f\]\.setInUse\(true\)',
    r'config\.ageing\.error\.null\.message', r'config\.ageing\.error\.zero\.days', r'config\.ageing\.error\.lastDay',
    r'if \(steps\[f\]\.getDays\(\) <= 0 \)', r'else \{steps\[f\]\.setDays\(0\);\}')

# P11 ageing decisions as implemented (AGE, AST)
BAT = S + 'process/task/BasicAgeingTask.java'
has('P11', 'AGE, AST', BAT, r'if \(calendar\.getTime\(\)\.before\(today\)\)',
    r'if \(calendar\.getTime\(\)\.equals\(today\) \|\| calendar\.getTime\(\)\.before\(today\)\)',
    r'STATUS_DELETED\) \{\s*LOG\.debug\("Deleting user[^;]*;\s*new UserBL\(user\.getId\(\)\)\.delete\(executorId\);\s*return;',
    r'if \(couldLogin && status\.getCanLogin\(\) == 0\)', r'if \(!couldLogin && status\.getCanLogin\(\) == 1\)',
    r'ORDER_STATUS_SUSPENDED_AGEING', r'stepStatusId\.compareTo\(currentStatusId\) > 0')
has('P11', 'AGE', S + 'user/db/UserDAS.java', r'a\.userStatus\.id > " \+ UserDTOEx\.STATUS_ACTIVE',
    r'a\.userStatus\.id <> " \+ UserDTOEx\.STATUS_DELETED', r'a\.customer\.excludeAging = 0')

# P12 ageing runs only from the scheduled plug-in, on the system clock, scheduled at startup (AGE, decision 5)
has('P12', 'AGE', S + 'process/task/AgeingProcessTask.java', r'extends AbstractBackwardSimpleScheduledTask',
    r'reviewUsersStatus\(getEntityId\(\), new Date\(\)\)', r'if \(useProperties\(\)\)')
has('P12', 'AGE', S + 'process/task/AbstractSimpleScheduledTask.java', r'new ParameterDescription\("start_time"',
    r'new ParameterDescription\("interval"')
has('P12', 'AGE', S + 'util/Bootstrap.java', r'public void init\(\) \{\s*scheduleBatchJobs\(\);\s*schedulePluggableTasks\(\);',
    r'for \(CompanyDTO entity : new CompanyDAS\(\)\.findEntities\(\)\)')

# P13 a status edit on the customer screen runs the ageing status code (AST)
has('P13', 'AST', S + 'user/UserBL.java', r'age\.setUserStatus\(executorId, user\.getUserId\(\), dto\.getStatusId\(\)')
has('P13', 'AST', 'grails-app/views/customer/edit.gsp', r'<g:userStatus name="user\.statusId"')
has('P13', 'AST', 'grails-app/controllers/jbilling/OrderBuilderController.groovy',
    r'OrderStatusDTO\.list\(\)\.findAll \{ it\.id != Constants\.ORDER_STATUS_SUSPENDED_AGEING \}')

# P14 date-range validation parses Date.toString() text; parse failure means invalid (ORD)
has('P14', 'ORD', S + 'order/validator/DateRangeValidator.java', r'new SimpleDateFormat\("EEE MMM d HH:mm:ss zzz yyyy"\)',
    r'catch \(ParseException e\) \{[^}]*\}\s*return false;')

# P15 refund-on-cancel path behind "already invoiced" (INV)
has('P15', 'INV', S + 'order/OrderBL.java', r'if \(isDateInvoiced\(to\)\)', r'new PeriodCancelledEvent\(',
    r'updateActiveUntil\(executorId, dto\.getActiveUntil\(\), dto\);')
has('P15', 'INV', S + 'order/task/RefundOnCancelTask.java', r'PeriodCancelledEvent\.class')

# P16 invoice due date: order override, else customer, else billing configuration (AGE back-dated invoices)
has('P16', 'AGE', S + 'order/OrderBL.java', r'if \(order\.getDueDateValue\(\) == null\)',
    r'getCustomer\(\)\.getDueDateValue\(\) == null', r'retValue\.setUnitId\(order\.getDueDateUnitId\(\)\);')
has('P16', 'AGE', 'grails-app/views/orderBuilder/_details.gsp', r'name="dueDateUnitId"', r'Constants\.PERIOD_UNIT_DAY')
has('P16', 'AGE', 'grails-app/views/billingconfiguration/_form.gsp', r'name="nextRunDate"', r'name="generateReport"',
    r'name="invoiceDateProcess"')

# P17 one-time orders have zero days in cycle; pro-rating needs preference 42 (PRO)
has('P17', 'PRO', S + 'pluggableTask/BasicOrderPeriodTask.java', r'new PeriodOfTime\(null, null, 0, 1\)')
has('P17', 'PRO', S + 'process/task/DailyProRateCompositionTask.java', r'if \(period\.getDaysInCycle\(\) == 0\)',
    r'if \(period\.getDaysInCycle\(\) == period\.getDaysInPeriod\(\)\)')
has('P17', 'PRO', S + 'process/task/ProRateOrderPeriodTask.java', r'PREFERENCE_USE_PRO_RATING', r'if \(pref\.getInt\(\) == 0\)')
has('P17', 'PRO, INV', 'grails-app/controllers/jbilling/OrderController.groovy', r'def generateInvoice = \{')

# P18 tax plug-in parameters have no form field; the save action accepts any plg-parm-* field (TAX, decision 2)
has('P18', 'TAX', S + 'process/task/SimpleTaxCompositionTask.java', r'"tax_item_id"', r'"custom_contact_field_id"',
    r'Tax line for percentage tax item ', r'Tax line with flat price for tax item ')
has('P18', 'TAX', S + 'process/task/SimpleTaxCompositionTask.java', r'ParameterDescription', absent=True)
has('P18', 'TAX', 'grails-app/controllers/jbilling/PluginController.groovy', r'key\.startsWith\("plg-parm-"\)',
    r'getParameterDescriptions\(\)')

# P19 UI-created customers always get a primary contact (TAX-07 needs SQL)
has('P19', 'TAX', 'src/groovy/com/sapienter/jbilling/client/user/UserHelper.groovy', r'def primaryContact = new ContactWS\(\)',
    r'bindData\(primaryContact, params, "contact-\$\{primaryContactTypeId\}"\)')

# P20 blacklist matches show only when preference 43 names a plug-in (BLK)
has('P20', 'BLK', S + 'payment/blacklist/BlacklistBL.java', r'if \(blacklistPluginId == 0\) \{\s*// blacklist isn\'t enabled\s*return null;')
has('P20', 'BLK', S + 'payment/tasks/PaymentFilterTask.java', r'new ParameterDescription\("enable_filter_user_id"')
has('P20', 'BLK', 'grails-app/views/customerInspector/inspect.gsp', r'<g:if test="\$\{blacklistMatches\}">',
    r'controller="blacklist" action="user"')
has('P20', 'BLK', 'grails-app/controllers/jbilling/BlacklistController.groovy', r'bl\.setUserBlacklisted\(')

# P21 jBilling's JVM formats dates in English, as the date-range validator expects (ORD)
java = os.path.join(os.path.dirname(JBILLING_SRC), 'jdk7', 'bin', 'java.exe')
try:
    out = subprocess.run([java, '-XshowSettings:properties', '-version'], capture_output=True, text=True).stderr
    c.require(re.search(r'user\.language = en\b', out) is not None, 'P21: jBilling JVM default language is not English')
except OSError as e:
    c.require(False, f'P21: cannot run {java}: {e}')

c.finish('premise verification passed', '21 premise groups checked against jBilling 748ed1d source and shipped data')
