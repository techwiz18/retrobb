"""Plugin migrations run only for enabled plugins (issue #296).

A staged (disabled) plugin's SQL files are never applied by the migrator and
are not reported as pending, whether the plugin was hand-copied or installed
from a zip. Enabling it surfaces the pending migration and the next Database
updates applies only the files not already recorded. Invalid directories stay
skipped. Staging/install itself writes no SQL.
"""
import io
import os
import shutil
import sys
import urllib.error
import urllib.request
import uuid
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE, ROOT, csrf, get, login, migrate, post, session, sql

PLUGINS = os.path.join(ROOT, 'plugins')
PID = os.getpid()
DIRP = 'zz296dir%d' % PID
UPP = 'zz296zip%d' % PID
BADP = 'zz296bad%d' % PID
BANNER = 'The database is behind'
MARK = 'zz296-mark-%s' % DIRP
T1 = 'zz296_t1_%d' % PID
T2 = 'zz296_t2_%d' % PID
T3 = 'zz296_t3_%d' % PID
T4 = 'zz296_t4_%d' % PID
made = [DIRP, BADP]


def plugin_json(name):
    return '{"id":"%s","name":"%s","version":"1.0","description":"t","author":"t"}' % (name, name)


def footer(marker):
    return ("<?php\ndeclare(strict_types=1);\nuse RetroBB\\Core\\Hooks;\n"
            "Hooks::add_action('footer', function () { echo '<span id=\"%s\">%s</span>'; });\n"
            % (marker, marker))


def write_plugin(name, valid=True, migrations=None):
    d = os.path.join(PLUGINS, name)
    made.append(d)
    os.makedirs(os.path.join(d, 'migrations'))
    if valid:
        with open(os.path.join(d, 'plugin.json'), 'w') as f:
            f.write(plugin_json(name))
        with open(os.path.join(d, 'bootstrap.php'), 'w') as f:
            f.write(footer('zz296-mark-' + name))
    else:
        with open(os.path.join(d, 'plugin.json'), 'w') as f:
            f.write(plugin_json('other-name'))
        with open(os.path.join(d, 'bootstrap.php'), 'w') as f:
            f.write('<?php\n')
    for fname, text in (migrations or {}).items():
        with open(os.path.join(d, 'migrations', fname), 'w') as f:
            f.write(text)


def sql_file(table):
    return 'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY) ENGINE=InnoDB;\n' % table


def table_exists(table):
    return sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() "
               "AND table_name='%s'" % table) == '1'


def row_state(name):
    return sql("SELECT COUNT(*), COALESCE(MAX(enabled), -1) FROM plugins WHERE name='%s'" % name)


def banner(op):
    return BANNER in get(op, '/admin')[2]


def enable(op, name):
    page = get(op, '/admin/plugins')[2]
    post(op, '/admin/plugin/' + name, {'csrf': csrf(page)})


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in entries.items():
            z.writestr(zipfile.ZipInfo(name), text)
    return buf.getvalue()


def upload(op, data):
    html = get(op, '/admin/plugins')[2]
    boundary = uuid.uuid4().hex
    parts = [
        ('--%s\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n%s\r\n' % (boundary, csrf(html))).encode(),
        ('--%s\r\nContent-Disposition: form-data; name="plugin_zip"; filename="plugin.zip"\r\n'
         'Content-Type: application/zip\r\n\r\n' % boundary).encode() + data + b'\r\n',
        ('--%s--\r\n' % boundary).encode(),
    ]
    req = urllib.request.Request(BASE + '/admin/plugins/upload', data=b''.join(parts), headers={
        'Content-Type': 'multipart/form-data; boundary=' + boundary})
    try:
        return op.open(req).status
    except urllib.error.HTTPError as e:
        return e.code


admin = session()
login(admin, 'admin', 'admin123')

