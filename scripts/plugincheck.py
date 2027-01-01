"""Plugin staging, identity validation, backfill and migrations (issue #28).

New directories are inert until a super admin enables them; invalid manifests
never load and never take the board or AdminCP down; the one-time backfill
keeps currently installed plugins on and preserves an explicit disable.

Run against the disposable board: RETROBB_TEST_BASE / RETROBB_TEST_DB.
"""
import html as htmllib
import http.cookiejar
import glob
import http.server
import json
import threading
import io
import uuid
import zipfile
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
from _webtest import sql as _webtest_sql
from _webtest import BOARD_CONFIG

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = BOARD_CONFIG
PLUGINS = os.path.join(ROOT, 'plugins')
MARKER_KEY = 'plugins_backfill_done'
PID = os.getpid()


def sh(*args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True)


def sql(q):
    return _webtest_sql(q)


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
pre = 'zz28-pre-%d' % PID
migr = 'zz28-migr-%d' % PID
badmigr = 'zz28-badmigr-%d' % PID
navp = 'zz28-nav-%d' % PID
fixtures = [stage, mismatch, nomanifest, noboot, broken, legacy, noid, late, pre, migr,
            badmigr, navp]
catalog_fixtures = []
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


# --- zip upload helpers (issue #213) ---------------------------------------
def make_zip(entries, symlinks=()):
    """entries: {archive name: text}; symlinks: names stored as unix symlinks."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in entries.items():
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = ((0o120777 if name in symlinks else 0o100644) << 16)
            z.writestr(info, text)
    return buf.getvalue()


def plugin_zip(folder, ident=None, extra=None, symlinks=()):
    entries = {folder + '/plugin.json': manifest(folder, ident),
               folder + '/bootstrap.php': footer('zz213-mark-' + folder)}
    entries.update(extra or {})
    return make_zip(entries, symlinks)


def upload(op, data, filename='plugin.zip', token=True):
    """POST a multipart zip to the upload route; returns (page after redirect, status)."""
    try:
        html = op.open(base + '/admin/plugins').read().decode()
    except urllib.error.HTTPError:  # a non-super admin cannot load the page; borrow a token
        html = op.open(base + '/settings/profile').read().decode()
    boundary = uuid.uuid4().hex
    parts = []
    if token:
        parts.append(('--%s\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n%s\r\n'
                      % (boundary, csrf(html))).encode())
    if data is not None:
        parts.append(('--%s\r\nContent-Disposition: form-data; name="plugin_zip"; filename="%s"\r\n'
                      'Content-Type: application/zip\r\n\r\n' % (boundary, filename)).encode()
                     + data + b'\r\n')
    parts.append(('--%s--\r\n' % boundary).encode())
    req = urllib.request.Request(base + '/admin/plugins/upload', data=b''.join(parts), headers={
        'Content-Type': 'multipart/form-data; boundary=' + boundary})
    try:
        return op.open(req).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code


def modlog_count(action, detail_like):
    return sql("SELECT COUNT(*) FROM modlog WHERE action='%s' AND detail LIKE '%s'" % (action, detail_like))


def plugin_dirs():
    return sorted(os.listdir(PLUGINS))


def staging_empty():
    d = os.path.join(ROOT, 'storage', 'plugin-staging')
    return not os.path.isdir(d) or not os.listdir(d)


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

    # A plugin installed while the marker is absent must still stage disabled:
    # without an explicit row the pre-backfill default would load it at once.
    premark = 'zz213-mark-' + pre
    body, code = upload(super_s, plugin_zip(pre))
    home, code2 = get(super_s, '/')
    page, row = listing(pre)
    check('pre-backfill zip install lands on disk',
          code == 200 and os.path.isfile(os.path.join(PLUGINS, pre, 'bootstrap.php')), code)
    check('pre-backfill install stores an explicit disabled row',
          row_state(pre) == '1\t0', row_state(pre))
    check('pre-backfill installed plugin stays off and unloaded',
          code2 == 200 and premark not in home and '[off]' in row, row)

    check('backfill migration runs', migrate())
    check('backfill keeps pre-existing valid plugins enabled', row_state(legacy) == '1\t1',
          row_state(legacy))
    check('backfill sets the marker', setting(MARKER_KEY) == '1', setting(MARKER_KEY))
    check('backfill never overwrites an explicit disable', row_state(stage) == '1\t0',
          row_state(stage))
    check('backfill keeps a pre-backfill install disabled',
          row_state(pre) == '1\t0' and premark not in get(super_s, '/')[0],
          row_state(pre))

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

    # --- disabled plugins are not migrated until enabled ---------------------
    write_plugin(migr, manifest(migr), footer(migr_marker),
                 {'001_probe.sql': 'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY);\n' % probe_table})
    check('migrate with a staged plugin succeeds', migrate())
    check('disabled plugin migration table is not created', not table_exists(probe_table))
    check('disabled plugin migration is not recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % migr) == '0')
    check('disabled plugin still does not load after migrating',
          row_state(migr) == '0\t-1' and get(super_s, '/')[0].find(migr_marker) < 0,
          row_state(migr))

    write_plugin(badmigr, manifest(badmigr, ident=migr), footer('zz28-mark-badmigr-%d' % PID),
                 {'001_bad.sql': 'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY);\n' % bad_table})
    check('migrate with an invalid plugin succeeds', migrate())
    check('invalid plugin migrations are skipped', not table_exists(bad_table))
    check('invalid plugin migration is not recorded',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % badmigr) == '0')

    # --- enabling then running Database updates applies its migration -------
    post(super_s, '/admin/plugins', '/admin/plugin/' + migr)
    home, _ = get(super_s, '/')
    check('enabling the staged plugin loads it', migr_marker in home)
    check('enabled staged plugin stored on', row_state(migr) == '1\t1', row_state(migr))
    check('Database updates after enabling applies the plugin migration',
          migrate() and table_exists(probe_table)
          and sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % migr) == '1')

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
    # === plugin catalogs (issue #214) ===============================
    # A local fixture server stands in for a catalog host; no real network.
    # The test board's config lets catalogs use plain http to a private
    # address (catalog_allow_http_private) so the fixtures can be reached.
    hits = []
    served = {}

    class Fixture(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            status, body, headers = served.get(self.path, (404, b'nope', {}))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    fsrv = http.server.ThreadingHTTPServer(('0.0.0.0', 0), Fixture)
    threading.Thread(target=fsrv.serve_forever, daemon=True).start()
    gateway = sh('docker', 'network', 'inspect', 'retrobb-net', '-f',
                 '{{range .IPAM.Config}}{{.Gateway}}{{end}}').stdout.strip() or '172.17.0.1'
    fbase = 'http://%s:%d' % (gateway, fsrv.server_address[1])
    cat_inst = 'zz214-inst-%d' % PID
    cat_upd = 'zz214-upd-%d' % PID
    cat_down = 'zz214-down-%d' % PID
    cat_new = 'zz214-new-%d' % PID
    cat_other = 'zz214-other-%d' % PID
    cat_xss = 'zz290-xss-%d' % PID
    sha = 'a' * 64

    def entry(pid_, version, **over):
        e = {'id': pid_, 'name': 'Name ' + pid_, 'version': version, 'description': 'desc ' + pid_,
             'author': 'auth', 'zip_url': fbase + '/z/' + pid_ + '.zip', 'sha256': sha}
        e.update(over)
        return e

    def doc(entries, fmt=1):
        return json.dumps({'format': fmt, 'plugins': entries}).encode()

    def inst_manifest(pid_, version):
        return ('{"id":"%s","name":"%s","version":"%s","description":"probe","author":"test"}'
                % (pid_, pid_, version))

    ok_headers = {'Content-Type': 'application/json'}
    cat_entries = [
        entry(cat_new, '1.0.0', rating=5, extra={'x': 1}),
        entry(cat_inst, '1.0.0'),
        entry(cat_upd, '1.10.0'),
        entry(cat_down, '0.9.0'),
        entry(cat_xss, "99.0.0'+(alert(1),'x')+'"),
        {k: v for k, v in entry('zz214-nosha-%d' % PID, '1.0.0').items() if k != 'sha256'},
        entry('zz214-badsha-%d' % PID, '1.0.0', sha256='xyz'),
        entry('zz214-ftp-%d' % PID, '1.0.0', zip_url='ftp://example.org/p.zip'),
        entry('zz214/slash', '1.0.0'),
    ]
    served['/good.json'] = (200, doc(cat_entries), ok_headers)
    served['/other.json'] = (200, doc([entry(cat_other, '3.0.0')]), ok_headers)
    served['/bad.json'] = (200, b'not json {', ok_headers)
    served['/err.json'] = (500, b'boom', ok_headers)
    served['/future.json'] = (200, doc([entry('zz214-f', '1')], fmt=99), ok_headers)
    served['/huge.json'] = (200, b'{"format":1,"plugins":[],"pad":"' + b'x' * 700000 + b'"}', ok_headers)
    served['/many.json'] = (200, doc([entry('zz214-m%d' % i, '1') for i in range(600)]), ok_headers)
    served['/redir-bad.json'] = (302, b'', {'Location': 'http://example.org/c.json'})
    served['/redir-ok.json'] = (302, b'', {'Location': fbase + '/other.json'})

    write_plugin(cat_inst, inst_manifest(cat_inst, '1.0.0'), footer('zz214-m1'))
    write_plugin(cat_upd, inst_manifest(cat_upd, '1.9.0'), footer('zz214-m2'))
    write_plugin(cat_down, inst_manifest(cat_down, '1.0.0'), footer('zz214-m3'))
    write_plugin(cat_xss, inst_manifest(cat_xss, '1.0.0'), footer('zz214-m4'))
    catalog_fixtures.extend([cat_inst, cat_upd, cat_down, cat_xss])

    def stored_catalogs():
        return setting('plugin_catalogs')

    def cat_modlog_count(action):
        return int(sql("SELECT COUNT(*) FROM modlog WHERE action='%s'" % action))

    def entry_block(page, pid_):
        pos = page.find('data-catalog-entry="%s"' % pid_)
        if pos < 0:
            return ''
        end = page.find('data-catalog-entry=', pos + 10)
        return page[pos:min(pos + 1500, end if end > 0 else pos + 1500)]

    def add_catalog(url):
        return post(super_s, '/admin/plugins', '/admin/plugins/catalog', {'url': url})[0]

    sql("DELETE FROM settings WHERE `key`='plugin_catalogs'")
    sql("DELETE FROM modlog WHERE action LIKE 'plugin_catalog%'")

    page, code = get(super_s, '/admin/plugins')
    check('a board with no catalog renders the plugins page', code == 200 and 'No catalogs' in page, code)
    check('a board with no catalog makes no outbound call', hits == [], hits)

    # Registry contract: default empty, owned by the plugins page.
    check('catalog setting is not seeded with a source', setting('plugin_catalogs') == '')

    # HTTPS only (http is accepted to private fixture addresses only, via the
    # test config flag; a public http host is refused like any other scheme).
    for bad in ('http://example.org/c.json', 'ftp://example.org/c.json', 'https://', 'example.org/c.json',
                'javascript:alert(1)', 'https://exa mple.org/c.json'):
        body = add_catalog(bad)
        check('catalog URL %r is rejected' % bad,
              stored_catalogs() == '' and 'flash-error' in body, stored_catalogs())
    check('rejected URLs never wrote a mod-log row', cat_modlog_count('plugin_catalog_add') == 0)
    check('rejected URLs never contacted anything', hits == [], hits)

    body = add_catalog(fbase + '/good.json')
    check('a valid catalog URL is stored', stored_catalogs() == fbase + '/good.json', stored_catalogs())
    check('adding a catalog is mod-logged', cat_modlog_count('plugin_catalog_add') == 1)
    add_catalog(fbase + '/good.json')
    check('adding the same catalog twice stores it once', stored_catalogs() == fbase + '/good.json')

    page, code = get(super_s, '/admin/plugins')
    check('the page lists the catalog and its entries', code == 200 and fbase + '/good.json' in page)
    new_b = entry_block(page, cat_new)
    check('an uninstalled entry shows display metadata and its catalog',
          'Name ' + cat_new in new_b and 'desc ' + cat_new in new_b and '1.0.0' in new_b
          and 'auth' in new_b and fbase + '/good.json' in new_b, new_b[:300])
    check('an uninstalled entry is available', 'Available' in new_b, new_b[:300])
    check('an entry at the installed version is installed with its version',
          'Installed' in entry_block(page, cat_inst) and '1.0.0' in entry_block(page, cat_inst),
          entry_block(page, cat_inst)[:300])
    upd_b = entry_block(page, cat_upd)
    check('a newer catalog version reads as update available (1.10.0 > 1.9.0)',
          'Update available' in upd_b and '1.9.0' in upd_b and '1.10.0' in upd_b, upd_b[:300])
    down_b = entry_block(page, cat_down)
    check('an older catalog version is not an update',
          'Installed' in down_b and 'Update available' not in down_b, down_b[:300])
    check('entries missing a field are skipped and reported',
          entry_block(page, 'zz214-nosha-%d' % PID) == '' and 'zz214-nosha-%d' % PID in page
          and 'skipped' in page.lower())
    check('entries with a bad digest, scheme or id are skipped',
          all(entry_block(page, i) == '' for i in ('zz214-badsha-%d' % PID, 'zz214-ftp-%d' % PID, 'zz214/slash')))
    check('an entry with a quote-bearing catalog version is skipped',
          entry_block(page, cat_xss) == '' and 'version must' in page.lower(),
          entry_block(page, cat_xss)[:300])
    # Markup contract: views/admin/_plugin_catalogs.php and views/admin/plugins.php
    # emit data-confirm, and public/assets/forum.js consumes it to show the
    # confirmation dialog. The scan for onsubmit= is the subject: it guards the
    # inline-JS seam this test exists to keep closed.
    check('catalog forms confirm through data attributes, not inline JS',
          'onsubmit=' not in page and 'data-confirm="Update ' in upd_b
          and 'data-confirm="Install ' in new_b, upd_b[:400])
    check('uninstall confirm is passed through a data attribute',
          'data-confirm="Uninstall ' in page, page[:200])
    check('listing never changed any plugin state',
          row_state(cat_new) == '0\t-1' and not os.path.isdir(os.path.join(PLUGINS, cat_new)))

    # A short cache avoids refetching on every view; refresh bypasses it.
    n = len(hits)
    get(super_s, '/admin/plugins')
    check('a second view is served from the short cache', len(hits) == n, (n, len(hits)))
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/refresh')
    check('refresh fetches again', len(hits) > n, (n, len(hits)))

    # Each failure is contained to its own catalog; the page still renders.
    second = fbase + '/other.json'
    dead = 'http://%s:1/never.json' % gateway
    broken_urls = ['/bad.json', '/err.json', '/future.json', '/huge.json', '/many.json', '/redir-bad.json']
    for u in [second, dead] + [fbase + b for b in broken_urls]:
        add_catalog(u)
    page, code = get(super_s, '/admin/plugins')
    check('broken catalogs leave the page rendering', code == 200, code)
    check('a second catalog contributes its entries and URL',
          'Name ' + cat_other in entry_block(page, cat_other) and second in entry_block(page, cat_other))
    check('good entries still list beside broken catalogs', 'Available' in entry_block(page, cat_new))

    def catalog_block(page, url):
        pos = page.find('data-catalog-url="%s"' % url)
        return page[pos:pos + 700] if pos >= 0 else ''

    for u, why in ((fbase + '/bad.json', 'not valid JSON'), (fbase + '/err.json', 'HTTP 500'),
                   (fbase + '/future.json', 'format'), (fbase + '/huge.json', 'too large'),
                   (fbase + '/many.json', 'too many'), (fbase + '/redir-bad.json', 'HTTPS'),
                   (dead, 'could not be reached')):
        cb = catalog_block(page, u)
        check('catalog %s shows its own error (%s)' % (u.replace(fbase, ''), why),
              'catalog-error' in cb and why.lower() in cb.lower(), cb[:400])
    check('a healthy catalog shows no error', 'catalog-error' not in catalog_block(page, fbase + '/good.json').split('data-catalog-url')[0])

    # Redirects that stay acceptable are followed.
    for u in [second, dead] + [fbase + b for b in broken_urls]:
        post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': u})
    add_catalog(fbase + '/redir-ok.json')
    page, _ = get(super_s, '/admin/plugins')
    check('an acceptable redirect is followed', cat_other in page)
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': fbase + '/redir-ok.json'})

    # Remove.
    before = cat_modlog_count('plugin_catalog_remove')
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': fbase + '/good.json'})
    check('removing a catalog drops it from the setting', stored_catalogs() == '', stored_catalogs())
    check('removing a catalog is mod-logged', cat_modlog_count('plugin_catalog_remove') == before + 1)
    n = len(hits)
    page, _ = get(super_s, '/admin/plugins')
    check('a removed catalog is no longer listed or contacted',
          'data-catalog-entry' not in page and len(hits) == n)

    # A host without outbound HTTP gets an explanation, not a fetch.
    add_catalog(fbase + '/good.json')
    cfg_text = open(CFG).read()
    try:
        with open(CFG, 'w') as f:
            f.write(cfg_text.replace("return [", "return [\n    'outbound_http_disabled' => true,", 1))
        n = len(hits)
        page, code = get(super_s, '/admin/plugins')
        check('a host without outbound HTTP explains the missing feature',
              code == 200 and 'outbound http' in page.lower() and 'not available' in page.lower(), code)
        post(super_s, '/admin/plugins', '/admin/plugins/catalog/refresh')
        check('no fetch is attempted without outbound HTTP', len(hits) == n, (n, len(hits)))
    finally:
        with open(CFG, 'w') as f:
            f.write(cfg_text)
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': fbase + '/good.json'})

    # The test-only flag is what lets the fixture work; with it UNSET (a real
    # board) private and loopback http addresses must be refused everywhere.
    cfg_text = open(CFG).read()
    nflag = cfg_text.count("'catalog_allow_http_private' => true,")
    check('the test config carries the private-http flag this block removes', nflag == 1, nflag)
    unset_cfg = cfg_text.replace("'catalog_allow_http_private' => true,", '')
    n = len(hits)
    try:
        with open(CFG, 'w') as f:
            f.write(unset_cfg)
        for bad in (fbase + '/good.json', 'http://localhost/c.json', 'http://127.0.0.1/c.json',
                    'http://[::1]/c.json', 'http://169.254.169.254/latest/meta-data'):
            body = add_catalog(bad)
            check('flag unset: catalog URL %r is refused' % bad,
                  stored_catalogs() == '' and 'flash-error' in body, stored_catalogs())
        check('flag unset: nothing was contacted', len(hits) == n, (n, len(hits)))
        # A redirect hop is checked with the same rule (Http::get calls
        # allowedUrl on every hop), so an https origin redirecting to a private
        # http address is refused: assert the rule on those targets directly.
        snippet = ("require 'core/Bootstrap.php'; \\RetroBB\\Core\\Bootstrap::cli(getcwd());"
                   "foreach (['http://localhost/x','http://127.0.0.1:8080/x','http://10.0.0.5/x',"
                   "'http://169.254.169.254/x','https://example.org/x'] as $u) "
                   "echo (\\RetroBB\\Core\\Http::allowedUrl($u) ? '1' : '0');")
        tmp_cfg = os.path.join(ROOT, 'storage', 'zz68-unset-%d.php' % PID)
        with open(tmp_cfg, 'w') as f:
            f.write(unset_cfg)
        try:
            r = sh('docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', tmp_cfg + ':/app/config.php',
                   '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php', '-r', snippet)
        finally:
            os.unlink(tmp_cfg)
        check('flag unset: private/loopback/metadata http hops are refused, https allowed',
              r.stdout.strip() == '00001', (r.stdout + r.stderr)[-300:])
    finally:
        with open(CFG, 'w') as f:
            f.write(cfg_text)

    # The 10-catalog cap refuses the 11th and says why in the mod log.
    sql("DELETE FROM modlog WHERE action='plugin_catalog_refused'")
    for i in range(10):
        add_catalog(fbase + '/cap%d.json' % i)
    check('ten catalogs are accepted', len(re.split(r'\\n|\n', stored_catalogs())) == 10, stored_catalogs())
    body = add_catalog(fbase + '/cap-extra.json')
    check('an eleventh catalog is refused', 'cap-extra' not in stored_catalogs() and 'flash-error' in body)
    check('a catalog refused for the cap is mod-logged with the reason',
          sql("SELECT COUNT(*) FROM modlog WHERE action='plugin_catalog_refused' "
              "AND detail LIKE '%limit%' AND detail LIKE '%cap-extra%'") == '1')
    sql("DELETE FROM settings WHERE `key`='plugin_catalogs'")

    # --- install from a catalog with a digest check (issue #215) -------------
    import hashlib

    def zsha(data):
        return hashlib.sha256(data).hexdigest()

    ci_ok = 'zz215-ok-%d' % PID
    ci_bad = 'zz215-bad-%d' % PID
    ci_id = 'zz215-id-%d' % PID
    ci_dup = cat_inst  # already on disk from the listing fixtures
    ci_junk = 'zz215-junk-%d' % PID
    catalog_fixtures.extend([ci_ok, ci_bad, ci_id, ci_junk])
    ok_zip = plugin_zip(ci_ok)
    bad_zip = plugin_zip(ci_bad)
    id_zip = plugin_zip('zz215-other-%d' % PID)  # folder differs from the entry id
    junk_zip = b'not a zip, but its digest matches'
    served['/z/' + ci_ok + '.zip'] = (200, ok_zip, {'Content-Type': 'application/zip'})
    served['/z/' + ci_bad + '.zip'] = (200, bad_zip + b'tamper', {'Content-Type': 'application/zip'})
    served['/z/' + ci_id + '.zip'] = (200, id_zip, {'Content-Type': 'application/zip'})
    served['/z/' + ci_dup + '.zip'] = (200, plugin_zip(ci_dup), {'Content-Type': 'application/zip'})
    served['/z/' + ci_junk + '.zip'] = (200, junk_zip, {'Content-Type': 'application/zip'})
    served['/inst.json'] = (200, doc([
        entry(ci_ok, '1.0.0', sha256=zsha(ok_zip)),
        entry(ci_bad, '1.0.0', sha256=zsha(bad_zip)),
        entry(ci_id, '1.0.0', sha256=zsha(id_zip)),
        entry(ci_dup, '2.0.0', sha256=zsha(plugin_zip(ci_dup))),
        entry(ci_junk, '1.0.0', sha256=zsha(junk_zip)),
    ]), ok_headers)
    inst_url = fbase + '/inst.json'
    add_catalog(inst_url)
    page, _ = get(super_s, '/admin/plugins')
    check('an available entry offers an Install button',
          '/admin/plugins/catalog/install' in entry_block(page, ci_ok) and 'Install' in entry_block(page, ci_ok),
          entry_block(page, ci_ok)[:300])
    check('an installed entry offers no Install button',
          '/admin/plugins/catalog/install' not in entry_block(page, cat_inst))

    def install(op, url, pid_, token=True):
        fields = {'url': url, 'id': pid_}
        if token and op is super_s:
            return post(op, '/admin/plugins', '/admin/plugins/catalog/install', fields)
        if token:  # a non-super admin cannot load the plugins page; borrow a token
            fields['csrf'] = csrf(op.open(base + '/settings/profile').read().decode())
        try:
            return op.open(urllib.request.Request(base + '/admin/plugins/catalog/install',
                           data=urllib.parse.urlencode(fields).encode())).read().decode(), 200
        except urllib.error.HTTPError as e:
            return '', e.code

    def flat(body):
        return re.sub(r'\s+', ' ', htmllib.unescape(re.sub(r'<[^>]+>', ' ', body))).lower()

    dirs_before = plugin_dirs()
    n_hits = len(hits)
    adm = session()
    orig = sql("SELECT user_group, is_super FROM users WHERE username='PixelMod'").split('\t')
    sql("UPDATE users SET user_group='admin', is_super=0 WHERE username='PixelMod'")
    html = adm.open(base + '/login').read().decode()
    adm.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
        {'csrf': csrf(html), 'login': 'PixelMod', 'password': 'password123'}).encode()))
    try:
        _, code = install(adm, inst_url, ci_ok)
        check('non-super admin cannot install from a catalog', code == 403 and plugin_dirs() == dirs_before, code)
    finally:
        sql("UPDATE users SET user_group='%s', is_super=%s WHERE username='PixelMod'" % tuple(orig))
    body, _ = install(super_s, inst_url, ci_ok, token=False)
    check('catalog install without a CSRF token is refused',
          plugin_dirs() == dirs_before and not any(h.startswith('/z/') for h in hits[n_hits:]), hits[n_hits:])

    mark = sql('SELECT COALESCE(MAX(id),0) FROM modlog')
    body, _ = install(super_s, inst_url, ci_ok)
    home, code = get(super_s, '/')
    page, row = listing(ci_ok)
    check('catalog install lands the plugin on disk', os.path.isfile(os.path.join(PLUGINS, ci_ok, 'bootstrap.php')))
    check('catalog-installed plugin lists as off with an explicit disabled row',
          '[off]' in row and row_state(ci_ok) == '1\t0', row_state(ci_ok))
    check('catalog-installed plugin is not loaded and home is 200',
          code == 200 and 'zz213-mark-' + ci_ok not in home, code)
    check('catalog install leaves no staging leftovers', staging_empty())
    check('catalog install is logged with its source catalog',
          sql("SELECT COUNT(*) FROM modlog WHERE action='plugin_install' AND detail LIKE '%%%s%%' "
              "AND detail LIKE '%%%s%%' AND id > %s" % (ci_ok, inst_url, mark)) == '1')
    after_b = entry_block(get(super_s, '/admin/plugins')[0], ci_ok)
    check('the installed entry no longer offers Install and shows its installed version',
          '/admin/plugins/catalog/install' not in after_b and '(installed 0)' in after_b, after_b[-300:])
    post(super_s, '/admin/plugins', '/admin/plugin/' + ci_ok)
    check('enabling the catalog-installed plugin then loads it',
          'zz213-mark-' + ci_ok in get(super_s, '/')[0])
    body, _ = install(super_s, inst_url, ci_ok)
    check('installing again is refused (folder exists)', 'already exists' in flat(body))

    def cat_refused(label, pid_, reason, url=inst_url):
        before = plugin_dirs()
        m = sql('SELECT COALESCE(MAX(id),0) FROM modlog')
        body, code = install(super_s, url, pid_)
        check(label + ': refused with a reason', code == 200 and reason.lower() in flat(body), flat(body)[:400])
        check(label + ': nothing left on disk', plugin_dirs() == before and staging_empty()
              and row_state(pid_) == '0\t-1')
        check(label + ': refusal is logged',
              sql("SELECT COUNT(*) FROM modlog WHERE action='plugin_install_refused' "
                  "AND detail LIKE '%%%s%%' AND id > %s" % (pid_, m)) == '1')

    cat_refused('digest mismatch', ci_bad, 'sha-256')
    cat_refused('identity mismatch', ci_id, 'does not match')
    cat_refused('existing folder', ci_dup, 'already exists')
    cat_refused('matching digest but not a zip', ci_junk, 'not a valid zip')
    cat_refused('entry absent from the catalog', 'zz215-nope-%d' % PID, 'not listed')
    cat_refused('catalog not configured', ci_ok + '-x', 'not a configured catalog', url=fbase + '/other-unlisted.json')
    served['/z/' + ci_bad + '.zip'] = (404, b'gone', {})
    cat_refused('unreachable zip', ci_bad, 'HTTP 404')

    cfg_text = open(CFG).read()
    try:
        with open(CFG, 'w') as f:
            f.write(cfg_text.replace('];', "    'plugin_zip_unavailable' => true,\n];"))
        page, _ = get(super_s, '/admin/plugins')
        check('without a zip extension the Install button is replaced by an explanation',
              '/admin/plugins/catalog/install' not in page and 'zip extension' in page.lower())
        n_hits = len(hits)
        install(super_s, inst_url, ci_bad)
        check('install without a zip extension downloads nothing', not any(h.startswith('/z/') for h in hits[n_hits:]))
    finally:
        with open(CFG, 'w') as f:
            f.write(cfg_text)

    post(super_s, '/admin/plugins', '/admin/plugin/%s/uninstall' % ci_ok)
    check('a catalog-installed plugin uninstalls completely',
          not os.path.isdir(os.path.join(PLUGINS, ci_ok)) and row_state(ci_ok) == '0\t-1'
          and sql("SELECT COUNT(*) FROM settings WHERE `key` LIKE '%s.%%'" % ci_ok) == '0')
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': inst_url})

    # --- update from a catalog with an atomic swap (issue #216) --------------
    u_en = 'zz216-en-%d' % PID      # enabled plugin that gets updated
    u_dis = 'zz216-dis-%d' % PID    # disabled plugin that gets updated
    u_none = 'zz216-none-%d' % PID  # in a catalog, never installed
    catalog_fixtures.extend([u_en, u_dis, u_none])
    u_table = 'zz216_probe_%d' % PID
    u_table2 = 'zz216_new_%d' % PID
    mk_en, mk_dis = 'zz216-v1en-%d' % PID, 'zz216-v1dis-%d' % PID
    v2_en, v2_dis = 'zz216-v2en-%d' % PID, 'zz216-v2dis-%d' % PID

    def ujson(pid_, v):
        return ('{"id":"%s","name":"%s","version":"%s","description":"probe","author":"test"}'
                % (pid_, pid_, v))

    def uzip(pid_, version, marker, extra=None, folder=None, ident=None):
        folder = folder or pid_
        entries = {folder + '/plugin.json': ujson(ident or pid_, version),
                   folder + '/bootstrap.php': footer(marker)}
        entries.update(extra or {})
        return make_zip(entries)

    for pid_, mk_ in ((u_en, mk_en), (u_dis, mk_dis)):
        write_plugin(pid_, ujson(pid_, '1.0.0'), footer(mk_),
                     {'001_probe.sql': 'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY);\n' % u_table})
        sql("INSERT INTO settings (`key`,`value`) VALUES ('%s.keep','mine') "
            "ON DUPLICATE KEY UPDATE `value`='mine'" % pid_)
    post(super_s, '/admin/plugins', '/admin/plugin/' + u_en)    # enable
    post(super_s, '/admin/plugins', '/admin/plugin/' + u_dis)   # enable ...
    post(super_s, '/admin/plugins', '/admin/plugin/' + u_dis)   # ... then explicit off
    check('update fixtures start enabled / disabled',
          row_state(u_en) == '1\t1' and row_state(u_dis) == '1\t0', row_state(u_en) + ' ' + row_state(u_dis))
    check('update fixtures migrate', migrate())
    check('only the enabled update fixture is migrated',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % u_en) == '1'
          and sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % u_dis) == '0')

    upd_seq = [0]
    new_mig = {u_en + '/migrations/002_new.sql':
               'CREATE TABLE IF NOT EXISTS `%s` (id INT PRIMARY KEY);\n' % u_table2}

    def updpost(op, url, pid_, token=True):
        fields = {'url': url, 'id': pid_}
        if op is super_s and token:
            return post(op, '/admin/plugins', '/admin/plugins/catalog/update', fields)
        if token:  # a non-super admin cannot load the plugins page; borrow a token
            fields['csrf'] = csrf(op.open(base + '/settings/profile').read().decode())
        try:
            return op.open(urllib.request.Request(base + '/admin/plugins/catalog/update',
                           data=urllib.parse.urlencode(fields).encode())).read().decode(), 200
        except urllib.error.HTTPError as e:
            return '', e.code

    def serve_update(pid_, version, zipdata, status=200, sha_of=None):
        """Publish a one-entry catalog for pid_, add it, return its URL."""
        upd_seq[0] += 1
        n = upd_seq[0]
        zpath = '/z/u%d-%s.zip' % (n, pid_)
        served[zpath] = (status, zipdata, {'Content-Type': 'application/zip'})
        served['/u%d.json' % n] = (200, doc([entry(pid_, version, zip_url=fbase + zpath,
                                   sha256=zsha(zipdata if sha_of is None else sha_of))]), ok_headers)
        url = fbase + '/u%d.json' % n
        add_catalog(url)
        return url

    def snapshot(pid_):
        return (plugin_dirs(), row_state(pid_),
                sql("SELECT COUNT(*), COALESCE(GROUP_CONCAT(`value`),'') FROM settings "
                    "WHERE `key` LIKE '%s.%%'" % pid_),
                sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % pid_),
                open(os.path.join(PLUGINS, pid_, 'plugin.json')).read(),
                open(os.path.join(PLUGINS, pid_, 'bootstrap.php')).read())

    def upd_refused(label, pid_, url, reason, marker, conf=None, downloads=None):
        before = snapshot(pid_)
        m = sql('SELECT COALESCE(MAX(id),0) FROM modlog')
        n_hits_ = len(hits)
        cfg0 = open(CFG).read()
        try:
            if conf:
                with open(CFG, 'w') as f:
                    f.write(cfg0.replace('];', "    %s\n];" % conf))
            body, code = updpost(super_s, url, pid_)
        finally:
            with open(CFG, 'w') as f:
                f.write(cfg0)
        home, hcode = get(super_s, '/')
        check(label + ': refused with a reason', code == 200 and reason.lower() in flat(body), flat(body)[:400])
        check(label + ': old version intact (files, state, settings, migrations)', snapshot(pid_) == before)
        check(label + ': no staging or aside folder left', staging_empty() and plugin_dirs() == before[0])
        check(label + ': old version still loads', hcode == 200 and marker in home)
        check(label + ': refusal is logged',
              sql("SELECT COUNT(*) FROM modlog WHERE action='plugin_update_refused' "
                  "AND detail LIKE '%%%s%%' AND id > %s" % (pid_, m)) == '1')
        if downloads is not None:
            got = [h for h in hits[n_hits_:] if h.startswith('/z/')]
            check(label + ': download count', len(got) == downloads, got)
        post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': url})

    # Offered only when the catalog version is greater.
    good2 = uzip(u_en, '2.0.0', v2_en, new_mig)
    u_url = serve_update(u_en, '2.0.0', good2)
    page, _ = get(super_s, '/admin/plugins')
    check('an update-available entry offers an Update button',
          '/admin/plugins/catalog/update' in entry_block(page, u_en) and 'Update' in entry_block(page, u_en),
          entry_block(page, u_en)[:300])
    check('an update-available entry offers no Install button',
          '/admin/plugins/catalog/install' not in entry_block(page, u_en))
    same_url = serve_update(u_dis, '1.0.0', uzip(u_dis, '1.0.0', 'x'))
    page, _ = get(super_s, '/admin/plugins')
    check('an equal-version entry offers no Update button',
          '/admin/plugins/catalog/update' not in entry_block(page, u_dis), entry_block(page, u_dis)[:300])
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': same_url})
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': u_url})

    # Authorization and CSRF: nothing is downloaded.
    u_url = serve_update(u_en, '2.0.0', good2)
    before = snapshot(u_en)
    n_hits = len(hits)
    adm = session()
    orig = sql("SELECT user_group, is_super FROM users WHERE username='PixelMod'").split('\t')
    sql("UPDATE users SET user_group='admin', is_super=0 WHERE username='PixelMod'")
    html = adm.open(base + '/login').read().decode()
    adm.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
        {'csrf': csrf(html), 'login': 'PixelMod', 'password': 'password123'}).encode()))
    try:
        _, code = updpost(adm, u_url, u_en)
        check('non-super admin cannot update from a catalog', code == 403 and snapshot(u_en) == before, code)
    finally:
        sql("UPDATE users SET user_group='%s', is_super=%s WHERE username='PixelMod'" % tuple(orig))
    updpost(super_s, u_url, u_en, token=False)
    check('catalog update without a CSRF token is refused',
          snapshot(u_en) == before and not any(h.startswith('/z/') for h in hits[n_hits:]), hits[n_hits:])
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': u_url})

    # Failure at each stage leaves the old version intact and loading.
    upd_refused('update download failure', u_en,
                serve_update(u_en, '2.0.0', b'gone', status=404, sha_of=good2), 'HTTP 404', mk_en)
    upd_refused('update digest mismatch', u_en,
                serve_update(u_en, '2.0.0', good2 + b'tamper', sha_of=good2), 'sha-256', mk_en)
    upd_refused('update extraction refused (path traversal)', u_en,
                serve_update(u_en, '2.0.0', uzip(u_en, '2.0.0', v2_en, {u_en + '/../../evil216.php': '<?php'})),
                'unsafe path', mk_en)
    upd_refused('update validation refused (manifest id differs from folder)', u_en,
                serve_update(u_en, '2.0.0', uzip(u_en, '2.0.0', v2_en, ident='zz216-other')),
                'does not match folder name', mk_en)
    upd_refused('update validation refused (zip folder differs from entry id)', u_en,
                serve_update(u_en, '2.0.0', uzip(u_en, '2.0.0', v2_en, folder='zz216-else-%d' % PID, ident='zz216-else-%d' % PID)),
                'does not match the catalog entry', mk_en)
    upd_refused('update swap failure', u_en, serve_update(u_en, '2.0.0', good2),
                'old version was restored', mk_en, conf="'plugin_update_fail_swap' => true,")
    upd_refused('update not newer', u_en, serve_update(u_en, '1.0.0', uzip(u_en, '1.0.0', v2_en)),
                'not newer', mk_en, downloads=0)
    # The catalog may claim a newer version than the zip actually ships.
    upd_refused('update where the zip ships an older version than the catalog claims', u_en,
                serve_update(u_en, '2.0.0', uzip(u_en, '1.0.0', v2_en)),
                'ships version 1.0.0', mk_en, downloads=1)
    none_url = serve_update(u_none, '2.0.0', uzip(u_none, '2.0.0', v2_en))
    body, _ = updpost(super_s, none_url, u_none)
    check('update of a plugin that is not installed is refused and creates nothing',
          'not installed' in flat(body) and not os.path.exists(os.path.join(PLUGINS, u_none)) and staging_empty(),
          flat(body)[:300])
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': none_url})
    check('the traversal path was never written', not os.path.exists(os.path.join(ROOT, 'evil216.php'))
          and not os.path.exists(os.path.join(PLUGINS, 'evil216.php')))

    cfg_text = open(CFG).read()
    zu_url = serve_update(u_en, '2.0.0', good2)
    try:
        with open(CFG, 'w') as f:
            f.write(cfg_text.replace('];', "    'plugin_zip_unavailable' => true,\n];"))
        page, _ = get(super_s, '/admin/plugins')
        check('without a zip extension the Update button is replaced by an explanation',
              '/admin/plugins/catalog/update' not in page and 'zip extension' in page.lower())
    finally:
        with open(CFG, 'w') as f:
            f.write(cfg_text)
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': zu_url})
    upd_refused('update without a zip extension', u_en, serve_update(u_en, '2.0.0', good2),
                'zip extension', mk_en, conf="'plugin_zip_unavailable' => true,", downloads=0)

    # Success: enabled stays enabled, settings and records untouched, nothing runs.
    pre = snapshot(u_en)
    m = sql('SELECT COALESCE(MAX(id),0) FROM modlog')
    u_url = serve_update(u_en, '2.0.0', good2)
    body, code = updpost(super_s, u_url, u_en)
    home, hcode = get(super_s, '/')
    after = snapshot(u_en)
    check('update replaces the files', ujson(u_en, '2.0.0') in after[4] and v2_en in after[5], after[4])
    check('update keeps an enabled plugin enabled and loading',
          hcode == 200 and row_state(u_en) == '1\t1' and v2_en in home and mk_en not in home)
    check('update leaves settings and migration records unchanged', pre[2:4] == after[2:4], (pre[2:4], after[2:4]))
    check('update does not run the new migration', not table_exists(u_table2))
    check('update leaves no staging or aside folder', staging_empty() and plugin_dirs() == pre[0])
    check('update is logged with old version, new version and source',
          sql("SELECT COUNT(*) FROM modlog WHERE action='plugin_update' AND detail LIKE '%%%s%%' "
              "AND detail LIKE '%%1.0.0%%' AND detail LIKE '%%2.0.0%%' AND detail LIKE '%%%s%%' AND id > %s"
              % (u_en, u_url, m)) == '1')
    page, _ = get(super_s, '/admin/plugins')
    check('after the update the entry shows installed and offers no Update',
          '/admin/plugins/catalog/update' not in entry_block(page, u_en)
          and '(installed 2.0.0)' in entry_block(page, u_en), entry_block(page, u_en)[:300])
    check('the core migrator applies the new version\'s migration',
          migrate() and table_exists(u_table2)
          and sql("SELECT COUNT(*) FROM plugin_migrations WHERE `plugin`='%s'" % u_en) == '2')
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': u_url})

    # A disabled plugin stays disabled.
    pre = snapshot(u_dis)
    u_url = serve_update(u_dis, '2.0.0', uzip(u_dis, '2.0.0', v2_dis))
    updpost(super_s, u_url, u_dis)
    home, hcode = get(super_s, '/')
    after = snapshot(u_dis)
    check('update replaces a disabled plugin\'s files', ujson(u_dis, '2.0.0') in after[4], after[4])
    check('update keeps a disabled plugin disabled and unloaded',
          row_state(u_dis) == '1\t0' and hcode == 200 and v2_dis not in home and mk_dis not in home)
    check('a disabled plugin\'s settings and migration records are unchanged', pre[2:4] == after[2:4])
    post(super_s, '/admin/plugins', '/admin/plugins/catalog/remove', {'url': u_url})

    # --- zip upload (issue #213) ---------------------------------------------
    zup = 'zz213-up-%d' % PID
    zmark = 'zz213-mark-' + zup
    fixtures.append(zup)
    page, _ = get(super_s, '/admin/plugins')
    check('plugins page offers the zip upload form',
          'name="plugin_zip"' in page and '/admin/plugins/upload' in page)
    dirs_before = plugin_dirs()

    # Non-super and token-less requests never reach the extractor.
    admin_s = session()
    orig = sql("SELECT user_group, is_super FROM users WHERE username='PixelMod'").split('\t')
    sql("UPDATE users SET user_group='admin', is_super=0 WHERE username='PixelMod'")
    html = admin_s.open(base + '/login').read().decode()
    admin_s.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
        {'csrf': csrf(html), 'login': 'PixelMod', 'password': 'password123'}).encode()))
    try:
        _, code = upload(admin_s, plugin_zip(zup))
        check('non-super admin cannot upload a plugin zip', code == 403 and plugin_dirs() == dirs_before, code)
    finally:
        sql("UPDATE users SET user_group='%s', is_super=%s WHERE username='PixelMod'" % tuple(orig))
    body, _ = upload(super_s, plugin_zip(zup), token=False)
    check('upload without a CSRF token is refused', plugin_dirs() == dirs_before and 'session expired' in body.lower())

    body, _ = upload(super_s, plugin_zip(zup))
    home, code = get(super_s, '/')
    page, row = listing(zup)
    check('valid zip installs into plugins/', os.path.isfile(os.path.join(PLUGINS, zup, 'bootstrap.php')))
    check('uploaded plugin lists as off', '[off]' in row, row)
    check('uploaded plugin has an explicit disabled row', row_state(zup) == '1\t0', row_state(zup))
    check('uploaded plugin is not loaded and home is 200', code == 200 and zmark not in home, code)
    check('upload leaves no staging leftovers', staging_empty())
    check('install is recorded with its source',
          modlog_count('plugin_install', '%' + zup + '%upload%') == '1')
    post(super_s, '/admin/plugins', '/admin/plugin/' + zup)
    check('enabling the uploaded plugin then loads it', zmark in get(super_s, '/')[0])

    def refused(label, data, reason, filename='plugin.zip'):
        before = plugin_dirs()
        body, code = upload(super_s, data, filename)
        check(label + ': refused with a reason', code == 200 and reason.lower() in htmllib.unescape(body).lower(),
              re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', body))[300:700] if reason not in body else reason)
        check(label + ': nothing left on disk', plugin_dirs() == before and staging_empty())
        check(label + ': refusal is logged',
              sql("SELECT COUNT(*) FROM modlog WHERE action='plugin_install_refused' "
                  "AND detail LIKE '%%%s%%' AND id > %s" % (reason[:20].replace("'", ''), mark)) != '0')

    mark = sql('SELECT COALESCE(MAX(id),0) FROM modlog')
    refused('existing target folder', plugin_zip(zup), 'already exists')
    refused('not a zip', b'this is not a zip at all', 'not a valid zip')
    refused('a zip named like text still must be a zip', b'PK\x03\x04junk', 'not a valid zip', 'x.txt')
    wl = 'zz213-lay-%d' % PID
    refused('two top-level folders',
            make_zip({wl + '/plugin.json': manifest(wl), wl + '/bootstrap.php': '<?php',
                      'other/readme.txt': 'x'}), 'exactly one top-level folder')
    refused('files at the zip root', make_zip({'plugin.json': manifest(wl), 'bootstrap.php': '<?php'}),
            'exactly one top-level folder')
    refused('folder without manifest', make_zip({wl + '/bootstrap.php': '<?php'}), 'plugin.json is missing')
    wid = 'zz213-id-%d' % PID
    refused('manifest id not matching folder', plugin_zip(wid, ident='zz213-other'),
            'manifest id "zz213-other" does not match folder name "%s"' % wid)
    refused('path traversal', plugin_zip(wl, extra={wl + '/../../evil.php': '<?php'}), 'unsafe path')
    refused('absolute path', plugin_zip(wl, extra={'/etc/evil.php': 'x'}), 'unsafe path')
    refused('drive prefix', plugin_zip(wl, extra={'C:/evil.php': 'x'}), 'unsafe path')
    refused('backslash path', plugin_zip(wl, extra={wl + '\\..\\evil.php': 'x'}), 'unsafe path')
    refused('symlink entry', plugin_zip(wl, extra={wl + '/link': '/etc/passwd'}, symlinks=(wl + '/link',)),
            'symbolic link')
    refused('oversized file', plugin_zip(wl, extra={wl + '/big.bin': '0' * (6 * 1024 * 1024)}), 'too large')
    refused('too many entries', plugin_zip(wl, extra={wl + '/f%d.txt' % i: 'x' for i in range(600)}),
            'too many files')
    check('traversal never wrote outside plugins/',
          not os.path.exists(os.path.join(ROOT, 'evil.php')) and not os.path.exists(os.path.join(PLUGINS, 'evil.php')))
    refused('no file chosen', None, 'choose a zip')

    # Hosts without ZipArchive get an explanation, not a broken form.
    cfg_text = open(CFG).read()
    try:
        with open(CFG, 'w') as f:
            f.write(cfg_text.replace('];', "    'plugin_zip_unavailable' => true,\n];"))
        page, _ = get(super_s, '/admin/plugins')
        check('missing zip extension is explained on the page',
              'zip extension' in page.lower() and 'name="plugin_zip"' not in page)
        body, _ = upload(super_s, plugin_zip('zz213-nozip-%d' % PID))
        check('upload is refused when the zip extension is missing',
              not os.path.isdir(os.path.join(PLUGINS, 'zz213-nozip-%d' % PID)))
    finally:
        with open(CFG, 'w') as f:
            f.write(cfg_text)
    check('upload form returns once the extension is back',
          'name="plugin_zip"' in get(super_s, '/admin/plugins')[0])
finally:
    for name in fixtures + catalog_fixtures + ['zz28-baduninstall-%d' % PID]:
        sql("DELETE FROM plugins WHERE name='%s'" % name)
        sql("DELETE FROM settings WHERE `key` LIKE '%s.%%'" % name)
        sql("DELETE FROM plugin_migrations WHERE `plugin`='%s'" % name)
        shutil.rmtree(os.path.join(PLUGINS, name), ignore_errors=True)
        if os.path.isdir(os.path.join(PLUGINS, name)):  # created by the web user
            try:
                post(super_s, '/admin/plugins', '/admin/plugin/%s/uninstall' % name)
            except Exception:
                pass
    for marker in glob.glob(os.path.join(ROOT, 'storage', 'zz28-baduninstall-%d.txt' % PID)):
        os.remove(marker)
    shutil.rmtree(os.path.join(ROOT, 'storage', 'plugin-staging'), ignore_errors=True)
    sql('DROP TABLE IF EXISTS `%s`' % probe_table)
    sql('DROP TABLE IF EXISTS `%s`' % bad_table)
    sql('DROP TABLE IF EXISTS `zz216_probe_%d`' % PID)
    sql('DROP TABLE IF EXISTS `zz216_new_%d`' % PID)
    sql("DELETE FROM settings WHERE `key`='homepage_url'")
    sql("DELETE FROM settings WHERE `key`='plugin_catalogs'")
    sql("DELETE FROM modlog WHERE action LIKE 'plugin_catalog%'")
    try:  # cache files belong to the web user; its refresh route clears them
        post(super_s, '/admin/plugins', '/admin/plugins/catalog/refresh')
    except Exception:
        pass
    for cache in glob.glob(os.path.join(ROOT, 'storage', 'cache', 'catalog-*.json')):
        try:
            os.remove(cache)
        except OSError:
            note('could not remove ' + cache)
    # Restore the regime marker if a failed run short-circuited the backfill.
    migrate()

finish()
