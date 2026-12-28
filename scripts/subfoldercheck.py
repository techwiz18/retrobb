"""Subfolder install (issue #288, v1.0.1).

A fresh package-root upload inside a site subfolder must work end to end: the
missing-config redirect keeps the prefix, the installer writes it into
config.php, and the board routes, assets, sitemap, 404, canonical links, forms,
login next and cookies all stay under it. The prefix is arbitrary (not the
reporter's /techwiz) and may be nested. Root installs stay at the root.
"""
import os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import csrf, request, session, sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test') + '-subfolder'
DB = os.environ.get('RETROBB_INSTALL_DB', 'retrobb_install_check') + '_sub'
BAD_DB = DB + '_bad'
EMPTY_DB = DB + '_empty'
KEPT_DB = DB + '_kept'
PREFIX = '/campus/commons'  # arbitrary, nested, not /techwiz

ROUTER = r'''<?php
declare(strict_types=1);
// Test router that reproduces the package-root .htaccess layout: real files
// under public/ serve as-is, everything else boots public/index.php, and
// SCRIPT_NAME names the entry script the way Apache does after a rewrite.
if (isset($_GET['__base_path_probe'])) {
    $_SERVER['SCRIPT_NAME'] = (string) $_GET['__base_path_probe'];
    require '/srv/root/core/helpers.php';
    echo base_path();
    return true;
}
if (isset($_GET['__rb_script_name'])) {
    $GLOBALS['rb_script_name'] = (string) $_GET['__rb_script_name'];
}
function rb_serve(string $prefix, string $root, string $rest): bool
{
    $rel = ltrim($rest, '/');
    $candidate = $root . '/public/' . $rel;
    if ($rel !== '' && is_file($candidate)) {
        if (str_ends_with($candidate, '.php')) {
            $_SERVER['SCRIPT_NAME'] = $GLOBALS['rb_script_name'] ?? ($prefix . '/public/' . $rel);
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
    $_SERVER['SCRIPT_NAME'] = $GLOBALS['rb_script_name'] ?? ($prefix . '/public/index.php');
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


def req(op, base, path, fields=None, method=None, headers=None):
    return request(op, path, fields=fields, method=method, base=base, headers=headers)


def start():
    tmp = tempfile.mkdtemp(prefix='retrobb-subfolder-')
    with open(os.path.join(tmp, 'router.php'), 'w', encoding='utf-8') as fh:
        fh.write(ROUTER)
    sh('docker', 'rm', '-f', NAME)
    r = sh('docker', 'run', '-d', '--rm', '--name', NAME, '-p', '0:8000', '-p', '0:8001',
           '--network', 'retrobb-net', '-v', ROOT + ':/app:ro',
           '-v', tmp + ':/router:ro', '-e', 'SUBPREFIX=' + PREFIX,
           'retrobb-php', 'sh', '-c',
           'mkdir -p /srv/root /srv/sub /srv/pub && cp -a /app/. /srv/root/ '
           '&& rm -rf /srv/root/.git /srv/root/config.php /srv/root/storage/* '
           '&& cp -a /srv/root/. /srv/sub/ && cp -a /srv/root/. /srv/pub/ '
           '&& (php -S 0.0.0.0:8001 -t /srv/pub/public /srv/pub/public/router.php '
           '>/dev/null 2>&1 &) && exec php -S 0.0.0.0:8000 /router/router.php')
    if r.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        return tmp, None, None
    out = sh('docker', 'port', NAME, '8000').stdout.strip()
    port = out.splitlines()[0].rsplit(':', 1)[-1] if out else ''
    pubout = sh('docker', 'port', NAME, '8001').stdout.strip()
    pubport = pubout.splitlines()[0].rsplit(':', 1)[-1] if pubout else ''
    if not port or not pubport:
        shutil.rmtree(tmp, ignore_errors=True)
        return tmp, None, None
    base = 'http://localhost:%s' % port
    pubbase = 'http://localhost:%s' % pubport
    for _ in range(40):
        try:
            urllib.request.urlopen(base + '/install.php', timeout=2).read()
            urllib.request.urlopen(pubbase + '/install.php', timeout=2).read()
            return tmp, base, pubbase
        except Exception:
            time.sleep(0.25)
    return tmp, base, pubbase


tmp = None
try:
    tmp, base, pubbase = start()
    if not check('subfolder board started', base is not None and pubbase is not None, '%s %s' % (base, pubbase)):
        pass
    else:
        # public/ as the document root at the domain root stays unchanged.
        code, hd, _ = req(session(follow=False), pubbase, '/')
        check('public-docroot fresh: / redirects to /install.php',
              code == 302 and hd.get('Location') == '/install.php', '%s %s' % (code, hd.get('Location')))
        code, _, body = req(session(follow=False), pubbase, '/install.php')
        check('public-docroot fresh: installer serves at the root',
              code == 200 and 'Before we begin' in body, '%s %s' % (code, body[:80]))

        # Fresh root layout: '/' redirects to /install.php and the installer serves.
        code, hd, _ = req(session(follow=False), base, '/')
        check('fresh root: / redirects to /install.php',
              code == 302 and hd.get('Location') == '/install.php', '%s %s' % (code, hd.get('Location')))
        code, _, body = req(session(follow=False), base, '/install.php')
        check('fresh root: installer resolves without a loop',
              code == 200 and 'Before we begin' in body, '%s %s' % (code, body[:80]))

        # In-process config.php changes are observed, not hidden by a static cache.
        chg = sh('docker', 'exec', NAME, 'php', '-r',
                 '$f="/srv/root/config.php"; require "/srv/root/core/helpers.php"; $out=[]; try {'
                 '$out[]=base_path();'
                 'file_put_contents($f,"<?php return [\'base_path\'=>\'/inproc-one\'];"); $out[]=base_path();'
                 'file_put_contents($f,"<?php return [\'base_path\'=>\'/inproc-two\'];"); $out[]=base_path();'
                 'file_put_contents($f,"<?php return [\'base_path\'=>\'\'];"); $out[]=base_path();'
                 '} finally { @unlink($f); } echo json_encode($out, JSON_UNESCAPED_SLASHES);')
        check('config.php base_path changes are observed in one process',
              chg.returncode == 0 and chg.stdout.strip() == '["","/inproc-one","/inproc-two",""]',
              chg.stdout.strip() or chg.stderr)

        # Explicit config.php base_path wins over script-name detection.
        for label, cfgval, want in [
            ('explicit prefix', '/explicit', '/explicit'),
            ('explicit empty', '', ''),
        ]:
            seed = sh('docker', 'exec', NAME, 'php', '-r',
                      'file_put_contents("/srv/root/config.php", "<?php return " . var_export(["base_path" => "'
                      + cfgval + '"], true) . ";");')
            q = urllib.parse.urlencode({'__base_path_probe': '/campus/commons/index.php'})
            code, _, body = req(session(follow=False), base, '/?' + q)
            sh('docker', 'exec', NAME, 'rm', '-f', '/srv/root/config.php')
            check('config base_path overrides script detection: ' + label,
                  seed.returncode == 0 and code == 200 and body == want,
                  '%s %r (want %r)' % (code, body, want))

        # Detected prefixes accept URL-safe segments only: traversal, empty
        # segments and unsafe characters yield ''; valid nested paths detect.
        for label, script, want in [
            ('root entry', '/index.php', ''),
            ('root install entry', '/install.php', ''),
            ('nested entry', '/campus/commons/index.php', '/campus/commons'),
            ('nested public entry', '/campus/commons/public/install.php', '/campus/commons'),
            ('url-safe segments', '/a~b/c.d_e-f/index.php', '/a~b/c.d_e-f'),
            ('angle bracket', '/bad<script>/index.php', ''),
            ('space', '/bad path/index.php', ''),
            ('percent', '/bad%20path/index.php', ''),
            ('dot segment', '/a/./b/index.php', ''),
            ('dotdot segment', '/a/../b/index.php', ''),
            ('leading dotdot', '/../index.php', ''),
            ('empty segment', '/a//b/index.php', ''),
            ('trailing newline script', '/campus/commons/index.php\n', ''),
            ('unrecognized script', '/foo/bar.php', ''),
            ('unrecognized nested script', '/campus/commons/other.php', ''),
            ('unrecognized public script', '/campus/commons/public/other.php', ''),
        ]:
            q = urllib.parse.urlencode({'__base_path_probe': script})
            code, _, body = req(session(follow=False), base, '/?' + q)
            check('base path detection: ' + label,
                  code == 200 and body == want, '%s %r (want %r)' % (code, body, want))
        seg = sh('docker', 'exec', NAME, 'php', '-r',
                 'require "/srv/root/core/helpers.php"; '
                 'echo json_encode([base_path_prefix_valid("campus/commons"), '
                 'base_path_prefix_valid("bad\\n"), base_path_prefix_valid("a/../b"), '
                 'base_path_prefix_valid("a//b"), base_path_prefix_valid("")]);')
        check('base path prefix validator rejects newline and traversal segments',
              seg.returncode == 0 and seg.stdout.strip() == '[true,false,false,false,true]',
              seg.stdout.strip() or seg.stderr)

        # Fresh arbitrary-prefix subfolder layout.
        code, hd, _ = req(session(follow=False), base, PREFIX + '/')
        check('fresh subfolder: / redirects to <base>/install.php',
              code == 302 and hd.get('Location') == PREFIX + '/install.php',
              '%s %s' % (code, hd.get('Location')))
        code, hd, body = req(session(follow=False), base, PREFIX + '/install.php')
        check('fresh subfolder: installer serves at the prefix without a loop',
              code == 200 and 'Before we begin' in body, '%s %s' % (code, hd.get('Location')))

        # Complete the wizard under the prefix on its own clean database.
        sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
           "DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
           "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
           % (DB, DB, DB))
        op = session(follow=False)
        def token(html):
            try:
                return csrf(html)
            except (AttributeError, TypeError):
                return ''
        code, hd, body = req(op, base, PREFIX + '/install.php?step=database')
        m = token(body)
        check('subfolder wizard: database step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'database', 'csrf': m,
                'mysql_host': 'retrobb-mysql', 'mysql_port': '3306',
                'mysql_db': DB, 'mysql_user': 'retrobb', 'mysql_pass': 'retrobb',
            }, method='POST')
            check('subfolder wizard: database redirect stays under the prefix',
                  code == 302 and hd.get('Location') == PREFIX + '/install.php?step=board',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(op, base, PREFIX + '/install.php?step=board',
                                headers={'Host': 'campus.example.test'})
            m = token(body)
            check('subfolder wizard: board step renders at the prefix', code == 200 and bool(m), code)
            check('subfolder wizard: Board URL prefill keeps the prefix',
                  'value="https://campus.example.test' + PREFIX + '/"' in body, body[:200])
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'board', 'csrf': m, 'board_name': 'Campus Board',
                'board_tagline': 't', 'board_url': '', 'default_skin': 'classic',
                'default_theme': 'auto', 'theme_auto': '1',
            }, method='POST')
            check('subfolder wizard: board redirect stays under the prefix',
                  code == 302 and hd.get('Location') == PREFIX + '/install.php?step=features',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(op, base, PREFIX + '/install.php?step=features')
            m = token(body)
            check('subfolder wizard: features step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'features', 'csrf': m, 'feature_alerts': '1',
                'feature_mentions': '1', 'feature_reactions': '1', 'feature_pms': '1',
            }, method='POST')
            check('subfolder wizard: features redirect stays under the prefix',
                  code == 302 and hd.get('Location') == PREFIX + '/install.php?step=owner',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(op, base, PREFIX + '/install.php?step=owner')
            m = token(body)
            check('subfolder wizard: owner step renders at the prefix', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op, base, PREFIX + '/install.php', {
                'form_step': 'owner', 'csrf': m, 'admin_user': 'campus_owner',
                'admin_email': 'campus_owner@example.test',
                'admin_pass': 'password123', 'admin_pass2': 'password123',
            }, method='POST')
            check('subfolder wizard: install completes', code == 200 and 'Welcome aboard' in body, code)

        cfg = sh('docker', 'exec', NAME, 'php', '-r',
                 '$c = require "/srv/sub/config.php"; echo $c["base_path"] ?? "<unset>";')
        check('subfolder wizard: config.php records the detected base path',
              cfg.returncode == 0 and cfg.stdout.strip() == PREFIX, cfg.stdout.strip() or cfg.stderr)
        envbase = sh('docker', 'exec', '-e', 'RETROBB_BASE_PATH=/forced', NAME, 'php', '-r',
                     'require "/srv/sub/core/helpers.php"; echo base_path();')
        check('env base path still wins over config.php',
              envbase.returncode == 0 and envbase.stdout.strip() == '/forced',
              envbase.stdout.strip() or envbase.stderr)
        cli = sh('docker', 'exec', NAME, 'php', '-r',
                 '$_SERVER["SCRIPT_NAME"]="/campus/commons/install.php";'
                 ' require "/srv/root/core/helpers.php"; echo base_path();')
        check('CLI base path detection yields empty', cli.returncode == 0 and cli.stdout.strip() == '',
              cli.stdout.strip() or cli.stderr)

        # Post-install: routes, assets, sitemap, 404 and cookies under the prefix.
        op2 = session(follow=False)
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
        op3 = session(follow=False)
        code, hd, body = req(op3, base, PREFIX + '/login?next=%2Fsettings%2Fprofile')
        m = token(body)
        check('subfolder board: login renders with a token', code == 200 and bool(m), code)
        if m:
            code, hd, body = req(op3, base, PREFIX + '/login', {
                'csrf': m, 'login': 'campus_owner', 'password': 'password123',
                'next': '/settings/profile',
            }, method='POST')
            check('subfolder board: login lands on the prefixed next destination',
                  code == 302 and hd.get('Location') == PREFIX + '/settings/profile',
                  '%s %s' % (code, hd.get('Location')))

        # Canonical redirect and canonical tag carry exactly one prefix.
        forum = sql('SELECT id, slug FROM forums ORDER BY id LIMIT 1', db=DB).split('\t')
        topic = sql('SELECT id, slug FROM topics ORDER BY id LIMIT 1', db=DB).split('\t')
        check('subfolder board: seeded forum and topic exist',
              len(forum) == 2 and len(topic) == 2, '%r %r' % (forum, topic))
        if len(topic) == 2:
            tid, tslug = topic
            want = PREFIX + '/topic/%s.t%s' % (tslug, tid)
            code, hd, body = req(session(follow=False), base, PREFIX + '/topic/wrong-%s.t%s' % (tslug, tid))
            check('subfolder board: canonical redirect carries one prefix',
                  code == 301 and hd.get('Location') == want, '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(session(follow=False), base, want)
            check('subfolder board: topic serves with one prefix in its canonical tag',
                  code == 200 and 'rel="canonical" href="' + want + '"' in body, code)
        if len(forum) == 2:
            fid, fslug = forum
            want = PREFIX + '/forum/%s.f%s' % (fslug, fid)
            code, hd, body = req(session(follow=False), base, want)
            check('subfolder board: forum route serves under the prefix', code == 200, code)
            code, hd, body = req(session(follow=False), base, PREFIX + '/forum/wrong-%s.f%s' % (fslug, fid))
            check('subfolder board: forum canonical redirect carries one prefix',
                  code == 301 and hd.get('Location') == want, '%s %s' % (code, hd.get('Location')))

        # An explicit empty base_path key is carried over verbatim on reinstall;
        # env stays external and still wins at runtime.
        sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
           "DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
           "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
           % (EMPTY_DB, EMPTY_DB, EMPTY_DB))
        ope = session(follow=False)
        code, hd, body = req(ope, base, '/install.php?step=database')
        me = token(body)
        check('empty-base installer: database step renders', code == 200 and bool(me), code)
        if me:
            code, hd, body = req(ope, base, '/install.php', {
                'form_step': 'database', 'csrf': me,
                'mysql_host': 'retrobb-mysql', 'mysql_port': '3306',
                'mysql_db': EMPTY_DB, 'mysql_user': 'retrobb', 'mysql_pass': 'retrobb',
            }, method='POST')
            check('empty-base installer: database step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=board',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(ope, base, '/install.php?step=board',
                                 headers={'Host': 'root.example.test'})
            me = token(body)
        if me:
            code, hd, body = req(ope, base, '/install.php', {
                'form_step': 'board', 'csrf': me, 'board_name': 'Root Board',
                'board_tagline': 't', 'board_url': '', 'default_skin': 'classic',
                'default_theme': 'auto', 'theme_auto': '1',
            }, method='POST')
            check('empty-base installer: board step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=features',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(ope, base, '/install.php?step=features')
            me = token(body)
        if me:
            code, hd, body = req(ope, base, '/install.php', {
                'form_step': 'features', 'csrf': me, 'feature_alerts': '1',
                'feature_mentions': '1', 'feature_reactions': '1', 'feature_pms': '1',
            }, method='POST')
            check('empty-base installer: features step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=owner',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(ope, base, '/install.php?step=owner')
            me = token(body)
        if me:
            seed = sh('docker', 'exec', NAME, 'php', '-r',
                      'file_put_contents("/srv/root/config.php", "<?php return " . var_export(['
                      '"mysql_host" => "retrobb-mysql", "mysql_port" => 3306, '
                      '"mysql_db" => "' + EMPTY_DB + '", "mysql_user" => "retrobb", '
                      '"mysql_pass" => "retrobb", "base_path" => ""], true) . ";");')
            check('empty-base installer: seeded explicit empty base path',
                  seed.returncode == 0, seed.stderr)
            code, hd, body = req(ope, base, '/install.php', {
                'form_step': 'owner', 'csrf': me, 'admin_user': 'root_owner',
                'admin_email': 'root_owner@example.test',
                'admin_pass': 'password123', 'admin_pass2': 'password123',
            }, method='POST')
            check('empty-base installer: install completes',
                  code == 200 and 'Welcome aboard' in body, code)
        cfg = sh('docker', 'exec', NAME, 'php', '-r',
                 '$c = require "/srv/root/config.php"; echo json_encode(['
                 'array_key_exists("base_path", $c), $c["base_path"] ?? null]);')
        check('empty-base installer: config.php keeps explicit empty base_path',
              cfg.returncode == 0 and cfg.stdout.strip() == '[true,""]', cfg.stdout.strip() or cfg.stderr)
        envbase = sh('docker', 'exec', '-e', 'RETROBB_BASE_PATH=/forced', NAME, 'php', '-r',
                     'require "/srv/root/core/helpers.php"; echo base_path();')
        check('empty-base: env remains external and wins over explicit empty base_path',
              envbase.returncode == 0 and envbase.stdout.strip() == '/forced',
              envbase.stdout.strip() or envbase.stderr)

        # Restore the root copy for the next installer run.
        sh('docker', 'exec', NAME, 'sh', '-c',
           'rm -f /srv/root/config.php /srv/root/storage/installed.lock '
           '&& cp /app/public/install.php /srv/root/public/install.php')

        # Reinstall over config.php preserves an existing base_path, even when
        # the entry script would detect a different prefix.
        sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
           "DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
           "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
           % (KEPT_DB, KEPT_DB, KEPT_DB))
        opk = session(follow=False)
        code, hd, body = req(opk, base, '/install.php?step=database')
        mk = token(body)
        check('kept-base installer: database step renders', code == 200 and bool(mk), code)
        if mk:
            code, hd, body = req(opk, base, '/install.php', {
                'form_step': 'database', 'csrf': mk,
                'mysql_host': 'retrobb-mysql', 'mysql_port': '3306',
                'mysql_db': KEPT_DB, 'mysql_user': 'retrobb', 'mysql_pass': 'retrobb',
            }, method='POST')
            check('kept-base installer: database step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=board',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opk, base, '/install.php?step=board',
                                 headers={'Host': 'root.example.test'})
            mk = token(body)
        if mk:
            code, hd, body = req(opk, base, '/install.php', {
                'form_step': 'board', 'csrf': mk, 'board_name': 'Root Board',
                'board_tagline': 't', 'board_url': '', 'default_skin': 'classic',
                'default_theme': 'auto', 'theme_auto': '1',
            }, method='POST')
            check('kept-base installer: board step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=features',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opk, base, '/install.php?step=features')
            mk = token(body)
        if mk:
            code, hd, body = req(opk, base, '/install.php', {
                'form_step': 'features', 'csrf': mk, 'feature_alerts': '1',
                'feature_mentions': '1', 'feature_reactions': '1', 'feature_pms': '1',
            }, method='POST')
            check('kept-base installer: features step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=owner',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opk, base, '/install.php?step=owner')
            mk = token(body)
        if mk:
            kept = '/legacy/board'
            seed = sh('docker', 'exec', NAME, 'php', '-r',
                      'file_put_contents("/srv/root/config.php", "<?php return " . var_export(['
                      '"mysql_host" => "retrobb-mysql", "mysql_port" => 3306, '
                      '"mysql_db" => "' + KEPT_DB + '", "mysql_user" => "retrobb", '
                      '"mysql_pass" => "retrobb", "base_path" => "' + kept + '"], true) . ";");')
            check('kept-base installer: seeded existing base path',
                  seed.returncode == 0, seed.stderr)
            q = urllib.parse.urlencode({'__rb_script_name': '/campus/commons/install.php'})
            code, hd, body = req(opk, base, '/install.php?' + q, {
                'form_step': 'owner', 'csrf': mk, 'admin_user': 'root_owner',
                'admin_email': 'root_owner@example.test',
                'admin_pass': 'password123', 'admin_pass2': 'password123',
            }, method='POST')
            check('kept-base installer: install completes',
                  code == 200 and 'Welcome aboard' in body, code)
        cfg = sh('docker', 'exec', NAME, 'php', '-r',
                 '$c = require "/srv/root/config.php"; echo $c["base_path"] ?? "<unset>";')
        check('kept-base installer: config.php keeps the existing base_path',
              cfg.returncode == 0 and cfg.stdout.strip() == '/legacy/board',
              cfg.stdout.strip() or cfg.stderr)
        q = urllib.parse.urlencode({'__base_path_probe': '/campus/commons/index.php'})
        code, _, body = req(session(follow=False), base, '/?' + q)
        check('kept-base installer: kept base_path overrides script detection',
              code == 200 and body == '/legacy/board', '%s %r' % (code, body))
        sh('docker', 'exec', NAME, 'sh', '-c',
           'rm -f /srv/root/config.php /srv/root/storage/installed.lock '
           '&& cp /app/public/install.php /srv/root/public/install.php')

        # Installer must refuse to persist a detected base path with invalid
        # characters (a vulnerable front end could leave SCRIPT_NAME unvalidated).
        sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
           "DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
           "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
           % (BAD_DB, BAD_DB, BAD_DB))
        opb = session(follow=False)
        code, hd, body = req(opb, base, '/install.php?step=database')
        mb = token(body)
        check('invalid-base installer: database step renders', code == 200 and bool(mb), code)
        if mb:
            code, hd, body = req(opb, base, '/install.php', {
                'form_step': 'database', 'csrf': mb,
                'mysql_host': 'retrobb-mysql', 'mysql_port': '3306',
                'mysql_db': BAD_DB, 'mysql_user': 'retrobb', 'mysql_pass': 'retrobb',
            }, method='POST')
            check('invalid-base installer: database step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=board',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opb, base, '/install.php?step=board',
                                 headers={'Host': 'root.example.test'})
            mb = token(body)
        if mb:
            code, hd, body = req(opb, base, '/install.php', {
                'form_step': 'board', 'csrf': mb, 'board_name': 'Root Board',
                'board_tagline': 't', 'board_url': '', 'default_skin': 'classic',
                'default_theme': 'auto', 'theme_auto': '1',
            }, method='POST')
            check('invalid-base installer: board step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=features',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opb, base, '/install.php?step=features')
            mb = token(body)
        if mb:
            code, hd, body = req(opb, base, '/install.php', {
                'form_step': 'features', 'csrf': mb, 'feature_alerts': '1',
                'feature_mentions': '1', 'feature_reactions': '1', 'feature_pms': '1',
            }, method='POST')
            check('invalid-base installer: features step passes',
                  code == 302 and hd.get('Location') == '/install.php?step=owner',
                  '%s %s' % (code, hd.get('Location')))
            code, hd, body = req(opb, base, '/install.php?step=owner')
            mb = token(body)
        if mb:
            # Seed an invalid existing config.php so the installer's own guard
            # (not just base_path() detection) must refuse to carry it over.
            seed = sh('docker', 'exec', NAME, 'php', '-r',
                      'file_put_contents("/srv/root/config.php", "<?php return " . var_export(['
                      '"mysql_host" => "retrobb-mysql", "mysql_port" => 3306, '
                      '"mysql_db" => "' + BAD_DB + '", "mysql_user" => "retrobb", '
                      '"mysql_pass" => "retrobb", "base_path" => "/bad\\n"], true) . ";");')
            check('invalid-base installer: seeded invalid existing base path',
                  seed.returncode == 0, seed.stderr)
            q = urllib.parse.urlencode({'__rb_script_name': '/bad x/index.php'})
            code, hd, body = req(opb, base, '/install.php?' + q, {
                'form_step': 'owner', 'csrf': mb, 'admin_user': 'root_owner',
                'admin_email': 'root_owner@example.test',
                'admin_pass': 'password123', 'admin_pass2': 'password123',
            }, method='POST')
            check('invalid-base installer: install completes',
                  code == 200 and 'Welcome aboard' in body, code)
        cfg = sh('docker', 'exec', NAME, 'php', '-r',
                 '$c = require "/srv/root/config.php"; echo array_key_exists("base_path", $c) ? $c["base_path"] : "<unset>";')
        check('invalid-base installer: config.php omits invalid base path',
              cfg.returncode == 0 and cfg.stdout.strip() == '<unset>', cfg.stdout.strip() or cfg.stderr)

        # public/ as the document root at the root serves the installed board.
        cp = sh('docker', 'exec', NAME, 'sh', '-c',
                'cp /srv/root/config.php /srv/pub/config.php '
                '&& (cp /srv/root/storage/installed.lock /srv/pub/storage/installed.lock 2>/dev/null || true)')
        check('public-docroot board: installed config copied', cp.returncode == 0, cp.stderr)
        code, hd, body = req(session(follow=False), pubbase, '/')
        check('public-docroot board: home serves at the root',
              code == 200 and '/login' in body, '%s %s' % (code, hd.get('Location')))
        code, hd, body = req(session(follow=False), pubbase, '/login')
        check('public-docroot board: login action stays unprefixed',
              code == 200 and 'action="/login"' in body, code)
        code, hd, body = req(session(follow=False), pubbase, '/assets/style-retro.css')
        check('public-docroot board: assets serve at the root',
              code == 200 and 'css' in (hd.get('Content-Type') or ''), hd.get('Content-Type'))
        code, hd, body = req(session(follow=False), pubbase, '/sitemap.xml')
        check('public-docroot board: sitemap links the root stylesheet',
              code == 200 and '/sitemap.xsl' in body and '/public/' not in body, code)

finally:
    sh('docker', 'rm', '-f', NAME)
    sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e',
       "DROP DATABASE IF EXISTS `%s`; DROP DATABASE IF EXISTS `%s`; DROP DATABASE IF EXISTS `%s`; DROP DATABASE IF EXISTS `%s`;"
       % (DB, BAD_DB, EMPTY_DB, KEPT_DB))
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)

finish()
