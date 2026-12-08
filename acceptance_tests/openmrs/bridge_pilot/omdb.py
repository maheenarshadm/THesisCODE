"""MariaDB access for the OpenMRS (C03) BRIDGE pilot, through the SUT's own mariadb.exe client.

Credentials are read from openmrs_env\\test-credentials.properties and passed through a temporary
defaults file (never printed, never on the command line).
"""
import os
import subprocess
import tempfile

ENV = r'D:\thesis_revision\case_study_3_openmrs\openmrs_env'
BIN = os.path.join(ENV, 'mariadb', 'bin')


def _creds():
    c = {}
    with open(os.path.join(ENV, 'test-credentials.properties'), encoding='utf-8-sig') as f:
        for line in f:
            if '=' in line and not line.startswith('#'):
                k, v = line.rstrip('\n').split('=', 1)
                c[k.strip()] = v.strip()
    return c


def _defaults_file(root=False):
    c = _creds()
    user, pw = ('root', c['db_root_password']) if root else (c['db_openmrs_user'], c['db_openmrs_password'])
    fd, path = tempfile.mkstemp(suffix='.cnf', dir=os.path.join(ENV, 'tmp'))
    with os.fdopen(fd, 'w') as f:
        f.write(f'[client]\nuser={user}\npassword={pw}\nhost=localhost\nport=3307\nprotocol=TCP\n')
    return path


def run(exe, args, stdin=None, root=False):
    cnf = _defaults_file(root)
    try:
        p = subprocess.run([os.path.join(BIN, exe), f'--defaults-extra-file={cnf}'] + list(args),
                           input=stdin, capture_output=True, text=True, encoding='utf-8')
        return p.returncode, p.stdout, p.stderr
    finally:
        os.remove(cnf)


def query(sql, db='openmrs', root=False):
    """Rows as lists of strings (NULL -> None)."""
    code, out, err = run('mariadb.exe', ['-N', '-B', '--raw', db, '-e', sql], root=root)
    if code:
        raise RuntimeError(err.strip())
    rows = []
    for line in out.splitlines():
        rows.append([None if v == 'NULL' else v for v in line.split('\t')])
    return rows


def script(sql_text, db='openmrs', root=False, force=True):
    """Runs a SQL script; with force, continues after errors. Returns (code, stdout, stderr)."""
    args = ['-N', '-B']
    if force:
        args.append('--force')
    return run('mariadb.exe', args + [db], stdin=sql_text, root=root)
