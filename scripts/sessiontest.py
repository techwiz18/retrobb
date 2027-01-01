import atexit, hashlib, os, re, subprocess, sys, time, urllib.request, urllib.parse, http.cookiejar, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import sql as _webtest_sql
from _webtest import BOARD_CONFIG

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')

def session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def get(op, path):
    url = path if path.startswith('http') else base + path
    try:
        r = op.open(url)
        return r.status, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, url, e.read().decode()

def post(op, path, fields):
    r = op.open(urllib.request.Request(base + path, data=urllib.parse.urlencode(fields, doseq=True).encode()))
    return r.url, r.read().decode()

def csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

def login(op, u, p):
    _, _, html = get(op, '/login')
    post(op, '/login', {'csrf': csrf(html), 'login': u, 'password': p})

admin = session()
login(admin, 'admin', 'admin123')
mod = session()
login(mod, 'PixelMod', 'password123')

# 1. demoting a mod revokes powers mid-session, restoring brings them back
code, _, _ = get(mod, '/mod/reports')
check('mod reaches queue before demote', code == 200, code)
_, _, html = get(admin, '/admin/users')
post(admin, '/admin/user/2/group', {'csrf': csrf(html), 'group': 'member'})
code, _, _ = get(mod, '/mod/reports')
check('demoted mod loses queue', code == 403, code)
_, _, html = get(admin, '/admin/users')
post(admin, '/admin/user/2/group', {'csrf': csrf(html), 'group': 'mod'})
code, _, _ = get(mod, '/mod/reports')
check('restored mod regains queue', code == 200, code)

# 2. ban while online boots the session
victim = session()
login(victim, 'dialup_dan', 'password123')
_, _, html = get(victim, '/')
check('victim logged in', 'dialup_dan' in html)
_, _, html = get(admin, '/members/dialup-dan.u3')
post(admin, '/members/3/ban', {'csrf': csrf(html), 'reason': 'session test', 'days': '1'})
_, _, html = get(victim, '/')
check('banned user booted mid-session', 'dialup_dan' not in html and 'Log in' in html)
check('ban reason shown', 'banned' in html.lower())
# unban, confirm login works again
_, _, html = get(admin, '/admin/bans')
m = re.search(r'/admin/unban/(\d+)', html)
post(admin, '/admin/unban/' + m.group(1), {'csrf': csrf(html)})
login(victim, 'dialup_dan', 'password123')
_, _, html = get(victim, '/')
check('login works after unban', 'dialup_dan' in html)

# 3. failed logins are counted in the DB per remote address + account, so a
#    fresh cookie jar does not reset the count (issue #33). DB truth, not page
#    text: the user is logged in on the live board while this runs.
def sql(q):
    return _webtest_sql(q)


# 2b. fail closed: if the ban lookup itself breaks, a live session ends
#     instead of being waved through as "not banned".
login(victim, 'dialup_dan', 'password123')
sql('RENAME TABLE bans TO bans_hidden')
try:
    _, _, html = get(victim, '/')
    check('ban lookup fault signs the session out', 'dialup_dan' not in html and 'Log in' in html)
finally:
    sql('RENAME TABLE bans_hidden TO bans')
login(victim, 'dialup_dan', 'password123')
_, _, html = get(victim, '/')
check('login works once the ban lookup recovers', 'dialup_dan' in html)

# 2c. stray text in lifted_at (a literal 'NULL' from a hand edit or an import)
#     must not switch a ban off: only a real timestamp lifts one.
_, _, html = get(admin, '/members/dialup-dan.u3')
post(admin, '/members/3/ban', {'csrf': csrf(html), 'reason': 'stray text test', 'days': ''})
sql("UPDATE bans SET lifted_at='NULL' WHERE reason='stray text test'")
_, _, html = get(victim, '/')
check('ban with text in lifted_at still boots the session', 'dialup_dan' not in html and 'Log in' in html)
fresh = session()
login(fresh, 'dialup_dan', 'password123')
_, _, html = get(fresh, '/')
check('ban with text in lifted_at still refuses login', 'dialup_dan' not in html)
_, _, html = get(admin, '/admin/bans')
check('ban list shows it ACTIVE', '[ACTIVE]' in html)
sql("UPDATE bans SET lifted_at=NOW() WHERE reason='stray text test'")
login(victim, 'dialup_dan', 'password123')
_, _, html = get(victim, '/')
check('login works once the stray-text ban is really lifted', 'dialup_dan' in html)

def key_row(login):
    return "SUBSTRING_INDEX(ip,'|',-1)='%s'" % login

def attempts(login='guest_2003'):
    out = sql('SELECT attempts FROM login_attempts WHERE ' + key_row(login))
    return int(out) if out else 0

def clear_key(login='guest_2003'):
    sql('DELETE FROM login_attempts WHERE ' + key_row(login))

def fail_login(op, login, pw='wrong-password'):
    _, _, html = get(op, '/login')
    return post(op, '/login', {'csrf': csrf(html), 'login': login, 'password': pw})[1]

def logged_in(op):
    # The board index also shows Guest_2003 as a post author, so key off nav.
    return 'Log out' in get(op, '/')[2]

clear_key()
clear_key('prune_probe')
# a stale row the one-day prune should remove
sql("INSERT INTO login_attempts (ip, attempts, last_at) VALUES ('192.0.2.9|prune_probe',3,NOW() - INTERVAL 2 DAY)"
    " ON DUPLICATE KEY UPDATE last_at=NOW() - INTERVAL 2 DAY")

page = fail_login(session(), 'Guest_2003')  # mixed case: key must be lowercased
check('failure writes an attempt row keyed ip|login', attempts() == 1, 'attempts=%d' % attempts())
check('login error is the ordinary one', 'Invalid login.' in page)

for _ in range(9):
    fail_login(session(), 'guest_2003')  # new cookie jar each time
check('10 failures in 15 min all counted despite cleared cookies', attempts() == 10, 'attempts=%d' % attempts())
check('one-day prune removed the stale row', sql("SELECT COUNT(*) FROM login_attempts WHERE " + key_row('prune_probe')) == '0')

throttled = session()
page = fail_login(throttled, 'guest_2003', 'password123')  # right password, blocked key
check('blocked attempt rejects the right password', not logged_in(throttled))
check('blocked attempt shows the ordinary login error', 'Invalid login.' in page)

# a successful login clears the key
clear_key()
fail_login(session(), 'guest_2003')
fail_login(session(), 'guest_2003')
check('count grows before the successful login', attempts() == 2, 'attempts=%d' % attempts())
ok = session()
fail_login(ok, 'guest_2003', 'password123')
check('successful login works once under the threshold', logged_in(ok))
check('successful login clears the attempt row', attempts() == 0, 'attempts=%d' % attempts())
clear_key()

