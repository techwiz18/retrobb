"""Self-service erasure with a 14-day Pending erasure (issue #189, spec #184).

A member asks to erase their own account (password, and a second factor when
enrolled), waits out a 14-day Pending erasure they can cancel from an emailed
link or by signing in, or cut short from a second emailed link, and is then
erased through Erasure::run(). Ordinary page views run the overdue ones, at
most hourly (settings row `erasure_sweep_at`). This suite
drives the real HTTP routes and asserts database truth. Time is faked by
rewriting `users.erasure_requested_at`, never by sleeping.

Mail is read from storage/mail.log, which Mail::send() mirrors to while
storage/dev-mail.php exists (both gitignored). The suite creates that flag and
sets the Board URL (a cancel link cannot be built without it), and puts both
back in `finally`.

Self-contained: it makes its own members and content (tag `sx<stamp>`), and
removes them, the demoted-admin trick and the mail files afterwards.
"""
import email
import email.policy
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql, ROOT

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
TAG = 'sx' + STAMP
PASSWORD = 'password123'
FORUM = 3
FLAG = os.path.join(ROOT, 'storage', 'dev-mail.php')
MAIL = os.path.join(ROOT, 'storage', 'mail.log')
BOARD_URL = 'https://board.example'


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0])
    except (ValueError, IndexError):
        return -1


def php(code):
    r = subprocess.run(['docker', 'exec', NAME, 'php', '-r',
                        'require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app"); ' + code],
                       capture_output=True, text=True)
    return r.stdout.strip(), r.stderr.strip()


def set_board_url(value):
    sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url','%s') "
        "ON DUPLICATE KEY UPDATE `value`='%s'" % (value, value))


def mail_text():
    try:
        with open(MAIL, encoding='utf-8') as fh:
            return fh.read()
    except OSError:
        return ''


def cancel_token(email, path='cancel'):
    """The raw token of this link in the newest mail to this address, or ''."""
    found = ''
    for block in mail_text().split('\n---\n'):
        if ' TO %s ' % email in block:
            m = re.search(r'erase-account/%s\?token=([0-9a-f]{64})' % path, block)
            found = m.group(1) if m else found
    return found


def now_token(email):
    return cancel_token(email, 'now')


def set_sweep(seconds_ago):
    """When the page-view check last ran; None forgets it."""
    sql("DELETE FROM settings WHERE `key`='erasure_sweep_at'")
    if seconds_ago is not None:
        sql("INSERT INTO settings (`key`,`value`) VALUES ('erasure_sweep_at','%d')" % (time.time() - seconds_ago))


def exists(uid):
    return num('SELECT COUNT(*) FROM users WHERE id=%d' % uid) == 1


def refusals_logged(uid):
    r = subprocess.run(['docker', 'logs', NAME], capture_output=True, text=True)
    return (r.stdout + r.stderr).count('pending erasure of member %d not run' % uid)


_hash = []


def mkmember(name, group='member', is_super=0):
    if not _hash:
        out, _ = php('echo password_hash_safe("%s");' % PASSWORD)
        _hash.append(out)
    sql("INSERT INTO users (username, email, password_hash, user_group, is_super, email_verified, created_at) "
        "VALUES ('%s','%s@example.test','%s','%s',%d,1,NOW())" % (name, name, _hash[0], group, is_super))
    return num("SELECT id FROM users WHERE username='%s'" % name)


def member_session(name):
    op = session()
    login(op, name, PASSWORD)
    return op


def signed_in(op):
    return 'Log out' in get(op, '/')[2]


def session_id(op):
    for handler in op.handlers:
        jar = getattr(handler, 'cookiejar', None)
        if jar is None:
            continue
        for cookie in jar:
            if cookie.name == 'PHPSESSID':
                return cookie.value
    return ''


def request_erasure(op, password=PASSWORD):
    """POST /settings/erase as the signed-in member; returns the page it ends on."""
    _, _, form = get(op, '/settings/erase')
    try:
        return post(op, '/settings/erase', {'csrf': csrf(form), 'password': password})[1]
    except AttributeError:
        return form


def pending_at(uid):
    return sql('SELECT erasure_requested_at FROM users WHERE id=%d' % uid)


def is_pending(uid):
    v = pending_at(uid)
    return v not in ('', 'NULL')


def user_row(uid):
    return sql("SELECT username,email,password_hash,user_group,bio,posts_count,email_verified "
               "FROM users WHERE id=%d" % uid)


def make_pending(uid, days_ago):
    sql("UPDATE users SET erasure_requested_at=NOW() - INTERVAL %d DAY WHERE id=%d" % (days_ago, uid))


