"""Host-header trust (issue #13 / H1) and proxy-header trust (issue #8).

With board_url blank, nothing may build absolute links from the request Host:
canonicals are relative, the sitemap omits locs, and password-reset mail
refuses to send. With board_url set, absolute links come only from it.

The canonical-host 301 may be skipped only when the request carries the
configured forwarded header with the Board URL's host as its first value, and
the request proves it came from the proxy: a direct peer (REMOTE_ADDR) inside
trusted_proxy_ips, or a matching proxy credential. An empty list trusts
nobody; the explicit legacy flag is the only header-only path. The suite drives
the HTTP surface; the peer is whatever the board actually sees, never a guessed
address.

Peer cheat-sheet for the disposable board:
  - requests from the host through the published port arrive from the docker
    bridge gateway (not loopback), so they are untrusted by default;
  - requests over loopback from inside the board container arrive from
    127.0.0.1 / ::1, which is how a trusted peer is produced.
"""
import http.cookiejar, os, re, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8081')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
CFG = os.path.join(ROOT, 'storage', 'test-config.php')
HEADER = 'X-Forwarded-Host'
V6_PID = '/tmp/hostcheck-v6.pid'


def sql(q):
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', q], capture_output=True, text=True,
                       cwd=ROOT, env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()


def set_board_url(v):
    sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url','%s') "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)" % v.replace("'", "''"))


def php(snippet):
    r = subprocess.run(['docker', 'exec', NAME, 'php', '-r', snippet],
                       capture_output=True, text=True)
    return (r.stdout or '').strip(), r.returncode


def reset_link():
    out, _ = php('require "/app/core/Db.php"; require "/app/core/helpers.php"; '
                 'require "/app/core/Mail.php"; echo RetroBB\\Core\\Mail::resetLink("tok");')
    return out


def fetch(path, host='evil.example'):
    req = urllib.request.Request(BASE + path, headers={'Host': host})
    try:
        return urllib.request.urlopen(req).read().decode()
    except Exception as e:
        return getattr(e, 'read', lambda: b'')().decode()


# --- configuration is re-read per request on the disposable board -----------
BASE_CFG = open(CFG).read() if os.path.isfile(CFG) else ''


