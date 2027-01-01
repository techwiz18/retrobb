"""cPanel-like bench checks (issue #241).

Runs only against the Apache bench from `sh scripts/cpanel-bench.sh`: the docroot
is the deployed package root, routing comes from the real .htaccess files, and
the files arrived via the tasks in deploy/cpanel.yml. Everything here is
something `php -S` + public/router.php cannot show.
"""
import os, re, subprocess, sys, urllib.error, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE, get, login, session

NAME = os.environ.get('RETROBB_TEST_NAME', '')
DOCROOT = '/srv/docroot'


class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(path):
    """(status, headers, body) with no redirects followed."""
    try:
        r = urllib.request.build_opener(NoRedir).open(BASE + path)
        return r.status, r.headers, r.read().decode(errors='replace')
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode(errors='replace')


def box(*cmd):
    """Run a command inside the bench container: (rc, stdout)."""
    r = subprocess.run(['docker', 'exec', NAME] + list(cmd), capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


if not NAME.startswith('retrobb-cpanel-'):
    print('cpanelcheck: needs the cPanel bench (sh scripts/cpanel-bench.sh <ns>); RETROBB_TEST_NAME=%r' % NAME)
    sys.exit(2)

# --- Apache really is the server, and the root .htaccess routes into public/ ---
st, hd, body = raw('/login')
check('login renders through root .htaccess', st == 200 and 'csrf' in body, st)
check('served by Apache', 'Apache' in (hd.get('Server') or ''), hd.get('Server'))
check('X-Powered-By not exposed', hd.get('X-Powered-By') is None, hd.get('X-Powered-By'))
st, _, body = raw('/no-such-page-xyz')
check('unknown route is the app 404, not Apache', st == 404 and 'Apache' not in body[:600], st)

# --- Code, config and data never web-served (.htaccess [F] rules) ---
for p in ('/config.php', '/config.example.php', '/core/helpers.php', '/controllers/', '/models/',
          '/migrations/', '/bin/migrate.php', '/storage/', '/storage/deploy-migrate.log',
          '/lang/', '/.htaccess', '/backup.sql', '/dump.sql.gz', '/x.sqlite'):
    st, _, _ = raw(p)
    check('forbidden: %s' % p, st == 403, st)
for p in ('/public/', '/plugins/', '/views/'):
    st, _, body = raw(p)
    check('no directory listing: %s' % p, 'Index of' not in body, st)

# --- Static assets come straight from public/ ---
_, _, home = get(session(), '/')
m = re.search(r'(?:href|src)="([^"]+\.css[^"]*)"', home)
if check('home page links a stylesheet', bool(m)):
    st, hd, _ = raw(m.group(1).replace(BASE, ''))
    check('stylesheet served as CSS', st == 200 and 'css' in (hd.get('Content-Type') or ''),
          '%s %s' % (st, hd.get('Content-Type')))

# --- Nested subfolder package-root layouts (issue #317) ---
SUB_FRESH = '/garden/forum'
SUB_BOARD = '/garden/board'
st, hd, _ = raw(SUB_FRESH + '/')
check('subfolder fresh: / redirects to prefixed installer',
      st == 302 and hd.get('Location') == SUB_FRESH + '/install.php',
      '%s %s' % (st, hd.get('Location')))
st, _, body = raw(SUB_FRESH + '/install.php')
check('subfolder fresh: installer serves through root .htaccess',
      st == 200 and 'Before we begin' in body, st)
st, hd, _ = raw(SUB_FRESH + '/assets/style-retro.css')
check('subfolder fresh: assets serve',
      st == 200 and 'css' in (hd.get('Content-Type') or ''),
      '%s %s' % (st, hd.get('Content-Type')))
for p in ('/config.php', '/core/helpers.php', '/storage/', '/.htaccess'):
    st, _, _ = raw(SUB_FRESH + p)
    check('subfolder fresh forbidden: %s' % p, st == 403, st)

st, _, body = raw(SUB_BOARD + '/login')
check('subfolder board: login serves through root .htaccess',
      st == 200 and 'action="' + SUB_BOARD + '/login"' in body, st)
st, hd, _ = raw(SUB_BOARD + '/assets/style-retro.css')
check('subfolder board: stylesheet serves as CSS',
      st == 200 and 'css' in (hd.get('Content-Type') or ''),
      '%s %s' % (st, hd.get('Content-Type')))
st, _, body = raw(SUB_BOARD + '/no-such-page-xyz')
check('subfolder board: unknown route is the app 404',
      st == 404 and 'Apache' not in body[:600], st)
for p in ('/config.php', '/core/helpers.php', '/storage/', '/.htaccess'):
    st, _, _ = raw(SUB_BOARD + p)
    check('subfolder board forbidden: %s' % p, st == 403, st)

# --- The deploy copy (deploy/cpanel.yml) ---
rc, cfg = box('grep', '-c', 'retrobb_cpanel_', DOCROOT + '/config.php')
check('config.php survived the deploy', rc == 0)
for gone in ('public/router.php', '.cpanel.yml', 'DEPLOY.md', 'scripts', 'docs', 'tests', 'bin/seed.php',
             'public/install.php', 'plugins/hello-world'):
    rc, _ = box('test', '-e', DOCROOT + '/' + gone)
    check('not on the docroot: %s' % gone, rc != 0)
for here in ('index.php', '.htaccess', 'public/.htaccess', 'public/index.php', 'core', 'migrations'):
    rc, _ = box('test', '-e', DOCROOT + '/' + here)
    check('deployed: %s' % here, rc == 0)
rc, log = box('tail', '-n', '3', DOCROOT + '/storage/deploy-migrate.log')
check('deploy migrate task logged OK', rc == 0 and log.splitlines()[-1:] == ['OK'], log[-120:])
rc, owner = box('stat', '-c', '%U', DOCROOT + '/storage')
check('storage/ owned by the web user', owner == 'www-data', owner)

# --- A real session works: PHP writes sessions/storage as the web user ---
op = session()
login(op, 'admin', 'admin123')
st, _, admin = get(op, '/admin')
check('admin login persists a session on Apache', st == 200 and 'AdminCP' in admin, st)

# --- Files served as stored are never type-sniffed, uploads included (#366) ---
for d in ('avatars', 'logos'):
    box('sh', '-c', 'mkdir -p %s/public/%s && printf x > %s/public/%s/zz366.png' % (DOCROOT, d, DOCROOT, d))
for p in ('/assets/forum.js', '/avatars/zz366.png', '/logos/zz366.png'):
    st, headers, _ = raw(p)
    nosniff = headers.get('X-Content-Type-Options')
    check('nosniff on %s' % p, st == 200 and nosniff == 'nosniff', (st, nosniff))
box('rm', '-f', DOCROOT + '/public/avatars/zz366.png', DOCROOT + '/public/logos/zz366.png')

# --- Host PHP environment ---
rc, ver = box('php', '-r', 'echo PHP_VERSION;')
check('php runs in bench', rc == 0 and ver.startswith('8.'), ver)
rc, ml = box('php', '-r', 'echo ini_get("memory_limit");')
check('shared-host php.ini applied', ml == '256M', ml)

finish()