# 4. Refusal seam (issue #38): a stale token re-renders a page with chrome and
# a message, and the action never runs.
def stale(op, path, fields):
    """POST a deliberately stale token; never follow a redirect."""
    data = urllib.parse.urlencode(dict(fields, csrf='stale')).encode()
    try:
        r = op.open(urllib.request.Request(base + path, data=data))
        return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()

def refused(html):
    text = html.lower()
    return ('session expired' in text and '<nav' in html and 'class="footer"' in html
            and 'csrf mismatch' not in text)

def post_noredir(op, path, fields):
    data = urllib.parse.urlencode(fields, doseq=True).encode()
    try:
        r = op.open(urllib.request.Request(base + path, data=data))
        return r.status, r.headers.get('Location') or ''
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location') or ''

home = get(admin, '/')[2]
fm = re.search(r'/forum/([a-z0-9\-]+)\.f(\d+)', home)
fhtml = get(admin, '/forum/%s.f%s' % (fm.group(1), fm.group(2)))[2]
tm = re.search(r'/topic/([a-z0-9\-]+)\.t(\d+)', fhtml)
thtml = get(admin, '/topic/%s.t%s' % (tm.group(1), tm.group(2)))[2]
pid = re.search(r'#p(\d+)', thtml).group(1)
topic_path = '/topic/%s.t%s' % (tm.group(1), tm.group(2))

code, body = stale(mod, '/pm/new', {'to': 'admin', 'subject': 'CSRF_PM_38', 'body': 'CSRF_PM_BODY_38'})
check('pm csrf refusal shows chrome + message', refused(body), code)
check('pm csrf refusal keeps the typed body', 'CSRF_PM_BODY_38' in body)
check('pm csrf refusal sends nothing', 'CSRF_PM_38' not in get(mod, '/pm/sent')[2])

code, body = stale(mod, '/post/%s/react' % pid, {'reaction': 'like'})
check('reaction csrf refusal shows chrome + message', refused(body), code)

code, body = stale(mod, '/settings/profile', {'form': 'profile', 'email': 'x@example.com', 'bio': 'CSRF_BIO_38'})
check('profile csrf refusal shows chrome + message', refused(body), code)
check('profile csrf refusal saves nothing', 'CSRF_BIO_38' not in get(mod, '/settings/profile')[2])

code, body = stale(session(), '/login', {'login': 'admin', 'password': 'admin123', 'next': '/pm/sent'})
check('login csrf refusal shows chrome + message', refused(body), code)
check('login csrf refusal keeps the destination', 'name="next"' in body and '/pm/sent' in body)
check('login csrf refusal never echoes the password', 'admin123' not in body)

code, body = stale(mod, '/members/3/warn', {'reason': 'CSRF_WARN_38'})
check('moderation csrf refusal shows chrome + message', refused(body), code)
check('moderation csrf refusal records nothing', 'CSRF_WARN_38' not in get(mod, '/members/dialup-dan.u3')[2])

# A bearer token is a secret like a password: a stale-token retry must not echo it.
bearer = 'ab' * 32
code, body = stale(session(), '/reset-password',
                   {'token': bearer, 'password': 'password123', 'password2': 'password123'})
check('reset csrf refusal shows chrome + message', refused(body), code)
check('reset csrf refusal hides the bearer token', bearer not in body)

# 5. A guest sent to the login form comes back to where they were going.
class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None

