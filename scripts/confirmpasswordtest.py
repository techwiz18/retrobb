"""Current-password confirmation throttle (issue #291, audit M-1).

Profile password changes, profile email changes, data export and the erase
form all confirm the signed-in member's current password through one shared
throttle key (`confirm-password:<username>`). This suite drives the real HTTP
routes and asserts lockout and success-clear against `login_attempts`.

Self-contained: it makes its own members, removes them, their verification
rows and throttle rows, and restores `board_url` in `finally`.
"""
import os
import subprocess
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, request, csrf, login, sql, input_attrs

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
TAG = 'cp' + STAMP
PW = 'password123'
NEW_PW = 'newpassword123'
BOARD_URL = 'https://board.example'


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0] or 0)
    except (ValueError, IndexError):
        return -1


_hash = []


def make_member(name):
    if not _hash:
        r = subprocess.run(['docker', 'exec', NAME, 'php', '-r',
                            'require "/app/core/helpers.php"; echo password_hash_safe("%s");' % PW],
                           capture_output=True, text=True)
        h = (r.stdout or '').strip()
        assert h.startswith('$'), r.stderr
        _hash.append(h)
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES (%s,%s,%s,'member',1,NOW())" % (q(name), q(name + '@example.test'), q(_hash[0])))
    return num("SELECT id FROM users WHERE username=%s" % q(name))


def set_board_url(value):
    sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url',%s) "
        "ON DUPLICATE KEY UPDATE `value`=%s" % (q(value), q(value)))


def attempts(username):
    return num("SELECT IFNULL(MAX(attempts),0) FROM login_attempts "
               "WHERE SUBSTRING_INDEX(ip,'|',-1)=%s" % q('confirm-password:' + username.lower()))


def password_change(op, current, new=NEW_PW):
    _, _, page = get(op, '/settings/profile')
    return post(op, '/settings/profile', {'csrf': csrf(page), 'form': 'password',
                                          'current': current, 'new': new, 'new2': new})


def email_change(op, email, password):
    _, _, page = get(op, '/settings/profile')
    return post(op, '/settings/profile', {'csrf': csrf(page), 'form': 'profile',
                                          'email': email, 'email_password': password, 'bio': 'bio'})


def export(op, password):
    _, _, html = get(op, '/settings/profile')
    return request(op, '/settings/export', {'csrf': csrf(html), 'password': password})


def erasure(op, password):
    _, _, page = get(op, '/settings/erase')
    return post(op, '/settings/erase', {'csrf': csrf(page), 'password': password})


