"""Plugin staging, identity validation, backfill and migrations (issue #28).

New directories are inert until a super admin enables them; invalid manifests
never load and never take the board or AdminCP down; the one-time backfill
keeps currently installed plugins on and preserves an explicit disable.

Run against the disposable board: RETROBB_TEST_BASE / RETROBB_TEST_DB.
"""
import http.cookiejar
import glob
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, 'storage', 'test-config.php')
PLUGINS = os.path.join(ROOT, 'plugins')
MARKER_KEY = 'plugins_backfill_done'
PID = os.getpid()


def sh(*args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True)


def sql(q):
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', q], capture_output=True, text=True,
                       cwd=ROOT, env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()


def migrate():
    r = sh('docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php',
           '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php', 'bin/migrate.php')
    if r.returncode != 0:
        note('migrate failed: ' + (r.stdout + r.stderr).strip()[-400:])
    return r.returncode == 0


def session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def csrf(html):
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    return m.group(1) if m else ''


def login(op):
    html = op.open(base + '/login').read().decode()
    op.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
        {'csrf': csrf(html), 'login': 'admin', 'password': 'admin123'}).encode()))


def get(op, path):
    try:
        return op.open(base + path).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code


def post(op, formpage, path, fields=None):
    fields = dict(fields or {})
    html = op.open(base + formpage).read().decode()
    fields['csrf'] = csrf(html)
    try:
        return op.open(urllib.request.Request(base + path,
            data=urllib.parse.urlencode(fields).encode())).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code


def setting(key):
    return sql("SELECT `value` FROM settings WHERE `key`='%s'" % key)


def row_state(name):
    return sql("SELECT COUNT(*), COALESCE(MAX(enabled), -1) FROM plugins WHERE name='%s'" % name)


def table_exists(table):
    return sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() "
               "AND table_name='%s'" % table) == '1'


