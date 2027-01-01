#!/usr/bin/env python3
"""Enrolling a first factor needs a recent proof of the password (#364)."""
import re
import time

from _harness import check, finish
from _webtest import BASE, csrf, get, login, no_redirect, post, request, session, sql

STAMP = str(int(time.time()))
PASS = 'password123'
NAME = 'ff_member_' + STAMP
STEPUP = '/settings/security/stepup'

prev = sql("SELECT `value` FROM settings WHERE `key`='mfa_stepup_seconds'")


# Passkeys are only offered when the board knows it is on localhost or HTTPS.
prev_url = sql("SELECT `value` FROM settings WHERE `key`='board_url'")
sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url','%s') "
    "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)" % BASE)


def window(seconds):
    sql("INSERT INTO settings (`key`,`value`) VALUES ('mfa_stepup_seconds','%s') "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)" % seconds)


def pending_secret(op):
    m = re.search(r'id="totp-secret">([A-Z2-7]+)<', get(op, '/settings/security/enroll')[2])
    return m.group(1) if m else ''


member = session()
page = get(member, '/register')[2]
post(member, '/register', {'csrf': csrf(page), 'username': NAME,
                           'email': NAME + '@example.test', 'password': PASS})
member = session()
login(member, NAME, PASS)
try:
    # A fresh password sign-in is proof enough: no second prompt.
    page = get(member, '/settings/security')[2]
    url, _ = post(member, '/settings/security/enroll', {'csrf': csrf(page)})
    check('a fresh sign-in starts enrollment without asking again',
          url.endswith('/settings/security/enroll'), url)

    # The same session once the proof is old, as a stolen or remembered one is.
    window(1)
    time.sleep(2)
    actor = no_redirect(member)
    token = csrf(get(member, '/settings/security')[2])
    for label, path, fields in (
            ('start', '/settings/security/enroll', {}),
            ('view', '/settings/security/enroll', None),
            ('confirm', '/settings/security/enroll/confirm', {'code': '000000'}),
            ('passkey form', '/settings/security/passkey/new', None),
            ('passkey add', '/settings/security/passkey/new', {'passkey': '{}'})):
        status, headers, _ = request(actor, path,
                                     None if fields is None else dict(fields, csrf=token))
        where = headers.get('Location', '')
        check('%s asks for the password first' % label,
              status == 302 and STEPUP in where, (status, where))

    nxt = '/settings/security/enroll'
    page = get(member, STEPUP + '?next=' + nxt)[2]
    check('the confirm screen asks an unenrolled member for the password',
          'type="password"' in page and 'Authenticator code' not in page)
    _, page = post(member, STEPUP, {'csrf': csrf(page), 'next': nxt, 'password': 'wrong-one'})
    check('a wrong password is refused', 'That password did not match' in page)
    status = request(actor, nxt)[0]
    check('and unlocks nothing', status == 302, status)
    window(600)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|confirm-password:%s'" % NAME)
    window(3)
    time.sleep(4)
    page = get(member, STEPUP + '?next=' + nxt)[2]
    url, page = post(member, STEPUP, {'csrf': csrf(page), 'next': nxt, 'password': PASS})
    check('the password opens enrollment', url.endswith(nxt) and pending_secret(member), url)
finally:
    sql("UPDATE settings SET `value`='%s' WHERE `key`='board_url'" % prev_url)
    if prev:
        window(prev)
    else:
        sql("DELETE FROM settings WHERE `key`='mfa_stepup_seconds'")

finish()