made = []
board_url_before = sql("SELECT `value` FROM settings WHERE `key`='board_url'")
try:
    # --- profile password change ------------------------------------------
    pname = TAG + 'p'
    pid = make_member(pname)
    made.append(pid)
    op = session()
    login(op, pname, PW)
    for _ in range(3):
        _, html = password_change(op, 'not-the-password')
    check('password change wrong guesses are counted', attempts(pname) == 3, attempts(pname))
    check('password change still shows the current-password error',
          'Current password is wrong.' in html, html[:300])
    hash_before = sql('SELECT password_hash FROM users WHERE id=%d' % pid)
    _, html = password_change(op, PW, NEW_PW)
    check('password change succeeds under the threshold', 'Password changed' in html)
    check('successful password change clears the counter', attempts(pname) == 0, attempts(pname))
    check('the stored password changed',
          sql('SELECT password_hash FROM users WHERE id=%d' % pid) != hash_before)
    new_hash = sql('SELECT password_hash FROM users WHERE id=%d' % pid)
    for _ in range(10):
        password_change(op, 'not-the-password')
    check('ten wrong guesses reach the login throttle limit', attempts(pname) == 10, attempts(pname))
    _, html = password_change(op, NEW_PW, 'anotherpass123')
    check('a correct password is refused while blocked',
          'Too many attempts' in html and 'Password changed' not in html, html[:300])
    check('the blocked password change changes nothing',
          sql('SELECT password_hash FROM users WHERE id=%d' % pid) == new_hash)

    # --- profile email change ----------------------------------------------
    ename = TAG + 'e'
    eid = make_member(ename)
    made.append(eid)
    op = session()
    login(op, ename, PW)
    first = ename + '@example.test'
    second = ename + '2@example.test'
    third = ename + '3@example.test'
    for _ in range(3):
        _, html = email_change(op, second, 'not-the-password')
    check('email change wrong guesses are counted', attempts(ename) == 3, attempts(ename))
    check('email change still shows the current-password prompt',
          'Enter your current password to change your email.' in html)
    check('wrong email confirmation keeps the old address',
          sql('SELECT email FROM users WHERE id=%d' % eid) == first)
    _, html = email_change(op, second, PW)
    check('email change succeeds under the threshold', 'Profile updated' in html)
    check('successful email change clears the counter', attempts(ename) == 0, attempts(ename))
    check('the stored email changed', sql('SELECT email FROM users WHERE id=%d' % eid) == second)
    for _ in range(10):
        email_change(op, third, 'not-the-password')
    check('ten wrong email guesses reach the login throttle limit', attempts(ename) == 10, attempts(ename))
    _, html = email_change(op, third, PW)
    check('a correct password is refused while blocked',
          'Too many attempts' in html and 'Profile updated' not in html, html[:300])
    check('the blocked email change keeps the address',
          sql('SELECT email FROM users WHERE id=%d' % eid) == second)

    # A stale token on the email-change form re-shows the submitted fields,
    # but the current password is a secret and must not be echoed back.
    secret = 'EmailSecret-' + STAMP
    st, _, body = request(op, '/settings/profile', {
        'csrf': 'stale-' + STAMP, 'form': 'profile', 'email': third,
        'email_password': secret, 'bio': 'retry bio'})
    check('stale profile token returns the retry page',
          'Session expired' in body and st != 419, st)
    check('stale profile token does not echo the current password',
          secret not in body and (input_attrs(body, 'email_password') or {}).get('value', '') in (None, ''),
          'field value: %r' % ((input_attrs(body, 'email_password') or {}).get('value'),))
    check('retry page keeps the non-secret fields',
          (input_attrs(body, 'email') or {}).get('value') == third
          and (input_attrs(body, 'bio') or {}).get('value') == 'retry bio')

    # --- data export --------------------------------------------------------
    xname = TAG + 'x'
    xid = make_member(xname)
    made.append(xid)
    op = session()
    login(op, xname, PW)
    for _ in range(3):
        export(op, 'not-the-password')
    check('export wrong guesses are counted', attempts(xname) == 3, attempts(xname))
    check('wrong export password starts no clock',
          sql('SELECT last_export_at IS NULL FROM users WHERE id=%d' % xid) == '1')
    st, hd, body = export(op, PW)
    check('export succeeds under the threshold',
          st == 200 and (hd.get('Content-Type') or '').lower().startswith('application/json'), st)
    check('successful export clears the counter', attempts(xname) == 0, attempts(xname))
    sql('UPDATE users SET last_export_at=NULL WHERE id=%d' % xid)
    for _ in range(10):
        export(op, 'not-the-password')
    check('ten wrong export guesses reach the login throttle limit', attempts(xname) == 10, attempts(xname))
    st, hd, body = export(op, PW)
    check('a correct export password is refused while blocked',
          'json' not in (hd.get('Content-Type') or '').lower()
          and 'Too many attempts' in body, (st, hd.get('Content-Type')))
    check('the blocked export starts no clock',
          sql('SELECT last_export_at IS NULL FROM users WHERE id=%d' % xid) == '1')

    # --- erase form ---------------------------------------------------------
    rname = TAG + 'r'
    rid = make_member(rname)
    made.append(rid)
    op = session()
    login(op, rname, PW)
    set_board_url(BOARD_URL)
    for _ in range(3):
        erasure(op, 'not-the-password')
    check('erase form wrong guesses use the shared confirm-password key',
          attempts(rname) == 3, attempts(rname))
    check('old erase-password rows are not written',
          num("SELECT COUNT(*) FROM login_attempts WHERE ip LIKE '%%|erase-password:%s'" % rname.lower()) == 0)
    for _ in range(7):
        erasure(op, 'not-the-password')
    check('ten wrong erase guesses reach the login throttle limit', attempts(rname) == 10, attempts(rname))
    _, html = erasure(op, PW)
    check('a correct erase password is refused while blocked',
          'Too many attempts' in html, html[:300])
    check('the blocked erase request starts nothing',
          sql('SELECT erasure_requested_at IS NULL FROM users WHERE id=%d' % rid) == '1')
finally:
    set_board_url(board_url_before)
    ids = ','.join(str(x) for x in made) or '0'
    sql('DELETE FROM email_verifications WHERE user_id IN (%s)' % ids)
    sql('DELETE FROM users WHERE id IN (%s)' % ids)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|confirm-password:%s%%'" % TAG.lower())

finish()