def erased_count():
    return num("SELECT COUNT(*) FROM modlog WHERE action='erase_member'")


made = []
demoted = []
admin = session()
login(admin, 'admin', 'admin123')
had_flag = os.path.exists(FLAG)
board_url_before = sql("SELECT `value` FROM settings WHERE `key`='board_url'")

try:
    sentinel = num("SELECT id FROM users WHERE user_group='deleted' LIMIT 1")
    check('the Deleted user exists', sentinel > 0)
    if not had_flag:
        open(FLAG, 'w').close()
    open(MAIL, 'w').close()
    os.chmod(MAIL, 0o666)

    # --- the form, and what it refuses --------------------------------------
    m = 'sxm' + STAMP
    mid = mkmember(m)
    made.append(mid)
    op = member_session(m)
    check('account settings links to the erase page', 'Erase my account' in get(op, '/settings/profile')[2])

    set_board_url('')
    request_erasure(op)
    check('with no Board URL (no email) it is refused', not is_pending(mid) and signed_in(op))
    check('the refusal tells the member to contact an admin',
          'contact an admin' in get(op, '/settings/erase')[2].lower())
    set_board_url(BOARD_URL)
    check('the erase page asks for the password', 'name="password"' in get(op, '/settings/erase')[2])

    request_erasure(op, 'not-the-password')
    check('a wrong password is refused', not is_pending(mid) and signed_in(op))

    # A member with a second factor must prove it; a bare credential row stands in
    # for an enrolled one (the step-up itself is covered by mfatest).
    mfa_name = 'sxf' + STAMP
    mfa_id = mkmember(mfa_name)
    made.append(mfa_id)
    mop = member_session(mfa_name)
    sql("INSERT INTO mfa_credentials (user_id, factor_type, created_at) VALUES (%d,'totp',NOW())" % mfa_id)
    _, url, _ = get(mop, '/settings/erase')
    check('a member with a second factor is sent to step-up first', '/settings/security/stepup' in url, url)
    token_page = get(mop, '/settings/security/stepup')[2]
    try:
        post(mop, '/settings/erase', {'csrf': csrf(token_page), 'password': PASSWORD})
    except urllib.error.HTTPError:
        pass
    check('a correct password without the second factor starts nothing', not is_pending(mfa_id))
    sql('DELETE FROM mfa_credentials WHERE user_id=%d' % mfa_id)

    # Super admins and the last admin cannot start it.
    sop = member_session('admin')
    request_erasure(sop, 'admin123')
    check('a super admin cannot start it', not is_pending(num("SELECT id FROM users WHERE username='admin'")))
    sadm = 'sxa' + STAMP
    sadm_id = mkmember(sadm, 'admin')
    made.append(sadm_id)
    for row in sql("SELECT id FROM users WHERE user_group='admin' AND id<>%d" % sadm_id).split():
        demoted.append(int(row))
    sql("UPDATE users SET user_group='member' WHERE user_group='admin' AND id<>%d" % sadm_id)
    aop = member_session(sadm)
    request_erasure(aop)
    check('the last admin cannot start it', not is_pending(sadm_id))
    for uid in demoted:
        sql("UPDATE users SET user_group='admin' WHERE id=%d" % uid)
    demoted.clear()

    # --- content, sessions and a remember-me token before the request --------
    _, _, form = get(op, '/new-topic/%d' % FORUM)
    post(op, '/new-topic/%d' % FORUM, {'csrf': csrf(form), 'title': 'Topic ' + TAG, 'body': 'Body ' + TAG})
    topic_id = num("SELECT id FROM topics WHERE title='Topic %s'" % TAG)
    check('the member has a topic before asking', topic_id > 0)
    topics_before = num('SELECT COUNT(*) FROM topics')
    posts_before = num('SELECT COUNT(*) FROM posts')

    other = session()                                  # a second device
    _, _, lf = get(other, '/login')
    post(other, '/login', {'csrf': csrf(lf), 'login': m, 'password': PASSWORD, 'remember': '1'})
    check('the second device is signed in with a remember-me token',
          signed_in(other) and num('SELECT COUNT(*) FROM remember_tokens WHERE user_id=%d' % mid) >= 1)
    snapshot = user_row(mid)

    # --- the request ----------------------------------------------------------
    request_erasure(op)
    check('the request records the time', is_pending(mid), pending_at(mid))
    check('the account is otherwise untouched', user_row(mid) == snapshot)
    check('every remember-me token is revoked', num('SELECT COUNT(*) FROM remember_tokens WHERE user_id=%d' % mid) == 0)
    check('the requesting session is signed out', not signed_in(op))
    check('another device is signed out too', not signed_in(other))
    token = cancel_token(m + '@example.test')
    check('a cancel email went out with a link', token != '', mail_text()[-300:])
    check('the link is built from the Board URL', BOARD_URL + '/erase-account/cancel?token=' in mail_text())
    check('only the token hash is stored',
          sql("SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d AND token_hash='%s'" % (mid, token)) == '0'
          and num("SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d AND token_hash=SHA2('%s',256)" % (mid, token)) == 1)
    check('the token expires when the period ends',
          num("SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d "
              "AND expires_at BETWEEN NOW() + INTERVAL 13 DAY AND NOW() + INTERVAL 15 DAY" % mid) == 1)

    # Posting and messaging are blocked: the old sessions no longer act.
    try:
        _, _, f2 = get(other, '/new-topic/%d' % FORUM)
        post(other, '/new-topic/%d' % FORUM, {'csrf': csrf(f2) if 'csrf' in f2 else 'x', 'title': 'Blocked ' + TAG, 'body': 'x'})
    except (urllib.error.HTTPError, AttributeError):
        pass
    check('a signed-out device cannot start a topic',
          num('SELECT COUNT(*) FROM topics') == topics_before and num('SELECT COUNT(*) FROM posts') == posts_before)
    check('content stays visible under the member name until erasure',
          m in get(session(), '/topic/x.t%d' % topic_id)[2])

    # --- signing in while pending shows only a cancel page --------------------
    held = session()
    _, _, lf = get(held, '/login')
    post(held, '/login', {'csrf': csrf(lf), 'login': m, 'password': PASSWORD})
    _, final, body = get(held, '/login/erasure')
    check('a correct sign-in lands on the cancel page', 'Erasure pending' in body and final.endswith('/login/erasure'), final)
    check('the visitor is not signed in', not signed_in(held))
    check('another page does not open to them', 'Log out' not in get(held, '/settings/profile')[2])
    bad = session()
    _, _, lf = get(bad, '/login')
    check('a wrong password still just fails',
          'Invalid login' in post(bad, '/login', {'csrf': csrf(lf), 'login': m, 'password': 'nope'})[1])
    check('the account is still pending', is_pending(mid))

    # --- cancelling from the page restores everything --------------------------
    _, _, body = get(held, '/login/erasure')
    post(held, '/login/erasure', {'csrf': csrf(body)})
    check('cancelling from the page clears the pending state', not is_pending(mid))
    check('cancelling signs the member in', signed_in(held))
    check('cancelling restores the account exactly', user_row(mid) == snapshot, user_row(mid))
    check('the dead cancel link no longer works',
          'Keep my account' not in get(session(), '/erase-account/cancel?token=' + token)[2])

    # --- cancelling from the emailed link: once, and it expires -----------------
    request_erasure(held)
    token2 = cancel_token(m + '@example.test')
    check('a second request mails a different link', token2 not in ('', token))
    anon = session()
    status, _, page = get(anon, '/erase-account/cancel?token=' + token2)
    check('opening the link only shows a confirm button (a GET never cancels)',
          'Keep my account' in page and is_pending(mid))
    post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': token2})
    check('confirming cancels', not is_pending(mid))
    check('the link was marked used',
          num("SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d AND used_at IS NOT NULL" % mid) >= 2)
    request_erasure(member_session(m))
    token3 = cancel_token(m + '@example.test')
    page = get(anon, '/erase-account/cancel?token=' + token3)[2]
    sql("UPDATE erasure_cancels SET used_at=NOW() WHERE token_hash=SHA2('%s',256)" % token3)
    post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': token3})
    check('a used link is refused and nothing changes', is_pending(mid))
    sql("UPDATE erasure_cancels SET used_at=NULL, expires_at=NOW() - INTERVAL 1 MINUTE WHERE token_hash=SHA2('%s',256)" % token3)
    post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': token3})
    check('an expired link is refused and nothing changes', is_pending(mid))
    check('a made-up token is refused',
          'invalid' in post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': 'f' * 64})[1].lower())

    # --- session state from a hold cannot outlive a normal sign-in (#306) ----
    hp = 'sxh' + STAMP
    hp_id = mkmember(hp)
    made.append(hp_id)
    request_erasure(member_session(hp))
    hb = session()
    _, _, lf = get(hb, '/login')
    before_hold = session_id(hb)
    post(hb, '/login', {'csrf': csrf(lf), 'login': hp, 'password': PASSWORD})
    held_id = session_id(hb)
    check('starting an erasure hold rotates the session id',
          before_hold != '' and held_id != '' and before_hold != held_id,
          '%s -> %s' % (before_hold, held_id))
    check('the held browser sees only the cancel page',
          'Erasure pending' in get(hb, '/login/erasure')[2])

    # The same browser then signs in as another account and signs out.
    bystander = 'sxj' + STAMP
    bystander_id = mkmember(bystander)
    made.append(bystander_id)
    _, _, lf = get(hb, '/login')
    post(hb, '/login', {'csrf': csrf(lf), 'login': bystander, 'password': PASSWORD})
    check('the normal sign-in replaces the held visitor', signed_in(hb))
    home = get(hb, '/')[2]
    post(hb, '/logout', {'csrf': csrf(home)})
    check('the ordinary account signed out', not signed_in(hb))
    _, _, lf = get(hb, '/login')
    post(hb, '/login/erasure', {'csrf': csrf(lf)})
    check('a stale hold cannot cancel after another account signed in and out',
          is_pending(hp_id) and not signed_in(hb))

    out, err = php('\\RetroBB\\Core\\Auth::startSession(); '
                   '$_SESSION["erasure_cancel"] = ["uid" => 1]; '
                   '\\RetroBB\\Core\\Auth::logout(); '
                   'echo isset($_SESSION["erasure_cancel"]) ? "set" : "unset"; session_destroy();')
    check('signing out clears a left-over erasure hold', out == 'unset', out + err)

    # --- a failing database leaves a trace (CODING_STANDARDS) -------------------
    broken = ('class BadPdo extends \\PDO { public function __construct() {} '
              'public function prepare(string $q, array $o = []): \\PDOStatement|false { throw new \\RuntimeException("boom-db"); } '
              'public function query(string $q, ?int $m = null, mixed ...$a): \\PDOStatement|false { throw new \\RuntimeException("boom-db"); } } '
              '$p = new \\ReflectionProperty(\\RetroBB\\Core\\Db::class, "pdo"); $p->setValue(null, new BadPdo()); ')
    out, err = php(broken + 'echo json_encode([\\RetroBB\\Models\\PendingErasure::listPending(), '
                   '\\RetroBB\\Models\\PendingErasure::checkToken(str_repeat("a", 64)), '
                   '\\RetroBB\\Models\\PendingErasure::cancelWithToken(str_repeat("a", 64)), '
                   '\\RetroBB\\Models\\PendingErasure::cancelSignedIn(1)]); '
                   '\\RetroBB\\Models\\PendingErasure::processAllDue(); echo "|".\\RetroBB\\Models\\PendingErasure::processIfDue(1);')
    check('a failing database keeps the old return values', out.startswith('[[],false,null,false]'), out + err)
    for what in ('pending list', 'cancel token lookup', 'cancel with token', 'cancel after sign-in',
                 'due-erasure scan', 'erase lock'):
        check('the "%s" failure is logged' % what, what in err and 'boom-db' in err, err[-300:])

    # --- throttles --------------------------------------------------------------
    sql("UPDATE erasure_cancels SET expires_at=NOW() + INTERVAL 14 DAY WHERE token_hash=SHA2('%s',256)" % token3)
    for _ in range(10):
        post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': 'e' * 64})
    post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': token3})
    check('ten bad tokens block the address, even for a good one', is_pending(mid))
    sql("DELETE FROM login_attempts WHERE ip LIKE '%|erasure-cancel'")
    post(anon, '/erase-account/cancel', {'csrf': csrf(page), 'token': token3})
    check('after the pause the good token works', not is_pending(mid))
    sql("DELETE FROM login_attempts WHERE ip LIKE '%|erasure-cancel'")
    issued = num('SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d' % mid)
    request_erasure(member_session(m))
    check('a fourth request within the hour is refused',
          issued >= 3 and not is_pending(mid) and num('SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d' % mid) == issued)

    # --- the emailed erase-now link ---------------------------------------------
    n = 'sxn' + STAMP
    nid = mkmember(n)
    made.append(nid)
    addr = n + '@example.test'
    request_erasure(member_session(n))
    keep1, now1 = cancel_token(addr), now_token(addr)
    check('the email carries a second, different erase-now token', now1 != '' and now1 != keep1)
    check('the erase-now link is built from the Board URL', BOARD_URL + '/erase-account/now?token=' in mail_text())
    check('only the hash of the erase-now token is stored',
          num("SELECT COUNT(*) FROM erasure_cancels WHERE user_id=%d AND erase_hash=SHA2('%s',256)" % (nid, now1)) == 1
          and now1 not in sql('SELECT * FROM erasure_cancels WHERE user_id=%d' % nid))
    html = mail_text().rsplit('[html]', 1)[-1]
    check('the formatted version links to both pages with the same tokens',
          'href="%s/erase-account/cancel?token=%s"' % (BOARD_URL, keep1) in html
          and 'href="%s/erase-account/now?token=%s"' % (BOARD_URL, now1) in html)
    # The message as handed to sendmail, read back by a standard mail parser.
    r = subprocess.run(
        ['docker', 'exec', NAME, 'php', '-d', 'sendmail_path="cat 1>&2"', '-r',
         'require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app"); '
         '\\RetroBB\\Core\\Mail::sendMessage("a@example.test", "Subj", ["heading" => "Hi", "intro" => "Plain <i>Zoë</i>", '
         '"sections" => [["code" => "123456"], ["title" => "Go", "link" => "https://b.example/k?a=1&b=2", "button" => "Go on"]], '
         '"footer" => ["Bye"]]);'],
        capture_output=True)
    msg = email.message_from_bytes(r.stderr, policy=email.policy.default)
    parts = [(p.get_content_type(), p.get_content()) for p in msg.iter_parts()]
    check('the mail carries plain text first, then HTML',
          msg.get_content_type() == 'multipart/alternative' and [p[0] for p in parts] == ['text/plain', 'text/html'], r.stderr[:300])
    check('both versions survive the trip with the same content, escaped in the HTML',
          len(parts) == 2 and parts[0][1].split() == 'Plain <i>Zoë</i> 123456 GO https://b.example/k?a=1&b=2 Bye'.split()
          and '&lt;i&gt;Zoë&lt;/i&gt;' in parts[1][1] and '>123456<' in parts[1][1]
          and 'href="https://b.example/k?a=1&amp;b=2"' in parts[1][1] and 'Bye' in parts[1][1], parts)
    out, err = php('echo json_encode(\\RetroBB\\Core\\Mail::html(["heading" => [], "intro" => ""]));')
    check('an HTML version that cannot be rendered falls back to plain text, and is logged',
          out.endswith('null') and 'not rendered' in err, out[-200:] + err[-200:])
    anon = session()
    status, _, page = get(anon, '/erase-account/now?token=' + now1)
    check('opening the erase-now link erases nothing', status == 200 and is_pending(nid))
    check('it names the account and says it is immediate and final',
          n in page and 'immediately' in page and 'cannot be undone' in page)
    form = {'csrf': csrf(page)}

    def erase_now(token):
        return post(anon, '/erase-account/now', dict(form, token=token))[1]

    def keep(token):
        return post(anon, '/erase-account/cancel', dict(form, token=token))[1]

    check('the cancel token does not open the erase-now page',
          'type="hidden" name="token"' not in get(anon, '/erase-account/now?token=' + keep1)[2])
    check('the erase-now token does not open the cancel page',
          'Keep my account' not in get(anon, '/erase-account/cancel?token=' + now1)[2])
    erase_now(keep1)
    check('the cancel token cannot erase', exists(nid) and is_pending(nid))
    keep(now1)
    check('the erase-now token cannot cancel', is_pending(nid))
    post(anon, '/erase-account/now', {'csrf': 'stale', 'token': now1})
    check('a POST without a valid form token erases nothing', exists(nid) and is_pending(nid))
    keep(keep1)
    check('cancelled before erasing', exists(nid) and not is_pending(nid))
    erase_now(now1)
    check('cancelling from the link kills the erase-now link', exists(nid))
    request_erasure(member_session(n))
    keep2, now2 = cancel_token(addr), now_token(addr)
    erase_now(now1)
    keep(keep1)
    check('asking again does not revive the old links', exists(nid) and is_pending(nid) and now2 not in ('', now1))
    held = session()
    _, _, lf = get(held, '/login')
    post(held, '/login', {'csrf': csrf(lf), 'login': n, 'password': PASSWORD})
    body = get(held, '/login/erasure')[2]
    check('the signed-in pending page points at the email and has no erase button',
          'email' in body and 'erase-account/now' not in body and body.count('Cancel erasure and keep') == 1)
    post(held, '/login/erasure', {'csrf': csrf(body)})
    request_erasure(held)
    now3 = now_token(addr)
    erase_now(now2)
    check('cancelling after sign-in kills the erase-now link too', exists(nid) and is_pending(nid))
    sql("UPDATE erasure_cancels SET expires_at=NOW() - INTERVAL 1 MINUTE WHERE erase_hash=SHA2('%s',256)" % now3)
    erase_now(now3)
    check('an expired erase-now link is refused', exists(nid))
    sql("UPDATE erasure_cancels SET expires_at=NOW() + INTERVAL 14 DAY WHERE erase_hash=SHA2('%s',256)" % now3)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%|erasure-now'")
    for _ in range(10):
        erase_now('e' * 64)
    erase_now(now3)
    check('ten bad tokens block the address, even for a good one', exists(nid))
    check('that does not block cancel links from the same address',
          num("SELECT COUNT(*) FROM login_attempts WHERE ip LIKE '%|erasure-cancel'") <= 1)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%|erasure-now' OR ip LIKE '%|erasure-cancel'")
    # Refused by the routine: nothing changes and both links stay usable.
    sql('UPDATE users SET is_super=1 WHERE id=%d' % nid)
    body = erase_now(now3)
    check('a refused erasure says so and changes nothing',
          exists(nid) and is_pending(nid) and 'could not be erased' in body)
    sql('UPDATE users SET is_super=0 WHERE id=%d' % nid)
    before = erased_count()
    body = erase_now(now3)
    check('confirming erases at once, through the erasure routine',
          not exists(nid) and erased_count() == before + 1 and 'has been erased' in body)
    body = erase_now(now3)
    check('the link works once', erased_count() == before + 1 and 'has been erased' not in body)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%|erasure-now'")

    # --- overdue erasures run from ordinary page views, at most hourly ----------
    guest = session()
    v = 'sxv' + STAMP
    vid = mkmember(v)
    made.append(vid)
    make_pending(vid, 15)
    set_sweep(600)
    status, _, _ = get(guest, '/')
    check('within the hour a page view does not check', status == 200 and exists(vid))
    set_sweep(3700)
    before = erased_count()
    status, _, body = get(guest, '/')
    get(guest, '/login')
    check('after an hour a guest page view erases an overdue account',
          not exists(vid) and erased_count() == before + 1)
    check('the visitor still gets the whole page', status == 200 and '</html>' in body)
    stamp = num("SELECT `value` FROM settings WHERE `key`='erasure_sweep_at'")
    check('the check records when it ran', abs(time.time() - stamp) < 60, stamp)

    refused = mkmember('sxs' + STAMP, 'admin', 1)
    made.append(refused)
    make_pending(refused, 20)
    waiting = mkmember('sxw' + STAMP)
    made.append(waiting)
    make_pending(waiting, 15)
    fresh = mkmember('sxy' + STAMP)
    made.append(fresh)
    make_pending(fresh, 13)
    set_sweep(None)
    for _ in range(4):
        get(guest, '/')
    check('a refused member stays and does not hold up the next one', exists(refused) and not exists(waiting))
    check('a member still inside the 14 days is left alone', is_pending(fresh))
    check('a refused member is tried once, not on every page view', refusals_logged(refused) == 1, refusals_logged(refused))
    sql('UPDATE users SET erasure_requested_at=NULL WHERE id=%d' % refused)

    both = mkmember('sxz' + STAMP)
    made.append(both)
    make_pending(both, 15)
    set_sweep(3700)
    before = erased_count()
    sweeps = [threading.Thread(target=php, args=('\\RetroBB\\Models\\PendingErasure::sweep();',)) for _ in range(4)]
    for t in sweeps:
        t.start()
    for t in sweeps:
        t.join()
    check('concurrent page-view checks erase once', not exists(both) and erased_count() == before + 1)
    out, err = php(broken + '\\RetroBB\\Models\\PendingErasure::sweep(); echo "alive";')
    check('a failing check never breaks the page and is logged', out == 'alive' and 'page-view check failed' in err, out + err)
    set_sweep(0)   # the sections below name their own trigger

    # --- after 14 days: a sign-in attempt erases, exactly once ------------------
    due = 'sxd' + STAMP
    due_id = mkmember(due)
    made.append(due_id)
    dop = member_session(due)
    _, _, form = get(dop, '/new-topic/%d' % FORUM)
    post(dop, '/new-topic/%d' % FORUM, {'csrf': csrf(form), 'title': 'Due topic ' + TAG, 'body': 'Due body ' + TAG})
    due_topic = num("SELECT id FROM topics WHERE title='Due topic %s'" % TAG)
    make_pending(due_id, 13)
    before = erased_count()
    attempt = session()
    _, _, lf = get(attempt, '/login')
    post(attempt, '/login', {'csrf': csrf(lf), 'login': due, 'password': PASSWORD})
    check('not yet due at 13 days: the member still exists', num('SELECT COUNT(*) FROM users WHERE id=%d' % due_id) == 1)
    make_pending(due_id, 15)
    attempt = session()
    _, _, lf = get(attempt, '/login')
    body = post(attempt, '/login', {'csrf': csrf(lf), 'login': due, 'password': PASSWORD})[1]
    check('the first sign-in attempt after 14 days erases the member',
          num('SELECT COUNT(*) FROM users WHERE id=%d' % due_id) == 0 and erased_count() == before + 1)
    check('the attempt then reads as an ordinary failed login', 'Invalid login' in body)
    check('their topic now belongs to the Deleted user',
          num('SELECT user_id FROM topics WHERE id=%d' % due_topic) == sentinel)

    # Two concurrent triggers (separate processes, separate connections) erase once.
    race = 'sxr' + STAMP
    race_id = mkmember(race)
    made.append(race_id)
    make_pending(race_id, 20)
    hook = ('\\RetroBB\\Core\\Hooks::add_action("member_erased", function ($id) { '
            '\\RetroBB\\Core\\Db::pdo()->prepare("INSERT INTO settings (`key`,`value`) VALUES (?,?)")'
            '->execute(["zz_%s_" . bin2hex(random_bytes(4)), (string) $id]); });' % TAG)
    before = erased_count()
    outs = []

    def trigger():
        outs.append(php(hook + ' echo json_encode(\\RetroBB\\Models\\PendingErasure::processIfDue(%d));' % race_id))

    def http_trigger():
        s = session()
        _, _, f = get(s, '/login')
        try:
            post(s, '/login', {'csrf': csrf(f), 'login': race, 'password': PASSWORD})
        except urllib.error.HTTPError:
            pass

    threads = [threading.Thread(target=trigger) for _ in range(3)] + [threading.Thread(target=http_trigger)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check('concurrent triggers erased the member exactly once',
          num('SELECT COUNT(*) FROM users WHERE id=%d' % race_id) == 0 and erased_count() == before + 1,
          '%d new erase_member rows' % (erased_count() - before))
    check('every trigger saw the member gone', all(o[0] == 'true' for o in outs), outs)
    check('the member_erased hook fired once from the three PHP triggers',
          num("SELECT COUNT(*) FROM settings WHERE `key` LIKE 'zz_%s_%%'" % TAG) <= 1)
    sql("DELETE FROM settings WHERE `key` LIKE 'zz_%s_%%'" % TAG)

    # --- a cancellation that commits between decision and run wins (#305) ---
    # process() holds the named lock, decides, then calls Erasure::run(), which
    # locks the user row; cancellation clears erasure_requested_at. The pause
    # is the existing $allowed callback seam on the private process() method,
    # reached with reflection in this CLI check (no production test hook): it
    # runs after the decision and before the run. The cancellation commits
    # there, so the re-check under the locked row must refuse the erasure.
    race_cancel = 'sxc' + STAMP
    race_cancel_id = mkmember(race_cancel)
    made.append(race_cancel_id)
    make_pending(race_cancel_id, 3)
    snippet = (
        '$id = %d;'
        '$m = new \\ReflectionMethod(\\RetroBB\\Models\\PendingErasure::class, "process");'
        '$cancelled = null;'
        '$res = $m->invoke(null, $id, $id, function (array $user) use (&$cancelled, $id): bool {'
        ' $cancelled = \\RetroBB\\Models\\PendingErasure::cancelSignedIn($id); return true; });'
        'echo json_encode(["cancelled" => $cancelled, "ran" => $res ? $res->ran : null, '
        '"refusal" => $res ? $res->refusal : null]);'
    ) % race_cancel_id
    out, err = php(snippet)
    try:
        race_res = json.loads(out.split('\n')[-1])
    except ValueError:
        race_res = {}
    check('the race fixture cancelled between decision and run',
          race_res.get('cancelled') is True, out + err)
    check('a cancellation that wins the race prevents the erasure',
          race_res.get('ran') is False and race_res.get('refusal') == 'not_due', race_res)
    check('the cancelled member still exists and is no longer pending',
          exists(race_cancel_id) and not is_pending(race_cancel_id))

    # A cancellation from another request waits for that same named lock.
    lock_id = mkmember('sxl' + STAMP)
    made.append(lock_id)
    make_pending(lock_id, 3)
    lock_name = 'retrobb_erase_%d' % lock_id
    marker = os.path.join(ROOT, 'storage', 'zz_lock_' + STAMP)
    release = os.path.join(ROOT, 'storage', 'zz_unlock_' + STAMP)
    marker_in = '/app/storage/zz_lock_' + STAMP
    release_in = '/app/storage/zz_unlock_' + STAMP
    holder = subprocess.Popen(
        ['docker', 'exec', NAME, 'php', '-r',
         'require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app");'
         '$pdo = \\RetroBB\\Core\\Db::pdo();'
         '$st = $pdo->prepare("SELECT GET_LOCK(?, 0)"); $st->execute([%s]);'
         'file_put_contents(%s, "1");'
         'for ($i = 0; $i < 400 && !file_exists(%s); $i++) { usleep(25000); }'
         '$pdo->prepare("SELECT RELEASE_LOCK(?)")->execute([%s]);'
         % (repr(lock_name).replace("'", '"'), repr(marker_in).replace("'", '"'),
            repr(release_in).replace("'", '"'), repr(lock_name).replace("'", '"'))],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cancel_out = []
    try:
        for _ in range(100):
            if os.path.exists(marker):
                break
            time.sleep(0.05)
        check('the lock fixture holder acquired the erasure lock', os.path.exists(marker))
        waiter = threading.Thread(target=lambda: cancel_out.append(
            php('echo json_encode(\\RetroBB\\Models\\PendingErasure::cancelSignedIn(%d));' % lock_id)))
        waiter.start()
        time.sleep(0.7)
        check('cancellation waits while the erasure trigger holds the lock',
              is_pending(lock_id), pending_at(lock_id))
        open(release, 'w').close()
        waiter.join(15)
    finally:
        open(release, 'w').close()
        holder.wait(timeout=15)
        for path in (marker, release):
            if os.path.exists(path):
                os.remove(path)
    check('the waiting cancellation succeeds once the lock is released',
          bool(cancel_out) and cancel_out[0][0] == 'true' and not is_pending(lock_id),
          cancel_out)

    # --- AdminCP: the page processes due members, lists the rest, Run now ------
    page_due = 'sxp' + STAMP
    page_due_id = mkmember(page_due)
    made.append(page_due_id)
    make_pending(page_due_id, 16)
    early = 'sxe' + STAMP
    early_id = mkmember(early)
    made.append(early_id)
    make_pending(early_id, 3)
    before = erased_count()
    _, _, listing = get(admin, '/admin/erasures')
    check('loading the AdminCP page erases a due member',
          num('SELECT COUNT(*) FROM users WHERE id=%d' % page_due_id) == 0 and erased_count() == before + 1)
    pending_row = next((block for block in listing.split('<div class="recent-row"') if early in block), '')
    check('it lists who is pending and since when',
          early in listing and 'asked 3 days ago' in pending_row and '<time' in pending_row)
    check('it does not list the member it just erased', page_due not in listing)
    check('a member of the board cannot open the page',
          get(member_session('sxm' + STAMP), '/admin/erasures')[0] == 403)
    post(admin, '/admin/erasures/%d/run' % early_id, {'csrf': csrf(listing)})
    check('Run now erases before the period ends', num('SELECT COUNT(*) FROM users WHERE id=%d' % early_id) == 0)
    check('Run now credits the admin in the modlog',
          num("SELECT COUNT(*) FROM modlog WHERE action='erase_member' AND actor_id=%d" %
              num("SELECT id FROM users WHERE username='admin'")) >= 1)
    check('Run now refuses a member who is not pending',
          'not pending' in post(admin, '/admin/erasures/%d/run' % mid, {'csrf': csrf(get(admin, '/admin/erasures')[2])})[1].lower()
          and num('SELECT COUNT(*) FROM users WHERE id=%d' % mid) == 1)

finally:
    for uid in demoted:
        sql("UPDATE users SET user_group='admin' WHERE id=%d" % uid)
    ids = ','.join(str(i) for i in made) or '0'
    sql("DELETE FROM topics WHERE title LIKE '%%%s'" % TAG)
    sql("DELETE p FROM posts p LEFT JOIN topics t ON t.id=p.topic_id WHERE t.id IS NULL OR p.body_bbcode LIKE '%%%s'" % TAG)
    # Raw deletes bypass the model: put the forum counters the pages read back.
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM "
        "(SELECT id, forum_id, deleted, last_post_at FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0 "
        "ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1)")
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM "
        "(SELECT id, forum_id, deleted FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0)")
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM "
        "(SELECT p.topic_id, p.id, p.deleted, t.deleted AS tdel FROM posts p JOIN topics t ON t.id=p.topic_id) p "
        "WHERE p.tdel=0 AND p.deleted=0 AND p.topic_id IN (SELECT id FROM topics WHERE forum_id=f.id))")
    sql("DELETE FROM modlog WHERE actor_id IN (%s)" % ids)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%|%s%%' OR ip LIKE '%%|erasure-cancel' OR ip LIKE '%%|erasure-now'" % TAG.lower())
    sql("DELETE FROM users WHERE id IN (%s)" % ids)
    # The Deleted user's own post count followed the raw deletes above.
    php('\\RetroBB\\Models\\Topic::recountUsers([\\RetroBB\\Core\\DeletedUser::id()]);')
    sql("DELETE FROM settings WHERE `key` LIKE 'zz_%s_%%'" % TAG)
    if board_url_before == '':
        set_board_url('')
    else:
        set_board_url(board_url_before)
    if not had_flag and os.path.exists(FLAG):
        os.remove(FLAG)
    if os.path.exists(MAIL) and not had_flag:
        os.remove(MAIL)

finish()
