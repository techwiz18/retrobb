#!/usr/bin/env python3
"""TOTP enrollment, recovery codes and passkeys (tickets #52/#57, spec #49).

Drives the member-facing security page over real HTTP against the disposable
board, then asserts the stored truth in the database: the credential row only
exists after a live code confirms, the TOTP secret is an encrypted envelope,
the recovery codes are stored as SHA-256 hashes only, and a passkey stores its
credential id, SPKI public key and signature counter.

Codes are computed here with hmac/base32 (RFC 6238), independently of the PHP
verifier, so the suite exercises the real algorithm rather than echoing it.
Passkeys are exercised with a software P-256 authenticator that signs the real
challenge (ES256, ASN.1 DER). It prefers Python's `cryptography` package and
falls back to the `openssl` CLI when that is absent; one of the two must be
installed. A dedicated probe member is registered and removed; seeded fixtures
never enroll.
"""
import base64
import hashlib
import hmac
import http.cookiejar
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import sql as _webtest_sql
from _webtest import BOARD_CONFIG, input_attrs

try:  # Preferred; the openssl CLI fallback below needs no Python packages.
    from cryptography.hazmat.primitives import hashes as _hashes
    from cryptography.hazmat.primitives.asymmetric import ec as _ec
    HAVE_CRYPTO = True
except Exception:  # pragma: no cover - environment dependent
    HAVE_CRYPTO = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')

PROBE = 'mfa_probe'
EMAIL = 'mfa_probe@example.test'
PASS = 'probe-pass-123'
NEW_PASS = 'probe-pass-456'
NEW_EMAIL = 'mfa_probe2@example.test'

# Staff-enforcement probes (ticket #55): created, promoted and removed by this
# suite so no seeded fixture is ever enrolled (existing suites assume not).
ADMIN_PROBE = 'mfa_enforce_admin'
MOD_PROBE = 'mfa_enforce_mod'
MEMBER_PROBE = 'mfa_enforce_member'
# Super-admin MFA reset target (ticket #56).
RESET_TARGET = 'mfa_reset_target'
# Passkey probes (ticket #57): one with TOTP as a fallback, one passkey-only.
PASSKEY_PROBE = 'mfa_passkey_probe'
PASSKEY_ONLY = 'mfa_passkey_only'
# Passkey sign-in probes (ticket #252): a discoverable passkey holder and a
# member whose only passkey is second-factor only.
PWLESS = 'mfa_pwless_probe'
PWLESS_OLD = 'mfa_pwless_old'
# Passkey lifecycle probes (ticket #254): remember-me parity, step-up, resets.
LIFE = 'mfa_life_probe'
LIFE_PW = 'mfa_life_pw'
LIFE_RESET = 'mfa_life_reset'
# Review-fix probes: a reset target holding a live session, a password-reset
# target, and an account whose session leaks into the next sign-in.
EPOCH_PROBE = 'mfa_epoch_probe'
PW_RESET_PROBE = 'mfa_pwreset_probe'
SHARED_PROBE = 'mfa_shared_probe'
# Provisioning probe (ticket #78): a non-super admin refused the app-key action.
APPKEY_ADMIN = 'mfa_appkey_admin'
# Enrollment-overview probe (ticket #80): an unenrolled non-super administrator.
OVERVIEW_ADMIN = 'mfa_overview_admin'
OVERVIEW_PREFIX = 'mfa_overview_%d' % os.getpid()
# Direct AdminCP erasure probes (issue #293): two member targets and an
# unenrolled admin, so the enrolled-admin step-up gate has something to guard.
ERASE_VICTIM = 'mfa_erase_victim'
ERASE_PLAIN_VICTIM = 'mfa_erase_plain_victim'
ERASE_PLAIN_ADMIN = 'mfa_erase_plain_admin'
# Super-tier step-up probes (issue #303): a member for the group change and a
# non-super admin for the super grant.
GRANT_TARGET = 'mfa_grant_target'
SUPER_TARGET = 'mfa_super_target'
PROBE_USERS = [PROBE, ADMIN_PROBE, MOD_PROBE, MEMBER_PROBE, RESET_TARGET,
               PASSKEY_PROBE, PASSKEY_ONLY, EPOCH_PROBE, PW_RESET_PROBE,
               SHARED_PROBE, APPKEY_ADMIN, OVERVIEW_ADMIN, PWLESS, PWLESS_OLD, LIFE, LIFE_PW, LIFE_RESET,
               ERASE_VICTIM, ERASE_PLAIN_VICTIM, ERASE_PLAIN_ADMIN,
               GRANT_TARGET, SUPER_TARGET]
BANNER = 'Two-step verification is required for staff'
BANNER_EVERYONE = 'Two-step verification is required for every account'
PASSKEY_ERROR = 'could not be added'
NEUTRAL_MFA = "Two-step verification isn't available on this board yet."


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
    r = op.open(urllib.request.Request(base + path,
                                       data=urllib.parse.urlencode(fields, doseq=True).encode()))
    return r.url, r.read().decode()


def headings(html):
    """Text of every section heading (h2) on the page, in order."""
    return [re.sub(r'<[^>]+>', '', h).strip()
            for h in re.findall(r'<h2\b[^>]*>(.*?)</h2>', html, re.S)]


def narrow_form_headings(html):
    """Headings inside a width-capped form, where the underline stops short."""
    forms = re.findall(r'<form\b[^>]*class="[^"]*\bnarrow\b[^"]*"[^>]*>(.*?)</form>', html, re.S)
    return [h for form in forms for h in headings(form)]


def csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def sql(q):
    return _webtest_sql(q)


def probe_id():
    out = sql("SELECT id FROM users WHERE username='%s'" % PROBE)
    return out or '0'


def uid(username):
    return sql("SELECT id FROM users WHERE username='%s'" % username) or '0'


def count_for(username, table):
    return sql('SELECT COUNT(*) FROM %s WHERE user_id=%s' % (table, uid(username)))


# --- AdminCP enrollment overview (ticket #80) -----------------------------

def overview_rows(html):
    """The overview rows as dicts, scraped from their stable data attributes."""
    out = []
    for m in re.finditer(r'<tr data-user="(\d+)" data-group="([^"]*)"'
                         r' data-enrolled="(yes|no)">(.*?)</tr>', html, re.S):
        last = re.search(r'<td class="mfa-lastused">(.*?)</td>', m.group(4), re.S)
        out.append({'id': int(m.group(1)), 'group': m.group(2),
                    'enrolled': m.group(3),
                    'last_used': last.group(1).strip() if last else None,
                    'html': m.group(0)})
    return out


def overview_counts(html):
    return {m.group(1): int(m.group(2))
            for m in re.finditer(r'data-filter="([a-z-]+)" data-count="(\d+)"', html)}


def overview_get(op, filter_name='all', page=1):
    status, _, html = get_noredirect(
        op, '/admin/security?filter=%s&page=%d' % (filter_name, page))
    return status, html


def overview_statement_count():
    """Prepared statements that join mfa_credentials (the overview's two)."""
    out = sql("SELECT COUNT(*) FROM mysql.general_log"
              " WHERE command_type='Prepare'"
              " AND argument LIKE '%LEFT JOIN mfa_credentials%'")
    return int(out or 0)


def mfa_unenrolled_count(groups):
    ins = ','.join("'%s'" % g for g in groups)
    return int(sql("SELECT COUNT(*) FROM users u WHERE u.user_group IN (%s)"
                   " AND NOT EXISTS (SELECT 1 FROM mfa_credentials c"
                   " WHERE c.user_id=u.id)" % ins)) if groups else 0


def policy():
    return sql("SELECT `value` FROM settings WHERE `key`='mfa_policy'")


def set_policy(value):
    sql("INSERT INTO settings (`key`, `value`) VALUES ('mfa_policy','%s')"
        " ON DUPLICATE KEY UPDATE `value`='%s'" % (value, value))


def board_url():
    return sql("SELECT `value` FROM settings WHERE `key`='board_url'")


def set_board_url(value):
    sql("INSERT INTO settings (`key`, `value`) VALUES ('board_url','%s')"
        " ON DUPLICATE KEY UPDATE `value`='%s'" % (value, value))


BOARD_URL_PREV = None


def restore_board_url():
    if BOARD_URL_PREV is not None:
        set_board_url(BOARD_URL_PREV)


def board_name():
    return sql("SELECT `value` FROM settings WHERE `key`='board_name'")


def count(table):
    return sql('SELECT COUNT(*) FROM %s WHERE user_id=%s' % (table, probe_id()))


def totp(secret, offset=0):
    """RFC 6238 code for the current (or shifted) 30-second step."""
    padded = secret + '=' * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded)
    counter = int(time.time() // 30) + offset
    digest = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    o = digest[-1] & 0x0F
    return '%06d' % ((struct.unpack('>I', digest[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def normalize(code):
    return re.sub(r'[^a-z0-9]', '', code.lower())


def enroll(op, label='Test phone'):
    """Start enrollment; return the proposed secret from the page."""
    _, _, page = get(op, '/settings/security')
    _, page = post(op, '/settings/security/enroll', {'csrf': csrf(page), 'label': label})
    m = re.search(r'id="totp-secret">([A-Z2-7]+)<', page)
    return (m.group(1) if m else ''), page


def confirm(op, code):
    _, _, page = get(op, '/settings/security/enroll')
    return post(op, '/settings/security/enroll/confirm', {'csrf': csrf(page), 'code': code})


AUTHENTICATORS = []


def cleanup():
    clear_passkeyless_attempts()
    restore_stepup()
    restore_policy()
    restore_board_url()
    for auth in AUTHENTICATORS:
        auth.close()
    AUTHENTICATORS.clear()
    # Reset entries name the target in detail and the actor by id; clear both
    # before the probe users (and their join targets) disappear.
    names = ','.join("'%s'" % u for u in PROBE_USERS)
    sql("DELETE FROM modlog WHERE action='mfa_app_key_generate'")
    sql("DELETE m FROM modlog m LEFT JOIN users u ON u.id=m.actor_id"
        " WHERE m.action='mfa_reset'"
        " AND (m.detail IN (%s) OR u.username IN (%s))" % (names, names))
    sql("DELETE m FROM modlog m LEFT JOIN users u ON u.id=m.actor_id"
        " WHERE m.action='erase_member' AND u.username IN (%s)" % names)
    sql("DELETE r FROM password_resets r LEFT JOIN users u ON u.id=r.user_id"
        " WHERE u.username IN (%s)" % names)
    # Bulk members inserted for the overview's 100+ user fixture (ticket #80).
    sql("DELETE FROM users WHERE username LIKE '%s_%%'" % OVERVIEW_PREFIX)
    # Ticket #81 posting fixtures: marker rows the user-row delete does not
    # cascade (topics and posts carry no user FK).
    sql("DELETE FROM topics WHERE title LIKE 'MFA81 %'")
    sql("DELETE FROM posts WHERE body_bbcode LIKE 'MFA81 %'")
    for user in PROBE_USERS:
        sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-enroll:%s'" % user)
        sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-verify:%s'" % user)
        sql("DELETE FROM login_attempts WHERE ip LIKE '%%|%s'" % user)
        sql("DELETE FROM remember_tokens WHERE user_id IN"
            " (SELECT id FROM users WHERE username='%s')" % user)
        # Credentials and recovery codes cascade with the user row.
        sql("DELETE FROM users WHERE username='%s'" % user)


# The board's policy before this suite ran: restored on every exit path so the
# suite is order-independent. Seeded default is off.
POLICY_PREV = None


def restore_policy():
    if POLICY_PREV is not None:
        set_policy(POLICY_PREV)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Leave a 302 in the caller's hands (its Location names the next step)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def gate_session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj), NoRedirect())


def login_gate(op, user, pw, next_path='/alerts'):
    """POST the password form; return the challenge Location (302) or the error page."""
    _, _, html = get(op, '/login')
    data = urllib.parse.urlencode({'csrf': csrf(html), 'login': user,
                                   'password': pw, 'next': next_path}).encode()
    try:
        r = op.open(urllib.request.Request(base + '/login', data=data))
        return 200, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def challenge_get(op):
    try:
        r = op.open(base + '/login/mfa')
        return 200, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def challenge_post(op, fields):
    """POST a factor; success is a 302 (its Location), failure the page."""
    _, _, html = challenge_get(op)
    data = urllib.parse.urlencode(dict(fields, csrf=csrf(html))).encode()
    try:
        r = op.open(urllib.request.Request(base + '/login/mfa', data=data))
        return 200, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def logout(op):
    _, _, page = get(op, '/')
    try:
        post(op, '/logout', {'csrf': csrf(page)})
    except urllib.error.HTTPError as e:
        if e.code != 302:
            raise


def mfa_attempts():
    return sql("SELECT IFNULL(MAX(attempts),0) FROM login_attempts"
               " WHERE ip LIKE '%%|mfa-verify:%s'" % PROBE)


def step_of(credential_label):
    return sql("SELECT last_accepted_step FROM mfa_credentials"
               " WHERE user_id=%s AND label='%s'" % (probe_id(), credential_label))


# Settings row may not exist on a fresh board: remember whether it did so the
# expiry test can restore the board exactly (ticket #54 test seam).
STEPUP_PREV = None


def set_stepup(value):
    sql("INSERT INTO settings (`key`, `value`) VALUES ('mfa_stepup_seconds','%s')"
        " ON DUPLICATE KEY UPDATE `value`='%s'" % (value, value))


def restore_stepup():
    if STEPUP_PREV is None:
        return
    if STEPUP_PREV == '':
        sql("DELETE FROM settings WHERE `key`='mfa_stepup_seconds'")
    else:
        sql("UPDATE settings SET `value`='%s' WHERE `key`='mfa_stepup_seconds'" % STEPUP_PREV)


def jar_of(op):
    for h in op.handlers:
        if isinstance(h, urllib.request.HTTPCookieProcessor):
            return h.cookiejar


def follow(op):
    """A redirect-following opener sharing this session's cookies."""
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar_of(op)))


def post_noredirect(op, path, fields):
    """POST with the session's cookies but stop at the 302, so Location is visible."""
    sub = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar_of(op)), NoRedirect())
    data = urllib.parse.urlencode(fields, doseq=True).encode()
    try:
        r = sub.open(urllib.request.Request(base + path, data=data))
        return 200, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def step_up(op, fields, next_path='/settings/security'):
    _, _, page = get(op, '/settings/security/stepup?next=' + urllib.parse.quote(next_path))
    return post_noredirect(op, '/settings/security/stepup',
                           dict(fields, csrf=csrf(page), next=next_path))


def get_noredirect(op, path):
    """GET with the session's cookies but stop at a 302, so Location is visible."""
    sub = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar_of(op)), NoRedirect())
    try:
        r = sub.open(base + path)
        return r.status, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def docker(*args):
    return subprocess.run(list(args), capture_output=True, text=True)


def copy_board_tree():
    """A throwaway copy of the app for a probe that must rewrite config.php.

    The gate board's config.php is a single-file bind mount, and Docker's
    mountpoint is a file at the repo root. Writing or removing that file
    detaches the mount, so later suites on the same board see a board that
    thinks it is not installed. A probe gets its own tree instead.
    """
    tree = tempfile.mkdtemp(prefix='retrobb-appkey-')
    app = os.path.join(tree, 'app')
    shutil.copytree(ROOT, app,
                    ignore=shutil.ignore_patterns('.git', 'storage', 'config.php'))
    os.makedirs(os.path.join(app, 'storage', 'sessions'))
    return app


def start_key_board(tag, app_root, ro_config=None):
    """A throwaway board for app-key writes (ticket #78).

    app_root is a copy_board_tree() copy, so the writable path rename()s over
    a plain file inside its own directory mount, never the gate board's config
    mount. ro_config mounts a file read-only over it for the refusal branch.
    """
    name = 'retrobb-mfatest-%s-%d' % (tag, os.getpid())
    docker('docker', 'rm', '-f', name)
    args = ['docker', 'run', '-d', '--rm', '--name', name, '-p', '0:8000',
            '-v', app_root + ':/app', '-w', '/app', '--network', 'retrobb-net',
            # Share sessions (and the rest of storage) with the gate board so
            # the signed-in cookie from the main board is valid on the probe.
            '-v', os.path.join(ROOT, 'storage') + ':/app/storage']
    if ro_config:
        args += ['-v', ro_config + ':/app/config.php:ro']
    args += ['retrobb-php', 'php', '-S', '0.0.0.0:8000',
             '-t', 'public', 'public/router.php']
    if docker(*args).returncode != 0:
        return name, None
    out = docker('docker', 'port', name, '8000').stdout.strip()
    port = out.splitlines()[0].rsplit(':', 1)[-1] if out else ''
    if not port:
        return name, None
    board = 'http://localhost:%s' % port
    for _ in range(20):
        try:
            urllib.request.urlopen(board + '/login', timeout=2).read()
            break
        except Exception:
            time.sleep(0.5)
    return name, board


# --- software authenticator (passkeys, ticket #57) ------------------------

