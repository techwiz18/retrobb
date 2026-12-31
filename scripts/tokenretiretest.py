"""Password and email changes retire outstanding links (issue #292, audit M-2).

A reset link issued before a password or email change must stop working. A
verification link is bound to the address it was issued for, and an email
change retires every live link even when the hourly mail cap blocks issuing a
fresh one; the profile flash then reports the real send result. Self-contained:
it creates and removes its own members, sets and restores `board_url`, and
restores the dev mail mirror.
"""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql, ROOT, BASE

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
TAG = 'tr' + STAMP
PW = 'password123'
NEW_PW = 'changedpass123'
FLAG = os.path.join(ROOT, 'storage', 'dev-mail.php')
MAIL = os.path.join(ROOT, 'storage', 'mail.log')
HAD_FLAG = os.path.isfile(FLAG)
LOG_BEFORE = open(MAIL, encoding='utf-8').read() if os.path.isfile(MAIL) else None
BOARD_URL_BEFORE = sql("SELECT `value` FROM settings WHERE `key`='board_url'")


def q(v):
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0] or 0)
    except (ValueError, IndexError):
        return -1


def set_board_url(value):
    sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url',%s) "
        "ON DUPLICATE KEY UPDATE `value`=%s" % (q(value), q(value)))


_hash = []


def make_member(name, email, verified=1):
    if not _hash:
        r = subprocess.run(['docker', 'exec', NAME, 'php', '-r',
                            'require "/app/core/helpers.php"; echo password_hash_safe("%s");' % PW],
                           capture_output=True, text=True)
        h = (r.stdout or '').strip()
        assert h.startswith('$'), r.stderr
        _hash.append(h)
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES (%s,%s,%s,'member',%d,NOW())" % (q(name), q(email), q(_hash[0]), verified))
    return num("SELECT id FROM users WHERE username=%s" % q(name))


def mail_blocks(addr):
    if not os.path.isfile(MAIL):
        return []
    blocks = open(MAIL, encoding='utf-8').read().split('\n---\n')
    return [b for b in blocks if (' TO %s ' % addr) in b]


def link_token(addr, route='verify-email'):
    found = ''
    for block in mail_blocks(addr):
        m = re.search(r'/%s\?token=([0-9a-f]{64})' % route, block)
        if m:
            found = m.group(1)
    return found


def flash_text(html, cls='flash-ok'):
    m = re.search(r'class="%s">([^<]*)</div>' % cls, html)
    return m.group(1) if m else ''


def request_reset(name):
    op = session()
    _, _, page = get(op, '/forgot-password')
    post(op, '/forgot-password', {'csrf': csrf(page), 'login': name})
    return op


def as_member(name, password=PW, follow=True):
    op = session()
    login(op, name, password)
    return op


def change_password(op, current, new):
    _, _, page = get(op, '/settings/profile')
    return post(op, '/settings/profile', {'csrf': csrf(page), 'form': 'password',
                                          'current': current, 'new': new, 'new2': new})[1]


def change_email(op, email):
    _, _, page = get(op, '/settings/profile')
    return post(op, '/settings/profile', {'csrf': csrf(page), 'form': 'profile',
                                          'email': email, 'email_password': PW, 'bio': ''})[1]