def php_lit(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    return "'" + str(v).replace('\\', '\\\\').replace("'", "\\'") + "'"


def write_config(**extra):
    """Rewrite the test config in place: the container bind-mount follows the
    inode, so a temp-file rename would leave the old config mounted.

    Wait out opcache: config.php is compiled by the first request after the
    board starts, and revalidation happens on a 2s timer (same pattern as
    scripts/mfatest.py: revalidation + file-update protection needs ~4s).
    Without the wait the first phase can read the old config while every
    phase is still inside the revalidation window.
    """
    if not BASE_CFG:
        return
    body = ''.join('    %s => %s,\n' % (php_lit(k), php_lit(v)) for k, v in extra.items())
    with open(CFG, 'w') as fh:
        fh.write(BASE_CFG.replace('\n];', '\n' + body + '];'))
    time.sleep(4)


class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


def get(url, headers=None):
    op = urllib.request.build_opener(NoRedir)
    req = urllib.request.Request(url, headers=headers or {})
    try:
        r = op.open(req, timeout=10)
        return r.code, r.headers.get('Location', ''), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def inner(path, headers=(), url='http://127.0.0.1:8000'):
    """One request from inside the board container (loopback peer)."""
    args = ['docker', 'exec', NAME, 'curl', '-sS', '--max-time', '10',
            '-o', '-', '-w', '\n__HTTP__%{http_code} %{redirect_url}']
    for h in headers:
        args += ['-H', h]
    args.append(url + path)
    r = subprocess.run(args, capture_output=True, text=True)
    body, sep, meta = r.stdout.rpartition('\n__HTTP__')
    if not sep:
        return 0, '', (r.stdout + r.stderr)
    code, _, loc = meta.partition(' ')
    return int(code), loc.strip(), body


def start_v6():
    """IPv6 loopback server, so a trusted IPv6 peer can actually hit the board.

    The published board listens on IPv4 only; ::1 has no route to it. A second
    built-in server inside the same container keeps the app, config and DB.
    """
    subprocess.run(['docker', 'exec', NAME, 'sh', '-c',
                    'kill "$(cat %s)" 2>/dev/null || true' % V6_PID], capture_output=True)
    subprocess.run(['docker', 'exec', '-d', NAME, 'sh', '-c',
                    "echo $$ > %s; exec php -S '[::1]:8001' -t public public/router.php" % V6_PID],
                   capture_output=True)
    for _ in range(40):
        code, _, _ = inner('/login', url='http://[::1]:8001')
        if code != 0:
            return True
        time.sleep(0.25)
    return False


def stop_v6():
    subprocess.run(['docker', 'exec', NAME, 'sh', '-c',
                    'kill "$(cat %s)" 2>/dev/null || true' % V6_PID], capture_output=True)


def logs():
    r = subprocess.run(['docker', 'logs', '--tail', '80', NAME], capture_output=True, text=True)
    return (r.stdout or '') + (r.stderr or '')


def start_env_board(gateway, extra=None):
    """A second board whose trust config comes only from env vars. Host
    requests arrive from the same bridge gateway, which is what we trust."""
    name = NAME + '-env'
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
    args = ['docker', 'run', '-d', '--rm', '--name', name, '-p', '0:8000',
            '-e', 'RETROBB_TRUSTED_PROXY_IPS=' + gateway,
            '-e', 'RETROBB_PROXY_HEADER=' + HEADER]
    for key, value in (extra or {}).items():
        args += ['-e', '%s=%s' % (key, value)]
    args += ['-v', ROOT + ':/app', '-w', '/app', '--network', 'retrobb-net']
    if os.path.isfile(CFG):
        args += ['-v', CFG + ':/app/config.php']
    args += ['retrobb-php', 'php', '-S', '0.0.0.0:8000', '-t', 'public', 'public/router.php']
    if subprocess.run(args, capture_output=True, text=True).returncode != 0:
        return None
    out = subprocess.run(['docker', 'port', name, '8000'], capture_output=True, text=True).stdout
    if not out.strip():
        return None
    base = 'http://localhost:' + out.strip().splitlines()[0].rsplit(':', 1)[-1]
    return base


def stop_env_board():
    subprocess.run(['docker', 'rm', '-f', NAME + '-env'], capture_output=True)


original_board_url = sql("SELECT `value` FROM settings WHERE `key`='board_url'")

try:
    # --- trusted-proxy trust boundary (issue #8) ----------------------------
    # A listed proxy with the header may skip the 301; everyone else may not.
    set_board_url('https://board.example/forum')
    write_config(force_board_host=True, trusted_proxy_header=HEADER,
                 trusted_proxy_ips='127.0.0.1')
    proxied = {'Host': 'evil.example', HEADER: 'board.example'}

    code, loc, _ = get(BASE + '/login', proxied)
    check('untrusted peer with the forwarded header still gets the 301',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))

    code, loc, page = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('trusted peer with the forwarded header is served',
          code == 200 and 'evil.example' not in page, '%s %s' % (code, loc))

    # A proxy that mirrors the client Host into the header exempts only when
    # that value is the board's canonical host (issue #13 M4).
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': evil.example'])
    check('trusted peer with a forged forwarded value still gets the 301',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example, evil.example'])
    check('the first forwarded value is the one compared',
          code == 200, '%s %s' % (code, loc))

    # A board URL with a port accepts both the host and host:port forms; nginx
    # commonly forwards $host (no port) or $http_host (with it) (issue #13 NEW-2).
    set_board_url('https://board.example:8443/forum')
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example:8443'])
    check('a host:port forwarded value is accepted when the board URL has that port',
          code == 200, '%s %s' % (code, loc))
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('a host-only forwarded value is accepted when the board URL has a port',
          code == 200, '%s %s' % (code, loc))
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example:443'])
    check('a different forwarded port is still refused',
          code == 301 and loc == 'https://board.example:8443/forum/login', '%s %s' % (code, loc))
    set_board_url('https://board.example/forum')

    code, loc, _ = inner('/login', ['Host: evil.example'])
    check('trusted peer without the forwarded header still gets the 301',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))

    write_config(force_board_host=True, trusted_proxy_header=HEADER, trusted_proxy_ips='')
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('an empty trusted list ignores the forwarded header',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))

    write_config(force_board_host=True, trusted_proxy_header=HEADER, trusted_proxy_ips='',
                 trust_legacy_proxy_header=True)
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('the explicit legacy flag restores the header-only exemption',
          code == 200, '%s %s' % (code, loc))

    # --- proxy credential: proof without a stable peer address --------------
    secret = 'hostcheck-secret-%d' % os.getpid()
    write_config(force_board_host=True, trusted_proxy_header=HEADER, trusted_proxy_ips='',
                 trusted_proxy_secret=secret, trusted_proxy_secret_header='X-Proxy-Secret')
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example',
                                    'X-Proxy-Secret: ' + secret])
    check('a valid proxy credential serves the proxied request',
          code == 200, '%s %s' % (code, loc))
    code, loc, _ = get(BASE + '/login', {'Host': 'evil.example', HEADER: 'board.example',
                                         'X-Proxy-Secret': secret})
    check('a proxy credential works from any source address',
          code == 200, '%s %s' % (code, loc))
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example',
                                    'X-Proxy-Secret: wrong-' + secret])
    check('a wrong proxy credential gets the 301',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': evil.example',
                                    'X-Proxy-Secret: ' + secret])
    check('a valid credential does not excuse a forged forwarded host',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))
    code, loc, _ = inner('/login', ['Host: evil.example', 'X-Proxy-Secret: ' + secret])
    check('a valid credential without the forwarded host still gets the 301',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))
    write_config(force_board_host=True, trusted_proxy_header=HEADER,
                 trusted_proxy_ips='127.0.0.1',
                 trusted_proxy_secret=secret, trusted_proxy_secret_header='X-Proxy-Secret')
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example',
                                    'X-Proxy-Secret: wrong-' + secret])
    check('a configured credential never falls back to the IP allowlist',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))

    write_config(force_board_host=True, trusted_proxy_header='', trusted_proxy_ips='127.0.0.1')
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('a blank forwarded-header name never exempts',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))

    # --- parsing: CIDR, both families, fail closed --------------------------
    write_config(force_board_host=True, trusted_proxy_header=HEADER,
                 trusted_proxy_ips='127.0.0.0/8')
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('an IPv4 CIDR entry trusts a peer inside the range',
          code == 200, '%s %s' % (code, loc))

    if start_v6():
        write_config(force_board_host=True, trusted_proxy_header=HEADER,
                     trusted_proxy_ips='::1/128')
        code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'],
                             url='http://[::1]:8001')
        check('an IPv6 entry trusts an IPv6 peer',
              code == 200 and 'evil.example' not in loc, '%s %s' % (code, loc))
        code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
        check('an IPv6 entry never matches an IPv4 peer',
              code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))
    else:
        check('IPv6 loopback board started', False, 'php -S [::1]:8001 did not come up')

    bad = 'not-an-ip-%d' % os.getpid()
    before = logs()
    write_config(force_board_host=True, trusted_proxy_header=HEADER,
                 trusted_proxy_ips='127.0.0.1,' + bad)
    code, loc, _ = inner('/login', ['Host: evil.example', HEADER + ': board.example'])
    check('one malformed entry fails the whole list closed',
          code == 301 and loc == 'https://board.example/forum/login', '%s %s' % (code, loc))
    check('a malformed entry is logged with the offending value',
          bad in logs() and bad not in before)

    # --- the matching environment variables win over config.php -------------
    gateway = subprocess.run(
        ['docker', 'network', 'inspect', 'retrobb-net', '--format',
         '{{range .IPAM.Config}}{{.Gateway}}{{end}}'],
        capture_output=True, text=True).stdout.strip()
    write_config(force_board_host=True, trusted_proxy_header='', trusted_proxy_ips='')
    try:
        env_base = start_env_board(gateway) if gateway else None
        ready = False
        for _ in range(20):
            if env_base:
                try:
                    code, _, _ = get(env_base + '/login', {'Host': 'localhost'})
                    ready = code != 0
                except Exception:
                    ready = False
            if ready:
                break
            time.sleep(0.5)
        code, loc, _ = get(env_base + '/login', {'Host': 'evil.example', HEADER: 'board.example'}) if ready else (0, '', '')
        check('env vars supply the forwarded header and trusted list',
              code == 200, '%s %s' % (code, loc))
    finally:
        stop_env_board()

    write_config(force_board_host=True, trusted_proxy_header='', trusted_proxy_ips='')
    try:
        env_base = start_env_board('', {
            'RETROBB_PROXY_SECRET': secret,
            'RETROBB_PROXY_SECRET_HEADER': 'X-Proxy-Secret',
        })
        ready = False
        for _ in range(20):
            if env_base:
                try:
                    code, _, _ = get(env_base + '/login', {'Host': 'localhost'})
                    ready = code != 0
                except Exception:
                    ready = False
            if ready:
                break
            time.sleep(0.5)
        code, loc, _ = get(env_base + '/login', {
            'Host': 'evil.example', HEADER: 'board.example',
            'X-Proxy-Secret': secret,
        }) if ready else (0, '', '')
        check('env vars supply the proxy credential and its header',
              code == 200, '%s %s' % (code, loc))
    finally:
        stop_env_board()

    # --- dashboard warnings -------------------------------------------------
    def dashboard():
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        page = op.open(BASE + '/login').read().decode()
        tok = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        op.open(urllib.request.Request(BASE + '/login', data=urllib.parse.urlencode(
            {'csrf': tok, 'login': 'admin', 'password': 'admin123', 'next': '/'}).encode()))
        return op.open(BASE + '/admin').read().decode()

    set_board_url('')
    write_config(trusted_proxy_header=HEADER, trusted_proxy_ips='')
    dash = dashboard()
    check('dashboard keeps warning about a blank board URL',
          'password-reset email is disabled' in dash)
    check('dashboard warns when an empty trusted list has no credential',
          'no usable proxy trust is set' in dash)
    write_config(trusted_proxy_header=HEADER, trusted_proxy_ips='',
                 trust_legacy_proxy_header=True)
    check('dashboard drops the warning under the explicit legacy flag',
          'no usable proxy trust is set' not in dashboard())
    write_config(trusted_proxy_header=HEADER, trusted_proxy_ips=bad)
    check('dashboard warns when the trusted proxy list is malformed',
          'no usable proxy trust is set' in dashboard())
    write_config(trusted_proxy_header=HEADER, trusted_proxy_ips='127.0.0.1')
    check('dashboard drops the warning once a proxy is trusted',
          'no usable proxy trust is set' not in dashboard())
    write_config(trusted_proxy_header=HEADER, trusted_proxy_ips='',
                 trusted_proxy_secret=secret, trusted_proxy_secret_header='X-Proxy-Secret')
    check('dashboard drops the warning once a credential is configured',
          'no usable proxy trust is set' not in dashboard())
    write_config(trusted_proxy_header=HEADER, trusted_proxy_ips='',
                 trusted_proxy_secret=secret, trusted_proxy_secret_header='')
    check('dashboard warns when the credential has no header name',
          'no usable proxy trust is set' in dashboard())
    write_config(trusted_proxy_header='', trusted_proxy_ips='')
    check('dashboard does not warn when no forwarded header is configured',
          'no usable proxy trust is set' not in dashboard())

    # --- board_url blank: nothing may echo the forged Host ------------------
    # Enforcement is inert without a trusted host, proxy header or not.
    write_config(force_board_host=True, trusted_proxy_header=HEADER,
                 trusted_proxy_ips='127.0.0.1')
    set_board_url('')
    code, loc, _ = get(BASE + '/login', {'Host': 'evil.example', HEADER: 'board.example'})
    check('a blank board URL never redirects on Host',
          code == 200, '%s %s' % (code, loc))
    page = fetch('/forum/general-chat.f2?hostcheck=1')
    check('canonical does not echo the request Host', 'evil.example' not in page, page[:120])
    sitemap = fetch('/sitemap.xml')
    check('sitemap omits absolute locs without board_url', '<loc>' not in sitemap)
    check('reset link refuses without board_url', reset_link() == '', reset_link())

    # --- board_url set: absolute links come only from it --------------------
    write_config()
    set_board_url('https://board.example/forum')
    link = reset_link()
    check('reset link uses board_url when set',
          link.startswith('https://board.example/forum/reset-password?token='), link)
    sitemap = fetch('/sitemap.xml')
    check('sitemap uses board_url locs',
          '<loc>https://board.example/forum/' in sitemap and 'evil.example' not in sitemap)
finally:
    stop_v6()
    if BASE_CFG:
        with open(CFG, 'w') as fh:
            fh.write(BASE_CFG)
    set_board_url(original_board_url)

finish()