guest = urllib.request.build_opener(NoRedir, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def redirect_to(path):
    try:
        guest.open(base + path)
        return 0, ''
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location') or ''

code, loc = redirect_to('/pm/1')
check('guest PM link returns to the message after login',
      code == 302 and 'next=%2Fpm%2F1' in loc, '%s %s' % (code, loc))
code, loc = redirect_to('/settings/profile')
check('guest settings link returns after login',
      code == 302 and 'next=%2Fsettings%2Fprofile' in loc, '%s %s' % (code, loc))

# 6. A `next` value never becomes an off-site redirect (tab/control chars used
#    to slip past the old str_starts_with test in the auth controller: the
#    browser strips the tab and "//evil.com" becomes protocol-relative).
def next_redirect(path, fields):
    op = urllib.request.build_opener(NoRedir, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    _, _, html = get(op, path.split('?')[0])
    try:
        op.open(urllib.request.Request(base + path, data=urllib.parse.urlencode(
            dict(fields, csrf=csrf(html), next='/\t/evil.com')).encode()))
        return 0, ''
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location') or ''

code, loc = next_redirect('/login', {'login': 'dialup_dan', 'password': 'password123'})
check('login next with a control character lands on the board',
      code in (302, 303) and loc == '/', '%s %s' % (code, loc))

provider = sql("SELECT `value` FROM settings WHERE `key`='captcha_provider'")
if provider == 'honeypot':
    sql("DELETE FROM users WHERE username='redir_probe'")
    code, loc = next_redirect('/register?next=' + urllib.parse.quote('/\t/evil.com', safe=''), {
        'username': 'redir_probe', 'email': 'redir_probe@example.com', 'password': 'password123'})
    check('register next with a control character lands on the board',
          code in (302, 303) and loc == '/', '%s %s' % (code, loc))
    sql("DELETE FROM users WHERE username='redir_probe'")
else:
    note('register redirect check skipped: captcha provider is ' + (provider or '?'))

# 7. No bare CSRF refusal survives outside the shared module (issue #38).
for name in ['AuthController', 'PmController', 'ProfileController', 'ReactionController', 'ModController']:
    src = open(os.path.join(ROOT, 'controllers', name + '.php')).read()
    check('refusal goes through the shared module: ' + name,
          'CSRF mismatch' not in src and '419' not in src and 'Csrf::verify' not in src)

# 8. Login persistence (issue #27). An opt-in remember-me cookie keeps the
#    browser signed in for 30 days; the database stores only a hash of the
#    validator half, never the cookie itself. Probe member: created and
#    removed by this suite, so no fixture ids or leftover tokens.
REMEMBER = 'retrobb_remember'
PROBE = 'remember_probe'
PROBE_PW = 'password123'

def member_op():
    cj = http.cookiejar.CookieJar()
    return cj, urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def login_as(op, user, pw, remember=False):
    _, _, html = get(op, '/login')
    fields = {'csrf': csrf(html), 'login': user, 'password': pw}
    if remember:
        fields['remember'] = '1'
    return post(op, '/login', fields)[1]

def cookie(cj, name):
    for c in cj:
        if c.name == name:
            return c
    return None

def _cookie_domain():
    # http.cookiejar rewrites single-label hosts to host.local.
    host = urllib.parse.urlsplit(base).hostname or 'localhost'
    return host if ('.' in host or ':' in host) else host + '.local'

def cookie_from(value):
    """A fresh browser jar holding only one remember-me cookie."""
    cj = http.cookiejar.CookieJar()
    cj.set_cookie(http.cookiejar.Cookie(0, REMEMBER, value, None, False, _cookie_domain(),
                                        False, False, '/', True, False, None, False,
                                        None, None, {}))
    return cj, urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def php(snippet, env=None):
    args = ['docker', 'exec']
    for k, v in (env or {}).items():
        args += ['-e', '%s=%s' % (k, v)]
    args += [NAME, 'php', '-r', snippet]
    r = subprocess.run(args, capture_output=True, text=True)
    return (r.stdout or '').strip(), r.returncode

def token_rows(uid):
    return int(sql('SELECT COUNT(*) FROM remember_tokens WHERE user_id=%d' % uid) or 0)

def clear_tokens(uid):
    sql('DELETE FROM remember_tokens WHERE user_id=%d' % uid)

def create_probe(name):
    sql("DELETE FROM users WHERE username='%s'" % name)
    h, code = php('require "/app/core/helpers.php"; echo password_hash_safe("' + PROBE_PW + '");')
    if code != 0 or not h.startswith('$'):
        note('remember-me probes skipped: could not hash a password')
        return 0
    sql("INSERT INTO users (username,email,password_hash,user_group,email_verified,created_at) "
        "VALUES ('%s','%s@example.com','%s','member',1,NOW())" % (name, name, h))
    return int(sql("SELECT id FROM users WHERE username='%s'" % name) or 0)

probe_id = create_probe(PROBE)
if probe_id == 0:
    note('remember-me section skipped: probe member missing')
else:
    # Unchecked by default: the box exists, is not pre-ticked, and an
    # ordinary sign-in stays exactly as before.
    _, op = member_op()
    form = get(op, '/login')[2]
    check('login form offers an opt-in remember-me box',
          re.search(r'<input[^>]*name="remember"', form) is not None
          and re.search(r'<input[^>]*name="remember"[^>]*checked', form) is None)
    check('remember-me box is labelled', 'Remember me' in form)

    cj, op = member_op()
    login_as(op, PROBE, PROBE_PW)
    check('unticked sign-in sets no remember cookie', cookie(cj, REMEMBER) is None)
    check('unticked sign-in writes no token row', token_rows(probe_id) == 0)
    check('unticked sign-in is still logged in', logged_in(op))

    # Ticked: one row, selector public, validator hashed, contract flags.
    cj, op = member_op()
    login_as(op, PROBE, PROBE_PW, remember=True)
    c = cookie(cj, REMEMBER)
    check('ticked sign-in sets the remember cookie', c is not None)
    if c is not None:
        value = c.value
        m = re.match(r'^([0-9a-f]{32}):([0-9a-f]{64})$', value)
        check('cookie carries selector:validator in hex', bool(m), value[:20])
        selector, validator = m.group(1), m.group(2)
        check('row stores the public selector', sql(
            'SELECT selector FROM remember_tokens WHERE user_id=%d' % probe_id) == selector)
        stored = sql('SELECT validator_hash FROM remember_tokens WHERE user_id=%d' % probe_id)
        check('row stores the validator hash, never the raw value',
              stored == hashlib.sha256(validator.encode()).hexdigest() and validator != stored)
        check('remember cookie is HttpOnly', 'HttpOnly' in c._rest)
        check('remember cookie is SameSite=Lax', c._rest.get('SameSite') == 'Lax')
        check('remember cookie is path-scoped to the install', c.path == '/')
        check('remember cookie lasts 30 days',
              c.expires is not None and 29.9 <= (c.expires - time.time()) / 86400 <= 30.1,
              c.expires)
        check('remember cookie is not Secure on plain HTTP', not c.secure)
        sess = cookie(cj, 'PHPSESSID')
        check('ordinary session cookie stays a browser-session cookie',
              sess is not None and sess.expires is None)

        # A fresh browser (only the remember cookie, no session) is restored
        # and the stored validator rotates on the way in.
        old_hash = stored
        cj2, op2 = cookie_from(value)
        check('remembered browser is signed in with a fresh cookie jar', logged_in(op2))
        check('restored visit creates an ordinary session', cookie(cj2, 'PHPSESSID') is not None)
        rotated = cookie(cj2, REMEMBER)
        check('restored visit reissues the remember cookie',
              rotated is not None and rotated.value != value)
        new_value = rotated.value if rotated is not None else ''
        new_hash = sql('SELECT validator_hash FROM remember_tokens WHERE user_id=%d' % probe_id)
        check('stored validator rotates on resume', new_hash != old_hash and new_hash != '')
        check('rotation keeps one row per browser', token_rows(probe_id) == 1)

        # A second restore rotates again. Then replaying the immediately
        # superseded value is a theft signal once the overlap has passed.
        cj3, op3 = cookie_from(new_value)
        check('second fresh jar is restored too', logged_in(op3))
        v3 = cookie(cj3, REMEMBER)
        v3 = v3.value if v3 is not None else ''
        check('second restore rotates again', v3 != '' and v3 != new_value)

        # Inside the overlap a concurrent double-submit is accepted, not
        # treated as theft, and does not rotate a third time.
        cj4, op4 = cookie_from(new_value)
        check('superseded validator still works inside the overlap', logged_in(op4))
        check('overlap replay does not revoke the family', token_rows(probe_id) == 1)

        time.sleep(6)
        cj5, op5 = cookie_from(new_value)
        check('superseded validator is refused after the overlap', not logged_in(op5))
        check('reused token revokes every token for the member', token_rows(probe_id) == 0)
        check('replayed cookie is cleared', cookie(cj5, REMEMBER) is None)
        cj6, op6 = cookie_from(v3)
        check('the current browser cookie is revoked with the family', not logged_in(op6))

        # Garbage cookies stay guests and never count as failed sign-ins.
        attempts_before = int(sql('SELECT COUNT(*) FROM login_attempts') or 0)
        cj7, op7 = cookie_from('not-a-token')
        check('malformed remember cookie signs nobody in', not logged_in(op7))
        check('failed cookie validation is not a failed sign-in',
              int(sql('SELECT COUNT(*) FROM login_attempts') or 0) == attempts_before)
        check('malformed remember cookie is cleared', cookie(cj7, REMEMBER) is None)

    # --- session lifetime actually matches the settings, and GC follows it ---
    CFG = BOARD_CONFIG
    ORIG_CFG = open(CFG).read() if os.path.isfile(CFG) else None

    def set_session_limits(idle, abs_, proxies='10.0.0.0/8'):
        if ORIG_CFG is None:
            return
        extra = ("    'session_idle_seconds' => %d,\n"
                 "    'session_absolute_seconds' => %d,\n"
                 "    'trusted_proxy_ips' => '%s',\n];" % (idle, abs_, proxies))
        open(CFG, 'w').write(ORIG_CFG.replace('];', extra, 1))
        time.sleep(0.1)  # flush the write; the test board disables opcache

    def restore_config():
        if ORIG_CFG is not None:
            open(CFG, 'w').write(ORIG_CFG)
            time.sleep(0.1)

    # A failed assertion must not leave the disposable board on 1-second
    # sessions for whichever suite runs next.
    atexit.register(restore_config)

    if ORIG_CFG is None:
        note('session lifetime checks skipped: no disposable test config')
    elif probe_id:
        set_session_limits(60, 1234)
        out, code = php('require "/app/core/helpers.php"; require "/app/core/Auth.php"; '
                        r'session_id("gcprobe".bin2hex(random_bytes(4))); '
                        r'\RetroBB\Core\Auth::startSession(true); '
                        '$m=ini_get("session.gc_maxlifetime"); $p=ini_get("session.save_path"); '
                        'session_destroy(); echo $m,"|",$p;')
        check('GC lifetime follows the absolute session limit',
              out.split('|')[0] == '1234', out)
        check('sessions live in a board-owned storage directory',
              out.split('|')[-1].rstrip('/').endswith('/storage/sessions'), out)

        strict, _ = php('require "/app/core/helpers.php"; require "/app/core/Auth.php"; '
                        r'\RetroBB\Core\Auth::startSession(true); '
                        'echo ini_get("session.use_strict_mode"), "|", '
                        'ini_get("session.use_only_cookies");')
        check('session bootstrap enables strict mode and cookies-only',
              strict == '1|1', strict)

        secure, _ = php('require "/app/core/helpers.php"; '
                        '$_SERVER["HTTPS"]="on"; $a=request_is_https(); '
                        '$_SERVER["HTTPS"]="off"; unset($_SERVER["HTTP_X_FORWARDED_PROTO"]); '
                        '$b=request_is_https(); echo $a?"1":"0", $b?"1":"0";')
        check('HTTPS is detected directly and never forced on plain HTTP', secure == '10', secure)
        trusted, _ = php('require "/app/core/helpers.php"; '
                         '$_SERVER["REMOTE_ADDR"]="10.1.2.3"; $_SERVER["HTTP_X_FORWARDED_PROTO"]="https"; '
                         '$a=request_is_https(); $_SERVER["REMOTE_ADDR"]="192.0.2.9"; '
                         '$b=request_is_https(); echo $a?"1":"0", $b?"1":"0";')
        check('a trusted proxy may report HTTPS, an untrusted peer cannot',
              trusted == '10', trusted)
        bad, _ = php('require "/app/core/helpers.php"; '
                     '$_SERVER["REMOTE_ADDR"]="10.1.2.3"; $_SERVER["HTTP_X_FORWARDED_PROTO"]="https"; '
                     'echo request_is_https() ? "1" : "0";',
                     env={'RETROBB_TRUSTED_PROXY_IPS': '10.0.0.0/abc'})
        check('a malformed proxy allowlist fails closed', bad == '0', bad)
        multi, _ = php('require "/app/core/helpers.php"; '
                       '$_SERVER["REMOTE_ADDR"]="10.1.2.3"; '
                       '$_SERVER["HTTP_X_FORWARDED_PROTO"]="https, http"; '
                       'echo request_is_https() ? "1" : "0";')
        check('a multi-valued forwarded protocol is not trusted', multi == '0', multi)

        # The anonymous switcher cookie follows the same HTTPS answer (#366).
        set_session_limits(600, 3600, '172.16.0.0/12,192.168.0.0/16,127.0.0.0/8,10.0.0.0/8')
        reply = urllib.request.urlopen(urllib.request.Request(
            base + '/', headers={'X-Forwarded-Proto': 'https'}))
        anon = [c for c in reply.headers.get_all('Set-Cookie', []) if c.startswith('retrobb_csrf=')]
        check('the anonymous CSRF cookie is Secure behind a trusted HTTPS proxy',
              bool(anon) and 'secure' in anon[0].lower(), anon)

        # Ordinary sessions still expire at the configured idle and absolute
        # limits, with the same message as before.
        set_session_limits(1, 600)
        cjI, opI = member_op()
        login_as(opI, PROBE, PROBE_PW)
        time.sleep(2)
        page = get(opI, '/')[2]
        check('ordinary session expires at the idle limit', 'Log out' not in page)
        check('idle expiry keeps the ordinary sign-in message',
              'session expired' in page.lower(), page[:80])

        set_session_limits(600, 1)
        cjA, opA = member_op()
        login_as(opA, PROBE, PROBE_PW)
        time.sleep(2)
        check('ordinary session expires at the absolute limit', not logged_in(opA))

        # A remembered browser outlives both clocks: the token mints a fresh
        # session and the visit continues without a message.
        set_session_limits(1, 1)
        cjR, opR = member_op()
        login_as(opR, PROBE, PROBE_PW, remember=True)
        time.sleep(2)
        page = get(opR, '/')[2]
        check('remembered browser survives the idle and absolute limits', 'Log out' in page)
        check('token restore shows no session-expired message',
              'session expired' not in page.lower(), page[:80])
        restore_config()

        # --- revocation paths ---
        # Explicit sign-out forgets the browser immediately.
        clear_tokens(probe_id)
        cjS, opS = member_op()
        login_as(opS, PROBE, PROBE_PW, remember=True)
        vS = cookie(cjS, REMEMBER).value if cookie(cjS, REMEMBER) else ''
        check('sign-out setup: one remembered browser', token_rows(probe_id) == 1)
        post(opS, '/logout', {'csrf': csrf(get(opS, '/')[2])})
        check('sign-out deletes the presented token', token_rows(probe_id) == 0)
        check('sign-out clears the remember cookie', cookie(cjS, REMEMBER) is None)
        cjS2, opS2 = cookie_from(vS)
        check('a signed-out cookie cannot resume', not logged_in(opS2))

        # Changing the password revokes every remembered browser and every
        # other ordinary session, while the acting browser stays signed in.
        clear_tokens(probe_id)
        cjP, opP = member_op()
        login_as(opP, PROBE, PROBE_PW, remember=True)
        vP = cookie(cjP, REMEMBER).value if cookie(cjP, REMEMBER) else ''
        cjO, opO = member_op()
        login_as(opO, PROBE, PROBE_PW)
        check('second ordinary session starts logged in', logged_in(opO))
        post(opP, '/settings/profile', {
            'csrf': csrf(get(opP, '/settings/profile')[2]),
            'form': 'password', 'current': PROBE_PW,
            'new': 'remember-newpass', 'new2': 'remember-newpass'})
        check('password change keeps the acting browser logged in', logged_in(opP))
        check('password change logs out other ordinary sessions', not logged_in(opO))
        opONR = urllib.request.build_opener(NoRedir, urllib.request.HTTPCookieProcessor(cjO))
        code, loc = post_noredir(opONR, topic_path + '/reply',
                                 {'csrf': 'stale', 'body': 'dead-session-reply-%d' % probe_id})
        check('a session killed by a password change cannot post',
              code in (302, 303) and '/login' in loc, '%s %s' % (code, loc))
        check('the dead session wrote no post',
              sql("SELECT COUNT(*) FROM posts WHERE body_bbcode='dead-session-reply-%d'" % probe_id) == '0')
        check('password change revokes every remembered browser', token_rows(probe_id) == 0)
        check('password change clears the local remember cookie',
              cookie(cjP, REMEMBER) is None)
        cjP2, opP2 = cookie_from(vP)
        check('a cookie from before a password change cannot resume', not logged_in(opP2))

        # A password reset by email does the same (the reset link is the
        # account-recovery path, so a stolen cookie must die with it).
        clear_tokens(probe_id)
        cjRst, opRst = member_op()
        login_as(opRst, PROBE, 'remember-newpass', remember=True)
        vRst = cookie(cjRst, REMEMBER).value if cookie(cjRst, REMEMBER) else ''
        cjRO, opRO = member_op()
        login_as(opRO, PROBE, 'remember-newpass')
        check('ordinary session before the reset starts logged in', logged_in(opRO))
        reset_tok, _ = php('require "/app/core/Db.php"; require "/app/models/PasswordReset.php"; '
                           'echo RetroBB\\Models\\PasswordReset::issue(%d);' % probe_id)
        check('reset flow setup: token issued', len(reset_tok) == 64)
        cjG, opG = member_op()
        page = get(opG, '/reset-password?token=' + reset_tok)[2]
        post(opG, '/reset-password', {'csrf': csrf(page), 'token': reset_tok,
                                      'password': 'remember-resetpass',
                                      'password2': 'remember-resetpass'})
        check('password reset revokes every remembered browser', token_rows(probe_id) == 0)
        check('password reset logs out other ordinary sessions', not logged_in(opRO))
        cjRst2, opRst2 = cookie_from(vRst)
        check('a cookie from before a password reset cannot resume', not logged_in(opRst2))

        # An imported (phpBB-style) hash is upgraded at sign-in. The session
        # fingerprint must follow the new stored hash, or the very next request
        # reads a mismatch and signs the user straight back out.
        legacy, _ = php('require "/app/core/helpers.php"; require "/app/core/Passwords.php"; '
                        'echo RetroBB\\Core\\Passwords::phpassHash("remember-resetpass", "abcdefgh");')
        sql("UPDATE users SET password_hash='%s', auth_scheme='phpbb' WHERE id=%d" % (legacy, probe_id))
        cjI, opI = member_op()
        login_as(opI, PROBE, 'remember-resetpass')
        check('a legacy-hash sign-in survives the next request', logged_in(opI))

        # --- a shared browser switching accounts forgets the old one (#307) ---
        # A stale login tab (or a shared browser) posts another account's
        # credentials while the first account is remembered. The previous
        # account's token must be revoked and its cookie cleared before any
        # new one is issued, so the browser cannot fall back to it later.
        PROBE_B = 'remember_probe_b'
        probe_b_id = create_probe(PROBE_B)
        if probe_b_id == 0:
            note('shared-browser sign-in checks skipped: second probe missing')
        else:
            try:
                clear_tokens(probe_id)
                clear_tokens(probe_b_id)
                cjS, opS = member_op()
                login_as(opS, PROBE, 'remember-resetpass', remember=True)
                old = cookie(cjS, REMEMBER)
                old_value = old.value if old else ''
                check('shared-browser setup: first account is remembered',
                      old_value != '' and token_rows(probe_id) == 1)
                home = get(opS, '/')[2]
                post(opS, '/login', {'csrf': csrf(home), 'login': PROBE_B,
                                     'password': PROBE_PW})
                check('the second account is signed in', logged_in(opS))
                check("signing in as another account revokes the first account's token",
                      token_rows(probe_id) == 0)
                check('signing in as another account clears the old remember cookie',
                      cookie(cjS, REMEMBER) is None)
                cjO, opO = cookie_from(old_value)
                check('the old cookie cannot resume the first account', not logged_in(opO))

                # The same switch with Remember me ticked for the new account.
                clear_tokens(probe_id)
                clear_tokens(probe_b_id)
                cjR, opR = member_op()
                login_as(opR, PROBE, 'remember-resetpass', remember=True)
                old2 = cookie(cjR, REMEMBER)
                old2_value = old2.value if old2 else ''
                home = get(opR, '/')[2]
                post(opR, '/login', {'csrf': csrf(home), 'login': PROBE_B,
                                     'password': PROBE_PW, 'remember': '1'})
                b_cookie = cookie(cjR, REMEMBER)
                check('switching with Remember me ticked leaves only the new account remembered',
                      token_rows(probe_id) == 0 and token_rows(probe_b_id) == 1
                      and b_cookie is not None and b_cookie.value != old2_value,
                      'A=%d B=%d' % (token_rows(probe_id), token_rows(probe_b_id)))
                cjO2, opO2 = cookie_from(old2_value)
                check("the previous account's cookie is dead after the remembered switch",
                      not logged_in(opO2))

                # Registration is a sign-in too: a stale registration tab must
                # not leave the previously remembered account resumable.
                captcha = sql("SELECT `value` FROM settings WHERE `key`='captcha_provider'")
                if captcha == 'honeypot':
                    clear_tokens(probe_id)
                    clear_tokens(probe_b_id)
                    cjG, opG = member_op()
                    login_as(opG, PROBE, 'remember-resetpass', remember=True)
                    old3 = cookie(cjG, REMEMBER)
                    old3_value = old3.value if old3 else ''
                    reg_name = 'remember_reg_probe'
                    sql("DELETE FROM users WHERE username='%s'" % reg_name)
                    home = get(opG, '/')[2]
                    post(opG, '/register', {'csrf': csrf(home), 'username': reg_name,
                                            'email': reg_name + '@example.com',
                                            'password': PROBE_PW})
                    reg_id = int(sql("SELECT id FROM users WHERE username='%s'" % reg_name) or 0)
                    check("registering another account revokes the remembered account's token",
                          reg_id > 0 and token_rows(probe_id) == 0, token_rows(probe_id))
                    check('registering another account clears the old remember cookie',
                          cookie(cjG, REMEMBER) is None)
                    cjO3, opO3 = cookie_from(old3_value)
                    check('the pre-registration cookie cannot resume the old account',
                          not logged_in(opO3))
                    sql("DELETE FROM users WHERE id=%d" % reg_id)
                else:
                    note('registration switch check skipped: captcha provider is ' + (captcha or '?'))
            finally:
                clear_tokens(probe_b_id)
                sql('DELETE FROM bans WHERE user_id=%d' % probe_b_id)
                sql("DELETE FROM users WHERE id=%d" % probe_b_id)

        # A ban reaches remembered browsers too. The long-lived admin session
        # can be swept by the 1-second GC windows above, so sign in again.
        login(admin, 'admin', 'admin123')
        clear_tokens(probe_id)
        cjB, opB = member_op()
        login_as(opB, PROBE, 'remember-resetpass', remember=True)
        vB = cookie(cjB, REMEMBER).value if cookie(cjB, REMEMBER) else ''
        ban_page = get(admin, '/members/remember_probe.u%d' % probe_id)[2]
        post(admin, '/members/%d/ban' % probe_id,
             {'csrf': csrf(ban_page), 'reason': 'remember-me ban probe', 'days': '1'})
        check('banned member is booted from the live session', not logged_in(opB))
        check('ban revokes remembered browsers', token_rows(probe_id) == 0)
        cjB2, opB2 = cookie_from(vB)
        check('a banned member cannot resume from a cookie', not logged_in(opB2))

    # cleanup: probe member rows cascade to tokens; bans have no FK.
    if probe_id:
        clear_tokens(probe_id)
        sql('DELETE FROM bans WHERE user_id=%d' % probe_id)
        sql("DELETE FROM users WHERE id=%d" % probe_id)

# 9. Email verification (issue #60). Registration mails one single-use,
#    expiring activation link and stores only its hash. An unverified member
#    may sign in but cannot post, may request a fresh link (which retires the
#    old one), and staff can verify the account from AdminCP. Resend and verify
#    answers never say whether an address belongs to an account.
MAIL_FLAG = os.path.join(ROOT, 'storage', 'dev-mail.php')
MAIL_LOG = os.path.join(ROOT, 'storage', 'mail.log')
HAD_FLAG = os.path.isfile(MAIL_FLAG)
LOG_BEFORE = open(MAIL_LOG).read() if os.path.isfile(MAIL_LOG) else None
VPROBE = 'verify_probe'
VPROBE2 = 'verify_staff_probe'
VPROBE_EMAIL = 'verify_probe@example.com'
VPROBE2_EMAIL = 'verify_staff_probe@example.com'
board_url_before = sql("SELECT `value` FROM settings WHERE `key`='board_url'")

def mails_to(addr):
    if not os.path.isfile(MAIL_LOG):
        return []
    return [b for b in open(MAIL_LOG).read().split('\n---\n') if ('TO %s ' % addr) in b]

def verify_token(blk):
    m = re.search(r'/verify-email\?token=([0-9a-f]{64})', blk)
    return m.group(1) if m else ''

def flash_text(html, cls='flash-error'):
    m = re.search(r'class="%s">([^<]*)</div>' % cls, html)
    return m.group(1) if m else ''

def sha(token):
    return hashlib.sha256(token.encode()).hexdigest()

def clean_verify_probes():
    ids = [int(x) for x in sql("SELECT id FROM users WHERE username IN ('%s','%s')"
                               % (VPROBE, VPROBE2)).splitlines() if x]
    joined = ','.join(str(i) for i in ids) or '0'
    sql("DELETE FROM modlog WHERE action='verify_email' AND target_id IN (%s)" % joined)
    sql("DELETE FROM pms WHERE subject LIKE 'VERIFY60 %'")
    sql("DELETE FROM pm_drafts WHERE subject LIKE 'VERIFY60 %'")
    sql("DELETE FROM topics WHERE title LIKE 'VERIFY60 %'")
    sql("DELETE FROM users WHERE id IN (%s)" % joined)
    sql("DELETE FROM users WHERE username IN ('verify_backfill','verify_new')")

def noredir_session():
    cj = http.cookiejar.CookieJar()
    return (urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj)),
            urllib.request.build_opener(NoRedir, urllib.request.HTTPCookieProcessor(cj)))

