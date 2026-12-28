"""Subfolder install (issue #288, v1.0.1).

A fresh package-root upload inside a site subfolder must work end to end: the
missing-config redirect keeps the prefix, the installer writes it into
config.php, and the board routes, assets, sitemap, 404, canonical links, forms,
login next and cookies all stay under it. The prefix is arbitrary (not the
reporter's /techwiz) and may be nested. Root installs stay at the root.
"""
import http.cookiejar
import os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test') + '-subfolder'
DB = os.environ.get('RETROBB_INSTALL_DB', 'retrobb_install_check') + '_sub'
PREFIX = '/campus/commons'  # arbitrary, nested, not /techwiz

ROUTER = r'''<?php
declare(strict_types=1);
// Test router that reproduces the package-root .htaccess layout: real files
// under public/ serve as-is, everything else boots public/index.php, and
// SCRIPT_NAME names the entry script the way Apache does after a rewrite.
function rb_serve(string $prefix, string $root, string $rest): bool
{
    $rel = ltrim($rest, '/');
    $candidate = $root . '/public/' . $rel;
    if ($rel !== '' && is_file($candidate)) {
        if (str_ends_with($candidate, '.php')) {
            $_SERVER['SCRIPT_NAME'] = $prefix . '/public/' . $rel;
            require $candidate;
            return true;
        }
        $ext = strtolower(pathinfo($candidate, PATHINFO_EXTENSION));
        $mime = [
            'css' => 'text/css', 'js' => 'application/javascript',
            'png' => 'image/png', 'jpg' => 'image/jpeg', 'jpeg' => 'image/jpeg',
            'webp' => 'image/webp', 'gif' => 'image/gif', 'svg' => 'image/svg+xml',
            'ico' => 'image/x-icon', 'woff2' => 'font/woff2',
        ][$ext] ?? 'application/octet-stream';
        header('Content-Type: ' . $mime);
        readfile($candidate);
        return true;
    }
    $_SERVER['SCRIPT_NAME'] = $prefix . '/public/index.php';
    require $root . '/public/index.php';
    return true;
}

$uri = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?? '/';
$prefix = getenv('SUBPREFIX') ?: '/campus/commons';
if ($uri === $prefix || str_starts_with($uri, $prefix . '/')) {
    $rest = substr($uri, strlen($prefix));
    return rb_serve($prefix, '/srv/sub', $rest === '' ? '/' : $rest);
}
return rb_serve('', '/srv/root', $uri);
'''


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True)


class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