def b64u(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()


def unb64u(text):
    return base64.urlsafe_b64decode(text + '=' * ((4 - len(text) % 4) % 4))


def cbor_head(major, n):
    if n < 24:
        return bytes([major << 5 | n])
    if n < 256:
        return bytes([major << 5 | 24, n])
    if n < 65536:
        return bytes([major << 5 | 25]) + n.to_bytes(2, 'big')
    if n < 2 ** 32:
        return bytes([major << 5 | 26]) + n.to_bytes(4, 'big')
    return bytes([major << 5 | 27]) + n.to_bytes(8, 'big')


def cbor_int(n):
    return cbor_head(0, n) if n >= 0 else cbor_head(1, -1 - n)


def cbor_bytes(raw):
    return cbor_head(2, len(raw)) + raw


def cbor_text(text):
    raw = text.encode()
    return cbor_head(3, len(raw)) + raw


def cbor_map(pairs):
    """Encode a map whose values are already CBOR-encoded bytes."""
    out = cbor_head(5, len(pairs))
    for key, value in pairs.items():
        out += cbor_int(key) if isinstance(key, int) else cbor_text(str(key))
        out += value
    return out


class SoftwareAuthenticator:
    """A real P-256 (ES256) authenticator: signs the actual challenge."""

    def __init__(self, rp_id, origin, discoverable=True):
        """discoverable=True models a resident-key credential: registration
        reports credProps.rk (the payload's `discoverable`) and assertions
        carry the user handle the board issued (`user_handle`, learned from
        the registration options by register_passkey). False models a
        hardware key without resident-key support."""
        self.rp_id = rp_id
        self.origin = origin
        self.discoverable = discoverable
        self.user_handle = None
        self.cred_id = os.urandom(16)
        self.count = 0
        self._tmp = None
        if HAVE_CRYPTO:
            self._key = _ec.generate_private_key(_ec.SECP256R1())
            nums = self._key.public_key().public_numbers()
            self.x = nums.x.to_bytes(32, 'big')
            self.y = nums.y.to_bytes(32, 'big')
        else:
            self._tmp = tempfile.mkdtemp(prefix='retrobb-passkey-')
            self._key_pem = os.path.join(self._tmp, 'key.pem')
            subprocess.run(['openssl', 'ecparam', '-name', 'prime256v1', '-genkey',
                            '-noout', '-out', self._key_pem], check=True, capture_output=True)
            der = subprocess.run(['openssl', 'ec', '-in', self._key_pem, '-pubout',
                                  '-outform', 'DER'], check=True, capture_output=True).stdout
            if len(der) < 65 or der[-65] != 0x04:
                raise RuntimeError('openssl did not return an uncompressed P-256 point')
            self.x, self.y = der[-64:-32], der[-32:]

    def close(self):
        if self._tmp:
            shutil.rmtree(self._tmp, ignore_errors=True)

    def sign(self, data):
        if HAVE_CRYPTO:
            return self._key.sign(data, _ec.ECDSA(_hashes.SHA256()))
        data_file = os.path.join(self._tmp, 'data.bin')
        sig_file = os.path.join(self._tmp, 'sig.bin')
        with open(data_file, 'wb') as fh:
            fh.write(data)
        subprocess.run(['openssl', 'dgst', '-sha256', '-sign', self._key_pem,
                        '-out', sig_file, data_file], check=True, capture_output=True)
        with open(sig_file, 'rb') as fh:
            return fh.read()

    def cose_key(self, alg=-7):
        return cbor_map({1: cbor_int(2), 3: cbor_int(alg), -1: cbor_int(1),
                         -2: cbor_bytes(self.x), -3: cbor_bytes(self.y)})

    def client_data(self, typ, challenge, origin=None):
        return json.dumps({'type': typ, 'challenge': challenge,
                           'origin': origin if origin is not None else self.origin,
                           'crossOrigin': False}, separators=(',', ':')).encode()

    def registration(self, challenge, sign_count=0, origin=None,
                     typ='webauthn.create', rp_id=None, alg=-7):
        client = self.client_data(typ, challenge, origin)
        auth_data = (hashlib.sha256((rp_id or self.rp_id).encode()).digest()
                     + bytes([0x45]) + struct.pack('>I', sign_count)
                     + b'\x00' * 16 + struct.pack('>H', len(self.cred_id))
                     + self.cred_id + self.cose_key(alg))
        attestation = cbor_map({'fmt': cbor_text('none'), 'attStmt': cbor_map({}),
                                'authData': cbor_bytes(auth_data)})
        return {'credentialId': b64u(self.cred_id),
                'clientDataJSON': b64u(client),
                'attestationObject': b64u(attestation),
                'discoverable': self.discoverable}

    def assertion(self, challenge, sign_count=None, origin=None,
                  typ='webauthn.get', rp_id=None, corrupt=False, flags=0x05):
        count = self.count if sign_count is None else sign_count
        client = self.client_data(typ, challenge, origin)
        auth_data = (hashlib.sha256((rp_id or self.rp_id).encode()).digest()
                     + bytes([flags]) + struct.pack('>I', count))
        signature = self.sign(auth_data + hashlib.sha256(client).digest())
        if corrupt:
            signature = signature[:-1] + bytes([signature[-1] ^ 0xFF])
        out = {'credentialId': b64u(self.cred_id),
               'clientDataJSON': b64u(client),
               'authenticatorData': b64u(auth_data),
               'signature': b64u(signature)}
        if self.discoverable and self.user_handle:
            out['userHandle'] = self.user_handle
        return out


def passkey_options(page):
    """The registration/assertion options the view embeds as JSON, or None."""
    m = re.search(r'<script type="application/json" id="passkey-options">(.*?)</script>',
                  page, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


def register_passkey(op, auth, label='Test passkey', build=None):
    """Open the add-passkey page and post a real attestation."""
    _, _, page = get(op, '/settings/security/passkey/new')
    opts = passkey_options(page)
    challenge = opts['publicKey']['challenge'] if opts else ''
    if opts:
        auth.user_handle = opts['publicKey']['user']['id']
    payload = build(challenge) if build else auth.registration(challenge)
    return post_noredirect(op, '/settings/security/passkey/new',
                           {'csrf': csrf(page), 'label': label,
                            'passkey': json.dumps(payload)})


def signin_passkey(op, auth, build=None):
    """Post a real assertion to the sign-in challenge."""
    _, _, page = challenge_get(op)
    opts = passkey_options(page)
    challenge = opts['publicKey']['challenge'] if opts else ''
    payload = build(challenge) if build else auth.assertion(challenge)
    return post_noredirect(op, '/login/mfa',
                           {'csrf': csrf(page), 'passkey': json.dumps(payload)})


def step_up_passkey(op, auth, next_path='/settings/security', build=None):
    _, _, page = get(op, '/settings/security/stepup?next=' + urllib.parse.quote(next_path))
    opts = passkey_options(page)
    challenge = opts['publicKey']['challenge'] if opts else ''
    payload = build(challenge) if build else auth.assertion(challenge)
    return post_noredirect(op, '/settings/security/stepup',
                           {'csrf': csrf(page), 'next': next_path,
                            'passkey': json.dumps(payload)})


def passkeyless_options(op):
    """GET the sign-in challenge route: (status, decoded JSON or None)."""
    status, _, body = get(op, '/login/passkey')
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None


def passkeyless_signin(op, auth, build=None, remember=False, next_path='/alerts',
                       mutate=None):
    """Press 'Sign in with a passkey': fetch a challenge, post the assertion."""
    _, _, page = get(op, '/login')
    _, opts = passkeyless_options(op)
    challenge = opts['publicKey']['challenge'] if opts else ''
    payload = build(challenge) if build else auth.assertion(challenge)
    if mutate:
        payload = mutate(payload)
    fields = {'csrf': csrf(page), 'next': next_path, 'passkey': json.dumps(payload)}
    if remember:
        fields['remember'] = '1'
    return post_noredirect(op, '/login/passkey', fields)


def submit_password_form(op, page, page_url, login, password):
    """Submit the page's password form where a browser would: to the form's
    action, or to the page's own URL when it has none."""
    form = next(f for f in re.findall(r'<form\b.*?</form>', page, re.S)
                if 'name="password"' in f)
    action = re.search(r'<form\b[^>]*\baction="([^"]*)"', form)
    path = urllib.parse.urlsplit(action.group(1)).path if action else page_url
    nxt = re.search(r'name="next" value="([^"]*)"', form)
    return post_noredirect(op, path, {
        'csrf': csrf(form), 'login': login, 'password': password,
        'next': nxt.group(1) if nxt else '/'})


def passkeyless_attempts():
    return sql("SELECT IFNULL(MAX(attempts),0) FROM login_attempts"
               " WHERE ip LIKE '%|passkey-signin'")


def clear_passkeyless_attempts():
    sql("DELETE FROM login_attempts WHERE ip LIKE '%|passkey-signin'")


# --- passkey sign-in failure handling (ticket #253) -----------------------
# Kept apart from the other helpers and probes so parallel tickets merge cleanly.

def body_shape(html, op=None):
    """A failure page with the per-request CSRF token and challenge removed."""
    return re.sub(r'(name="[a-z_]*csrf" value=")[^"]*', r'\1', html)


def age_signin_challenge(op, seconds=3600):
    """Rewrite the stored challenge's timestamp in the board's session file."""
    sid = [c.value for c in jar_of(op) if 'sess' in c.name.lower()]
    name = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
    for value in sid:
        old = int(time.time()) - seconds
        r = docker('docker', 'exec', name, 'sh', '-c',
                   "f=$(find / -name 'sess_%s' -path '*storage/sessions*' 2>/dev/null | head -1);"
                   " [ -n \"$f\" ] && sed -i 's/s:2:\"at\";i:[0-9]*;/s:2:\"at\";i:%d;/' \"$f\""
                   " && echo done" % (re.sub('[^A-Za-z0-9,-]', '', value), old))
        if 'done' in r.stdout:
            return True
    return False


def passkey_rows(username):
    out = sql("SELECT id, credential_id, sign_count, public_key FROM mfa_credentials"
              " WHERE user_id=%s AND factor_type='passkey' ORDER BY id" % uid(username))
    return [line.split('\t') for line in out.splitlines() if line]


def passkey_flags(username):
    """The stored discoverable flag of each passkey, oldest first."""
    out = sql("SELECT discoverable FROM mfa_credentials WHERE user_id=%s"
              " AND factor_type='passkey' ORDER BY id" % uid(username))
    return out.split()


def clear_mfa_attempts(username):
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-verify:%s'" % username)


def make_user(username, group=None, is_super=0):
    """Register a throwaway account (signed in), optionally promote it."""
    op = session()
    _, _, page = get(op, '/register')
    post(op, '/register', {'csrf': csrf(page), 'username': username,
                           'email': username + '@example.test', 'password': PASS})
    if group:
        sql("UPDATE users SET user_group='%s', is_super=%d WHERE username='%s'"
            % (group, is_super, username))
    return op


def sign_in(username, password=PASS):
    """Log in and follow redirects; returns (session, landing url, page)."""
    op = session()
    _, _, page = get(op, '/login')
    url, page = post(op, '/login', {'csrf': csrf(page), 'login': username,
                                    'password': password})
    return op, url, page


def reset_step_for(username):
    """Tear down the replay guard so a fresh TOTP step can be proven."""
    sql('UPDATE mfa_credentials SET last_accepted_step=0 WHERE user_id=%s'
        % uid(username))


def mfa_reset(op, user_id, token_page='/admin/users'):
    """POST the super-admin MFA reset; the token comes from any CSRF-bearing page."""
    _, _, page = get(op, token_page)
    return post_noredirect(op, '/admin/user/%s/mfa-reset' % user_id, {'csrf': csrf(page)})


def credentials():
    out = sql('SELECT id, label FROM mfa_credentials WHERE user_id=%s ORDER BY id' % probe_id())
    return [line.split('\t') for line in out.splitlines() if line]


def used_codes():
    return sql('SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=%s'
               ' AND used_at IS NOT NULL' % probe_id())


def reset_step(label):
    """Tear down the replay guard so a fresh TOTP step can be proven."""
    sql("UPDATE mfa_credentials SET last_accepted_step=0"
        " WHERE user_id=%s AND label='%s'" % (probe_id(), label))


GENERIC = 'could not be completed'


def assert_signin_refused(label, status, body, home, detail=None):
    """A passkey sign-in refusal: the generic failure page, and the follow-up
    request to / shows no session (home has no Log out link)."""
    check(label, status == 200 and 'Invalid login' in body and 'Log out' not in home,
          detail if detail is not None else status)


BOARD_URL_PREV = board_url()
cleanup()
POLICY_PREV = policy()
try:
    # --- login-only page + enrollment surface -------------------------------
    guest = session()
    _, url, _ = get(guest, '/settings/security')
    check('security page is login-only', '/login' in url and 'settings' in url, url)

    probe = session()
    _, _, html = get(probe, '/register')
    post(probe, '/register', {'csrf': csrf(html), 'username': PROBE, 'email': EMAIL, 'password': PASS})
    _, _, home = get(probe, '/')
    check('probe member registered and signed in', 'Log out' in home)

    _, _, profile = get(probe, '/settings/profile')
    link = re.search(r'<a\b[^>]*\bhref="([^"]*)"[^>]*>Passkeys and two-step verification</a>', profile)
    check('profile page links to passkeys and two-step verification', bool(link))
    _, url, _ = get(probe, urllib.parse.urljoin(base, link.group(1)) if link else '/')
    check('the profile link opens the security page', url.endswith('/settings/security'), url)

    status, _, page = get(probe, '/settings/security')
    check('security page renders for a member', status == 200 and 'Add authenticator app' in page)
    check('with nothing enrolled there is no recovery-codes section',
          'Recovery codes' not in headings(page), headings(page))
    check('no section heading sits in a narrow form with nothing enrolled',
          narrow_form_headings(page) == [], narrow_form_headings(page))

    secret, page = enroll(probe)
    check('enrollment shows a base32 secret', bool(re.fullmatch(r'[A-Z2-7]{16,64}', secret)), secret[:8])
    check('enrollment shows an otpauth URI', 'otpauth://totp/' in page)
    check('otpauth URI carries the proposed secret', secret in urllib.parse.unquote(page))
    check('no credential row before a code is confirmed', count('mfa_credentials') == '0')

    # --- the QR code shows on enrollment, and nowhere else (ticket #79) ----
    # (The board logo is an inline SVG too, so match the QR's role and label.)
    check('enrollment shows the QR code as inline SVG',
          'role="img"' in page and 'Scan this code' in page)
    fetched = re.findall(r'(?:src|href|action)="([^"]*)"', page)
    check('the secret and URI never travel in a URL attribute',
          all(secret not in a and 'otpauth:' not in a for a in fetched))
    check('manual entry is folded behind a disclosure', "Can&rsquo;t scan" in page)
    _, _, home = get(probe, '/')
    check('the home page shows neither secret nor URI',
          secret not in home and 'otpauth://' not in home)
    _, _, prof = get(probe, '/settings/profile')
    check('the profile page shows neither secret nor URI',
          secret not in prof and 'otpauth://' not in prof)

    # --- confirm-before-store ---------------------------------------------
    page = confirm(probe, totp(secret, offset=10))[1]
    check('a wrong code is refused', 'did not match' in page)
    check('a wrong code stores nothing', count('mfa_credentials') == '0')

    page = confirm(probe, totp(secret, offset=-10))[1]
    check('an expired code is refused', 'did not match' in page)
    check('an expired code stores nothing', count('mfa_credentials') == '0')

    # A stale form token must not echo a one-time code back into the page.
    _, _, page = get(probe, '/settings/security/enroll')
    r = probe.open(urllib.request.Request(
        base + '/settings/security/enroll/confirm',
        data=urllib.parse.urlencode({'csrf': 'stale', 'code': '123456'}).encode()))
    refused = r.read().decode()
    check('stale token refuses the confirmation', 'session expired' in refused.lower())
    check('stale token does not echo the submitted code', '123456' not in refused)
    check('stale token stores nothing', count('mfa_credentials') == '0')

    url, page = confirm(probe, totp(secret))
    check('confirming a live code lands on the security page',
          url.endswith('/settings/security'), url)
    check('the QR code is gone after confirmation', 'Scan this code' not in page)
    check('activation asks the member to save the recovery codes',
          'confirm you have saved them' in page)

    # --- stored truth ------------------------------------------------------
    row = sql("SELECT factor_type, label, secret_ciphertext, last_accepted_step"
              " FROM mfa_credentials WHERE user_id=%s" % probe_id())
    fields = row.split('\t')
    check('one TOTP credential stored', len(fields) == 4 and fields[0] == 'totp', row[:80])
    check('credential keeps its label', len(fields) > 1 and fields[1] == 'Test phone', row[:80])
    cipher = fields[2] if len(fields) > 2 else ''
    check('TOTP secret is stored as a v1 envelope', cipher.startswith('v1.'), cipher[:12])
    check('stored secret is not the plaintext', secret not in cipher)
    check('credential records the accepted time step',
          len(fields) > 3 and int(fields[3] or 0) > 0, fields[3] if len(fields) > 3 else '')

    m = re.search(r'id="recovery-codes"[^>]*>(.*?)</textarea>', page, re.S)
    codes = m.group(1).strip().split() if m else []
    check('ten recovery codes are shown once', len(codes) == 10, len(codes))
    check('recovery codes are formatted for transcription',
          all(re.fullmatch(r'[a-z0-9]{4}(-[a-z0-9]{4}){3}', c) for c in codes), codes[:2])
    check('recovery codes are distinct', len(set(codes)) == 10)

    hashes = set(sql('SELECT code_hash FROM mfa_recovery_codes WHERE user_id=%s' % probe_id()).splitlines())
    expected = {hashlib.sha256(normalize(c).encode()).hexdigest() for c in codes}
    check('exactly the shown codes are stored, as SHA-256', hashes == expected,
          '%d stored, %d expected' % (len(hashes), len(expected)))
    check('all recovery hashes are 64 hex chars',
          all(re.fullmatch(r'[0-9a-f]{64}', h) for h in hashes))
    dump = sql('SELECT code_hash, IFNULL(used_at, "") FROM mfa_recovery_codes WHERE user_id=%s' % probe_id())
    check('no plaintext recovery code is persisted', not any(c in dump for c in codes))

    # --- the secret appears only in the enrollment flow ---------------------
    _, _, page = get(probe, '/settings/security')
    check('secret is not shown on later page loads', secret not in page)
    check('otpauth URI is not shown on later page loads', 'otpauth://' not in page)
    # A GET the member did not ask for must not use up the only display (#359).
    _, _, page = get(probe, '/settings/security')
    check('undismissed recovery codes survive another visit',
          all(c in page for c in codes))
    _, page = post(probe, '/settings/security/codes/dismiss', {'csrf': csrf(page)})
    _, _, page = get(probe, '/settings/security')
    check('recovery codes are not shown after dismissal', 'recovery-codes' not in page)
    check('the enrolled credential is listed', 'Test phone' in page)
    check('an enrolled factor adds the recovery-codes section',
          'Recovery codes' in headings(page), headings(page))
    check('no section heading sits in a narrow form with a factor enrolled',
          narrow_form_headings(page) == [], narrow_form_headings(page))

    # --- adding another credential reuses enrollment ------------------------
    reset_step('Test phone')
    _, loc, _ = step_up(probe, {'code': totp(secret)})
    check('a second credential can be added after step-up', loc.endswith('/settings/security'), loc)
    secret2, page = enroll(probe, 'Backup app')
    check('a second enrollment gets a fresh secret', secret2 and secret2 != secret)
    check('second credential is not stored before confirmation', count('mfa_credentials') == '1')
    for _ in range(5):
        confirm(probe, totp(secret2, offset=10))
    attempts = sql("SELECT attempts FROM login_attempts WHERE ip LIKE '%%|mfa-enroll:%s'" % PROBE)
    check('five failed confirmations are counted', attempts == '5', attempts)
    _, page = confirm(probe, totp(secret2))
    check('a correct code is refused while throttled', 'Too many attempts' in page)
    check('the throttled confirmation stores nothing', count('mfa_credentials') == '1')

    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-enroll:%s'" % PROBE)
    confirm(probe, totp(secret2))
    check('a second credential is stored after the throttle clears',
          count('mfa_credentials') == '2')
    check('a second credential does not mint another code set',
          count('mfa_recovery_codes') == '10')
    _, _, page = get(probe, '/settings/security')
    check('both credentials are listed', 'Test phone' in page and 'Backup app' in page)

    # --- the sign-in gate (ticket #53) -------------------------------------
    gate = gate_session()
    _, loc, _ = login_gate(gate, PROBE, PASS, '/alerts')
    check('password alone lands on the challenge', loc.endswith('/login/mfa'), loc)
    _, _, home = get(gate, '/')
    check('password alone issues no session', 'Log out' not in home)
    _, loc, _ = challenge_get(gate)
    check('navigating away discards the pending challenge', loc.endswith('/login'), loc)

    gate = gate_session()
    _, loc, _ = login_gate(gate, PROBE, PASS, '/alerts')
    _, _, page = challenge_post(gate, {'code': 'xxxxxx'})
    check('a wrong code is refused', GENERIC in page)
    check('a wrong code keeps the visitor a guest', 'Log out' not in page)
    check('a wrong code is counted against the MFA key', mfa_attempts() == '1', mfa_attempts())

    _, _, page = challenge_post(gate, {'code': totp(secret, offset=10)})
    check('an out-of-window code is refused', GENERIC in page)
    check('out-of-window counts against the MFA key only', mfa_attempts() == '2', mfa_attempts())

    accepted = totp(secret, offset=1)
    _, loc, _ = challenge_post(gate, {'code': accepted})
    check('a correct code signs in and follows next', loc.endswith('/alerts'), loc)
    check('the MFA throttle clears after a valid proof', mfa_attempts() == '0', mfa_attempts())
    _, _, alerts = get(gate, '/alerts')
    check('the signed-in session reaches the next page', 'Log out' in alerts)

    # Signing out must require the factor again.
    logout(gate)
    _, loc, _ = login_gate(gate, PROBE, PASS, '/alerts')
    check('signing out requires the factor again', loc.endswith('/login/mfa'), loc)

    # Replay the very code that was accepted: computing it again would yield a
    # new, valid one if a 30-second step passed in between.
    before = step_of('Test phone')
    _, _, page = challenge_post(gate, {'code': accepted})
    check('a replayed accepted code is refused', GENERIC in page)
    check('a replay does not advance the stored step', step_of('Test phone') == before,
          '%s -> %s' % (before, step_of('Test phone')))
    check('a replay keeps the visitor a guest', 'Log out' not in page)

    # Recovery code: valid once, then dead.
    used = lambda: sql('SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=%s'
                       ' AND used_at IS NOT NULL' % probe_id())
    check('no recovery code is used yet', used() == '0', used())
    _, loc, _ = challenge_post(gate, {'recovery': codes[0]})
    check('a recovery code signs in', loc.endswith('/alerts'), loc)
    check('a used recovery code is marked used', used() == '1', used())

    logout(gate)
    gate = gate_session()
    login_gate(gate, PROBE, PASS)
    _, _, page = challenge_post(gate, {'recovery': codes[0].upper().replace('-', ' ')})
    check('a recovery code works only once', GENERIC in page)
    check('a refused recovery code stays a guest', 'Log out' not in page)
    check('a refused recovery code is not marked twice', used() == '1', used())

    # Five failures lock the challenge; a correct code cannot pass the lock.
    for _ in range(4):
        challenge_post(gate, {'code': 'nope'})
    check('five failures are counted on the MFA key', mfa_attempts() == '5', mfa_attempts())
    locked_step = step_of('Backup app')
    _, _, page = challenge_post(gate, {'code': totp(secret2, offset=1)})
    check('a correct code is refused while locked', 'Too many attempts' in page)
    check('the lock consumes no stored step', step_of('Backup app') == locked_step)
    check('the locked challenge stays a guest', 'Log out' not in page)

    # Once the lock lapses (row cleared here), the factor still works.
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-verify:%s'" % PROBE)
    _, loc, _ = challenge_post(gate, {'code': totp(secret2, offset=1)})
    check('the factor works after the lock clears', loc.endswith('/alerts'), loc)
    _, _, home = get(gate, '/')
    check('the recovered session is signed in', 'Log out' in home)
    check('the second credential records its use',
          sql("SELECT COUNT(*) FROM mfa_credentials WHERE user_id=%s"
              " AND label='Backup app' AND last_used_at IS NOT NULL" % probe_id()) == '1')

    # --- step-up and protected changes (ticket #54) ------------------------
    STEPUP_PREV = sql("SELECT value FROM settings WHERE `key`='mfa_stepup_seconds'")

    creds = credentials()
    check('probe has two credentials before the step-up checks', len(creds) == 2, creds)
    phone = creds[0][0] if creds else '0'

    # A half-finished enrollment must not outlive the proof that started it
    # (issue #297): start one while recent, then let the step-up window expire.
    pending_secret, pending_page = enroll(probe, 'Pending #297')
    check('a pending enrollment starts while the factor proof is recent',
          bool(pending_secret) and 'totp-secret' in pending_page)

    # The step-up before the second enrollment is stale now. Shorten the window
    # through the test seam so every protected action must refuse itself.
    set_stepup('1')
    try:
        time.sleep(2)
        status, loc, body = get_noredirect(probe, '/settings/security/enroll')
        check('the pending enrollment page needs a recent proof again',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('the pending secret is not shown after the window expires',
              pending_secret not in body)
        _, _, sec2 = get(probe, '/settings/security')
        status, loc, _ = post_noredirect(probe, '/settings/security/enroll/confirm',
                                         {'csrf': csrf(sec2),
                                          'code': totp(pending_secret)})
        check('confirming a pending enrollment without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('confirming without recent auth stores no credential',
              count('mfa_credentials') == '2')

        _, _, sec = get(probe, '/settings/security')
        status, loc, _ = post_noredirect(probe, '/settings/security/remove',
                                         {'csrf': csrf(sec), 'credential': phone})
        check('removal without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('removal without recent auth changes nothing', count('mfa_credentials') == '2')

        status, loc, _ = post_noredirect(probe, '/settings/security/regenerate',
                                         {'csrf': csrf(sec)})
        check('regeneration without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('regeneration without recent auth leaves the codes alone',
              count('mfa_recovery_codes') == '10')

        status, loc, _ = post_noredirect(probe, '/settings/security/enroll',
                                         {'csrf': csrf(sec), 'label': 'Sneaky'})
        check('adding another credential goes to step-up too',
              status == 302 and '/settings/security/stepup' in loc, loc)

        before_hash = sql('SELECT password_hash FROM users WHERE id=%s' % probe_id())
        before_email = sql('SELECT email FROM users WHERE id=%s' % probe_id())
        _, _, prof = get(probe, '/settings/profile')
        status, loc, _ = post_noredirect(probe, '/settings/profile',
                                         {'csrf': csrf(prof), 'form': 'password',
                                          'current': PASS, 'new': NEW_PASS, 'new2': NEW_PASS})
        check('a password change without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('the refused password change changes nothing',
              sql('SELECT password_hash FROM users WHERE id=%s' % probe_id()) == before_hash)

        status, loc, _ = post_noredirect(probe, '/settings/profile',
                                         {'csrf': csrf(prof), 'form': 'profile',
                                          'email': NEW_EMAIL, 'email_password': NEW_PASS, 'bio': 'sneaky'})
        check('an email change without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('the refused email change changes nothing',
              sql('SELECT email FROM users WHERE id=%s' % probe_id()) == before_email)

        _, _, prof = get(probe, '/settings/profile')
        _, page = post(probe, '/settings/profile',
                       {'csrf': csrf(prof), 'form': 'profile',
                        'email': before_email, 'bio': 'bio-only edit'})
        check('a bio-only edit still works without step-up', 'Profile updated' in page)
        check('the bio-only edit keeps the email',
              sql('SELECT email FROM users WHERE id=%s' % probe_id()) == before_email)

        # Unknown credential state must fail closed (audit L-3): a lookup
        # error must not make an enrolled account look unenrolled and skip
        # step-up. A table without user_id produces a SQLSTATE other than the
        # missing-table 42S02, so credentialState() returns null.
        sql("RENAME TABLE mfa_credentials TO mfa_credentials_l3")
        try:
            sql("CREATE TABLE mfa_credentials (id INT PRIMARY KEY)")
            _, _, prof = get(probe, '/settings/profile')
            status, loc, _ = post_noredirect(probe, '/settings/profile',
                                             {'csrf': csrf(prof), 'form': 'password',
                                              'current': PASS, 'new': 'a', 'new2': 'b'})
            check('an unknown credential state still demands step-up',
                  status == 302 and '/settings/security/stepup' in loc, loc)
            _, url, page = get(probe,
                               '/settings/security/stepup?next=/settings/security')
            check('step-up refuses while the credential state is unknown',
                  url.endswith('/settings/security')
                  and 'Add a second factor first' in page, url)
        finally:
            sql("DROP TABLE IF EXISTS mfa_credentials")
            sql("RENAME TABLE mfa_credentials_l3 TO mfa_credentials")
        check('the refused password change changed nothing',
              count('mfa_credentials') == '2')
    finally:
        restore_stepup()

    # --- the step-up screen ------------------------------------------------
    status, _, page = get(probe, '/settings/security/stepup?next=/settings/security')
    check('step-up page asks for a factor', status == 200 and 'name="code"' in page)

    status, _, page = post_noredirect(probe, '/settings/security/stepup',
                                      {'csrf': csrf(page), 'next': '/settings/security',
                                       'code': 'xxxxxx'})
    check('a wrong step-up code is refused on the form',
          status == 200 and 'did not match' in page)
    check('a wrong step-up code counts on the shared MFA key', mfa_attempts() == '1',
          mfa_attempts())
    check('a wrong step-up code changes nothing', count('mfa_credentials') == '2')

    reset_step('Test phone')
    status, loc, _ = step_up(probe, {'code': totp(secret)})
    check('a correct step-up returns to the requested page',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('a correct step-up clears the shared MFA counter', mfa_attempts() == '0', mfa_attempts())

    # After step-up the same actions work.
    _, _, sec = get(probe, '/settings/security')
    status, loc, _ = post_noredirect(probe, '/settings/security/remove',
                                     {'csrf': csrf(sec), 'credential': phone})
    check('removal succeeds after step-up',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('one credential remains', count('mfa_credentials') == '1')
    check('removing one of two credentials keeps recovery codes',
          count('mfa_recovery_codes') == '10')

    old_code = codes[1]
    old_hash = hashlib.sha256(normalize(old_code).encode()).hexdigest()
    check('the old unused code is stored before regeneration',
          sql("SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=%s AND code_hash='%s'"
              % (probe_id(), old_hash)) == '1')

    _, page = post(probe, '/settings/security/regenerate', {'csrf': csrf(sec)})
    m = re.search(r'id="recovery-codes"[^>]*>(.*?)</textarea>', page, re.S)
    new_codes = m.group(1).strip().split() if m else []
    check('regeneration shows ten new codes once', len(new_codes) == 10, len(new_codes))
    check('regeneration invalidates every unused code',
          sql('SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=%s'
              ' AND used_at IS NULL' % probe_id()) == '10')
    check('a regenerated set does not keep an old code',
          sql("SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=%s AND code_hash='%s'"
              % (probe_id(), old_hash)) == '0')
    _, _, page = get(probe, '/settings/security')
    check('regenerated codes stay until dismissed', all(c in page for c in new_codes))
    post(probe, '/settings/security/codes/dismiss', {'csrf': csrf(page)})
    _, _, page = get(probe, '/settings/security')
    check('dismissed codes are gone', 'recovery-codes' not in page)

    before_used = used_codes()
    status, _, page = step_up(probe, {'recovery': old_code})
    check('an old unused recovery code no longer steps up',
          status == 200 and 'did not match' in page)
    check('a refused old code consumes nothing', used_codes() == before_used)

    status, loc, _ = step_up(probe, {'recovery': new_codes[0]})
    check('a new recovery code steps up',
          status == 302 and loc.endswith('/settings/security'), loc)

    # After step-up the password and email changes succeed.

    _, _, prof = get(probe, '/settings/profile')
    _, page = post(probe, '/settings/profile',
                   {'csrf': csrf(prof), 'form': 'password',
                    'current': PASS, 'new': NEW_PASS, 'new2': NEW_PASS})
    check('the password change succeeds after step-up', 'Password changed' in page)
    check('the stored password changed',
          sql('SELECT password_hash FROM users WHERE id=%s' % probe_id()) != before_hash)

    _, _, prof = get(probe, '/settings/profile')
    _, page = post(probe, '/settings/profile',
                   {'csrf': csrf(prof), 'form': 'profile',
                    'email': NEW_EMAIL, 'email_password': NEW_PASS, 'bio': 'moved'})
    check('the email change succeeds after step-up', 'Profile updated' in page)
    check('the stored email changed',
          sql('SELECT email FROM users WHERE id=%s' % probe_id()) == NEW_EMAIL)

    # Removing the last credential also clears the dead recovery codes.
    creds = credentials()
    check('one credential is left to remove', len(creds) == 1, creds)
    _, _, sec = get(probe, '/settings/security')
    status, loc, _ = post_noredirect(probe, '/settings/security/remove',
                                     {'csrf': csrf(sec), 'credential': creds[0][0]})
    check('removing the last credential succeeds while recent',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('removing the last credential clears the recovery codes',
          count('mfa_recovery_codes') == '0')

    plain = session()
    _, _, page = get(plain, '/login')
    post(plain, '/login', {'csrf': csrf(page), 'login': PROBE, 'password': NEW_PASS})
    _, _, home = get(plain, '/')
    check('password alone signs in once no factor is enrolled', 'Log out' in home)

    # --- staff enforcement policy and surfaces (ticket #55) ----------------
    # Start from a known policy; cleanup() restores the board's prior value.
    set_policy('off')
    admin, _, _ = sign_in('admin', 'admin123')
    status, _, dash = get_noredirect(admin, '/admin')
    check('off: an unenrolled admin reaches the AdminCP',
          status == 200 and 'Dashboard' in dash, status)

    status, _, page = get_noredirect(admin, '/admin/security')
    check('the security policy page is super-admin only and renders',
          status == 200 and 'name="mfa_policy"' in page, status)
    check('the policy page shows the default off',
          re.search(r'<option value="off" selected>', page) is not None)
    check('the policy select offers an everyone option (ticket #81)',
          'value="everyone"' in page and 'Required for everyone' in page, page[:160])

    status, loc, _ = post_noredirect(admin, '/admin/settings',
                                     {'csrf': csrf(page), 'return': 'security',
                                      'mfa_policy': 'bogus'})
    check('an unknown policy is rejected, not stored',
          status == 302 and policy() == 'off', policy())

    before_board = board_name()
    status, loc, _ = post_noredirect(admin, '/admin/settings',
                                     {'csrf': csrf(page), 'return': 'security',
                                      'mfa_policy': 'off', 'board_name': 'ENFORCE_HIJACK'})
    check('the security page writes only its own key',
          status == 302 and loc.endswith('/admin/security?saved=1')
          and board_name() == before_board, '%s / %s' % (loc, board_name()))

    make_user(ADMIN_PROBE, 'admin', 1)
    member_sess = make_user(MEMBER_PROBE)

    # Content an unenrolled moderator must not get staff powers over (#361):
    # a live topic by someone else, a hidden one, and a forum members can't see.
    fid361 = int(sql('SELECT id FROM forums ORDER BY id LIMIT 1'))
    topics361 = []
    for title in ('zz361 live', 'zz361 hidden'):
        _, _, form = get(admin, '/new-topic/%d' % fid361)
        url361, _ = post(admin, '/new-topic/%d' % fid361,
                         {'csrf': csrf(form), 'title': title, 'body': title})
        topics361.append(url361[url361.index('/topic/'):])
    live361, hidden361 = topics361
    sql("UPDATE topics SET deleted=1 WHERE title='zz361 hidden'")
    post361 = sql("SELECT MIN(p.id) FROM posts p JOIN topics t ON t.id=p.topic_id"
                  " WHERE t.title='zz361 live'")
    sql("INSERT INTO forums (category_id,name,slug,description,sort) SELECT category_id,"
        "'zz361 staff','zz361-staff','',0 FROM forums WHERE id=%d" % fid361)
    staff361 = int(sql("SELECT id FROM forums WHERE slug='zz361-staff'"))
    sql("INSERT INTO forum_permissions (forum_id,group_name,can_view,can_reply,can_start)"
        " VALUES (%d,'member',0,0,0),(%d,'guest',0,0,0)" % (staff361, staff361))
    staff_forum361 = '/forum/zz361-staff.f%d' % staff361

    # Admins policy.
    set_policy('admins')
    probe_admin, url, page = sign_in(ADMIN_PROBE)
    check('an unenrolled admin is sent to enrollment at sign-in',
          url.endswith('/settings/security') and 'Add authenticator app' in page, url)
    status, loc, _ = get_noredirect(probe_admin, '/admin')
    check('an unenrolled admin cannot reach the AdminCP',
          status == 302 and loc.endswith('/settings/security'), loc)
    status, loc, _ = post_noredirect(probe_admin, '/admin/settings',
                                     {'csrf': csrf(page), 'return': 'settings',
                                      'board_name': 'ENFORCE_HIJACK'})
    check('an unenrolled admin cannot complete an admin POST',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('the blocked admin POST changes nothing', board_name() == before_board)

    secret, _ = enroll(probe_admin)
    confirm(probe_admin, totp(secret))
    check('an enrolled admin stores the credential',
          count_for(ADMIN_PROBE, 'mfa_credentials') == '1')
    status, _, dash = get_noredirect(probe_admin, '/admin')
    check('an enrolled admin reaches the AdminCP', status == 200 and 'Dashboard' in dash)

    # The policy page is a protected admin surface: enrolled is not enough.
    status, loc, _ = get_noredirect(probe_admin, '/admin/security')
    check('the policy page asks for a recent factor proof',
          status == 302 and '/settings/security/stepup' in loc, loc)

    # The enrolled super admin can raise the policy to all staff.
    reset_step_for(ADMIN_PROBE)
    status, loc, _ = step_up(probe_admin, {'code': totp(secret)}, '/admin/security')
    check('the policy page opens after a recent factor proof',
          status == 302 and loc.endswith('/admin/security'), loc)
    status, _, page = get_noredirect(probe_admin, '/admin/security')
    status, loc, _ = post_noredirect(probe_admin, '/admin/settings',
                                     {'csrf': csrf(page), 'return': 'security',
                                      'mfa_policy': 'staff'})
    check('the policy page stores all-staff enforcement',
          status == 302 and policy() == 'staff', policy())

    # Ticket #81: the same writer accepts the new enum value; straight back
    # to staff so the mod checks below keep their meaning.
    status, loc, _ = post_noredirect(probe_admin, '/admin/settings',
                                     {'csrf': csrf(page), 'return': 'security',
                                      'mfa_policy': 'everyone'})
    check('the policy page stores the everyone value',
          status == 302 and loc.endswith('/admin/security?saved=1')
          and policy() == 'everyone', '%s / %s' % (loc, policy()))
    set_policy('staff')

    # Staff policy: mods are now covered too.
    mod_sess = make_user(MOD_PROBE, 'mod')
    status, _, home = get_noredirect(mod_sess, '/')
    check('an unenrolled mod sees the banner on a normal page', BANNER in home)
    probe_mod, url, _ = sign_in(MOD_PROBE)
    check('an unenrolled mod is sent to enrollment at sign-in',
          url.endswith('/settings/security'), url)
    status, loc, _ = get_noredirect(probe_mod, '/mod')
    check('an unenrolled mod cannot reach the ModCP',
          status == 302 and loc.endswith('/settings/security'), loc)
    status, _, _ = get_noredirect(probe_mod, '/admin')
    check('a mod still gets the ordinary admin-only 403', status == 403, status)
    status, _, home = get_noredirect(admin, '/')
    check('an unenrolled super admin also sees the banner', BANNER in home)

    # A member is not staff: refusal semantics stay exactly as before.
    status, _, _ = get_noredirect(member_sess, '/admin')
    check('a member still gets the ordinary admin 403', status == 403, status)
    status, _, _ = get_noredirect(member_sess, '/mod')
    check('a member still gets the ordinary staff 403', status == 403, status)

    status, _, page = get_noredirect(probe_mod, live361)
    check('an unenrolled mod reads a topic but gets no moderation tools',
          status == 200 and 'Moderation:' not in page
          and '/post/%s/edit' % post361 not in page, status)
    status, _, _ = get_noredirect(probe_mod, hidden361)
    check('an unenrolled mod cannot view a hidden topic', status == 404, status)
    status, _, _ = get_noredirect(probe_mod, staff_forum361)
    check('an unenrolled mod cannot view a staff-only forum', status == 404, status)
    post_noredirect(probe_mod, '/post/%s/edit' % post361,
                    {'csrf': csrf(page), 'title': 'zz361 taken', 'body': 'zz361 taken'})
    post_noredirect(probe_mod, '/post/%s/delete' % post361, {'csrf': csrf(page)})
    check('an unenrolled mod cannot edit or delete another member post',
          sql("SELECT CONCAT(body_bbcode,'|',deleted) FROM posts WHERE id=%s" % post361)
          == 'zz361 live|0')

    secret_m, _ = enroll(probe_mod)
    confirm(probe_mod, totp(secret_m))
    status, _, page = get_noredirect(probe_mod, hidden361)
    check('an enrolled mod views the hidden topic again',
          status == 200 and 'Moderation:' in page, status)
    check('an enrolled mod views the staff-only forum again',
          get_noredirect(probe_mod, staff_forum361)[0] == 200)
    status, _, modpage = get_noredirect(probe_mod, '/mod')
    check('an enrolled mod reaches the ModCP', status == 200 and 'ModCP' in modpage)

    # Off again: everything is as it was, banner included.
    set_policy('off')
    status, _, home = get_noredirect(admin, '/')
    check('the banner is absent when the policy is off', BANNER not in home)
    status, _, dash = get_noredirect(admin, '/admin')
    check('off: the unenrolled admin reaches the AdminCP again',
          status == 200 and 'Dashboard' in dash, status)

    # --- the everyone policy: members owe enrollment too (ticket #81) -----
    # The posting gate sits behind the verified gate (Guard::requireVerified),
    # so the probe becomes an established member first: verified, like the
    # members a real rollout concerns. The session is minted before the policy
    # exists, so this is an existing member mid-session. Flood control is
    # relaxed for the two real posts and restored after (deltest pattern).
    flood_prev = sql("SELECT `value` FROM settings WHERE `key`='flood_seconds'")
    sql("UPDATE settings SET `value`='0' WHERE `key`='flood_seconds'")
    sql("UPDATE users SET email_verified=1 WHERE username='%s'" % MEMBER_PROBE)
    member_sess, _, _ = sign_in(MEMBER_PROBE)
    home = get(member_sess, '/')[2]
    fm = re.search(r'/forum/([a-z0-9\-]+)\.f(\d+)', home)
    fhtml = get(member_sess, '/forum/%s.f%s' % (fm.group(1), fm.group(2)))[2]
    tm = re.search(r'/topic/([a-z0-9\-]+)\.t(\d+)', fhtml)
    topic_path = '/topic/%s.t%s' % (tm.group(1), tm.group(2))

    set_policy('everyone')
    status, _, home = get_noredirect(member_sess, '/')
    check('a member signed in before the policy keeps browsing',
          status == 200 and 'Log out' in home, status)
    check('an unenrolled member sees the everyone banner', BANNER_EVERYONE in home)
    check('the staff banner copy is not shown to a member', BANNER not in home)

    fresh_member, url, page = sign_in(MEMBER_PROBE)
    check('an unenrolled member is sent to enrollment at sign-in',
          url.endswith('/settings/security') and 'Add authenticator app' in page, url)

    # Posting is the member surface the policy gates. Every refusal is the
    # staff-style prompt to /settings/security and stores nothing.
    nform = get(member_sess, '/new-topic/%s' % fm.group(2))[2]
    status, loc, _ = post_noredirect(member_sess, '/new-topic/%s' % fm.group(2),
                                     {'csrf': csrf(nform), 'title': 'MFA81 BLOCKED TOPIC',
                                      'body': 'MFA81 blocked body'})
    check('an unenrolled member cannot start a topic',
          status == 302 and loc.endswith('/settings/security'), '%s %s' % (status, loc))
    check('the blocked new-topic stores nothing',
          sql("SELECT COUNT(*) FROM topics WHERE title='MFA81 BLOCKED TOPIC'") == '0')

    tform = get(member_sess, topic_path)[2]
    status, loc, _ = post_noredirect(member_sess, topic_path + '/reply',
                                     {'csrf': csrf(tform), 'body': 'MFA81 BLOCKED REPLY'})
    check('an unenrolled member cannot reply',
          status == 302 and loc.endswith('/settings/security'), '%s %s' % (status, loc))
    check('the blocked reply stores nothing',
          sql("SELECT COUNT(*) FROM posts WHERE body_bbcode='MFA81 BLOCKED REPLY'") == '0')

    pform = get(member_sess, '/pm/new')[2]
    status, loc, _ = post_noredirect(member_sess, '/pm/new',
                                     {'csrf': csrf(pform), 'to': 'admin',
                                      'subject': 'MFA81 PM', 'body': 'MFA81 blocked pm body'})
    check('an unenrolled member cannot send a PM',
          status == 302 and loc.endswith('/settings/security'), '%s %s' % (status, loc))
    check('the blocked PM stores nothing',
          sql("SELECT COUNT(*) FROM pms WHERE subject='MFA81 PM'") == '0')

    # Turning the policy off restores normal access with no data change: the
    # same member, still unenrolled, posts straight away.
    set_policy('off')
    status, _, home = get_noredirect(member_sess, '/')
    check('the banner is absent once the policy is off', BANNER_EVERYONE not in home)
    nform = get(member_sess, '/new-topic/%s' % fm.group(2))[2]
    post_url, _ = post(member_sess, '/new-topic/%s' % fm.group(2),
                       {'csrf': csrf(nform), 'title': 'MFA81 AFTER OFF',
                        'body': 'MFA81 after off body'})
    check('policy off: the unenrolled member posts again',
          '/topic/' in post_url
          and sql("SELECT COUNT(*) FROM topics WHERE title='MFA81 AFTER OFF'") == '1',
          post_url)
    check('the policy flip enrolled nobody by force',
          count_for(MEMBER_PROBE, 'mfa_credentials') == '0'
          and count_for(MEMBER_PROBE, 'mfa_recovery_codes') == '0')

    # Back under the policy: enrollment releases posting. The grace behaviour
    # is the staff model — a prompt, never an eviction.
    set_policy('everyone')
    secret_mem, _ = enroll(member_sess)
    confirm(member_sess, totp(secret_mem))
    check('the member enrolls a credential',
          count_for(MEMBER_PROBE, 'mfa_credentials') == '1')
    check('the first enrollment mints the ten recovery codes',
          count_for(MEMBER_PROBE, 'mfa_recovery_codes') == '10')
    status, _, home = get_noredirect(member_sess, '/')
    check('the banner is absent once the member is enrolled',
          BANNER_EVERYONE not in home)

    tform = get(member_sess, topic_path)[2]
    status, loc, _ = post_noredirect(member_sess, topic_path + '/reply',
                                     {'csrf': csrf(tform), 'body': 'MFA81 ENROLLED REPLY'})
    check('an enrolled member can reply under the policy',
          status == 302 and loc.endswith(topic_path + '#reply'), loc)
    check('the enrolled reply is stored',
          sql("SELECT COUNT(*) FROM posts WHERE body_bbcode='MFA81 ENROLLED REPLY'") == '1')

    set_policy('off')
    if flood_prev not in ('', 'NULL'):
        sql("UPDATE settings SET `value`='%s' WHERE `key`='flood_seconds'" % flood_prev)
    # Return the probe to the unenrolled state later sections assume: the
    # shared-browser section signs in with this password-only account.
    sql("DELETE FROM mfa_credentials WHERE user_id=%s" % uid(MEMBER_PROBE))
    sql("DELETE FROM mfa_recovery_codes WHERE user_id=%s" % uid(MEMBER_PROBE))

    # --- super-admin MFA reset with modlog (ticket #56) --------------------
    set_policy('off')
    target_op = make_user(RESET_TARGET)
    secret_t, _ = enroll(target_op)
    confirm(target_op, totp(secret_t))
    target_id = uid(RESET_TARGET)
    admin_id = uid(ADMIN_PROBE)
    check('reset target enrolls a credential and codes',
          count_for(RESET_TARGET, 'mfa_credentials') == '1'
          and count_for(RESET_TARGET, 'mfa_recovery_codes') == '10')

    _, _, users_page = get(probe_admin, '/admin/users')
    check('the user list offers a reset for another member',
          '/admin/user/%s/mfa-reset' % target_id in users_page)
    check('the user list offers no reset on the actor own row',
          '/admin/user/%s/mfa-reset' % admin_id not in users_page)

    # Fresh recent proof for the enrolled super admin.
    reset_step_for(ADMIN_PROBE)
    status, loc, _ = step_up(probe_admin, {'code': totp(secret)}, '/admin/security')
    check('the reset actor steps up', status == 302, loc)

    reset_logs = lambda: sql("SELECT COUNT(*) FROM modlog WHERE action='mfa_reset'")
    before_logs = reset_logs()
    status, loc, _ = mfa_reset(probe_admin, target_id)
    check('a super admin reset redirects to the user list',
          status == 302 and loc.endswith('/admin/users'), loc)
    check('the reset clears the target credential',
          count_for(RESET_TARGET, 'mfa_credentials') == '0')
    check('the reset clears the target recovery codes',
          count_for(RESET_TARGET, 'mfa_recovery_codes') == '0')
    row = sql("SELECT actor_id, target_type, target_id, detail FROM modlog"
              " WHERE action='mfa_reset' ORDER BY id DESC LIMIT 1")
    check('the reset is modlogged against the target, naming the actor',
          row.split('\t') == [admin_id, 'user', target_id, RESET_TARGET], row)
    check('the reset writes exactly one modlog row', reset_logs() == str(int(before_logs) + 1),
          '%s -> %s' % (before_logs, reset_logs()))
    status, _, logpage = get_noredirect(probe_admin, '/admin/modlog')
    check('the modlog page shows the reset', 'mfa_reset' in logpage and RESET_TARGET in logpage)

    # Re-enroll: the remaining refusals must have something to protect. The
    # reset evicted the target's session too, so the password signs in again
    # (the account is unenrolled, so no factor is asked for).
    target_op, _, _ = sign_in(RESET_TARGET)
    secret_t, _ = enroll(target_op)
    confirm(target_op, totp(secret_t))
    check('the target re-enrolls for the refusal checks',
          count_for(RESET_TARGET, 'mfa_credentials') == '1'
          and count_for(RESET_TARGET, 'mfa_recovery_codes') == '10')

    before_logs = reset_logs()
    status, loc, _ = mfa_reset(probe_admin, admin_id)
    check('a self reset redirects without acting',
          status == 302 and loc.endswith('/admin/users'), loc)
    check('the self reset keeps the actor credential',
          count_for(ADMIN_PROBE, 'mfa_credentials') == '1')
    check('the self reset keeps the actor recovery codes',
          count_for(ADMIN_PROBE, 'mfa_recovery_codes') == '10')
    check('the self reset writes no modlog row', reset_logs() == before_logs)

    set_stepup('1')
    try:
        time.sleep(2)
        status, loc, _ = mfa_reset(probe_admin, target_id)
        check('a reset without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('the refused reset leaves the target credential',
              count_for(RESET_TARGET, 'mfa_credentials') == '1')
        check('the refused reset leaves the target codes',
              count_for(RESET_TARGET, 'mfa_recovery_codes') == '10')
        check('the refused reset writes no modlog row', reset_logs() == before_logs)
    finally:
        restore_stepup()

    status, loc, _ = mfa_reset(probe_mod, target_id, '/')
    check('a mod reset is refused with 403', status == 403, status)
    check('the refused mod reset leaves the target credential',
          count_for(RESET_TARGET, 'mfa_credentials') == '1')
    check('the refused mod reset leaves the target codes',
          count_for(RESET_TARGET, 'mfa_recovery_codes') == '10')
    check('the refused mod reset writes no modlog row', reset_logs() == before_logs)

    # --- direct AdminCP erasure requires step-up (issue #293) ----------------
    set_policy('off')
    make_user(ERASE_VICTIM)
    make_user(ERASE_PLAIN_VICTIM)
    plain_admin = make_user(ERASE_PLAIN_ADMIN, 'admin', 0)
    ev_id = uid(ERASE_VICTIM)
    pv_id = uid(ERASE_PLAIN_VICTIM)
    erase_path = '/admin/user/%s/erase' % ev_id
    erase_stepup = '/settings/security/stepup?next=' + urllib.parse.quote('/admin/users', safe='')

    set_stepup('1')
    try:
        time.sleep(2)
        status, loc, _ = get_noredirect(probe_admin, erase_path)
        check('opening erase confirmation without recent auth goes to step-up',
              status == 302 and loc.startswith(erase_stepup), loc)
        _, _, page = get(probe_admin, '/admin/users')
        status, loc, _ = post_noredirect(probe_admin, erase_path,
                                         {'csrf': csrf(page), 'username': ERASE_VICTIM})
        check('submitting erase without recent auth goes to step-up',
              status == 302 and loc.startswith(erase_stepup), loc)
        check('a refused erase leaves the member', uid(ERASE_VICTIM) == ev_id)

        reset_step_for(ADMIN_PROBE)
        status, loc, _ = step_up(probe_admin, {'code': totp(secret)}, '/admin/users')
        check('the admin steps up for the erasure',
              status == 302 and loc.endswith('/admin/users'), loc)
        status, _, page = get(probe_admin, erase_path)
        check('the erase confirmation opens after step-up', status == 200, status)
        url, _ = post(probe_admin, erase_path,
                      {'csrf': csrf(page), 'username': ERASE_VICTIM})
        check('the erasure completes after step-up',
              url.endswith('/admin/users') and uid(ERASE_VICTIM) == '0', url)

        status, _, page = get(plain_admin, '/admin/user/%s/erase' % pv_id)
        check('an unenrolled admin opens the erase confirmation without step-up',
              status == 200 and input_attrs(page, 'username') is not None, status)
        url, _ = post(plain_admin, '/admin/user/%s/erase' % pv_id,
                      {'csrf': csrf(page), 'username': ERASE_PLAIN_VICTIM})
        check('an unenrolled admin can erase without step-up',
              url.endswith('/admin/users') and uid(ERASE_PLAIN_VICTIM) == '0', url)
    finally:
        restore_stepup()

    # --- super-tier role and plugin management require step-up (issue #303) --
    set_policy('off')
    make_user(GRANT_TARGET)
    make_user(SUPER_TARGET, 'admin', 0)
    grant_id = uid(GRANT_TARGET)
    super_id = uid(SUPER_TARGET)
    plug303 = 'zz303-stepup-%d' % os.getpid()
    pdir303 = os.path.join(ROOT, 'plugins', plug303)
    os.makedirs(pdir303)
    with open(os.path.join(pdir303, 'plugin.json'), 'w') as f:
        f.write('{"id":"%s","name":"%s","version":"0","description":"stepup probe","author":"test"}'
                % (plug303, plug303))
    with open(os.path.join(pdir303, 'bootstrap.php'), 'w') as f:
        f.write('<?php\ndeclare(strict_types=1);\n')
    catalog_row = sql(
        "SELECT COUNT(*) FROM settings WHERE `key`='plugin_catalogs'")
    catalog_prev = sql(
        "SELECT `value` FROM settings WHERE `key`='plugin_catalogs'")
    _, _, admin_page = get(probe_admin, '/admin/users')
    admin_csrf = csrf(admin_page)
    users_stepup = ('/settings/security/stepup?next='
                    + urllib.parse.quote('/admin/users', safe=''))
    plugins_stepup = ('/settings/security/stepup?next='
                      + urllib.parse.quote('/admin/plugins', safe=''))

    set_stepup('1')
    try:
        time.sleep(2)
        # Every other super-tier POST that changes board state (#343).
        def state():
            return sql("SELECT CONCAT_WS('|', (SELECT COUNT(*) FROM theme_overrides),"
                       " (SELECT GROUP_CONCAT(`value` ORDER BY `key`) FROM settings"
                       "  WHERE `key` IN ('board_name','captcha_provider','theme_light')))")
        before = state()
        for path, back, fields in (
                ('/admin/theme/save', '/admin/theme', {}),
                ('/admin/theme/reset/classic', '/admin/theme', {}),
                ('/admin/theme/reset-all', '/admin/theme', {}),
                ('/admin/features', '/admin/features', {}),
                ('/admin/settings', '/admin/settings', {'board_name': 'zz343'}),
                ('/admin/settings', '/admin/spam', {'return': 'spam', 'captcha_provider': 'zz343'}),
                ('/admin/import/test', '/admin/import', {'source': 'phpbb'}),
                ('/admin/import/run', '/admin/import', {'t': 'zz343'}),
                ('/admin/migrate', '/admin/maintenance', {}),
                ('/admin/repair-html', '/admin/maintenance', {})):
            status, loc, _ = post_noredirect(
                probe_admin, path, dict(fields, csrf=admin_csrf))
            check('%s (%s) without recent auth goes to step-up' % (path, back),
                  status == 302 and loc == '/settings/security/stepup?next='
                  + urllib.parse.quote(back, safe=''), loc)
        check('the refused admin posts change nothing', state() == before)

        status, loc, _ = post_noredirect(
            probe_admin, '/admin/user/%s/group' % grant_id,
            {'csrf': admin_csrf, 'group': 'admin'})
        check('changing a member group without recent auth goes to step-up',
              status == 302 and loc == users_stepup, loc)
        check('the refused group change leaves the member a member',
              sql("SELECT user_group FROM users WHERE id=%s" % grant_id) == 'member')

        status, loc, _ = post_noredirect(
            probe_admin, '/admin/user/%s/super' % super_id,
            {'csrf': admin_csrf})
        check('granting super without recent auth goes to step-up',
              status == 302 and loc == users_stepup, loc)
        check('the refused super grant leaves the admin non-super',
              sql("SELECT is_super FROM users WHERE id=%s" % super_id) == '0')

        sql("DELETE FROM plugins WHERE name='%s'" % plug303)
        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugin/' + plug303, {'csrf': admin_csrf})
        check('enabling a plugin without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        check('the refused enable leaves the plugin off',
              sql("SELECT COUNT(*) FROM plugins WHERE name='%s'" % plug303) == '0')

        sql("INSERT INTO plugins (name, enabled) VALUES ('%s', 1)" % plug303)
        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugin/' + plug303, {'csrf': admin_csrf})
        check('disabling a plugin without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        check('the refused disable leaves the plugin on',
              sql("SELECT enabled FROM plugins WHERE name='%s'" % plug303) == '1')

        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugin/%s/uninstall' % plug303,
            {'csrf': admin_csrf})
        check('uninstalling a plugin without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        check('the refused uninstall leaves the plugin row and files',
              sql("SELECT COUNT(*) FROM plugins WHERE name='%s'" % plug303) == '1'
              and os.path.isdir(pdir303))

        boundary = 'zz303' + os.urandom(8).hex()
        body = ('--%s\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n%s\r\n'
                '--%s--\r\n' % (boundary, admin_csrf, boundary)).encode()
        sub = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar_of(probe_admin)), NoRedirect())
        try:
            r = sub.open(urllib.request.Request(
                base + '/admin/plugins/upload', data=body,
                headers={'Content-Type': 'multipart/form-data; boundary=' + boundary}))
            status, loc = r.status, r.url
        except urllib.error.HTTPError as e:
            status, loc = e.code, e.headers.get('Location', '')
        check('uploading a plugin without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)

        sql("DELETE FROM settings WHERE `key`='plugin_catalogs'")
        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugins/catalog',
            {'csrf': admin_csrf, 'url': 'https://example.invalid/zz303.json'})
        check('adding a catalog without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        check('the refused catalog add stores nothing',
              sql("SELECT COUNT(*) FROM settings WHERE `key`='plugin_catalogs'") == '0')

        sql("INSERT INTO settings (`key`, `value`) VALUES"
            " ('plugin_catalogs', 'https://example.invalid/zz303-existing.json')"
            " ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)")
        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugins/catalog/remove',
            {'csrf': admin_csrf, 'url': 'https://example.invalid/zz303-existing.json'})
        check('removing a catalog without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        check('the refused catalog remove keeps the catalog',
              sql("SELECT COUNT(*) FROM settings WHERE `key`='plugin_catalogs'"
                  " AND `value` LIKE '%%zz303-existing%%'") == '1')

        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugins/catalog/install',
            {'csrf': admin_csrf, 'url': 'https://example.invalid/zz303.json',
             'id': 'zz303-none'})
        check('installing from a catalog without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugins/catalog/update',
            {'csrf': admin_csrf, 'url': 'https://example.invalid/zz303.json',
             'id': 'zz303-none'})
        check('updating from a catalog without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
        status, loc, _ = post_noredirect(
            probe_admin, '/admin/plugins/catalog/refresh', {'csrf': admin_csrf})
        check('refreshing catalogs without recent auth goes to step-up',
              status == 302 and loc == plugins_stepup, loc)
    finally:
        restore_stepup()
        sql("DELETE FROM plugins WHERE name='%s'" % plug303)
        shutil.rmtree(pdir303, ignore_errors=True)
        if catalog_row == '0':
            sql("DELETE FROM settings WHERE `key`='plugin_catalogs'")
        else:
            sql("INSERT INTO settings (`key`, `value`) VALUES ('plugin_catalogs', '%s')"
                " ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)"
                % catalog_prev.replace("\\", "\\\\").replace("'", "\\'"))

    # --- an MFA reset evicts the target's live sessions ---------------------
    set_policy('off')
    epoch_op = make_user(EPOCH_PROBE, 'admin')
    secret_e, _ = enroll(epoch_op)
    confirm(epoch_op, totp(secret_e))
    logout(epoch_op)
    live = gate_session()
    _, loc, _ = login_gate(live, EPOCH_PROBE, PASS, '/alerts')
    reset_step_for(EPOCH_PROBE)
    _, loc, _ = challenge_post(live, {'code': totp(secret_e, offset=1)})
    check('the reset target signs in with its factor', loc.endswith('/alerts'), loc)
    _, _, home = get(live, '/')
    check('the reset target has a live factor-proven session', 'Log out' in home)
    epoch_id = uid(EPOCH_PROBE)

    reset_step_for(ADMIN_PROBE)
    status, loc, _ = step_up(probe_admin, {'code': totp(secret)}, '/admin/users')
    check('the reset actor steps up again', loc.endswith('/admin/users'), loc)
    status, loc, _ = mfa_reset(probe_admin, epoch_id)
    check('the session-eviction reset lands',
          status == 302 and loc.endswith('/admin/users'), loc)
    _, _, home = get(live, '/')
    check('the reset evicts the target live session',
          'Log out' not in home and 'log in again' in home.lower(), home[:160])
    status, loc, _ = get_noredirect(live, '/settings/security')
    check('the evicted session cannot reach the enrollment page',
          status == 302 and '/login' in loc, loc)
    set_policy('admins')
    _, url, page = sign_in(EPOCH_PROBE)
    check('the reset target is unenrolled and forced to enroll under policy',
          url.endswith('/settings/security') and 'Add authenticator app' in page, url)
    set_policy('off')

    # --- a password reset leaves MFA intact (ADR-0001) ----------------------
    pw_op = make_user(PW_RESET_PROBE)
    secret_pw, _ = enroll(pw_op)
    confirm(pw_op, totp(secret_pw))
    pw_id = uid(PW_RESET_PROBE)
    creds_before = sql("SELECT id, factor_type, secret_ciphertext FROM mfa_credentials"
                       " WHERE user_id=%s ORDER BY id" % pw_id)
    codes_before = sql("SELECT code_hash FROM mfa_recovery_codes"
                       " WHERE user_id=%s ORDER BY id" % pw_id)
    token = os.urandom(32).hex()
    sql("INSERT INTO password_resets (user_id, token_hash, expires_at, created_at)"
        " VALUES (%s, SHA2('%s',256), DATE_ADD(NOW(), INTERVAL 1 HOUR), NOW())"
        % (pw_id, token))
    reset_op = session()
    _, _, page = get(reset_op, '/reset-password?token=' + token)
    check('the reset form opens for a live token', 'Set new password' in page)
    _, page = post(reset_op, '/reset-password',
                   {'csrf': csrf(page), 'token': token,
                    'password': NEW_PASS, 'password2': NEW_PASS})
    check('the password reset completes', 'Password set' in page, page[:160])
    check('a password reset leaves the credential rows unchanged',
          sql("SELECT id, factor_type, secret_ciphertext FROM mfa_credentials"
              " WHERE user_id=%s ORDER BY id" % pw_id) == creds_before)
    check('a password reset leaves the recovery codes unchanged',
          sql("SELECT code_hash FROM mfa_recovery_codes"
              " WHERE user_id=%s ORDER BY id" % pw_id) == codes_before)
    pw_gate = gate_session()
    _, loc, _ = login_gate(pw_gate, PW_RESET_PROBE, NEW_PASS)
    check('after a password reset the new password still lands on the challenge',
          loc.endswith('/login/mfa'), loc)
    _, _, home = get(pw_gate, '/')
    check('after a password reset the new password alone issues no session',
          'Log out' not in home)

    # --- passkeys, phase two (ticket #57) ----------------------------------
    set_policy('off')
    set_board_url(base)
    split = urllib.parse.urlsplit(base)
    origin = '%s://%s' % (split.scheme, split.netloc)
    rp_id = split.hostname or 'localhost'

    # --- session state never outlives the account on a shared browser ------
    shared = make_user(SHARED_PROBE)
    secret_sh, _ = enroll(shared)
    confirm(shared, totp(secret_sh))
    status, loc, _ = step_up(shared, {'code': totp(secret_sh, offset=1)})
    check('the shared-browser probe steps up', loc.endswith('/settings/security'), loc)
    secret_half, page = enroll(shared, 'Pending app')
    check('A starts a half-finished enrollment',
          bool(secret_half) and secret_half in page)
    _, _, pkpage = get(shared, '/settings/security/passkey/new')
    shared_opts = passkey_options(pkpage)
    check('A starts a passkey registration', shared_opts is not None)
    shared_challenge = shared_opts['publicKey']['challenge'] if shared_opts else ''
    # Regenerate last and do not load the security page: the new codes must
    # still be sitting in A's session when A signs out.
    _, _, sec = get(shared, '/settings/security')
    status, loc, _ = post_noredirect(shared, '/settings/security/regenerate',
                                     {'csrf': csrf(sec)})
    check('A regenerates recovery codes',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('A has a fresh code set to leak', count_for(SHARED_PROBE,
                                                      'mfa_recovery_codes') == '10')
    logout(shared)

    _, _, html = get(shared, '/login')
    post(shared, '/login', {'csrf': csrf(html), 'login': MEMBER_PROBE, 'password': PASS})
    _, _, page = get(shared, '/settings/security')
    check("a previous account's recovery codes never render for the next account",
          'recovery-codes' not in page and 'Save these recovery codes' not in page,
          page[:160])
    status, loc, page = get_noredirect(shared, '/settings/security/enroll')
    check("a previous account's half-finished enrollment cannot be resumed",
          loc.endswith('/settings/security') and secret_half not in page, loc)

    auth_b = SoftwareAuthenticator(rp_id, origin)
    AUTHENTICATORS.append(auth_b)
    _, _, bsec = get(shared, '/settings/security')
    payload = auth_b.registration(shared_challenge)
    status, _, page = post_noredirect(shared, '/settings/security/passkey/new',
                                      {'csrf': csrf(bsec), 'label': 'Leftover',
                                       'passkey': json.dumps(payload)})
    check('a passkey challenge left by the previous account is refused',
          status == 200 and PASSKEY_ERROR in page, page[-160:])
    check('the left-behind challenge stores no passkey',
          passkey_rows(MEMBER_PROBE) == [])
    logout(shared)

    pk_user = session()
    _, _, html = get(pk_user, '/register')
    post(pk_user, '/register', {'csrf': csrf(html), 'username': PASSKEY_PROBE,
                                'email': PASSKEY_PROBE + '@example.test', 'password': PASS})
    auth = SoftwareAuthenticator(rp_id, origin)
    AUTHENTICATORS.append(auth)

    # The passkey payload is a secret field: a stale token must not echo it.
    _, _, page = get(pk_user, '/settings/security/passkey/new')
    refused = pk_user.open(urllib.request.Request(
        base + '/settings/security/passkey/new',
        data=urllib.parse.urlencode({'csrf': 'stale', 'label': 'Sneaky',
                                     'passkey': 'PASSKEY_SECRET_SENTINEL'}).encode())).read().decode()
    check('a stale token refuses the passkey form', 'session expired' in refused.lower())
    check('a stale token does not echo the passkey payload',
          'PASSKEY_SECRET_SENTINEL' not in refused)

    # Discoverable passkeys (ticket #251): the options demand a resident key.
    _, _, addpage = get(pk_user, '/settings/security/passkey/new')
    pk_opts = (passkey_options(addpage) or {}).get('publicKey', {})
    sel = pk_opts.get('authenticatorSelection', {})
    check('registration requires a resident key',
          sel.get('residentKey') == 'required' and sel.get('requireResidentKey') is True
          and sel.get('userVerification') == 'required', sel)
    check('registration asks the browser to report credProps',
          pk_opts.get('extensions', {}).get('credProps') is True, pk_opts.get('extensions'))
    check('the add-passkey page explains the resident-key requirement',
          'resident' in addpage.lower() and 'cannot be registered' in addpage, addpage[-400:])
    # Refused registrations first: with no credential yet, adding needs no
    # step-up, so each attempt can reach the verifier.
    def registration_refused(label, build):
        status, _, page = register_passkey(pk_user, auth, 'Rejected', build)
        check(label, status == 200 and PASSKEY_ERROR in page, page[-160:])
        check(label + ' stores nothing', passkey_rows(PASSKEY_PROBE) == [])

    registration_refused('a registration challenge mismatch is refused',
                         lambda c: auth.registration(b64u(os.urandom(32))))
    registration_refused('a registration origin mismatch is refused',
                         lambda c: auth.registration(c, origin='https://evil.example'))
    registration_refused('a registration RP ID mismatch is refused',
                         lambda c: auth.registration(c, rp_id='evil.example'))
    registration_refused('a truncated CBOR attestation is refused',
                         lambda c: dict(auth.registration(c), attestationObject=b64u(
                             unb64u(auth.registration(c)['attestationObject'])[:-3])))
    registration_refused('a CBOR attestation with trailing bytes is refused',
                         lambda c: dict(auth.registration(c), attestationObject=b64u(
                             unb64u(auth.registration(c)['attestationObject']) + b'\x00')))
    registration_refused('a registration with the wrong clientData type is refused',
                         lambda c: auth.registration(c, typ='webauthn.get'))
    registration_refused('an unsupported COSE algorithm is refused',
                         lambda c: auth.registration(c, alg=-8))

    status, loc, page = register_passkey(pk_user, auth, 'Test passkey')
    check('a valid registration returns to the security page',
          status == 302 and loc.endswith('/settings/security'), loc)
    rows = passkey_rows(PASSKEY_PROBE)
    check('the passkey is stored with its credential id and a zero counter',
          len(rows) == 1 and rows[0][1] == b64u(auth.cred_id) and rows[0][2] == '0', rows)
    check('the passkey stores a public key (not a secret)',
          len(rows) == 1 and len(rows[0][3]) > 40, rows)
    check('a first passkey enrollment mints ten recovery codes',
          count_for(PASSKEY_PROBE, 'mfa_recovery_codes') == '10')
    _, _, page = get(pk_user, '/settings/security')
    m = re.search(r'id="recovery-codes"[^>]*>(.*?)</textarea>', page, re.S)
    pk_codes = m.group(1).strip().split() if m else []
    check('the passkey recovery codes are shown once', len(pk_codes) == 10,
          len(pk_codes))
    pk_hashes = set(sql('SELECT code_hash FROM mfa_recovery_codes'
                        ' WHERE user_id=%s' % uid(PASSKEY_PROBE)).splitlines())
    check('the passkey recovery codes are stored as SHA-256 hashes',
          pk_hashes == {hashlib.sha256(normalize(c).encode()).hexdigest()
                        for c in pk_codes})
    check('no passkey recovery code is stored in plaintext',
          not any(c in sql('SELECT code_hash, IFNULL(used_at, "")'
                           ' FROM mfa_recovery_codes WHERE user_id=%s'
                           % uid(PASSKEY_PROBE)) for c in pk_codes))
    _, _, page = get(pk_user, '/settings/security')
    if 'recovery-codes' in page:
        post(pk_user, '/settings/security/codes/dismiss', {'csrf': csrf(page)})
        _, _, page = get(pk_user, '/settings/security')
    check('the passkey recovery codes are gone once dismissed',
          'recovery-codes' not in page)
    check('the passkey is listed on the security page', 'Test passkey' in page)

    # Discoverable passkeys (ticket #251, spec #250).
    check('a passkey reported discoverable is stored with the flag set',
          passkey_flags(PASSKEY_PROBE) == ['1'], passkey_flags(PASSKEY_PROBE))
    check('the security page says which passkeys can sign you in',
          'Can sign you in' in page and 'Not used to sign in yet' not in page)
    check('the migration leaves existing passkeys non-discoverable by default',
          sql("SELECT COLUMN_DEFAULT FROM information_schema.COLUMNS"
              " WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='mfa_credentials'"
              " AND COLUMN_NAME='discoverable'") == '0')
    # Model a pre-migration row: the flag unset. It must keep working as a
    # second factor (the sign-in probes below) and be labelled as such.
    sql("UPDATE mfa_credentials SET discoverable=0 WHERE user_id=%s" % uid(PASSKEY_PROBE))
    _, _, page = get(pk_user, '/settings/security')
    check('a passkey without the flag is shown as not used to sign in yet',
          'Not used to sign in yet' in page and 'Can sign you in' not in page)

    # A code minted by the passkey path must sign in, not just be stored.
    pk_gate = gate_session()
    login_gate(pk_gate, PASSKEY_PROBE, PASS)
    _, loc, page = challenge_post(pk_gate, {'recovery': pk_codes[0]})
    check('a passkey-minted recovery code signs in', loc.endswith('/alerts'), loc)

    # A missing app key refuses passkey enrollment as well as TOTP (spec #49).
    cfg_path = BOARD_CONFIG
    with open(cfg_path) as fh:
        cfg_orig = fh.read()
    try:
        with open(cfg_path, 'w') as fh:
            fh.write(re.sub(r"'app_key' => '[^']*'", "'app_key' => ''", cfg_orig))
        time.sleep(0.1)  # flush the write; the test board disables opcache
        status, loc, _ = get_noredirect(pk_user, '/settings/security/passkey/new')
        check('passkey enrollment is refused without an app key',
              status == 302 and loc.endswith('/settings/security'), loc)
        _, _, sec = get(pk_user, '/settings/security')
        check('the passkey refusal stays neutral about board setup',
              NEUTRAL_MFA in sec and 'app_key' not in sec and 'config.php' not in sec)
        status, loc, _ = register_passkey(pk_user, auth, 'Keyless')
        check('a passkey registration without an app key is refused',
              status == 302 and loc.endswith('/settings/security'), loc)
        check('the keyless registration stores nothing',
              len(passkey_rows(PASSKEY_PROBE)) == 1)
    finally:
        with open(cfg_path, 'w') as fh:
            fh.write(cfg_orig)
        time.sleep(0.1)

    # A passkey-only account goes through the same gate, passkey first.
    logout(pk_user)
    gate = gate_session()
    _, loc, _ = login_gate(gate, PASSKEY_PROBE, PASS, '/alerts')
    check('a passkey-only account still lands on the challenge',
          loc.endswith('/login/mfa'), loc)
    _, _, page = challenge_get(gate)
    check('the challenge offers the passkey first',
          passkey_options(page) is not None
          and page.find('Use passkey') < page.find('name="code"'), page[:120])
    auth.count = 1
    status, loc, _ = signin_passkey(gate, auth)
    check('a valid passkey assertion signs in and follows next',
          status == 302 and loc.endswith('/alerts'), loc)
    check('the passkey use advances the stored counter',
          passkey_rows(PASSKEY_PROBE)[0][2] == '1')
    check('the passkey use records last-used',
          sql("SELECT COUNT(*) FROM mfa_credentials WHERE user_id=%s"
              " AND factor_type='passkey' AND last_used_at IS NOT NULL"
              % uid(PASSKEY_PROBE)) == '1')

    # Passkey sign-in is a recent proof, so TOTP can be added as a fallback.
    followed = follow(gate)
    secret_pk, _ = enroll(followed)
    confirm(followed, totp(secret_pk))
    check('a passkey sign-in counts as recent for adding TOTP',
          count_for(PASSKEY_PROBE, 'mfa_credentials') == '2')

    status, _, page = register_passkey(gate, auth, 'Duplicate')
    check('a duplicate credential id is refused', status == 200 and PASSKEY_ERROR in page,
          page[-160:])
    check('the duplicate stores nothing', len(passkey_rows(PASSKEY_PROBE)) == 1)

    # Replay: a challenge is single-use even when the first proof succeeded.
    _, _, page = get(gate, '/settings/security/stepup?next=/settings/security')
    opts = passkey_options(page)
    check('step-up offers the passkey to a passkey holder', opts is not None)
    auth.count = 2
    payload = auth.assertion(opts['publicKey']['challenge'] if opts else '')
    status, loc, _ = post_noredirect(gate, '/settings/security/stepup',
                                     {'csrf': csrf(page), 'next': '/settings/security',
                                      'passkey': json.dumps(payload)})
    check('a passkey can complete step-up',
          status == 302 and loc.endswith('/settings/security'), loc)
    status, _, page = post_noredirect(gate, '/settings/security/stepup',
                                      {'csrf': csrf(page), 'next': '/settings/security',
                                       'passkey': json.dumps(payload)})
    check('a replayed assertion is refused', status == 200 and 'did not match' in page,
          page[-160:])
    check('a replay does not advance the stored counter',
          passkey_rows(PASSKEY_PROBE)[0][2] == '2')
    clear_mfa_attempts(PASSKEY_PROBE)
    logout(gate)

    # Refused assertions at the sign-in gate. Each gets a fresh pending
    # session and challenge; the throttle is cleared between probes.
    def signin_refused(label, build):
        op = gate_session()
        _, _, _ = login_gate(op, PASSKEY_PROBE, PASS, '/alerts')
        status, _, page = signin_passkey(op, auth, build)
        check(label, status == 200 and GENERIC in page and 'Log out' not in page,
              page[-160:])
        clear_mfa_attempts(PASSKEY_PROBE)

    signin_refused('a clientData challenge mismatch is refused',
                   lambda c: auth.assertion(b64u(os.urandom(32))))
    signin_refused('a clientData origin mismatch is refused',
                   lambda c: auth.assertion(c, origin='https://evil.example'))
    signin_refused('an RP ID mismatch is refused',
                   lambda c: auth.assertion(c, rp_id='evil.example'))
    signin_refused('a bad signature is refused',
                   lambda c: auth.assertion(c, corrupt=True))
    signin_refused('a wrong clientData type is refused',
                   lambda c: auth.assertion(c, typ='webauthn.create'))
    signin_refused('a signature counter rollback is refused',
                   lambda c: auth.assertion(c, sign_count=0))

    # Fails closed on an insecure board URL: no passkey option, TOTP works.
    set_board_url('http://passkeys.invalid')
    op = gate_session()
    _, _, _ = login_gate(op, PASSKEY_PROBE, PASS, '/alerts')
    _, _, page = challenge_get(op)
    check('the passkey option is hidden when the board URL is not secure',
          passkey_options(page) is None and 'Use passkey' not in page)
    reset_step_for(PASSKEY_PROBE)
    _, loc, _ = challenge_post(op, {'code': totp(secret_pk, offset=1)})
    check('TOTP still signs in when passkeys are unavailable', loc.endswith('/alerts'), loc)
    _, _, page = get(op, '/settings/security')
    check('the security page explains why passkeys are unavailable',
          'HTTPS or localhost' in page)
    set_board_url(base)  # back to a secure-context URL for the rest of the run

    # Removing a passkey is a protected change.
    set_stepup('1')
    try:
        time.sleep(2)
        _, _, page = get(op, '/settings/security')
        passkey_id = passkey_rows(PASSKEY_PROBE)[0][0]
        status, loc, _ = post_noredirect(op, '/settings/security/remove',
                                         {'csrf': csrf(page), 'credential': passkey_id})
        check('removing a passkey without recent auth goes to step-up',
              status == 302 and '/settings/security/stepup' in loc, loc)
        check('the refused removal keeps the passkey',
              len(passkey_rows(PASSKEY_PROBE)) == 1)
    finally:
        restore_stepup()

    auth.count = 3
    status, loc, _ = step_up_passkey(op, auth)
    check('a passkey completes the step-up for its own removal',
          status == 302 and loc.endswith('/settings/security'), loc)
    _, _, page = get(op, '/settings/security')
    status, loc, _ = post_noredirect(op, '/settings/security/remove',
                                     {'csrf': csrf(page), 'credential': passkey_id})
    check('passkey removal succeeds after step-up',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('the removed passkey row is gone', passkey_rows(PASSKEY_PROBE) == [])

    logout(op)
    op = gate_session()
    _, loc, _ = login_gate(op, PASSKEY_PROBE, PASS, '/alerts')
    _, _, page = challenge_get(op)
    check('no passkey is offered once it is removed', passkey_options(page) is None)
    reset_step_for(PASSKEY_PROBE)
    _, loc, _ = challenge_post(op, {'code': totp(secret_pk, offset=1)})
    check('TOTP still signs in after the passkey is removed',
          loc.endswith('/alerts'), loc)
    logout(op)

    # A passkey counts as enrollment for staff policy, and a passkey-only
    # account needs a recent proof to remove it.
    set_policy('admins')
    only = make_user(PASSKEY_ONLY, 'admin', 1)
    status, loc, _ = get_noredirect(only, '/admin')
    check('an unenrolled admin without a factor is sent to enrollment',
          status == 302 and loc.endswith('/settings/security'), loc)
    auth_only = SoftwareAuthenticator(rp_id, origin, discoverable=False)
    AUTHENTICATORS.append(auth_only)
    status, loc, _ = register_passkey(only, auth_only, 'Admin passkey')
    check('a passkey can be added without a prior factor or step-up',
          status == 302 and loc.endswith('/settings/security')
          and len(passkey_rows(PASSKEY_ONLY)) == 1, loc)
    check('a passkey reported non-discoverable is stored with the flag unset',
          passkey_flags(PASSKEY_ONLY) == ['0'], passkey_flags(PASSKEY_ONLY))
    status, _, dash = get_noredirect(only, '/admin')
    check('a passkey counts as enrollment for the staff policy',
          status == 200 and 'Dashboard' in dash, status)
    set_policy('off')
    only_id = passkey_rows(PASSKEY_ONLY)[0][0]
    _, _, page = get(only, '/settings/security')
    status, loc, _ = post_noredirect(only, '/settings/security/remove',
                                     {'csrf': csrf(page), 'credential': only_id})
    check('removing a passkey-only credential requires recent auth',
          status == 302 and '/settings/security/stepup' in loc, loc)
    check('the refused removal keeps the passkey-only credential',
          len(passkey_rows(PASSKEY_ONLY)) == 1)
    auth_only.count = 1
    status, loc, _ = step_up_passkey(only, auth_only)
    check('a passkey-only member can step up with the passkey',
          status == 302 and loc.endswith('/settings/security'), loc)
    _, _, page = get(only, '/settings/security')
    status, loc, _ = post_noredirect(only, '/settings/security/remove',
                                     {'csrf': csrf(page), 'credential': only_id})
    check('the passkey-only credential is removed after step-up',
          status == 302 and passkey_rows(PASSKEY_ONLY) == [], loc)

    # --- passkey sign-in, no password (ticket #252, spec #250) ---------------
    set_policy('off')
    set_board_url(base)
    pl = make_user(PWLESS)
    auth_pl = SoftwareAuthenticator(rp_id, origin)
    AUTHENTICATORS.append(auth_pl)
    status, loc, _ = register_passkey(pl, auth_pl, 'Sign-in passkey')
    check('the sign-in probe registers a discoverable passkey',
          status == 302 and passkey_flags(PWLESS) == ['1'], passkey_flags(PWLESS))
    logout(pl)

    guest = session()
    _, page = get(guest, '/login')[1:]
    check('the login page offers a passkey button on a secure board URL',
          # The id is the hook the page's JS binds to; without it the button
          # renders but does nothing, so it is the property under test.
          'Sign in with a passkey' in page and 'id="passkey-btn"' in page)
    check('the password form is still on the login page',
          'name="login"' in page and 'name="password"' in page)
    status, opts = passkeyless_options(guest)
    pk = (opts or {}).get('publicKey', {})
    check('the challenge route returns options with an empty allow-list',
          status == 200 and pk.get('allowCredentials') == [] and bool(pk.get('challenge'))
          and pk.get('userVerification') == 'required' and pk.get('rpId') == rp_id, opts)

    for pol, group in (('off', 'member'), ('admins', 'admin'),
                       ('staff', 'mod'), ('everyone', 'member')):
        set_policy(pol)
        sql("UPDATE users SET user_group='%s' WHERE username='%s'" % (group, PWLESS))
        auth_pl.count += 1
        op = session()
        status, loc, _ = passkeyless_signin(op, auth_pl, next_path='/alerts')
        check('passkey-only sign-in succeeds under %s (%s) and follows next' % (pol, group),
              status == 302 and loc.endswith('/alerts'), loc)
        check('passkey-only sign-in under %s asks for no second factor or enrollment' % pol,
              '/login/mfa' not in loc and '/settings/security' not in loc, loc)
        status, loc2, home = get_noredirect(op, '/')
        check('the passkey session under %s is a real session' % pol,
              status == 200 and 'Log out' in home, loc2)
        check('the passkey session under %s is not sent to enrollment' % pol,
              'is required for' not in home, home[:80])
        status, loc2, _ = get_noredirect(op, '/settings/security/passkey/new')
        check('a passkey sign-in counts as a recent proof under %s' % pol,
              status == 200 and '/stepup' not in loc2, loc2)
        logout(op)
    check('the passkey sign-ins advanced the stored counter',
          passkey_rows(PWLESS)[0][2] == str(auth_pl.count), passkey_rows(PWLESS))
    check('successful passkey sign-ins leave the throttle clear', passkeyless_attempts() == '0')
    set_policy('off')
    sql("UPDATE users SET user_group='member' WHERE username='%s'" % PWLESS)

    # An administrator with only a passkey reaches the AdminCP under 'admins'.
    set_policy('admins')
    sql("UPDATE users SET user_group='admin' WHERE username='%s'" % PWLESS)
    auth_pl.count += 1
    op = session()
    passkeyless_signin(op, auth_pl)
    status, loc, dash = get_noredirect(op, '/admin')
    check('a passkey-only administrator under the admins policy reaches the AdminCP',
          status == 200 and 'Dashboard' in dash, loc)
    logout(op)
    set_policy('off')
    sql("UPDATE users SET user_group='member' WHERE username='%s'" % PWLESS)

    # Remember-me sets the same persistent cookie as the password path.
    auth_pl.count += 1
    op = session()
    passkeyless_signin(op, auth_pl, remember=True)
    names = [c.name for c in jar_of(op)]
    check('remember-me with a passkey sets the remember cookie', 'retrobb_remember' in names,
          names)
    check('remember-me with a passkey stores one token',
          sql("SELECT COUNT(*) FROM remember_tokens WHERE user_id=%s" % uid(PWLESS)) == '1')
    logout(op)
    auth_pl.count += 1
    op = session()
    passkeyless_signin(op, auth_pl)
    check('a passkey sign-in without the checkbox sets no remember cookie',
          'retrobb_remember' not in [c.name for c in jar_of(op)])
    logout(op)

    # A temporary ban refuses the passkey with the password path's message,
    # expiry timezone included (banexpirytest covers the other pages).
    sql("INSERT INTO bans (user_id, banned_by, reason, expires_at, created_at)"
        " VALUES (%s, 1, 'passkey ban probe', '2099-07-04 18:30:00', NOW())" % uid(PWLESS))
    try:
        auth_pl.count += 1
        op = session()
        status, _, body = passkeyless_signin(op, auth_pl)
        text = re.sub(r'<[^>]+>', '', body)
        check('a banned member\'s passkey is refused, naming the expiry and its timezone',
              status == 200 and 'This account is banned until Jul 4, 2099, 6:30 PM UTC.'
              ' Reason: passkey ban probe' in text, (status, text[-200:]))
        check('a banned member\'s passkey starts no session', 'Log out' not in get(op, '/')[2])
    finally:
        sql("DELETE FROM bans WHERE reason='passkey ban probe'")

    # Refusals: one generic failure each, never a session, always counted.
    def pl_refused(label, build=None, user_auth=None, mutate=None):
        clear_passkeyless_attempts()
        op = session()
        status, loc, body = passkeyless_signin(op, user_auth or auth_pl, build, mutate=mutate)
        _, _, home = get(op, '/')
        assert_signin_refused(label, status, body, home, (status, loc, body[-120:]))
        check(label + ' and counts against the throttle', passkeyless_attempts() == '1',
              passkeyless_attempts())
        clear_passkeyless_attempts()

    auth_pl.count += 1
    pl_refused('a wrong challenge is refused',
               lambda c: auth_pl.assertion(b64u(os.urandom(32))))
    pl_refused('a wrong origin is refused',
               lambda c: auth_pl.assertion(c, origin='https://evil.example'))
    pl_refused('a wrong RP ID is refused', lambda c: auth_pl.assertion(c, rp_id='evil.example'))
    pl_refused('a bad signature is refused', lambda c: auth_pl.assertion(c, corrupt=True))
    pl_refused('a wrong clientData type is refused',
               lambda c: auth_pl.assertion(c, typ='webauthn.create'))
    pl_refused('an assertion without user verification is refused',
               lambda c: auth_pl.assertion(c, flags=0x01))
    pl_refused('an assertion without user presence is refused',
               lambda c: auth_pl.assertion(c, flags=0x04))
    pl_refused('a counter regression is refused', lambda c: auth_pl.assertion(c, sign_count=0))
    pl_refused('an assertion with no user handle is refused',
               mutate=lambda p: {k: v for k, v in p.items() if k != 'userHandle'})
    # Literal handle format ("retrobb-user-<id>"): see WebAuthn::userHandle().
    pl_refused('an unknown user handle is refused',
               mutate=lambda p: dict(p, userHandle=b64u(b'retrobb-user-99999999')))
    pl_refused('a garbage user handle is refused',
               mutate=lambda p: dict(p, userHandle=b64u(b'someone-else')))
    pl_refused('an empty payload is refused', mutate=lambda p: {})

    # A replayed assertion: the challenge was spent by the first sign-in.
    clear_passkeyless_attempts()
    auth_pl.count += 1
    op = session()
    _, _, page = get(op, '/login')
    _, opts = passkeyless_options(op)
    payload = auth_pl.assertion(opts['publicKey']['challenge'])
    fields = {'csrf': csrf(page), 'next': '/alerts', 'passkey': json.dumps(payload)}
    status, loc, _ = post_noredirect(op, '/login/passkey', fields)
    check('the first use of an assertion signs in', status == 302 and loc.endswith('/alerts'), loc)
    logout(op)
    op2 = session()
    _, _, page2 = get(op2, '/login')
    passkeyless_options(op2)
    status, _, body = post_noredirect(op2, '/login/passkey',
                                      dict(fields, csrf=csrf(page2)))
    check('a replayed assertion is refused', status == 200 and 'Invalid login' in body)
    # No challenge at all (the options route was never called).
    op3 = session()
    _, _, page3 = get(op3, '/login')
    status, _, body = post_noredirect(op3, '/login/passkey',
                                      dict(fields, csrf=csrf(page3)))
    check('an assertion with no challenge in the session is refused',
          status == 200 and 'Invalid login' in body)
    clear_passkeyless_attempts()

    # A handle that names another member never signs in as them.
    other = make_user(PWLESS_OLD)
    auth_old = SoftwareAuthenticator(rp_id, origin, discoverable=False)
    AUTHENTICATORS.append(auth_old)
    register_passkey(other, auth_old, 'Old passkey')
    check('a passkey not reported discoverable is stored unflagged',
          passkey_flags(PWLESS_OLD) == ['0'])
    logout(other)
    # Literal on purpose: the handle format is a wire contract with every
    # passkey already registered, so the test must not follow WebAuthn::userHandle().
    auth_old.user_handle = b64u(('retrobb-user-%s' % uid(PWLESS_OLD)).encode())
    pl_refused('a non-discoverable passkey without a handle cannot sign in', user_auth=auth_old)
    pl_refused('an unflagged passkey with a bad signature is refused', user_auth=auth_old,
               build=lambda c: dict(auth_old.assertion(c, corrupt=True),
                                    userHandle=auth_old.user_handle))
    check('a refused sign-in leaves the passkey unflagged', passkey_flags(PWLESS_OLD) == ['0'])
    pl_refused('a discoverable passkey with another member\'s handle is refused',
               mutate=lambda p: dict(p, userHandle=auth_old.user_handle))
    # ...but the pre-existing passkey still works as a second factor.
    gate_old = gate_session()
    _, loc, _ = login_gate(gate_old, PWLESS_OLD, PASS, '/alerts')
    auth_old.count += 1
    status, loc, _ = signin_passkey(gate_old, auth_old)
    check('a second-factor-only passkey still works after the password',
          status == 302 and loc.endswith('/alerts'), loc)
    check('second-factor use alone does not flag a passkey for sign-in',
          passkey_flags(PWLESS_OLD) == ['0'])
    logout(gate_old)

    # A passkey that predates the flag, or whose password manager did not
    # report credProps.rk, is still offered by the picker. Answering an empty
    # allow-list with the member's handle proves it is discoverable.
    auth_old.count += 1
    op = session()
    status, loc, _ = passkeyless_signin(
        op, auth_old, mutate=lambda p: dict(p, userHandle=auth_old.user_handle))
    _, _, home = get(op, '/')
    check('an unflagged passkey the picker offers signs its member in',
          status == 302 and loc.endswith('/alerts') and 'Log out' in home, (status, loc))
    check('that sign-in records the passkey as discoverable',
          passkey_flags(PWLESS_OLD) == ['1'], passkey_flags(PWLESS_OLD))
    logout(op)
    clear_passkeyless_attempts()

    # After a failed passkey attempt the page's URL is /login/passkey. The
    # password form on it must still reach the password sign-in.
    op = session()
    _, _, body = passkeyless_signin(op, auth_pl, lambda c: auth_pl.assertion(c, corrupt=True),
                                    next_path='/alerts')
    status, loc, body = submit_password_form(op, body, '/login/passkey', PWLESS, PASS)
    check('the password form works after a failed passkey sign-in',
          status == 302 and loc.endswith('/login/mfa'), (status, loc))
    check('that password attempt is not counted as a passkey failure',
          passkeyless_attempts() == '1', passkeyless_attempts())
    auth_pl.count += 1
    status, loc, _ = signin_passkey(op, auth_pl)
    check('the page to return to survives the failed passkey attempt',
          status == 302 and loc.endswith('/alerts'), (status, loc))
    logout(op)
    clear_passkeyless_attempts()

    # A removed credential no longer signs in.
    auth_gone = SoftwareAuthenticator(rp_id, origin)
    AUTHENTICATORS.append(auth_gone)
    gate_pl = gate_session()
    login_gate(gate_pl, PWLESS, PASS, '/alerts')
    auth_pl.count += 1
    signin_passkey(gate_pl, auth_pl)
    status, loc, _ = register_passkey(gate_pl, auth_gone, 'Doomed passkey')
    check('a second discoverable passkey registers', status == 302, loc)
    sql("DELETE FROM mfa_credentials WHERE user_id=%s AND label='Doomed passkey'"
        % uid(PWLESS))
    pl_refused('a removed passkey cannot sign in', user_auth=auth_gone)

    # The password path is unchanged: a passkey holder still meets the challenge.
    gate_pw = gate_session()
    _, loc, _ = login_gate(gate_pw, PWLESS, PASS, '/alerts')
    check('the password form still routes a passkey holder to the challenge',
          loc.endswith('/login/mfa'), loc)

    # Insecure board URL: no button, no options, no sign-in.
    set_board_url('http://passkeys.invalid')
    guest = session()
    _, _, page = get(guest, '/login')
    check('the passkey button is absent on an insecure Board URL',
          'Sign in with a passkey' not in page and 'passkey-btn' not in page
          and 'name="password"' in page)
    status, _ = passkeyless_options(guest)
    check('the challenge route is unavailable on an insecure Board URL', status == 404, status)
    auth_pl.count += 1
    status, _, body = post_noredirect(guest, '/login/passkey',
                                      {'csrf': csrf(page), 'passkey': json.dumps(
                                          auth_pl.assertion(b64u(os.urandom(32))))})
    _, _, home = get(guest, '/')
    check('a passkey sign-in post is refused on an insecure Board URL',
          status == 200 and 'Log out' not in home, status)
    set_board_url(base)
    clear_passkeyless_attempts()
    logout(gate_pl)

    # === Passkey lifecycle (ticket #254, spec #250) ========================
    # Kept apart from the sign-in section above so parallel tickets merge cleanly.
    set_policy('off')
    set_board_url(base)

    def remember_cookie_facts(op):
        c = next((c for c in jar_of(op) if c.name == 'retrobb_remember'), None)
        sess = next((c for c in jar_of(op) if c.name == 'PHPSESSID'), None)
        if c is None:
            return None
        return {'format': bool(re.match(r'^[0-9a-f]{32}:[0-9a-f]{64}$', c.value)),
                'httponly': 'HttpOnly' in c._rest, 'samesite': c._rest.get('SameSite'),
                'path': c.path, 'secure': bool(c.secure),
                'days': round((c.expires - time.time()) / 86400) if c.expires else None,
                'session_persistent': bool(sess is not None and sess.expires is not None)}

    # Password path baseline: a plain member ticking remember-me.
    base_op = make_user(LIFE_PW)
    logout(base_op)
    base_op = session()
    _, _, page = get(base_op, '/login')
    post(base_op, '/login', {'csrf': csrf(page), 'login': LIFE_PW, 'password': PASS,
                             'remember': '1'})
    want = remember_cookie_facts(base_op)
    logout(base_op)

    life = make_user(LIFE)
    auth_life = SoftwareAuthenticator(rp_id, origin)
    AUTHENTICATORS.append(auth_life)
    register_passkey(life, auth_life, 'Lifecycle passkey')
    logout(life)

    auth_life.count += 1
    op = session()
    passkeyless_signin(op, auth_life, remember=True)
    got = remember_cookie_facts(op)
    check('remember-me via passkey sets the same cookie as the password path',
          got is not None and got == want, (got, want))
    check('remember-me via passkey cookie lasts 30 days', bool(got) and got['days'] == 30, got)
    logout(op)
    check('logout revokes the passkey remember token',
          sql("SELECT COUNT(*) FROM remember_tokens WHERE user_id=%s" % uid(LIFE)) == '0')
    auth_life.count += 1
    op = session()
    passkeyless_signin(op, auth_life)
    names = [c.name for c in jar_of(op)]
    check('passkey sign-in without remember-me sets no remember cookie, as on the password path',
          'retrobb_remember' not in names)
    sess = next((c for c in jar_of(op) if c.name == 'PHPSESSID'), None)
    check('passkey sign-in without remember-me keeps a browser-session cookie',
          sess is not None and sess.expires is None)
    check('passkey sign-in without remember-me writes no token row',
          sql("SELECT COUNT(*) FROM remember_tokens WHERE user_id=%s" % uid(LIFE)) == '0')

    # Step-up: a protected change right after passkey sign-in needs no challenge.
    logout(op)
    auth_life.count += 1
    op = session()
    passkeyless_signin(op, auth_life)
    _, _, prof = get(op, '/settings/profile')
    status, loc, body = post_noredirect(op, '/settings/profile',
                                        {'csrf': csrf(prof), 'form': 'password',
                                         'current': PASS, 'new': NEW_PASS, 'new2': NEW_PASS})
    check('a password change right after passkey sign-in needs no challenge',
          '/stepup' not in (loc or ''), (status, loc))
    status, loc, _ = post_noredirect(op, '/settings/security/enroll',
                                     {'csrf': csrf(get(op, '/settings/security')[2]),
                                      'label': 'Right after passkey'})
    check('adding a credential right after passkey sign-in needs no challenge',
          '/stepup' not in (loc or ''), (status, loc))
    logout(op)

    # Password reset leaves passkeys; the passkey still signs in (ADR 0001).
    before = passkey_rows(LIFE)
    token = os.urandom(32).hex()
    sql("INSERT INTO password_resets (user_id, token_hash, expires_at, created_at)"
        " VALUES (%s, SHA2('%s',256), DATE_ADD(NOW(), INTERVAL 1 HOUR), NOW())"
        % (uid(LIFE), token))
    rop = session()
    _, _, page = get(rop, '/reset-password?token=' + token)
    _, page = post(rop, '/reset-password', {'csrf': csrf(page), 'token': token,
                                            'password': PASS, 'password2': PASS})
    check('the passkey holder password reset completes', 'Password set' in page, page[:120])
    check('a password reset leaves the passkey rows alone',
          passkey_rows(LIFE) == before and len(before) == 1, passkey_rows(LIFE))
    auth_life.count += 1
    op = session()
    status, loc, _ = passkeyless_signin(op, auth_life)
    _, _, home = get(op, '/')
    check('after a password reset the passkey still signs in',
          status == 302 and 'Log out' in home, (status, loc))
    logout(op)

    # Removing the last factor must revoke remembered browsers (audit L-2): a
    # remember-me token issued at passkey sign-in becomes usable again once
    # every credential is gone, and the removed device must not resume.
    auth_life.count += 1
    op = session()
    passkeyless_signin(op, auth_life, remember=True)
    check('a remembered passkey browser has a token before the removal',
          sql("SELECT COUNT(*) FROM remember_tokens WHERE user_id=%s" % uid(LIFE)) == '1')
    life_cred = sql("SELECT id FROM mfa_credentials WHERE user_id=%s" % uid(LIFE))
    _, _, sec = get(op, '/settings/security')
    status, loc, _ = post_noredirect(op, '/settings/security/remove',
                                     {'csrf': csrf(sec), 'credential': life_cred})
    check('removing the last passkey succeeds while recent',
          status == 302 and loc.endswith('/settings/security'), loc)
    check('removing the last passkey leaves no credential',
          count_for(LIFE, 'mfa_credentials') == '0')
    check('removing the last factor revokes remember-me tokens',
          sql("SELECT COUNT(*) FROM remember_tokens WHERE user_id=%s" % uid(LIFE)) == '0')

    # AdminCP MFA reset removes passkeys with everything else.
    reset_user = make_user(LIFE_RESET)
    auth_rst = SoftwareAuthenticator(rp_id, origin)
    AUTHENTICATORS.append(auth_rst)
    register_passkey(reset_user, auth_rst, 'Doomed by reset')
    logout(reset_user)
    check('the reset target holds a discoverable passkey',
          passkey_flags(LIFE_RESET) == ['1'], passkey_flags(LIFE_RESET))
    reset_step_for(ADMIN_PROBE)
    step_up(probe_admin, {'code': totp(secret)}, '/admin/users')
    status, loc, _ = mfa_reset(probe_admin, uid(LIFE_RESET))
    check('the AdminCP MFA reset lands', status == 302 and loc.endswith('/admin/users'), loc)
    check('after an MFA reset the member\'s passkeys are gone',
          count_for(LIFE_RESET, 'mfa_credentials') == '0' and passkey_rows(LIFE_RESET) == [])
    auth_rst.count += 1
    clear_passkeyless_attempts()
    rop = session()
    status, _, body = passkeyless_signin(rop, auth_rst)
    _, _, home = get(rop, '/')
    assert_signin_refused('a passkey removed by the MFA reset can no longer sign in',
                          status, body, home)

    # --- passkey sign-in failure handling and throttle (ticket #253) ---------
    set_policy('off')
    clear_passkeyless_attempts()

    # Replayed assertion and a missing challenge each count once.
    auth_pl.count += 1
    op = session()
    _, _, page = get(op, '/login')
    _, opts = passkeyless_options(op)
    fields = {'csrf': csrf(page), 'next': '/alerts',
              'passkey': json.dumps(auth_pl.assertion(opts['publicKey']['challenge']))}
    status, loc, _ = post_noredirect(op, '/login/passkey', fields)
    check('the first use of an assertion signs in (throttle probe)',
          status == 302 and loc.endswith('/alerts'), loc)
    logout(op)
    check('a successful passkey sign-in leaves no throttle row', passkeyless_attempts() == '0')
    op2 = session()
    _, _, page2 = get(op2, '/login')
    passkeyless_options(op2)
    post_noredirect(op2, '/login/passkey', dict(fields, csrf=csrf(page2)))
    check('a replayed assertion counts against the throttle', passkeyless_attempts() == '1',
          passkeyless_attempts())
    op3 = session()
    _, _, page3 = get(op3, '/login')
    post_noredirect(op3, '/login/passkey', dict(fields, csrf=csrf(page3)))
    check('an assertion with no challenge counts against the throttle',
          passkeyless_attempts() == '2', passkeyless_attempts())
    clear_passkeyless_attempts()

    # A stale challenge (past its lifetime) is refused and counted.
    auth_pl.count += 1
    op = session()
    _, _, page = get(op, '/login')
    _, opts = passkeyless_options(op)
    payload = auth_pl.assertion(opts['publicKey']['challenge'])
    if age_signin_challenge(op):
        status, _, body = post_noredirect(op, '/login/passkey',
                                          {'csrf': csrf(page), 'passkey': json.dumps(payload)})
        _, _, home = get(op, '/')
        assert_signin_refused('a stale challenge is refused with the generic failure',
                              status, body, home)
        check('a stale challenge counts against the throttle',
              passkeyless_attempts() == '1', passkeyless_attempts())
    else:
        check('the stale-challenge probe could age the session file', False)
    clear_passkeyless_attempts()

    # No account-existence leak: a real member's failure looks like a stranger's.
    def failure_page(mutate=None, build=None, user_auth=None):
        op = session()
        return body_shape(passkeyless_signin(op, user_auth or auth_pl, build,
                                             mutate=mutate)[2])
    known = failure_page(build=lambda c: auth_pl.assertion(c, sign_count=0))
    unknown = failure_page(mutate=lambda p: dict(p, userHandle=b64u(b'retrobb-user-99999999')))
    nohandle = failure_page(mutate=lambda p: {k: v for k, v in p.items() if k != 'userHandle'})
    check('a failure for a real member is identical to one for an unknown handle',
          known == unknown and known == nohandle and 'Invalid login.' in known,
          len(known))
    clear_passkeyless_attempts()

    # The limit: ten failures block the eleventh attempt, even a valid one.
    for _ in range(10):
        op = session()
        passkeyless_signin(op, auth_pl, lambda c: auth_pl.assertion(b64u(os.urandom(32))))
    check('ten failed passkey attempts fill the throttle', passkeyless_attempts() == '10',
          passkeyless_attempts())
    auth_pl.count += 1
    op = session()
    status, loc, body = passkeyless_signin(op, auth_pl)
    _, _, home = get(op, '/')
    assert_signin_refused('a valid passkey is refused while the IP is throttled',
                          status, body, home, (status, loc))
    check('a blocked passkey attempt reads like a password failure (same message)',
          'Too many' not in body and 'locked' not in body.lower())
    check('a blocked passkey attempt does not extend the count', passkeyless_attempts() == '10',
          passkeyless_attempts())
    # Password sign-in has its own per-account key and is unaffected.
    gate_t = gate_session()
    _, loc, _ = login_gate(gate_t, PWLESS, PASS, '/alerts')
    check('the passkey throttle does not block the password form', loc.endswith('/login/mfa'), loc)
    # The block lifts after the window, like the password throttle.
    sql("UPDATE login_attempts SET last_at = NOW() - INTERVAL 20 MINUTE"
        " WHERE ip LIKE '%|passkey-signin'")
    auth_pl.count += 1
    op = session()
    status, loc, _ = passkeyless_signin(op, auth_pl)
    check('the passkey throttle lifts after the window',
          status == 302 and loc.endswith('/alerts'), (status, loc))
    check('a successful sign-in clears the passkey throttle', passkeyless_attempts() == '0')
    logout(op)
    clear_passkeyless_attempts()

    # --- AdminCP enrollment overview (ticket #80) --------------------------
    # Policy off keeps the staff guard out of mfa_credentials, so the
    # statement counter below measures the overview itself.
    set_policy('off')
    overview_admin = make_user(OVERVIEW_ADMIN, 'admin', 0)
    status, _, _ = get_noredirect(overview_admin, '/admin/security')
    check('a non-super administrator cannot load the security tab',
          status == 403, status)
    # A board past one page: an N+1 lookup would show up in the counter.
    bulk = ','.join("('%s_%03d','%s_%03d@example.test','x','member',NOW())"
                    % (OVERVIEW_PREFIX, i, OVERVIEW_PREFIX, i) for i in range(105))
    sql('INSERT INTO users (username,email,password_hash,user_group,created_at)'
        ' VALUES ' + bulk)

    reset_step_for(ADMIN_PROBE)
    status, loc, _ = step_up(probe_admin, {'code': totp(secret)}, '/admin/security')
    check('the overview actor steps up',
          status == 302 and loc.endswith('/admin/security'), loc)

    status, html = overview_get(probe_admin)
    counts = overview_counts(html)
    rows = overview_rows(html)
    by_id = {r['id']: r for r in rows}
    total = int(sql("SELECT COUNT(*) FROM users WHERE user_group<>'deleted'"))
    enrolled_total = int(sql('SELECT COUNT(*) FROM users u WHERE u.user_group<>\'deleted\' AND EXISTS'
                             ' (SELECT 1 FROM mfa_credentials c WHERE c.user_id=u.id)'))
    check('the security tab renders the enrollment overview',
          status == 200 and 'mfa-overview' in html, status)
    check('the overview counts every member', counts.get('all') == total,
          '%s != %s' % (counts.get('all'), total))
    check('the enrolled count matches the database',
          counts.get('enrolled') == enrolled_total,
          '%s != %s' % (counts.get('enrolled'), enrolled_total))
    check('the not-enrolled count matches the database',
          counts.get('not-enrolled') == total - enrolled_total,
          '%s != %s' % (counts.get('not-enrolled'), total - enrolled_total))
    check('required-but-missing is empty while the policy is off',
          counts.get('required-missing') == 0, counts.get('required-missing'))

    enrolled_id = int(uid(ADMIN_PROBE))
    member_id = int(uid(MEMBER_PROBE))
    target_id = int(uid(RESET_TARGET))
    check('the overview marks an enrolled member',
          by_id.get(enrolled_id, {}).get('enrolled') == 'yes',
          by_id.get(enrolled_id, {}).get('enrolled'))
    check('the overview marks an unenrolled member',
          by_id.get(member_id, {}).get('enrolled') == 'no',
          by_id.get(member_id, {}).get('enrolled'))
    check('the overview shows the member group',
          by_id.get(member_id, {}).get('group') == 'member')
    stored_last = sql('SELECT IFNULL(MAX(last_used_at), "") FROM mfa_credentials'
                      ' WHERE user_id=%d' % enrolled_id)
    last_cell = by_id.get(enrolled_id, {}).get('last_used') or ''
    check('the overview shows the stored last-used time',
          bool(stored_last) and stored_last not in last_cell
          and ('<time datetime=' in last_cell
               or re.fullmatch(r'(just now|\d+ (?:min|hr|days?) ago)', last_cell) is not None),
          '%s != %s' % (last_cell, stored_last))
    check('the overview shows no last-used time before enrollment',
          by_id.get(member_id, {}).get('last_used') == '—')
    check('the overview links the reset at the existing per-user action',
          '/admin/user/%d/mfa-reset' % target_id
          in by_id.get(target_id, {}).get('html', ''))

    for filt, want in (('enrolled', 'yes'), ('not-enrolled', 'no')):
        status, page_html = overview_get(probe_admin, filt)
        filt_counts = overview_counts(page_html)
        filt_rows = overview_rows(page_html)
        expected_n = enrolled_total if filt == 'enrolled' else total - enrolled_total
        check('the %s filter count matches the database' % filt,
              status == 200 and filt_counts.get(filt) == expected_n,
              '%s != %s' % (filt_counts.get(filt), expected_n))
        check('the %s filter page holds only matching rows' % filt,
              len(filt_rows) == min(100, expected_n)
              and all(r['enrolled'] == want for r in filt_rows), len(filt_rows))

    set_policy('admins')
    try:
        status, page_html = overview_get(probe_admin, 'required-missing')
        filt_counts = overview_counts(page_html)
        filt_rows = overview_rows(page_html)
        truth = mfa_unenrolled_count(['admin'])
        check('required-but-missing under admins matches the database',
              status == 200 and filt_counts.get('required-missing') == truth,
              '%s != %s' % (filt_counts.get('required-missing'), truth))
        check('required-but-missing lists only unenrolled administrators',
              all(r['group'] == 'admin' and r['enrolled'] == 'no' for r in filt_rows))
        filt_ids = {r['id'] for r in filt_rows}
        check('required-but-missing includes an unenrolled admin',
              int(uid(OVERVIEW_ADMIN)) in filt_ids)
        check('required-but-missing excludes an enrolled admin',
              enrolled_id not in filt_ids)
    finally:
        set_policy('off')

    set_policy('staff')
    try:
        status, page_html = overview_get(probe_admin, 'required-missing')
        filt_counts = overview_counts(page_html)
        filt_rows = overview_rows(page_html)
        truth = mfa_unenrolled_count(['admin', 'mod'])
        check('required-but-missing under staff matches the database',
              status == 200 and filt_counts.get('required-missing') == truth,
              '%s != %s' % (filt_counts.get('required-missing'), truth))
        check('required-but-missing under staff lists admins and mods only',
              all(r['group'] in ('admin', 'mod') and r['enrolled'] == 'no'
                  for r in filt_rows))
    finally:
        set_policy('off')

    # Count the statements the request prepares. The digest view is evicted
    # on a busy shared MySQL, so use the general log (table output) instead.
    log_output = sql('SELECT @@log_output')
    general_log = sql('SELECT @@general_log')
    statements = 0
    try:
        sql("SET GLOBAL log_output='TABLE'")
        sql('SET GLOBAL general_log=ON')
        sql('TRUNCATE TABLE mysql.general_log')
        status, page_html = overview_get(probe_admin, 'all')
        statements = overview_statement_count()
    finally:
        sql('SET GLOBAL general_log=OFF')
        sql("SET GLOBAL log_output='%s'" % log_output)
        if general_log == '1':
            sql('SET GLOBAL general_log=ON')
        sql('TRUNCATE TABLE mysql.general_log')
    check('the overview paginates a large board at 100 rows',
          status == 200 and len(overview_rows(page_html)) == 100,
          len(overview_rows(page_html)))
    check('the overview runs a fixed number of MFA statements',
          0 < statements <= 5, statements)

    # Read-only: the existing per-user POST stays the only reset route.
    before_creds = count_for(RESET_TARGET, 'mfa_credentials')
    status, _, _ = post_noredirect(probe_admin, '/admin/security',
                                   {'csrf': csrf(page_html), 'user': str(target_id),
                                    'target': str(target_id), 'action': 'mfa-reset'})
    check('the security route accepts no reset POST', status == 404, status)
    status, _, _ = post_noredirect(probe_admin, '/admin/security/mfa-reset',
                                   {'csrf': csrf(page_html), 'user': str(target_id)})
    check('the security route exposes no second reset endpoint', status == 404, status)
    check('the refused reset POST changes nothing',
          count_for(RESET_TARGET, 'mfa_credentials') == before_creds)

    # --- app-key provisioning (issue #78) ---------------------------------
    # An existing board without an app_key: a super admin generates one from
    # AdminCP → Security. The gate board's config.php is a single-file bind
    # mount (rename() there is EBUSY), so the write paths run on probe boards
    # built from their own copy of the app and their own config file.
    main_base = base
    cfg_src = BOARD_CONFIG
    with open(cfg_src) as fh:
        live_cfg = fh.read()
    keyless_cfg = re.sub(r"'app_key' => '[^']*'", "'app_key' => ''", live_cfg)
    key_board = ro_board = ro_dir = None
    trees = []
    try:
        sql("DELETE FROM modlog WHERE action='mfa_app_key_generate'")
        app = copy_board_tree()
        trees.append(app)
        probe_cfg = os.path.join(app, 'config.php')
        with open(probe_cfg, 'w') as fh:
            fh.write(keyless_cfg)
        os.chmod(probe_cfg, 0o604)  # not the umask default: the mode must survive
        key_board, key_base = start_key_board('appkey', app)
        check('the keyless probe board starts', key_base is not None, key_board)
        if key_base:
            base = key_base
            status, _, page = get(admin, '/admin/security')
            check('the security page offers to generate a missing app key',
                  status == 200 and 'Generate app key' in page, page[-200:])
            check('a missing key is not reported as configured',
                  'App key configured' not in page)
            status, loc, _ = post_noredirect(admin, '/admin/security/app-key',
                                             {'csrf': csrf(page)})
            check('generating an app key returns to the security page',
                  status == 302 and loc.endswith('/admin/security'), loc)
            with open(probe_cfg) as fh:
                written = fh.read()
            m = re.search(r"'app_key' => '([0-9a-f]{64})'", written)
            new_key = m.group(1) if m else ''
            check('generating writes a 64-hex app_key into config.php',
                  bool(new_key), written[-200:])
            check('generating keeps every other config value',
                  "=> '%s'," % DB in written and "'mysql_pass' => 'retrobb'" in written)
            check('generating preserves the config file mode',
                  os.stat(probe_cfg).st_mode & 0o777 == 0o604,
                  oct(os.stat(probe_cfg).st_mode & 0o777))
            check('generating keeps the super admin signed in',
                  get(admin, '/admin/security')[0] == 200)
            status, _, page = get(admin, '/admin/security')
            fingerprint = (hashlib.sha256(bytes.fromhex(new_key)).hexdigest()[:8]
                           if new_key else '')
            check('a configured key is reported with its fingerprint',
                  status == 200 and 'App key configured' in page and fingerprint in page,
                  page[-200:])
            check('a configured key offers no rotation control',
                  'Generate app key' not in page and 'Rotate' not in page)
            status, loc, _ = post_noredirect(admin, '/admin/security/app-key',
                                             {'csrf': csrf(page)})
            check('generating again is refused',
                  status == 302 and loc.endswith('/admin/security'), loc)
            with open(probe_cfg) as fh:
                again = re.search(r"'app_key' => '([0-9a-f]{64})'", fh.read())
            check('the refusal never rewrites the key',
                  again is not None and again.group(1) == new_key)
            check('one generation writes exactly one modlog row',
                  sql("SELECT COUNT(*) FROM modlog WHERE action='mfa_app_key_generate'")
                  == '1')
            logged_detail = sql("SELECT detail FROM modlog"
                                " WHERE action='mfa_app_key_generate'")
            logged_type = sql("SELECT target_type FROM modlog"
                              " WHERE action='mfa_app_key_generate'")
            check('the modlog entry carries no secret',
                  logged_detail == '' and logged_type == 'board'
                  and new_key not in logged_detail)
            _, _, sec = get(admin, '/settings/security')
            check('enrollment is offered on the next request',
                  NEUTRAL_MFA not in sec and 'Add authenticator app' in sec, sec[-200:])
            check('members never see the app key or the config path',
                  'app_key' not in sec and 'config.php' not in sec)
            new_secret, enroll_page = enroll(admin)
            check('enrollment starts now the key exists', bool(new_secret),
                  enroll_page[-200:])
            logout(admin)
            admin, _, _ = sign_in('admin', 'admin123')

        # An unwritable config.php: the snippet is shown and nothing is written.
        generation_rows = sql("SELECT COUNT(*) FROM modlog"
                              " WHERE action='mfa_app_key_generate'")
        ro_dir = tempfile.mkdtemp(prefix='retrobb-appkey-ro-')
        ro_cfg = os.path.join(ro_dir, 'config.php')
        with open(ro_cfg, 'w') as fh:
            fh.write(keyless_cfg)
        app_ro = copy_board_tree()
        trees.append(app_ro)
        ro_board, ro_base = start_key_board('appkey-ro', app_ro, ro_cfg)
        check('the read-only config probe board starts', ro_base is not None, ro_board)
        if ro_base:
            base = ro_base
            status, _, page = get(admin, '/admin/security')
            check('the read-only board also offers generation',
                  status == 200 and 'Generate app key' in page, page[-200:])
            status, _, page = post_noredirect(admin, '/admin/security/app-key',
                                              {'csrf': csrf(page)})
            m = re.search(r"'app_key' =&gt; '([0-9a-f]{64})'", page)
            check('an unwritable config shows the exact snippet and env alternative',
                  status == 200 and bool(m) and 'RETROBB_APP_KEY' in page, page[-300:])
            with open(ro_cfg) as fh:
                check('the unwritable config file is unchanged', fh.read() == keyless_cfg)
            shown = m.group(1) if m else ''
            check('a failed write stores no key in the settings table',
                  bool(shown)
                  and sql("SELECT COUNT(*) FROM settings WHERE `key`='app_key'") == '0'
                  and sql("SELECT COUNT(*) FROM settings WHERE `value` LIKE '%%%s%%'"
                          % shown) == '0')
            check('a failed write logs nothing',
                  sql("SELECT COUNT(*) FROM modlog WHERE action='mfa_app_key_generate'")
                  == generation_rows)

        # Tier and step-up on the main board (which already has a key): both
        # must refuse before the key check, and never touch the config.
        base = main_base
        plain_admin = make_user(APPKEY_ADMIN, 'admin', 0)
        status, _, _ = post_noredirect(plain_admin, '/admin/security/app-key',
                                       {'csrf': 'stale'})
        check('a non-super administrator cannot generate an app key',
              status == 403, status)
        set_stepup('1')
        try:
            time.sleep(2)
            _, _, page = get(probe_admin, '/settings/security')
            status, loc, _ = post_noredirect(probe_admin, '/admin/security/app-key',
                                             {'csrf': csrf(page)})
            check('generating without a recent proof goes to step-up',
                  status == 302 and '/settings/security/stepup' in loc, loc)
        finally:
            restore_stepup()
        with open(cfg_src) as fh:
            check('the refused attempts leave the live config untouched',
                  fh.read() == live_cfg)
        check('the refused attempts log nothing',
              sql("SELECT COUNT(*) FROM modlog WHERE action='mfa_app_key_generate'")
              == generation_rows)
    finally:
        base = main_base
        for name in (key_board, ro_board):
            if name:
                docker('docker', 'rm', '-f', name)
        if ro_dir:
            shutil.rmtree(ro_dir, ignore_errors=True)
        for app in trees:
            shutil.rmtree(os.path.dirname(app), ignore_errors=True)

    # --- a per-account cap on authenticator codes (#360) -------------------
    # The per-IP limit alone gives every new address a fresh allowance.
    capped = 'cap360probe'
    set_policy('off')
    owner = make_user(capped)
    cap_secret, _ = enroll(owner)
    _, cap_page = confirm(owner, totp(cap_secret))
    cap_codes = re.search(r'id="recovery-codes"[^>]*>(.*?)</textarea>',
                          cap_page, re.S).group(1).split()
    account_key = '|mfa-totp:' + capped

    def account_attempts():
        return sql("SELECT IFNULL(MAX(attempts),0) FROM login_attempts"
                   " WHERE ip='%s'" % account_key)

    def try_factor(fields):
        op, _, page = sign_in(capped)
        return post(op, '/login/mfa', dict(fields, csrf=csrf(page)))[1]

    try_factor({'code': 'nope'})
    check('a wrong code counts against the account', account_attempts() == '1',
          account_attempts())
    # Nineteen more from addresses this test cannot send from.
    sql("UPDATE login_attempts SET attempts=20 WHERE ip='%s'" % account_key)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-verify:%s'" % capped)
    sql("UPDATE mfa_credentials SET last_accepted_step=0 WHERE user_id=%s" % uid(capped))
    page = try_factor({'code': totp(cap_secret)})
    check('a correct code from a fresh address is refused at the account cap',
          'Too many' in page and 'Log out' not in page)
    page = try_factor({'recovery': cap_codes[0]})
    check('a recovery code still signs the owner in', 'Log out' in page)
    sql("UPDATE login_attempts SET last_at=NOW() - INTERVAL 16 MINUTE WHERE ip='%s'"
        % account_key)
    page = try_factor({'code': totp(cap_secret, offset=1)})
    check('the account cap lapses after the window', 'Log out' in page)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%%s'" % capped)

    # Ordering guarantee: the default suite order hides a broken shared board
    # because upgradetest (board-free) runs last. Whatever runs next must
    # still get a working board, not one redirecting to /install.php.
    status, _, page = get_noredirect(session(), '/login')
    check('the gate board still answers after the app-key probes',
          status == 200 and 'name="login"' in page,
          '%s %s' % (status, page[:120]))

finally:
    cleanup()

finish()