made = []
try:
    set_board_url(BASE)
    if not HAD_FLAG:
        open(FLAG, 'w').close()
    open(MAIL, 'w').close()
    os.chmod(MAIL, 0o666)

    # --- a reset link dies when the password changes -----------------------
    pname = TAG + 'p'
    pemail = pname + '@example.test'
    pid = make_member(pname, pemail)
    made.append(pid)
    guest = request_reset(pname)
    ptok = link_token(pemail, 'reset-password')
    check('reset setup: link mailed to the member', len(ptok) == 64, ptok[:12])
    check('reset link opens before the password change',
          'name="token"' in get(guest, '/reset-password?token=' + ptok)[2])
    op = as_member(pname)
    html = change_password(op, PW, NEW_PW)
    check('password change succeeds', 'Password changed' in html)
    page = get(guest, '/reset-password?token=' + ptok)[2]
    check('reset link issued before a password change is refused',
          'invalid or expired' in page.lower() and 'name="token"' not in page)
    hash_before = sql('SELECT password_hash FROM users WHERE id=%d' % pid)
    _, _, forgot = get(guest, '/forgot-password')
    post(guest, '/reset-password', {'csrf': csrf(forgot), 'token': ptok,
                                     'password': 'stolenpass123', 'password2': 'stolenpass123'})
    check('stale reset cannot replace the changed password',
          sql('SELECT password_hash FROM users WHERE id=%d' % pid) == hash_before)

    # --- a reset link mailed to the old address dies on an email change ----
    ename = TAG + 'e'
    eold = ename + '@example.test'
    enew = ename + '_new@example.test'
    eid = make_member(ename, eold)
    made.append(eid)
    guest = request_reset(ename)
    etok = link_token(eold, 'reset-password')
    check('email-change reset setup: old address got a reset link', len(etok) == 64, etok[:12])
    op = as_member(ename)
    html = change_email(op, enew)
    check('email change succeeds', 'Profile updated' in html)
    check('email change updated the stored address',
          sql('SELECT email FROM users WHERE id=%d' % eid) == enew)
    page = get(guest, '/reset-password?token=' + etok)[2]
    check('reset link sent to the old address is refused after an email change',
          'invalid or expired' in page.lower() and 'name="token"' not in page)
    hash_before = sql('SELECT password_hash FROM users WHERE id=%d' % eid)
    _, _, forgot = get(guest, '/forgot-password')
    post(guest, '/reset-password', {'csrf': csrf(forgot), 'token': etok,
                                     'password': 'stolenpass123', 'password2': 'stolenpass123'})
    check('stale old-address reset cannot change the password',
          sql('SELECT password_hash FROM users WHERE id=%d' % eid) == hash_before)

    # --- a verification token is bound to the address it was issued for ----
    vname = TAG + 'v'
    vold = vname + '@example.test'
    vnew = vname + '_new@example.test'
    vid = make_member(vname, vold, verified=0)
    made.append(vid)
    op = as_member(vname)
    _, _, vpage = get(op, '/verify-email')
    post(op, '/verify-email/resend', {'csrf': csrf(vpage)})
    vtok_old = link_token(vold)
    check('binding setup: verification link mailed to the old address',
          len(vtok_old) == 64, vtok_old[:12])
    html = change_email(op, vnew)
    check('binding: email change updated the stored address',
          sql('SELECT email FROM users WHERE id=%d' % vid) == vnew)
    # Simulate a token that escaped retirement: it must still fail because it
    # names the previous address.
    sql("UPDATE email_verifications SET used_at=NULL WHERE user_id=%d AND token_hash=SHA2(%s,256)"
        % (vid, q(vtok_old)))
    page = get(op, '/verify-email?token=' + vtok_old)[2]
    check('a token for the old address is not offered for the new address',
          'name="token"' not in page and 'invalid or has expired' in page.lower())
    _, _, vpage = get(op, '/verify-email')
    post(op, '/verify-email', {'csrf': csrf(vpage), 'token': vtok_old})
    check('a token for the old address cannot verify the new address',
          sql('SELECT email_verified FROM users WHERE id=%d' % vid) == '0')
    vtok_new = link_token(vnew)
    check('email change mails a fresh token to the new address',
          len(vtok_new) == 64 and vtok_new != vtok_old, vtok_new[:12])
    page = get(op, '/verify-email?token=' + vtok_new)[2]
    check('the new-address token is offered', 'name="token"' in page)
    post(op, '/verify-email', {'csrf': csrf(page), 'token': vtok_new})
    check('the new-address token verifies the account',
          sql('SELECT email_verified FROM users WHERE id=%d' % vid) == '1')

    # --- throttled email change still retires the old link; flash is honest -
    tname = TAG + 't'
    told = tname + '@example.test'
    tnew = tname + '_new@example.test'
    tid = make_member(tname, told, verified=0)
    made.append(tid)
    op = as_member(tname)
    for _ in range(3):
        _, _, vpage = get(op, '/verify-email')
        post(op, '/verify-email/resend', {'csrf': csrf(vpage)})
    ttok = link_token(told)
    check('throttle setup: three verification links issued in the hour',
          num('SELECT COUNT(*) FROM email_verifications WHERE user_id=%d' % tid) == 3)
    check('throttle setup: the latest old-address link is live',
          len(ttok) == 64
          and num("SELECT COUNT(*) FROM email_verifications WHERE user_id=%d "
                  "AND token_hash=SHA2(%s,256) AND used_at IS NULL" % (tid, q(ttok))) == 1)
    before_new = len(mail_blocks(tnew))
    html = change_email(op, tnew)
    check('throttled email change still updates the address',
          sql('SELECT email FROM users WHERE id=%d' % tid) == tnew)
    flash = flash_text(html)
    check('throttled email change does not claim a verification link was sent',
          'Profile updated' in flash and 'Check your new address' not in flash, flash)
    check('throttled email change sent no mail to the new address',
          len(mail_blocks(tnew)) == before_new)
    check('throttled email change still retires the old verification token',
          num('SELECT COUNT(*) FROM email_verifications WHERE user_id=%d AND used_at IS NULL' % tid) == 0)
    page = get(op, '/verify-email?token=' + ttok)[2]
    check('the retired old verification token is refused',
          'name="token"' not in page and 'invalid or has expired' in page.lower())
    _, _, vpage = get(op, '/verify-email')
    post(op, '/verify-email', {'csrf': csrf(vpage), 'token': ttok})
    check('the retired old token cannot verify the changed address',
          sql('SELECT email_verified FROM users WHERE id=%d' % tid) == '0')
finally:
    if BOARD_URL_BEFORE == '':
        set_board_url('')
    else:
        set_board_url(BOARD_URL_BEFORE)
    ids = ','.join(str(x) for x in made) or '0'
    sql('DELETE FROM email_verifications WHERE user_id IN (%s)' % ids)
    sql('DELETE FROM password_resets WHERE user_id IN (%s)' % ids)
    sql('DELETE FROM users WHERE id IN (%s)' % ids)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|confirm-password:%s%%'" % TAG.lower())
    if not HAD_FLAG and os.path.exists(FLAG):
        os.remove(FLAG)
    if LOG_BEFORE is None:
        if os.path.exists(MAIL):
            os.remove(MAIL)
    else:
        if os.path.exists(MAIL):
            os.remove(MAIL)
        open(MAIL, 'w', encoding='utf-8').write(LOG_BEFORE)

finish()
