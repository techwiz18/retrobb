"""Update closure (#174): while the core schema is behind the files, non-staff
get a 503 with Retry-After and a fixed notice (never the owner's custom
message); staff browse normally with the banner; sign-in and logout stay
open; running Database updates lifts it with no other action."""
import os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE as base, session, get, login, migrate as _migrate, sql

FIXED = 'The board is being updated and will be back shortly'
CUSTOM = 'Custom owner message, should not appear during an update.'
BANNER = 'Run Database updates'


def fetch(op, path):
    try:
        r = op.open(base + path)
        return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def migrate():
    _migrate(admin)


def behind():
    sql("REPLACE INTO settings (`key`, `value`) VALUES ('schema_level', '000_behind.sql')")


admin = session()
login(admin, 'admin', 'admin123')
guest = session()
prior_closed = sql("SELECT `value` FROM settings WHERE `key`='board_closed'")
prior_msg = sql("SELECT `value` FROM settings WHERE `key`='board_closed_message'")

try:
    migrate()
    status, _, _ = fetch(guest, '/')
    check('schema current: guest browses normally', status == 200, status)

    behind()
    status, headers, body = fetch(guest, '/')
    check('behind: guest gets 503', status == 503, status)
    check('behind: Retry-After header', headers.get('Retry-After') is not None)
    check('behind: fixed notice shown', FIXED in body)
    check('behind: title and heading agree', 'Board updating —' in body and 'Board closed' not in body)
    check('behind: login stays open', fetch(guest, '/login')[0] == 200)
    check('behind: logout stays open', fetch(guest, '/logout')[0] != 503)

    status, _, body = fetch(admin, '/')
    check('behind: staff browse normally', status == 200, status)
    check('behind: staff see the banner', BANNER in get(admin, '/admin')[2])

    sql("REPLACE INTO settings (`key`, `value`) VALUES ('board_closed', '1'), "
        "('board_closed_message', '%s')" % CUSTOM)
    status, _, body = fetch(guest, '/')
    check('both closures: update notice wins',
          status == 503 and FIXED in body and CUSTOM not in body, status)

    migrate()
    sql("REPLACE INTO settings (`key`, `value`) VALUES ('board_closed', '0')")
    status, _, body = fetch(guest, '/')
    check('after Database updates: closure lifts', status == 200 and FIXED not in body, status)
finally:
    sql("REPLACE INTO settings (`key`, `value`) VALUES ('board_closed', '%s'), "
        "('board_closed_message', '%s')" % (prior_closed or '0', prior_msg.replace("'", "''")))
    migrate()
finish()
