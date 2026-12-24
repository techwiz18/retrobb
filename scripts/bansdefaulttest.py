"""A ban made on a board whose bans.lifted_at defaulted to the TEXT 'NULL' (a
hand-built or imported table) stored that text, so `lifted_at IS NULL` was
false and the ban read as lifted: the member kept logging in and posting.

Simulated by giving lifted_at and expires_at that default. The ban must hold
even before the repair (only a real timestamp lifts one), and migration 033
must restore a real NULL default and reset the rows already written.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql, migrate

REASON = 'bans default test'
admin = session()
login(admin, 'admin', 'admin123')


def ban_member():
    _, _, html = get(admin, '/members/dialup-dan.u3')
    post(admin, '/members/3/ban', {'csrf': csrf(html), 'reason': REASON, 'days': ''})


def member_in():
    s = session()
    login(s, 'dialup_dan', 'password123')
    return 'dialup_dan' in get(s, '/')[2]


def clear():
    sql("DELETE FROM bans WHERE reason='%s'" % REASON)


try:
    clear()
    for col in ('lifted_at', 'expires_at'):
        sql("ALTER TABLE bans MODIFY %s VARCHAR(32) NULL DEFAULT 'NULL'" % col)
    ban_member()
    check('broken default: the app stores the text NULL (the bug)',
          sql("SELECT lifted_at FROM bans WHERE reason='%s'" % REASON) == 'NULL')
    check('the ban still holds before the repair', not member_in())

    migrate(admin)

    check('lifted_at repaired to SQL NULL',
          sql("SELECT lifted_at IS NULL FROM bans WHERE reason='%s'" % REASON) == '1')
    check('expires_at repaired to SQL NULL',
          sql("SELECT expires_at IS NULL FROM bans WHERE reason='%s'" % REASON) == '1')
    check('the ban still holds after the repair', not member_in())

    clear()
    ban_member()
    check('a new ban gets a real NULL lifted_at',
          sql("SELECT lifted_at IS NULL FROM bans WHERE reason='%s'" % REASON) == '1')

    sql("UPDATE bans SET lifted_at='2026-01-01 00:00:00' WHERE reason='%s'" % REASON)
    migrate(admin)
    check('a genuinely lifted ban keeps its timestamp',
          sql("SELECT lifted_at FROM bans WHERE reason='%s'" % REASON) == '2026-01-01 00:00:00')
    check('a lifted ban lets the member in', member_in())
finally:
    clear()
    migrate(admin)
finish()