def migrate_now():
    return subprocess.run(['docker', 'exec', NAME, 'php', 'bin/migrate.php'],
                          cwd=ROOT, capture_output=True, text=True)

clean_verify_probes()
sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url','%s') "
    "ON DUPLICATE KEY UPDATE `value`='%s'" % (base, base))
open(MAIL_FLAG, 'w').write("<?php\n// Test-only mail mirror: Mail::send() logs to storage/mail.log.\nreturn true;\n")
if os.path.isfile(MAIL_LOG):
    os.remove(MAIL_LOG)  # empty start so one email means one email; restored in finally

try:
    provider = sql("SELECT `value` FROM settings WHERE `key`='captcha_provider'")
    if provider != 'honeypot':
        note('email verification section skipped: captcha provider is ' + (provider or '?'))
    else:
        # --- registration mails one hashed, expiring token ----------------
        vf, vn = noredir_session()
        _, _, page = get(vf, '/register')
        post(vf, '/register', {'csrf': csrf(page), 'username': VPROBE,
                               'email': VPROBE_EMAIL, 'password': 'password123'})
        check('an unverified member can sign in after registering', logged_in(vf))
        uid = int(sql("SELECT id FROM users WHERE username='%s'" % VPROBE) or 0)
        check('registration stores the account unverified',
              sql("SELECT email_verified FROM users WHERE id=%d" % uid) == '0')
        sent = mails_to(VPROBE_EMAIL)
        check('registration sends exactly one activation email', len(sent) == 1, len(sent))
        tok = verify_token(sent[-1]) if sent else ''
        check('the activation mail carries a 64-hex link token', len(tok) == 64, tok[:12])
        check('the activation mail has a formatted version with a button for the same link',
              bool(sent) and ('href="%s/verify-email?token=%s"' % (base, tok)) in sent[-1].partition('[html]')[2])
        check('the link is built from board_url',
              bool(sent) and (base + '/verify-email?token=' + tok) in sent[-1])
        stored = sql("SELECT token_hash, expires_at > NOW(), "
                     "TIMESTAMPDIFF(HOUR, NOW(), expires_at) FROM email_verifications "
                     "WHERE user_id=%d ORDER BY id DESC LIMIT 1" % uid)
        parts = stored.split('\t') if stored else ['', '', '']
        check('the database stores the token hash, never the token',
              parts[0] == sha(tok) and parts[0] != tok, stored[:24])
        check('the token expires in the near future',
              parts[1] == '1' and 0 <= int(parts[2] or 0) <= 24, stored)

        # --- posting is refused until verified ----------------------------
        home = get(vf, '/')[2]
        fm = re.search(r'/forum/([a-z0-9\-]+)\.f(\d+)', home)
        forum_id = fm.group(2)
        furl = '/forum/%s.f%s' % (fm.group(1), fm.group(2))
        form = get(vf, '/new-topic/' + forum_id)[2]
        st, loc = post_noredir(vn, '/new-topic/' + forum_id,
                               {'csrf': csrf(form), 'title': 'VERIFY60 TOPIC',
                                'body': 'VERIFY60 BODY'})
        check('unverified new-topic is refused to the verify page',
              st in (302, 303) and loc.endswith('/verify-email'), '%s %s' % (st, loc))
        check('unverified new-topic stores nothing',
              sql("SELECT COUNT(*) FROM topics WHERE title='VERIFY60 TOPIC'") == '0')

        fhtml = get(vf, furl)[2]
        tm = re.search(r'/topic/([a-z0-9\-]+)\.t(\d+)', fhtml)
        topic_path = '/topic/%s.t%s' % (tm.group(1), tm.group(2))
        thtml = get(vf, topic_path)[2]
        st, loc = post_noredir(vn, topic_path + '/reply',
                               {'csrf': csrf(thtml), 'body': 'VERIFY60 REPLY'})
        check('unverified reply is refused to the verify page',
              st in (302, 303) and loc.endswith('/verify-email'), '%s %s' % (st, loc))
        check('unverified reply stores nothing',
              sql("SELECT COUNT(*) FROM posts WHERE body_bbcode='VERIFY60 REPLY'") == '0')

        pmform = get(vf, '/pm/new')[2]
        st, loc = post_noredir(vn, '/pm/new', {'csrf': csrf(pmform), 'to': 'admin',
                                               'subject': 'VERIFY60 PM', 'body': 'x'})
        check('unverified PM is refused to the verify page',
              st in (302, 303) and loc.endswith('/verify-email'), '%s %s' % (st, loc))
        check('unverified PM stores nothing',
              sql("SELECT COUNT(*) FROM pms WHERE subject='VERIFY60 PM'") == '0')

        # Saving a draft is not posting; pressing Send from it is (review fix).
        dform = get(vf, '/pm/draft/new')[2]
        post(vf, '/pm/draft/new', {'csrf': csrf(dform), 'to': 'admin',
                                   'subject': 'VERIFY60 DRAFT PM', 'body': 'x', 'save': 'Save draft'})
        did = int(sql("SELECT id FROM pm_drafts WHERE user_id=%d "
                      "AND subject='VERIFY60 DRAFT PM' ORDER BY id DESC LIMIT 1" % uid) or 0)
        check('an unverified member may still save a draft', did > 0, did)
        dform = get(vf, '/pm/draft/%d' % did)[2]
        st, loc = post_noredir(vn, '/pm/draft/%d' % did,
                               {'csrf': csrf(dform), 'to': 'admin',
                                'subject': 'VERIFY60 DRAFT PM', 'body': 'x', 'send': 'Send'})
        check('unverified draft send is refused to the verify page',
              st in (302, 303) and loc.endswith('/verify-email'), '%s %s' % (st, loc))
        check('unverified draft send stores nothing',
              sql("SELECT COUNT(*) FROM pms WHERE subject='VERIFY60 DRAFT PM'") == '0')
        check('the refusal explains that verification is required',
              'verify your email address before posting'
              in get(vf, '/verify-email')[2].lower())

        # --- a live link shows the confirm button and no resend prompt ----
        page = get(vf, '/verify-email?token=' + tok)[2]
        check('a live link offers the confirm button', 'name="token"' in page)
        check('a live link does not also offer a new link', 'Send a new link' not in page)

        # --- a dead token is refused with a neutral message ---------------
        sql("UPDATE email_verifications SET expires_at='2000-01-01 00:00:00' WHERE user_id=%d" % uid)
        page = get(vf, '/verify-email?token=' + tok)[2]
        check('a dead link still offers a new link', 'Send a new link' in page)
        check('an expired link offers no confirm button', 'name="token"' not in page)
        check('an expired link is refused neutrally', 'invalid or has expired' in page.lower())
        _, html = post(vf, '/verify-email', {'csrf': csrf(page), 'token': tok})
        expired_msg = flash_text(html)
        check('an expired token does not verify the account',
              sql("SELECT email_verified FROM users WHERE id=%d" % uid) == '0')
        unknown = 'f' * 64
        page = get(vf, '/verify-email?token=' + unknown)[2]
        check('an unknown link is refused the same way', 'invalid or has expired' in page.lower())
        _, html = post(vf, '/verify-email', {'csrf': csrf(page), 'token': unknown})
        unknown_msg = flash_text(html)
        check('expired and unknown links are indistinguishable',
              expired_msg != '' and expired_msg == unknown_msg,
              '%r / %r' % (expired_msg, unknown_msg))

        # --- a fresh link retires the last one ----------------------------
        before = len(mails_to(VPROBE_EMAIL))
        page = get(vf, '/verify-email')[2]
        post(vf, '/verify-email/resend', {'csrf': csrf(page)})
        sent = mails_to(VPROBE_EMAIL)
        check('resend sends exactly one fresh activation email', len(sent) - before == 1)
        tok2 = verify_token(sent[-1]) if sent else ''
        check('resend issues a different token', len(tok2) == 64 and tok2 != tok)

        # Asking again kills the previous link while it is still unused and live.
        page = get(vf, '/verify-email')[2]
        post(vf, '/verify-email/resend', {'csrf': csrf(page)})
        sent = mails_to(VPROBE_EMAIL)
        check('a second resend sends one more email', len(sent) - before == 2)
        tok3 = verify_token(sent[-1]) if sent else ''
        check('the newer link is a third token',
              len(tok3) == 64 and tok3 not in (tok, tok2))
        check('resend leaves exactly one live token',
              sql("SELECT COUNT(*) FROM email_verifications WHERE user_id=%d "
                  "AND used_at IS NULL" % uid) == '1')
        check('the superseded link is marked used',
              sql("SELECT COUNT(*) FROM email_verifications WHERE user_id=%d "
                  "AND token_hash='%s' AND used_at IS NOT NULL" % (uid, sha(tok2))) == '1')
        _, html = post(vf, '/verify-email',
                       {'csrf': csrf(get(vf, '/verify-email')[2]), 'token': tok2})
        check('the superseded link no longer verifies', 'invalid or has expired' in html.lower())
        check('the account stays unverified after the superseded link',
              sql("SELECT email_verified FROM users WHERE id=%d" % uid) == '0')

        # --- the happy path -------------------------------------------------
        page = get(vf, '/verify-email?token=' + tok3)[2]
        check('a live token offers the confirm button', 'name="token"' in page)
        _, html = post(vf, '/verify-email', {'csrf': csrf(page), 'token': tok3})
        check('confirming the link verifies the account',
              sql("SELECT email_verified FROM users WHERE id=%d" % uid) == '1')
        check('the confirmed token is burned',
              sql("SELECT COUNT(*) FROM email_verifications WHERE user_id=%d "
                  "AND used_at IS NULL" % uid) == '0')
        check('the member is told the address is verified', 'verified' in html.lower())

        _, html = post(vf, '/verify-email',
                       {'csrf': csrf(get(vf, '/verify-email')[2]), 'token': tok3})
        check('a reused token is refused neutrally', 'invalid or has expired' in html.lower())
        check('a reused token does not unverify the account',
              sql("SELECT email_verified FROM users WHERE id=%d" % uid) == '1')

        form = get(vf, '/new-topic/' + forum_id)[2]
        post(vf, '/new-topic/' + forum_id,
             {'csrf': csrf(form), 'title': 'VERIFY60 TOPIC OK', 'body': 'VERIFY60 BODY OK'})
        check('a verified member can start a topic',
              sql("SELECT COUNT(*) FROM topics WHERE title='VERIFY60 TOPIC OK'") == '1')

        # --- staff verify, CSRF-guarded and modlogged ----------------------
        h, code = php('require "/app/core/helpers.php"; echo password_hash_safe("password123");')
        sql("INSERT INTO users (username,email,password_hash,user_group,created_at,email_verified) "
            "VALUES ('%s','%s','%s','member',NOW(),0)" % (VPROBE2, VPROBE2_EMAIL, h))
        target = int(sql("SELECT id FROM users WHERE username='%s'" % VPROBE2) or 0)
        pf, pn = noredir_session()
        login(pf, VPROBE2, 'password123')
        check('an unverified member can sign in', logged_in(pf))

        # The same answer for an account that needs mail and one that does not.
        before2 = len(mails_to(VPROBE2_EMAIL))
        page = get(pf, '/verify-email')[2]
        _, html = post(pf, '/verify-email/resend', {'csrf': csrf(page)})
        msg_unverified = flash_text(html, 'flash-ok')
        check('resend mails the unverified member',
              len(mails_to(VPROBE2_EMAIL)) - before2 == 1)
        login(admin, 'admin', 'admin123')
        before_admin = len(mails_to('admin@example.com'))
        page = get(admin, '/verify-email')[2]
        _, html = post(admin, '/verify-email/resend', {'csrf': csrf(page)})
        msg_verified = flash_text(html, 'flash-ok')
        check('resend answers a verified account identically',
              msg_unverified != '' and msg_unverified == msg_verified,
              '%r / %r' % (msg_unverified, msg_verified))
        check('resend mails nothing to a verified account',
              len(mails_to('admin@example.com')) == before_admin)

        login(admin, 'admin', 'admin123')
        page = get(admin, '/admin/users')[2]
        check('AdminCP offers a verify action for the unverified member',
              '/admin/user/%d/verify' % target in page)
        code, body = stale(admin, '/admin/user/%d/verify' % target, {})
        check('the verify action refuses a stale token',
              code == 200 and 'session expired' in body.lower(), code)
        check('a refused verify action changes nothing',
              sql("SELECT email_verified FROM users WHERE id=%d" % target) == '0')
        post(admin, '/admin/user/%d/verify' % target, {'csrf': csrf(page)})
        check('staff verify marks the account verified',
              sql("SELECT email_verified FROM users WHERE id=%d" % target) == '1')
        check('staff verify is modlogged',
              sql("SELECT COUNT(*) FROM modlog WHERE action='verify_email' "
                  "AND target_id=%d" % target) == '1')

        # --- upgrade backfill -----------------------------------------------
        sql("ALTER TABLE users DROP COLUMN email_verified")
        check('fixture: the pre-upgrade schema loses the column',
              sql("SHOW COLUMNS FROM users LIKE 'email_verified'") == '')
        sql("INSERT INTO users (username,email,password_hash,user_group,created_at) "
            "VALUES ('verify_backfill','verify_backfill@example.com','x','member',NOW())")
        r = migrate_now()
        check('the migration re-applies over the old schema', r.returncode == 0,
              (r.stderr or r.stdout)[-200:])
        check('the upgrade backfills existing accounts as verified',
              sql("SELECT email_verified FROM users WHERE username='verify_backfill'") == '1')
        sql("INSERT INTO users (username,email,password_hash,user_group,created_at) "
            "VALUES ('verify_new','verify_new@example.com','x','member',NOW())")
        check('an account added after the upgrade starts unverified',
              sql("SELECT email_verified FROM users WHERE username='verify_new'") == '0')