def opener():
    return urllib.request.build_opener(NoRedir, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def req(op, base, path, fields=None, method=None):
    data = urllib.parse.urlencode(fields).encode() if fields is not None else None
    r = urllib.request.Request(base + path, data=data, method=method)
    try:
        resp = op.open(r, timeout=15)
        return resp.status, resp.headers, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def sql(db, q):
    r = sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-N', '-B', db, '-e', q)
    return r.stdout.strip()


def start():
    tmp = tempfile.mkdtemp(prefix='retrobb-subfolder-')
    with open(os.path.join(tmp, 'router.php'), 'w', encoding='utf-8') as fh:
        fh.write(ROUTER)
    sh('docker', 'rm', '-f', NAME)
    r = sh('docker', 'run', '-d', '--rm', '--name', NAME, '-p', '0:8000',
           '--network', 'retrobb-net', '-v', ROOT + ':/app:ro',
           '-v', tmp + ':/router:ro', '-e', 'SUBPREFIX=' + PREFIX,
           'retrobb-php', 'sh', '-c',
           'mkdir -p /srv/root /srv/sub && cp -a /app/. /srv/root/ '
           '&& rm -rf /srv/root/.git /srv/root/config.php /srv/root/storage/* '
           '&& cp -a /srv/root/. /srv/sub/ && exec php -S 0.0.0.0:8000 /router/router.php')
    if r.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        return tmp, None
    out = sh('docker', 'port', NAME, '8000').stdout.strip()
    port = out.splitlines()[0].rsplit(':', 1)[-1] if out else ''
    if not port:
        shutil.rmtree(tmp, ignore_errors=True)
        return tmp, None
    base = 'http://localhost:%s' % port
    for _ in range(40):
        try:
            urllib.request.urlopen(base + '/install.php', timeout=2).read()
            return tmp, base
        except Exception:
            time.sleep(0.25)
    return tmp, base


tmp = None
try:
    tmp, base = start()
    if not check('subfolder board started', base is not None, base):
        pass
    else:
        # Fresh root layout: '/' redirects to /install.php and the installer serves.
        code, hd, _ = req(opener(), base, '/')
        check('fresh root: / redirects to /install.php',
              code == 302 and hd.get('Location') == '/install.php', '%s %s' % (code, hd.get('Location')))
        code, _, body = req(opener(), base, '/install.php')
        check('fresh root: installer resolves without a loop',
              code == 200 and 'Before we begin' in body, '%s %s' % (code, body[:80]))

        # Fresh arbitrary-prefix subfolder layout.
        code, hd, _ = req(opener(), base, PREFIX + '/')
        check('fresh subfolder: / redirects to <base>/install.php',
              code == 302 and hd.get('Location') == PREFIX + '/install.php',
              '%s %s' % (code, hd.get('Location')))
        code, hd, body = req(opener(), base, PREFIX + '/install.php')
        check('fresh subfolder: installer serves at the prefix without a loop',
              code == 200 and 'Before we begin' in body, '%s %s' % (code, hd.get('Location')))

        # Complete the wizard under the prefix on its own clean database.
        sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
           "DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
           "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
           % (DB, DB, DB))
        op = opener()
        tok = re.compile(r'name="csrf" value="([^"]+)"')
        code, hd, body = req(op, base, PREFIX + '/install.php?step=database')
        m = tok.search(body)
        check('subfolder wizard: database step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'database', 'csrf': m.group(1),
                'mysql_host': 'retrobb-mysql', 'mysql_port': '3306',
                'mysql_db': DB, 'mysql_user': 'retrobb', 'mysql_pass': 'retrobb',
            }, method='POST')
            check('subfolder wizard: database redirect stays under the prefix',
                  code == 302 and hd.get('Location') == PREFIX + '/install.php?step=board',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(op, base, PREFIX + '/install.php?step=board')
            m = tok.search(body)
            check('subfolder wizard: board step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'board', 'csrf': m.group(1), 'board_name': 'Campus Board',
                'board_tagline': 't', 'board_url': '', 'default_skin': 'classic',
                'default_theme': 'auto', 'theme_auto': '1',
            }, method='POST')
            check('subfolder wizard: board redirect stays under the prefix',
                  code == 302 and hd.get('Location') == PREFIX + '/install.php?step=features',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(op, base, PREFIX + '/install.php?step=features')
            m = tok.search(body)
            check('subfolder wizard: features step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'features', 'csrf': m.group(1), 'feature_alerts': '1',
                'feature_mentions': '1', 'feature_reactions': '1', 'feature_pms': '1',
            }, method='POST')
            check('subfolder wizard: features redirect stays under the prefix',
                  code == 302 and hd.get('Location') == PREFIX + '/install.php?step=owner',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(op, base, PREFIX + '/install.php?step=owner')
            m = tok.search(body)
            check('subfolder wizard: owner step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'owner', 'csrf': m.group(1), 'admin_user': 'campus_owner',
                'admin_email': 'campus_owner@example.test',
                'admin_pass': 'password123', 'admin_pass2': 'password123',
            }, method='POST')
            check('subfolder wizard: install completes', code == 200 and 'Welcome aboard' in body, code)

        cfg = sh('docker', 'exec', NAME, 'php', '-r',
                 '$c = require "/srv/sub/config.php"; echo $c["base_path"] ?? "<unset>";')
        check('subfolder wizard: config.php records the detected base path',
              cfg.returncode == 0 and cfg.stdout.strip() == PREFIX, cfg.stdout.strip() or cfg.stderr)

        # Post-install: routes, assets, sitemap, 404 and cookies under the prefix.
        op2 = opener()
        code, hd, body = req(op2, base, PREFIX + '/')
        check('subfolder board: home serves', code == 200 and PREFIX + '/login' in body, '%s %s' % (code, hd.get('Location')))
        code, hd, body = req(op2, base, PREFIX + '/login')
        check('subfolder board: login serves and its form action is prefixed',
              code == 200 and 'action="' + PREFIX + '/login"' in body, code)
        cookies = hd.get_all('Set-Cookie') or []
        check('subfolder board: session cookie path is scoped to the prefix',
              any(re.search(r'[Pp]ath=' + re.escape(PREFIX) + r'(;|$)', c) for c in cookies),
              cookies)

        code, hd, body = req(op2, base, PREFIX + '/assets/style-retro.css')
        check('subfolder board: assets serve under the prefix',
              code == 200 and 'css' in (hd.get('Content-Type') or ''), hd.get('Content-Type'))

        code, hd, body = req(op2, base, PREFIX + '/sitemap.xml')
        check('subfolder board: sitemap serves and links the prefixed stylesheet',
              code == 200 and PREFIX + '/sitemap.xsl' in body, code)

        code, hd, body = req(op2, base, PREFIX + '/nonexistent-page')
        check('subfolder board: 404 echoes the prefixed path',
              code == 404 and '<title>404 — Not found' in body
              and '<code>' + PREFIX + '/nonexistent-page</code>' in body, code)

        # Guest login redirect and the stored next destination stay inside the prefix.
        code, hd, body = req(op2, base, PREFIX + '/settings/profile')
        check('subfolder board: guest is sent to the prefixed login with a relative next',
              code == 302 and hd.get('Location') == PREFIX + '/login?next=%2Fsettings%2Fprofile',
              '%s %s' % (code, hd.get('Location')))
        op3 = opener()
        code, hd, body = req(op3, base, PREFIX + '/login?next=%2Fsettings%2Fprofile')
        m = tok.search(body)
        check('subfolder board: login renders with a token', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op3, base, PREFIX + '/login', {
                'csrf': m.group(1), 'login': 'campus_owner', 'password': 'password123',
                'next': '/settings/profile',
            }, method='POST')
            check('subfolder board: login lands on the prefixed next destination',
                  code == 302 and hd.get('Location') == PREFIX + '/settings/profile',
                  '%s %s' % (code, hd.get('Location')))

        # Canonical redirect and canonical tag carry exactly one prefix.
        forum = sql(DB, 'SELECT id, slug FROM forums ORDER BY id LIMIT 1').split('\t')
        topic = sql(DB, 'SELECT id, slug FROM topics ORDER BY id LIMIT 1').split('\t')
        check('subfolder board: seeded forum and topic exist',
              len(forum) == 2 and len(topic) == 2, '%r %r' % (forum, topic))
        if len(topic) == 2:
            tid, tslug = topic
            want = PREFIX + '/topic/%s.t%s' % (tslug, tid)
            code, hd, body = req(opener(), base, PREFIX + '/topic/wrong-%s.t%s' % (tslug, tid))
            check('subfolder board: canonical redirect carries one prefix',
                  code == 301 and hd.get('Location') == want, '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opener(), base, want)
            check('subfolder board: topic serves with one prefix in its canonical tag',
                  code == 200 and 'rel="canonical" href="' + want + '"' in body, code)
        if len(forum) == 2:
            fid, fslug = forum
            want = PREFIX + '/forum/%s.f%s' % (fslug, fid)
            code, hd, body = req(opener(), base, want)
            check('subfolder board: forum route serves under the prefix', code == 200, code)
            code, hd, body = req(opener(), base, PREFIX + '/forum/wrong-%s.f%s' % (fslug, fid))
            check('subfolder board: forum canonical redirect carries one prefix',
                  code == 301 and hd.get('Location') == want, '%s %s' % (code, hd.get('Location')))
finally:
    sh('docker', 'rm', '-f', NAME)
    sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
       "DROP DATABASE IF EXISTS `%s`;" % DB)
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)

finish()
