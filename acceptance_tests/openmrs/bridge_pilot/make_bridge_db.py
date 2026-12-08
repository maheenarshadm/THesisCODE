"""Creates (or re-creates) the pilot database `openmrs_bridge` as an exact copy of OpenMRS's `openmrs` database.

    python make_bridge_db.py

The first run dumps `openmrs` to db/openmrs_before_pilot.sql (kept as the backup of the acceptance-test
database); later runs reuse that dump, so `openmrs_bridge` always starts from the same state. `openmrs` itself
is only read.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import omdb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DUMP = os.path.join(HERE, 'db', 'openmrs_before_pilot.sql')
os.makedirs(os.path.dirname(DUMP), exist_ok=True)

if not os.path.exists(DUMP):
    code, out, err = omdb.run('mariadb-dump.exe', ['--single-transaction', '--routines', '--triggers', 'openmrs'],
                              root=True)
    if code:
        sys.exit(err)
    with open(DUMP, 'w', encoding='utf-8') as f:
        f.write(out)
    print(f'dumped openmrs -> {DUMP} ({os.path.getsize(DUMP) // 1024} KB)')

user = omdb._creds()['db_openmrs_user']
code, out, err = omdb.run('mariadb.exe', ['-e', 'DROP DATABASE IF EXISTS openmrs_bridge; '
                                          'CREATE DATABASE openmrs_bridge CHARACTER SET utf8mb4; '
                                          f"GRANT ALL PRIVILEGES ON openmrs_bridge.* TO '{user}'@'localhost'; "
                                          'FLUSH PRIVILEGES;'], root=True)
if code:
    sys.exit(err)
with open(DUMP, encoding='utf-8') as f:
    code, out, err = omdb.run('mariadb.exe', ['openmrs_bridge'], stdin=f.read(), root=True)
if code:
    sys.exit(err)
n = omdb.query("select count(*) from information_schema.tables where table_schema='openmrs_bridge'")[0][0]
p = omdb.query('select count(*) from person', db='openmrs_bridge')[0][0]
print(f'openmrs_bridge re-created from the dump: {n} tables, {p} persons')
