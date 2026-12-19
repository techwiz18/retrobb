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
    catalog_fixtures.extend([cat_inst, cat_upd, cat_down])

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
    check('catalog-installed plugin lists as off with no state row',
          '[off]' in row and row_state(ci_ok) == '0\t-1', row_state(ci_ok))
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
    check('uploaded plugin has no state row', row_state(zup) == '0\t-1', row_state(zup))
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
