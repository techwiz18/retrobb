#!/usr/bin/env python3
"""TOTP enrolment and recovery codes (ticket #52, spec #49).

Drives the member-facing security page over real HTTP against the disposable
board, then asserts the stored truth in the database: the credential row only
exists after a live code confirms, the TOTP secret is an encrypted envelope,
and the recovery codes are stored as SHA-256 hashes only.

Codes are computed here with hmac/base32 (RFC 6238), independently of the PHP
verifier, so the suite exercises the real algorithm rather than echoing it.
A dedicated probe member is registered and removed; seeded fixtures never
enrol.
"""
import base64
import hashlib
import hmac
import http.cookiejar
import os
import re
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')

PROBE = 'mfa_probe'
EMAIL = 'mfa_probe@example.test'
PASS = 'probe-pass-123'
NEW_PASS = 'probe-pass-456'
NEW_EMAIL = 'mfa_probe2@example.test'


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


def csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def sql(q):
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', q], cwd=ROOT, capture_output=True,
                       text=True, env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()


def probe_id():
    out = sql("SELECT id FROM users WHERE username='%s'" % PROBE)
    return out or '0'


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
    """Start enrolment; return the proposed secret from the page."""
    _, _, page = get(op, '/settings/security')
    _, page = post(op, '/settings/security/enroll', {'csrf': csrf(page), 'label': label})
    m = re.search(r'id="totp-secret">([A-Z2-7]+)<', page)
    return (m.group(1) if m else ''), page


def confirm(op, code):
    _, _, page = get(op, '/settings/security/enroll')
    return post(op, '/settings/security/enroll/confirm', {'csrf': csrf(page), 'code': code})


def cleanup():
    restore_stepup()
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-enroll:%s'" % PROBE)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|mfa-verify:%s'" % PROBE)
    sql("DELETE FROM users WHERE username='%s'" % PROBE)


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


cleanup()
try:
    # --- login-only page + enrolment surface -------------------------------
    guest = session()
    _, url, _ = get(guest, '/settings/security')
    check('security page is login-only', '/login' in url and 'settings' in url, url)

    probe = session()
    _, _, html = get(probe, '/register')
    post(probe, '/register', {'csrf': csrf(html), 'username': PROBE, 'email': EMAIL, 'password': PASS})
    _, _, home = get(probe, '/')
    check('probe member registered and signed in', 'Log out' in home)

    _, _, profile = get(probe, '/settings/profile')
    check('profile page links to the security page', '/settings/security' in profile)

    status, _, page = get(probe, '/settings/security')
    check('security page renders for a member', status == 200 and 'Add authenticator app' in page)

    secret, page = enroll(probe)
    check('enrolment shows a base32 secret', bool(re.fullmatch(r'[A-Z2-7]{16,64}', secret)), secret[:8])
    check('enrolment shows an otpauth URI', 'otpauth://totp/' in page)
    check('otpauth URI carries the proposed secret', secret in urllib.parse.unquote(page))
    check('no credential row before a code is confirmed', count('mfa_credentials') == '0')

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
    check('activation warns the recovery codes are shown once',
          'will not be shown again' in page)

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

    # --- the secret appears only in the enrolment flow ---------------------
    _, _, page = get(probe, '/settings/security')
    check('secret is not shown on later page loads', secret not in page)
    check('otpauth URI is not shown on later page loads', 'otpauth://' not in page)
    check('recovery codes are not shown on later page loads', 'recovery-codes' not in page)
    check('the enrolled credential is listed', 'Test phone' in page)

    # --- adding another credential reuses enrolment ------------------------
    reset_step('Test phone')
    _, loc, _ = step_up(probe, {'code': totp(secret)})
    check('a second credential can be added after step-up', loc.endswith('/settings/security'), loc)
    secret2, page = enroll(probe, 'Backup app')
    check('a second enrolment gets a fresh secret', secret2 and secret2 != secret)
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

    _, loc, _ = challenge_post(gate, {'code': totp(secret, offset=1)})
    check('a correct code signs in and follows next', loc.endswith('/alerts'), loc)
    check('the MFA throttle clears after a valid proof', mfa_attempts() == '0', mfa_attempts())
    _, _, alerts = get(gate, '/alerts')
    check('the signed-in session reaches the next page', 'Log out' in alerts)

    # Signing out must require the factor again.
    logout(gate)
    _, loc, _ = login_gate(gate, PROBE, PASS, '/alerts')
    check('signing out requires the factor again', loc.endswith('/login/mfa'), loc)

    replayed = totp(secret, offset=1)
    before = step_of('Test phone')
    _, _, page = challenge_post(gate, {'code': replayed})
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

    # The step-up before the second enrolment is stale now. Shorten the window
    # through the test seam so every protected action must refuse itself.
    set_stepup('1')
    try:
        time.sleep(2)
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
                                          'email': NEW_EMAIL, 'bio': 'sneaky'})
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
    check('regenerated codes are not shown on the next load', 'recovery-codes' not in page)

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
                    'email': NEW_EMAIL, 'bio': 'moved'})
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

finally:
    cleanup()

finish()