finally:
    clean_verify_probes()
    sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url','%s') "
        "ON DUPLICATE KEY UPDATE `value`='%s'" % (board_url_before, board_url_before))
    if sql("SHOW COLUMNS FROM users LIKE 'email_verified'") == '':
        migrate_now()
    if not HAD_FLAG and os.path.isfile(MAIL_FLAG):
        os.remove(MAIL_FLAG)
    if LOG_BEFORE is None:
        if os.path.isfile(MAIL_LOG):
            os.remove(MAIL_LOG)
    else:
        # The board container may have recreated the log as another user;
        # the directory is ours, so unlink and rewrite rather than truncate.
        if os.path.isfile(MAIL_LOG):
            os.remove(MAIL_LOG)
        open(MAIL_LOG, 'w').write(LOG_BEFORE)

# 9. Re-audit R-1..R-3: remember-me vs a later factor, email change, resend cap.
R1 = 'reaudit_probe'
r1id = create_probe(R1)
if r1id == 0:
    note('re-audit probes skipped: probe member missing')
else:
    try:
        cj, op = member_op()
        login_as(op, R1, PROBE_PW, remember=True)
        c = cookie(cj, REMEMBER)
        check('R-1: remember cookie issued before enrolment', c is not None and token_rows(r1id) == 1)
        value = c.value if c is not None else ''
        # A factor appears (enrolment writes this row, then revokes tokens).
        sql("INSERT INTO mfa_credentials (user_id,factor_type,label,secret_ciphertext,created_at) "
            "VALUES (%d,'totp','probe','x','2026-01-01 00:00:00')" % r1id)
        _, op2 = cookie_from(value)
        check('R-1: a remember cookie no longer skips an enrolled factor', not logged_in(op2))
        check('R-1: the refused token is revoked', token_rows(r1id) == 0)
        sql("DELETE FROM mfa_credentials WHERE user_id=%d" % r1id)

        # R-2: email change needs the current password and unverifies.
        cj, op = member_op()
        login_as(op, R1, PROBE_PW)
        _, _, prof = get(op, '/settings/profile')
        _, page = post(op, '/settings/profile', {'csrf': csrf(prof), 'form': 'profile',
                       'email': 'reaudit_new@example.com', 'bio': ''})
        check('R-2: email change without the password is refused',
              sql("SELECT email FROM users WHERE id=%d" % r1id) == R1 + '@example.com')
        _, _, prof = get(op, '/settings/profile')
        post(op, '/settings/profile', {'csrf': csrf(prof), 'form': 'profile',
             'email': 'reaudit_new@example.com', 'email_password': PROBE_PW, 'bio': ''})
        check('R-2: email changes with the password',
              sql("SELECT email FROM users WHERE id=%d" % r1id) == 'reaudit_new@example.com')
        check('R-2: the new address starts unverified',
              sql("SELECT email_verified FROM users WHERE id=%d" % r1id) == '0')

        # R-3: resend is capped per hour.
        for _i in range(6):
            _, _, v = get(op, '/verify-email')
            post(op, '/verify-email/resend', {'csrf': csrf(v)})
        check('R-3: verification mail is capped at 3 per hour',
              int(sql("SELECT COUNT(*) FROM email_verifications WHERE user_id=%d" % r1id) or 0) <= 3)
    finally:
        sql("DELETE FROM email_verifications WHERE user_id=%d" % r1id)
        sql("DELETE FROM users WHERE id=%d" % r1id)

finish()
