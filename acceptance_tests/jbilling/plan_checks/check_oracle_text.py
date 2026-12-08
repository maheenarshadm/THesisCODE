"""G5: every quoted UI text in the test cases exists in jBilling, or is a value the tests type themselves.

Searched: grails-app/i18n/messages.properties, src/java/entityNotifications.properties, every GSP view,
every Java source file, and the labels (international_description) of jBilling's shipped data.
Placeholders written as <...> or ... split a quote into fragments; each fragment of 3+ characters must be found.
"""
import os
import re

from common import JBILLING_SRC, PLAN_MD, Checker, load_cases, read_text

# values the tests themselves enter (product names, custom field name and values)
TEST_DATA = {'yes', 'TRUE', 'no', 'Tax exempt', 'VAT 10%', 'Flat tax'}

c = Checker('oracle text')
c.require(os.path.isdir(JBILLING_SRC), f'jBilling source not found at {JBILLING_SRC}')

parts = []
for rel in ('grails-app/i18n/messages.properties', 'src/java/entityNotifications.properties'):
    parts.append(read_text(os.path.join(JBILLING_SRC, rel)))
for base, exts in (('grails-app/views', '.gsp'), ('src/java', '.java')):
    for root, _dirs, files in os.walk(os.path.join(JBILLING_SRC, base)):
        parts.extend(read_text(os.path.join(root, f)) for f in files if f.endswith(exts))
dump = read_text(os.path.join(JBILLING_SRC, 'sql', 'jbilling_test.sql'))
m = re.search(r'^COPY international_description [^\n]*\n(.*?)^\\\.$', dump, re.S | re.M)
c.require(m is not None, 'international_description block not found in sql/jbilling_test.sql')
if m:
    parts.append(m.group(1))
corpus = '\n'.join(parts)


def fragments(text):
    out = []
    for piece in re.split(r'<[^>]*>|\.\.\.', text):
        piece = piece.strip()
        if len(piece) >= 3:
            out.append(piece)
    return out


def found(text):
    frs = fragments(text)
    return bool(frs) and all(f in corpus for f in frs)


# controls: a known label is found, a one-letter corruption of it is not
c.require(found('Remaining Balance'), 'control failed: known label "Remaining Balance" not found')
c.require(not found('Remaining Balanze'), 'control failed: corrupted label was found')
c.require(not found('zz unknown phrase'), 'control failed: invented phrase was found')

sources = []
_, rows = load_cases()
for r in rows:
    for col in ('arrange', 'act', 'expected', 'notes'):
        sources.append((f'{r["test_id"]}.{col}', r[col]))
md = read_text(PLAN_MD)
for line in md.splitlines():
    if line.startswith('**Action:**'):
        sources.append(('suite setup', line))

checked = 0
for where, text in sources:
    for q in re.findall(r'"([^"]*)"', text):
        checked += 1
        if q in TEST_DATA:
            continue
        c.require(found(q), f'{where}: "{q}" not found in jBilling messages, views, sources or labels')

c.finish('oracle text verification passed', f'{checked} quoted texts checked against jBilling ({len(corpus) // 1024} KiB searched)')
