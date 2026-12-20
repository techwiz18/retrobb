"""Tokens died on arrival on a live board whose used_at columns defaulted to
the TEXT 'NULL' (a hand-built or imported table): every lookup tests
`used_at IS NULL`, which that default makes false, so reset and verification
links read "invalid or expired" and older links were never retired.

Simulated by giving the three used_at columns that default; the migration
must restore a real NULL default and repair the rows already written. The
reset page is the end-to-end witness: a freshly issued token must open.
"""
import hashlib, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, login, sql, migrate

TABLES = ['password_resets', 'email_verifications', 'mfa_recovery_codes']
TOKEN = 'ab' * 32
HASH = hashlib.sha256(TOKEN.encode()).hexdigest()

admin = session()
login(admin, 'admin', 'admin123')


INSERTS = {
    'password_resets': "(user_id, token_hash, expires_at, created_at) VALUES (%(u)s, 'probe', 'x', 'x')",
    'email_verifications': "(user_id, token_hash, expires_at, created_at) VALUES (%(u)s, 'probe', 'x', 'x')",
    'mfa_recovery_codes': "(user_id, code_hash, created_at) VALUES (%(u)s, 'probe', 'x')",
}


def default_is_real_null(table):
    """Insert a row that omits used_at and see what the column defaulted to."""
    col = 'code_hash' if table == 'mfa_recovery_codes' else 'token_hash'
    uid = sql("SELECT id FROM users WHERE username='admin'")
    sql("DELETE FROM %s WHERE %s='probe'" % (table, col))
    sql("INSERT INTO %s %s" % (table, INSERTS[table] % {'u': uid}))
    res = sql("SELECT used_at IS NULL FROM %s WHERE %s='probe'" % (table, col))
    sql("DELETE FROM %s WHERE %s='probe'" % (table, col))
    return res == '1'


def reset_page_opens():
    html = get(session(), '/reset-password?token=' + TOKEN)[2]
    return 'name="token"' in html and 'invalid or expired' not in html


def issue_row():
    uid = sql("SELECT id FROM users WHERE username='admin'")
    sql("DELETE FROM password_resets WHERE token_hash='%s'" % HASH)
    sql("INSERT INTO password_resets (user_id, token_hash, expires_at, created_at) "
        "VALUES (%s, '%s', DATE_FORMAT(NOW() + INTERVAL 1 HOUR, '%%Y-%%m-%%d %%H:%%i:%%s'), "
        "DATE_FORMAT(NOW(), '%%Y-%%m-%%d %%H:%%i:%%s'))" % (uid, HASH))


try:
    for t in TABLES:
        sql("ALTER TABLE %s MODIFY used_at VARCHAR(32) NULL DEFAULT 'NULL'" % t)
    issue_row()
    check('broken default: a fresh token reads as already used (the bug)',
          not default_is_real_null('password_resets') and sql("SELECT used_at FROM password_resets WHERE token_hash='%s'" % HASH) == 'NULL'
          and not reset_page_opens())

    migrate(admin)

    for t in TABLES:
        check('%s: a row omitting used_at gets a real NULL' % t, default_is_real_null(t))
    check('existing never-used row repaired to SQL NULL',
          sql("SELECT used_at IS NULL FROM password_resets WHERE token_hash='%s'" % HASH) == '1')
    check('repaired token opens the reset page', reset_page_opens())

    issue_row()
    check('new token after the repair opens the reset page', reset_page_opens())

    sql("UPDATE password_resets SET used_at='2026-01-01 00:00:00' WHERE token_hash='%s'" % HASH)
    migrate(admin)
    check('a genuinely used token keeps its timestamp',
          sql("SELECT used_at FROM password_resets WHERE token_hash='%s'" % HASH) == '2026-01-01 00:00:00')
    check('a used token stays rejected', not reset_page_opens())
finally:
    sql("DELETE FROM password_resets WHERE token_hash='%s'" % HASH)
    migrate(admin)
finish()