def write_plugin(folder, manifest, bootstrap, migrations=None, files=None):
    d = os.path.join(PLUGINS, folder)
    os.makedirs(d, exist_ok=True)
    if manifest is not None:
        with open(os.path.join(d, 'plugin.json'), 'w') as f:
            f.write(manifest)
    if bootstrap is not None:
        with open(os.path.join(d, 'bootstrap.php'), 'w') as f:
            f.write(bootstrap)
    if migrations:
        os.makedirs(os.path.join(d, 'migrations'), exist_ok=True)
        for name, sqltext in migrations.items():
            with open(os.path.join(d, 'migrations', name), 'w') as f:
                f.write(sqltext)
    for name, text in (files or {}).items():
        path = os.path.join(d, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            f.write(text)


def manifest(pid_name, ident=None, extra=''):
    ident = pid_name if ident is None else ident
    return '{"id":"%s","name":"%s","version":"0","description":"probe","author":"test"%s}' % (
        ident, pid_name, extra)


def footer(value):
    return ("<?php\ndeclare(strict_types=1);\nuse RetroBB\\Core\\Hooks;\n"
            "Hooks::add_action('footer', function () { echo '<span id=\"%s\">%s</span>'; });\n"
            % (value, value))


stage = 'zz28-stage-%d' % PID
mismatch = 'zz28-mismatch-%d' % PID
nomanifest = 'zz28-nomanifest-%d' % PID
noboot = 'zz28-noboot-%d' % PID
broken = 'zz28-broken-%d' % PID
legacy = 'zz28-legacy-%d' % PID
noid = 'zz28-noid-%d' % PID
late = 'zz28-late-%d' % PID
migr = 'zz28-migr-%d' % PID
badmigr = 'zz28-badmigr-%d' % PID
navp = 'zz28-nav-%d' % PID
fixtures = [stage, mismatch, nomanifest, noboot, broken, legacy, noid, late, migr, badmigr,
            navp]
probe_table = 'zz28_probe_%d' % PID
bad_table = 'zz28_bad_%d' % PID
stage_marker = 'zz28-mark-stage-%d' % PID
mismatch_marker = 'zz28-mark-mismatch-%d' % PID
broken_marker = 'zz28-mark-broken-%d' % PID
legacy_marker = 'zz28-mark-legacy-%d' % PID
noid_marker = 'zz28-mark-noid-%d' % PID
late_marker = 'zz28-mark-late-%d' % PID
migr_marker = 'zz28-mark-migr-%d' % PID


def block(page, name):
    pos = page.find('<b>%s</b>' % name)
    return page[pos:pos + 1000] if pos >= 0 else ''


def listing(name):
    page, _ = get(super_s, '/admin/plugins')
    return page, block(page, name)


try:
    super_s = session()
    login(super_s)

    # The test board is migrated during setup, so the regime marker exists and
    # a missing state row now means "off".
    check('fresh board has the backfill marker', setting(MARKER_KEY) == '1', setting(MARKER_KEY))

    # --- a fresh valid directory is inert until enabled --------------------
    write_plugin(stage, manifest(stage), footer(stage_marker))
    home, code = get(super_s, '/')
    page, row = listing(stage)
    check('new plugin directory stays off', code == 200 and stage_marker not in home, code)
    check('new plugin lists as off', '<b>%s</b>' % stage in page and '[off]' in row)
    check('new plugin has no state row', row_state(stage) == '0\t-1', row_state(stage))

    post(super_s, '/admin/plugins', '/admin/plugin/' + stage)
    home, _ = get(super_s, '/')
    page, row = listing(stage)
    check('enabling a staged plugin stores on', row_state(stage) == '1\t1', row_state(stage))
    check('enabled plugin loads on the next request', stage_marker in home)
    check('enabled plugin lists as on', '[on]' in row)

    post(super_s, '/admin/plugins', '/admin/plugin/' + stage)
    home, _ = get(super_s, '/')
    _, row = listing(stage)
    check('disabling stores off', row_state(stage) == '1\t0', row_state(stage))
    check('disabled plugin no longer loads', stage_marker not in home)
    check('disabled plugin lists as off', '[off]' in row)

    # --- a beta manifest without id still uses the folder name -------------
    write_plugin(noid, '{"name":"%s","version":"0","description":"beta probe","author":"test"}' % noid,
                 footer(noid_marker))
    page, row = listing(noid)
    check('manifest without id falls back to the folder name', '[off]' in row, row)
    check('id-less manifest is flagged as legacy',
          'Legacy manifest' in block(page, noid) and noid in block(page, noid),
          block(page, noid))
    post(super_s, '/admin/plugins', '/admin/plugin/' + noid)
    home, _ = get(super_s, '/')
    check('id-less plugin enables and loads',
          noid_marker in home and row_state(noid) == '1\t1',
          row_state(noid))

    # --- invalid plugins: listed with a reason, never load ------------------
    write_plugin(mismatch, manifest(stage), footer(mismatch_marker))
    write_plugin(nomanifest, None, footer('zz28-mark-nomanifest-%d' % PID))
    write_plugin(noboot, manifest(noboot), None)
    home, code = get(super_s, '/')
    page, code2 = get(super_s, '/admin/plugins')
    check('invalid plugins never load', mismatch_marker not in home and code == 200, code)
    check('board and AdminCP survive invalid plugins', code2 == 200, code2)
    check('renamed copy lists as off', '[off]' in block(page, mismatch))
    check('renamed copy names both identities',
          mismatch in block(page, mismatch) and stage in block(page, mismatch)
          and 'does not match folder name' in block(page, mismatch))
    check('missing manifest lists its reason',
          'plugin.json is missing' in block(page, nomanifest))
    check('missing bootstrap lists its reason',
          'bootstrap.php is missing' in block(page, noboot))

    before = row_state(mismatch)
    body, _ = post(super_s, '/admin/plugins', '/admin/plugin/' + mismatch)
    check('enabling an invalid copy is refused',
          row_state(mismatch) == before == '0\t-1' and 'Could not save plugin state.' in body,
          row_state(mismatch))
    check('plugins page still renders after a refused enable',
          get(super_s, '/admin/plugins')[1] == 200)

    # Uninstall is the natural remediation for an invalid copy, so it must not
    # run the code validation just refused. The fixture bootstrap drops a
    # marker file if it ever executes (security audit, Low 1).
    badun = 'zz28-baduninstall-%d' % PID
    badun_marker = os.path.join(ROOT, 'storage', 'zz28-baduninstall-%d.txt' % PID)
    write_plugin(badun, manifest(stage),
                 "<?php declare(strict_types=1); "
                 "file_put_contents(dirname(__DIR__, 2) . '/storage/zz28-baduninstall-%d.txt', 'ran');\n" % PID)
    sql("INSERT INTO plugins (name, enabled) VALUES ('%s', 1) ON DUPLICATE KEY UPDATE enabled=1" % badun)
    get(super_s, '/')
    check('invalid uninstall fixture never loaded', not os.path.exists(badun_marker))
    post(super_s, '/admin/plugins', '/admin/plugin/%s/uninstall' % badun)
    check('uninstall removes an invalid plugin directory',
          not os.path.isdir(os.path.join(PLUGINS, badun)))
    check('uninstall never executes an invalid plugin bootstrap', not os.path.exists(badun_marker))
    check('uninstall removes the invalid plugin state row', row_state(badun) == '0\t-1', row_state(badun))
    check('board and AdminCP alive after uninstalling an invalid plugin',
          get(super_s, '/')[1] == 200 and get(super_s, '/admin/plugins')[1] == 200)

    # A valid manifest whose bootstrap throws must not whitescreen the board:
    # the loader includes it, catches the throw, and keeps serving.
    write_plugin(broken, manifest(broken),
                 "<?php declare(strict_types=1); throw new RuntimeException('zz28 boom');\n")
    post(super_s, '/admin/plugins', '/admin/plugin/' + broken)
    home, code = get(super_s, '/')
    _, code2 = get(super_s, '/admin/plugins')
    check('throwing bootstrap leaves the board up', code == 200 and broken_marker not in home, code)
    check('throwing bootstrap leaves AdminCP up', code2 == 200, code2)
    post(super_s, '/admin/plugins', '/admin/plugin/' + broken)  # back off

    # --- legacy window, then the one-time backfill --------------------------
    write_plugin(legacy, manifest(legacy), footer(legacy_marker))
    sql("DELETE FROM settings WHERE `key`='%s'" % MARKER_KEY)
    home, code = get(super_s, '/')
    page, row = listing(legacy)
    check('without the marker a row-less plugin still reads enabled',
          code == 200 and legacy_marker in home, code)
    check('without the marker it lists as on', '[on]' in row)
    check('staged plugin keeps its explicit off across the legacy window',
          row_state(stage) == '1\t0', row_state(stage))

    check('backfill migration runs', migrate())
    check('backfill keeps pre-existing valid plugins enabled', row_state(legacy) == '1\t1',
          row_state(legacy))
    check('backfill sets the marker', setting(MARKER_KEY) == '1', setting(MARKER_KEY))
    check('backfill never overwrites an explicit disable', row_state(stage) == '1\t0',
          row_state(stage))

    # Re-run the backfill itself (not just a no-op migrate) and prove an
    # administrator's explicit off survives.
    sql("DELETE FROM settings WHERE `key`='%s'" % MARKER_KEY)
    check('second backfill run succeeds', migrate())
    check('rerun keeps the explicit disable', row_state(stage) == '1\t0', row_state(stage))
    check('rerun keeps the marker and a single row',
          setting(MARKER_KEY) == '1' and row_state(legacy) == '1\t1',
          setting(MARKER_KEY) + ' / ' + row_state(legacy))

    write_plugin(late, manifest(late), footer(late_marker))
    home, _ = get(super_s, '/')
    _, row = listing(late)
    check('a directory added after the backfill stages off', late_marker not in home and '[off]' in row)
    check('a late directory gets no state row', row_state(late) == '0\t-1', row_state(late))

    # --- the optional core Home link must not displace a plugin's nav links --
    write_plugin(navp, manifest(navp),
                 "<?php declare(strict_types=1);\nuse RetroBB\\Core\\Hooks;\n"
                 "Hooks::add_template_hook('nav_links', __DIR__ . '/views/a.php');\n"
                 "Hooks::add_template_hook('nav_links', __DIR__ . '/views/b.php');\n",
                 files={'views/a.php': "<?php echo ' <a id=\"zz28-nav-a\" href=\"/zz-nav-a\">A</a>';",
                        'views/b.php': "<?php echo ' <a id=\"zz28-nav-b\" href=\"/zz-nav-b\">B</a>';"})
    post(super_s, '/admin/plugins', '/admin/plugin/' + navp)

    def nav_offsets(page):
        anchor = page.find('Sitemap')
        return [page.find('zz28-nav-a') - anchor, page.find('zz28-nav-b') - anchor]

    plain = get(super_s, '/')[0]
    sql("INSERT INTO settings (`key`,`value`) VALUES ('homepage_url','https://example.org/portal') "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)")
    with_home = get(super_s, '/')[0]
    sql("DELETE FROM settings WHERE `key`='homepage_url'")
    check('plugin nav links keep their order and offset beside the Home link',
          nav_offsets(plain) == nav_offsets(with_home)
          and nav_offsets(with_home)[0] >= 0
          and nav_offsets(with_home)[0] < nav_offsets(with_home)[1]
          and 'https://example.org/portal">Home</a>' in with_home,
          [nav_offsets(plain), nav_offsets(with_home)])

    # --- valid disabled plugins still get their migrations -------------------
    write_plugin(migr, manifest(migr), footer(migr_marker),
                 {'001_probe.sql': 'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY);\n' % probe_table})
    check('migrate with a staged plugin succeeds', migrate())
    check('disabled plugin still gets its migration table', table_exists(probe_table))
    check('disabled plugin migration is recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % migr) == '1')
    check('disabled plugin still does not load after migrating',
          row_state(migr) == '0\t-1' and get(super_s, '/')[0].find(migr_marker) < 0,
          row_state(migr))

    write_plugin(badmigr, manifest(badmigr, ident=migr), footer('zz28-mark-badmigr-%d' % PID),
                 {'001_bad.sql': 'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY);\n' % bad_table})
    check('migrate with an invalid plugin succeeds', migrate())
    check('invalid plugin migrations are skipped', not table_exists(bad_table))
    check('invalid plugin migration is not recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % badmigr) == '0')

    # --- enable works immediately thanks to the earlier migration ------------
    post(super_s, '/admin/plugins', '/admin/plugin/' + migr)
    home, _ = get(super_s, '/')
    check('enabling a pre-migrated plugin works immediately', migr_marker in home)
    check('enabled pre-migrated plugin stored on', row_state(migr) == '1\t1', row_state(migr))

    # --- uninstall still removes state, settings, records and files ---------
    sql("INSERT INTO settings (`key`, `value`) VALUES ('%s.keep', 'x') "
        "ON DUPLICATE KEY UPDATE `value`='x'" % migr)
    post(super_s, '/admin/plugins', '/admin/plugin/%s/uninstall' % migr)
    check('uninstall removes the plugin directory', not os.path.isdir(os.path.join(PLUGINS, migr)))
    check('uninstall removes the state row', row_state(migr) == '0\t-1', row_state(migr))
    check('uninstall removes prefixed settings',
          sql("SELECT COUNT(*) FROM settings WHERE `key` LIKE '%s.%%'" % migr) == '0')
    check('uninstall removes migration records',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % migr) == '0')
finally:
    for name in fixtures + ['zz28-baduninstall-%d' % PID]:
        sql("DELETE FROM plugins WHERE name='%s'" % name)
        sql("DELETE FROM settings WHERE `key` LIKE '%s.%%'" % name)
        sql("DELETE FROM plugin_migrations WHERE `plugin`='%s'" % name)
        shutil.rmtree(os.path.join(PLUGINS, name), ignore_errors=True)
    for marker in glob.glob(os.path.join(ROOT, 'storage', 'zz28-baduninstall-%d.txt' % PID)):
        os.remove(marker)
    sql('DROP TABLE IF EXISTS `%s`' % probe_table)
    sql('DROP TABLE IF EXISTS `%s`' % bad_table)
    sql("DELETE FROM settings WHERE `key`='homepage_url'")
    # Restore the regime marker if a failed run short-circuited the backfill.
    migrate()

finish()
