"""A file-only deploy leaves the database behind the code (live 1.0.0 incident).

The board index reads columns added by newer migrations. When they are missing
the forum query fails; the board must not stay silently empty: an admin gets a
banner pointing at Database updates, and running them (the AdminCP button)
restores the forums and clears the banner. Simulated by dropping the 028
columns and the schema marker; the suite migrates the board back at the end.
"""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql

BANNER = 'Run Database updates'
FORUMS = '/forum/'

admin = session()
login(admin, 'admin', 'admin123')


def forum_links(path='/'):
    return len(set(re.findall(r'href="[^"]*/forum/[^"]+"', get(admin, path)[2])))


def migrate():
    _, _, page = get(admin, '/admin/maintenance')
    post(admin, '/admin/migrate', {'csrf': csrf(page)})


try:
    migrate()
    check('migrated board: forums listed', forum_links() > 0)
    check('migrated board: no banner', BANNER not in get(admin, '/admin')[2])
    sql("DELETE FROM settings WHERE `key`='schema_level'")
    check('marker missing: banner shown', BANNER in get(admin, '/admin')[2])
    migrate()
    check('marker written by migrate: banner gone', BANNER not in get(admin, '/admin')[2])

    sql('ALTER TABLE topics DROP COLUMN deleted_at, DROP COLUMN deleted_by, DROP COLUMN deleted; '
        'ALTER TABLE posts DROP COLUMN deleted_at, DROP COLUMN deleted_by, DROP COLUMN deleted; '
        "DELETE FROM settings WHERE `key`='schema_level'")
    check('stale schema: forum list empty (the incident)', forum_links() == 0)
    check('stale schema: admin sees the banner', BANNER in get(admin, '/admin')[2])
    migrate()
    check('after Database updates: forums back', forum_links() > 0)
    check('after Database updates: banner gone', BANNER not in get(admin, '/admin')[2])
finally:
    migrate()
finish()