try:
    migrate(admin)
    check('baseline: no pending banner', not banner(admin))
    before_tables = all(not table_exists(t) for t in (T1, T2, T3, T4))

    # --- hand-copied disabled plugin: no SQL, no pending banner ------------
    write_plugin(DIRP, migrations={'001_first.sql': sql_file(T1)})
    check('disabled plugin is not enabled', row_state(DIRP) == '0\t-1', row_state(DIRP))
    check('disabled-only pending migration does not trigger the banner', not banner(admin))
    migrate(admin)
    check('migrator applies no SQL for a disabled plugin', not table_exists(T1))
    check('disabled plugin migration is not recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % DIRP) == '0')
    check('disabled plugin does not load', MARK not in get(admin, '/')[2])

    # --- enabling surfaces and applies only unapplied files ----------------
    enable(admin, DIRP)
    check('enabled plugin stored on', row_state(DIRP) == '1\t1', row_state(DIRP))
    check('enabling surfaces the pending migration as a banner', banner(admin))
    migrate(admin)
    check('enabled plugin migration is applied', table_exists(T1))
    check('enabled plugin migration is recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % DIRP) == '1')
    check('banner clears after the migration runs', not banner(admin))
    check('enabled plugin loads', MARK in get(admin, '/')[2])

    # A later migration arriving while disabled waits, then runs on its own.
    enable(admin, DIRP)
    check('plugin disabled again', row_state(DIRP) == '1\t0', row_state(DIRP))
    with open(os.path.join(PLUGINS, DIRP, 'migrations', '002_second.sql'), 'w') as f:
        f.write(sql_file(T2))
    check('new migration on a disabled plugin does not trigger the banner', not banner(admin))
    migrate(admin)
    check('new migration on a disabled plugin is not applied', not table_exists(T2))
    check('only the earlier migration is recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % DIRP) == '1')
    enable(admin, DIRP)
    check('re-enabling surfaces the new migration', banner(admin))
    migrate(admin)
    check('re-enabling applies only the unapplied file', table_exists(T2))
    check('per-plugin migration ledger now has both files',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % DIRP) == '2')

    # --- invalid directory remains skipped entirely -------------------------
    write_plugin(BADP, valid=False, migrations={'001_bad.sql': sql_file(T3)})
    check('invalid directory with a migration does not trigger the banner', not banner(admin))
    migrate(admin)
    check('invalid plugin migration is skipped', not table_exists(T3))
    check('invalid plugin migration is not recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % BADP) == '0')

    # --- zip upload stages disabled and writes no SQL -----------------------
    up_marker = 'zz296-mark-' + UPP
    zdata = make_zip({
        UPP + '/plugin.json': plugin_json(UPP),
        UPP + '/bootstrap.php': footer(up_marker),
        UPP + '/migrations/001_zip.sql': sql_file(T4),
    })
    code = upload(admin, zdata)
    check('zip upload succeeds', code == 200 and os.path.isdir(os.path.join(PLUGINS, UPP)), code)
    check('uploaded plugin is staged disabled with no state row', row_state(UPP) == '0\t-1', row_state(UPP))
    check('installing a disabled plugin writes no SQL', not table_exists(T4))
    check('uploaded plugin with migration is not reported pending', not banner(admin))
    migrate(admin)
    check('migrator applies no SQL for the staged upload', not table_exists(T4))
    check('uploaded plugin migration is not recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='%s'" % UPP) == '0')
    check('uploaded plugin is not loaded', up_marker not in get(admin, '/')[2])
    enable(admin, UPP)
    check('enabling the uploaded plugin surfaces its migration', banner(admin))
    migrate(admin)
    check('enabled uploaded plugin migration is applied', table_exists(T4))
    check('enabled uploaded plugin loads after migrating', up_marker in get(admin, '/')[2])
    check('unused tables stayed absent',
          before_tables and not table_exists(T3))
finally:
    for name in made:
        shutil.rmtree(os.path.join(PLUGINS, name), ignore_errors=True)
    if os.path.isdir(os.path.join(PLUGINS, UPP)):
        try:
            page = get(admin, '/admin/plugins')[2]
            post(admin, '/admin/plugin/%s/uninstall' % UPP, {'csrf': csrf(page)})
        except Exception:
            pass
    for name in (DIRP, UPP, BADP):
        sql("DELETE FROM plugins WHERE name='%s'" % name)
        sql("DELETE FROM plugin_migrations WHERE plugin='%s'" % name)
        sql("DELETE FROM modlog WHERE detail LIKE '%%%s%%'" % name)
    for table in (T1, T2, T3, T4):
        sql('DROP TABLE IF EXISTS `%s`' % table)
    migrate(admin)

finish()
