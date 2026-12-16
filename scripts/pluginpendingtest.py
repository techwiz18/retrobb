"""Admin banner reports pending plugin migrations (#175, spec #168).

The full pending check is true when core is behind or any VALID plugin
directory (enabled or not) holds a migration file with no plugin_migrations
row. Invalid directories are ignored, as Migrator::run() ignores them. Visitors
are never closed out by a plugin-only pending state."""
import os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE as base, ROOT, session, get, post, csrf, login, sql

PLUGINS = os.path.join(ROOT, 'plugins')
PID = os.getpid()
GOOD = 'pend%dgood' % PID
BAD = 'pend%dbad' % PID
BANNER = 'The database is behind'
made = []


def plugin(name, valid):
    d = os.path.join(PLUGINS, name)
    made.append(d)
    os.makedirs(os.path.join(d, 'migrations'))
    with open(os.path.join(d, 'migrations', '001_t.sql'), 'w') as f:
        f.write('CREATE TABLE IF NOT EXISTS `%s_t` (id INT) ENGINE=InnoDB;\n' % name)
    if valid:
        with open(os.path.join(d, 'plugin.json'), 'w') as f:
            f.write('{"id":"%s","version":"1.0","description":"t","author":"t"}' % name)
        with open(os.path.join(d, 'bootstrap.php'), 'w') as f:
            f.write('<?php\n')


def banner(op):
    return BANNER in get(op, '/admin')[2]


admin = session()
login(admin, 'admin', 'admin123')
guest = session()

try:
    # Start from a fully migrated board.
    _, _, page = get(admin, '/admin/maintenance')
    post(admin, '/admin/migrate', {'csrf': csrf(page)})
    check('baseline: no banner on a migrated board', not banner(admin))

    plugin(BAD, False)
    check('invalid plugin directory with migrations does not trigger it', not banner(admin))

    plugin(GOOD, True)
    check('valid (staged-disabled) plugin with unapplied migration shows the banner', banner(admin))
    st, _, body = get(guest, '/')
    check('visitor is not closed out and sees no banner', st == 200 and BANNER not in body, st)

    _, _, page = get(admin, '/admin/maintenance')
    post(admin, '/admin/migrate', {'csrf': csrf(page)})
    check('plugin migration recorded by Database updates',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % GOOD) == '1')
    check('banner disappears after Database updates', not banner(admin))
    check('invalid plugin migration never recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % BAD) == '0')
finally:
    for d in made:
        shutil.rmtree(d, ignore_errors=True)
    for n in (GOOD, BAD):
        sql("DROP TABLE IF EXISTS `%s_t`" % n)
        sql("DELETE FROM plugin_migrations WHERE plugin='%s'" % n)
        sql("DELETE FROM plugins WHERE name='%s'" % n)

finish()
