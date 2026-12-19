"""Member data export (issue #190, spec #184, docs/privacy.md).

POST /settings/export, after the password is entered again, answers with a
JSON download of the member's own personal data, once per 24 hours. This suite
drives the real route over HTTP and asserts the file's contents against rows it
planted itself, including that no secret and no other member's data leaks.

Self-contained: it makes two members, their content and a fixture plugin, and
removes all of it in `finally`.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, csrf, login, sql, ROOT, BASE

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
ME = 'exm' + STAMP
OTHER = 'exo' + STAMP
PW = 'password123'
PLUG = 'zz190-export-' + STAMP
PDIR = os.path.join(ROOT, 'plugins', PLUG)
MARK = 'zz190' + STAMP
SECRET = 'SECRETVALUE' + STAMP


def q(v):
    if v is None:
        return 'NULL'
    if isinstance(v, int):
        return str(v)
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def ins(table, **cols):
    out = sql('INSERT INTO `%s` (%s) VALUES (%s); SELECT LAST_INSERT_ID()' % (
        table, ','.join('`%s`' % c for c in cols), ','.join(q(v) for v in cols.values())))
    return int(out.split('\n')[-1] or 0)


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0])
    except (ValueError, IndexError):
        return -1


def export(op, password, page='/settings/profile'):
    """POST the export form with a token scraped from the settings page.
    Returns (status, headers, body); an HTTP error returns its code, not a raise."""
    _, _, html = get(op, page)
    data = urllib.parse.urlencode({'csrf': csrf(html), 'password': password}).encode()
    try:
        r = op.open(urllib.request.Request(BASE + '/settings/export', data=data))
        return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def make_member(name):
    r = subprocess.run(['docker', 'exec', NAME, 'php', '-r',
                        'require "/app/core/helpers.php"; echo password_hash_safe("%s");' % PW],
                       capture_output=True, text=True)
    h = (r.stdout or '').strip()
    assert h.startswith('$'), r.stderr
    return ins('users', username=name, email=name + '@example.com', password_hash=h,
               user_group='member', email_verified=1, created_at='2024-01-02 03:04:05',
               bio='bio ' + MARK, passwd_salt=SECRET + 'salt')


def clean():
    sql("DELETE FROM users WHERE username IN (%s,%s)" % (q(ME), q(OTHER)))
    sql("DELETE FROM plugins WHERE name=%s" % q(PLUG))
    shutil.rmtree(PDIR, ignore_errors=True)


uid = oid = 0
try:
    uid, oid = make_member(ME), make_member(OTHER)
    sql("DELETE FROM modlog WHERE detail LIKE '%%%s%%'" % MARK)
    forum = num("SELECT id FROM forums ORDER BY id LIMIT 1")
    now = '2024-05-06 07:08:09'
    tid = ins('topics', forum_id=forum, user_id=uid, title='Topic ' + MARK, created_at=now, last_post_at=now,
              last_post_user_id=uid)
    pid = ins('posts', topic_id=tid, user_id=uid, body_bbcode='[b]source ' + MARK + '[/b]',
              body_html='<b>html</b>', created_at=now)
    opid = ins('posts', topic_id=tid, user_id=oid, body_bbcode='other post ' + MARK,
               body_html='x', created_at=now)
    ins('pms', sender_id=uid, recipient_id=oid, subject='sent ' + MARK, body_bbcode='sent body',
        body_html='x', created_at=now)
    ins('pms', sender_id=oid, recipient_id=uid, subject='got ' + MARK, body_bbcode='got body',
        body_html='x', created_at=now)
    ins('pms', sender_id=oid, recipient_id=uid, subject='binned ' + MARK, body_bbcode='x', body_html='x',
        created_at=now, recipient_deleted=1)
    ins('post_reactions', post_id=opid, user_id=uid, reaction='like', created_at=now)
    ins('post_reactions', post_id=pid, user_id=oid, reaction='like', created_at=now)
    ins('notifications', user_id=uid, actor_id=oid, type='mention', topic_id=tid, post_id=opid,
        created_at=now, detail='alert ' + MARK)
    ins('pm_drafts', user_id=uid, to_name=OTHER, subject='draft ' + MARK, body_bbcode='draft body',
        created_at=now, updated_at=now)
    ins('warnings', user_id=uid, warned_by=oid, reason='warn ' + MARK, created_at=now)
    ins('bans', user_id=uid, banned_by=oid, reason='ban ' + MARK, created_at=now,
        lifted_at='2024-06-01 00:00:00')  # lifted: an active ban would stop the login
    ins('reports', post_id=opid, topic_id=tid, reporter_id=uid, reason='filed ' + MARK, created_at=now)
    ins('reports', post_id=pid, topic_id=tid, reporter_id=oid, reason='about me ' + MARK, created_at=now)
    ins('modlog', actor_id=oid, action='warn', target_type='user', target_id=uid, detail='modlog ' + MARK,
        created_at=now)
    ins('mfa_recovery_codes', user_id=uid, code_hash='f' * 56 + 'deadbeef', created_at=now)
    ins('remember_tokens', user_id=uid, selector='a' * 32, validator_hash='b' * 56 + 'cafebabe',
        expires_at='2099-01-01 00:00:00', created_at=now)

    # Fixture plugin: one section, one that throws, one that returns junk.
    os.makedirs(PDIR)
    with open(os.path.join(PDIR, 'plugin.json'), 'w') as f:
        f.write('{"id":"%s","name":"%s","version":"0","description":"export probe","author":"test"}' % (PLUG, PLUG))
    with open(os.path.join(PDIR, 'bootstrap.php'), 'w') as f:
        f.write("""<?php
declare(strict_types=1);
// Test fixture (scripts/exporttest.py). Never ship.
use RetroBB\\Core\\Hooks;
Hooks::add_filter('member_export', function (array $sections, int $userId): array {
    $sections['zz190_notes'] = ['for_user' => $userId, 'note' => 'plugin section'];
    return $sections;
});
Hooks::add_filter('member_export', function (array $sections, int $userId): array {
    throw new \\RuntimeException('boom-%s');
});
Hooks::add_filter('member_export', function (array $sections, int $userId): array {
    $sections['zz190_after'] = true;
    return $sections;
}, 20);
""" % STAMP)
    sql("INSERT INTO plugins (name, enabled) VALUES (%s, 1) ON DUPLICATE KEY UPDATE enabled=1" % q(PLUG))

    anon = session()
    op = session()
    login(op, ME, PW)
    check('probe member signed in', 'Log out' in get(op, '/')[2])
    _, _, settings = get(op, '/settings/profile')
    check('account settings offers the download', 'action="/settings/export"' in settings.replace(BASE, '')
          or '/settings/export' in settings)

    # Guest: no export, no data.
    try:
        r = anon.open(urllib.request.Request(BASE + '/settings/export', data=b'csrf=x&password=' + PW.encode()))
        landed = r.url
        body = r.read().decode()
    except urllib.error.HTTPError as e:
        landed, body = str(e.code), e.read().decode()
    check('guest is sent to log in, no data', '/login' in landed and ('Topic ' + MARK) not in body, landed)

    # A member with a second factor must have proved it recently: a stolen
    # session alone gets nothing. (The factor is planted after the login, which
    # would otherwise have asked for it.)
    ins('mfa_credentials', user_id=uid, factor_type='totp', secret_ciphertext=SECRET + 'totp', created_at=now)
    st, hd, body = export(op, PW)
    check('second factor not proven recently: no data',
          'json' not in (hd.get('Content-Type') or '').lower() and ('Topic ' + MARK) not in body, st)
    check('step-up refusal does not start the clock',
          sql("SELECT last_export_at IS NULL FROM users WHERE id=%d" % uid) == '1')
    sql("DELETE FROM mfa_credentials WHERE user_id=%d" % uid)

    # Wrong password refused, nothing stored, rate limit untouched.
    st, hd, body = export(op, 'not-the-password')
    check('wrong password refused: no JSON download', 'json' not in (hd.get('Content-Type') or '').lower()
          and ('Topic ' + MARK) not in body, hd.get('Content-Type'))
    check('wrong password does not start the 24 hour clock',
          sql("SELECT last_export_at IS NULL FROM users WHERE id=%d" % uid) == '1')
    st, hd, body = export(op, '')
    check('empty password refused', ('Topic ' + MARK) not in body)

    # Right password: a direct JSON download.
    st, hd, body = export(op, PW)
    ctype = (hd.get('Content-Type') or '').lower()
    check('export answers 200', st == 200, st)
    check('content type is JSON', ctype.startswith('application/json'), ctype)
    check('served as an attachment', 'attachment' in (hd.get('Content-Disposition') or '').lower()
          and '.json' in (hd.get('Content-Disposition') or ''), hd.get('Content-Disposition'))
    check('not cacheable', 'no-store' in (hd.get('Cache-Control') or '').lower(), hd.get('Cache-Control'))
    try:
        data = json.loads(body)
    except ValueError as e:
        data = {}
        check('body is valid JSON', False, str(e))
    else:
        check('body is valid JSON', isinstance(data, dict))

    core = ['profile', 'topics', 'posts', 'messages', 'reactions', 'alerts', 'drafts', 'warnings', 'bans', 'reports']
    check('exactly the documented sections',
          set(data) == set(core) | {'exported_at', 'plugins', 'skipped_plugins'}, sorted(data))

    prof = data.get('profile', {})
    check('profile: username, email, bio, joined, group',
          prof.get('username') == ME and prof.get('email') == ME + '@example.com'
          and prof.get('bio') == 'bio ' + MARK and prof.get('joined') == '2024-01-02 03:04:05'
          and prof.get('group') == 'member', prof)
    check('profile has an avatar_url key', 'avatar_url' in prof, prof)
    check('topics: own topic', [t.get('title') for t in data.get('topics', [])] == ['Topic ' + MARK], data.get('topics'))
    check('posts: own post with BBCode source, not the other member\'s',
          [p.get('body_bbcode') for p in data.get('posts', [])] == ['[b]source ' + MARK + '[/b]'], data.get('posts'))
    msgs = {m.get('subject'): m for m in data.get('messages', [])}
    check('messages: sent and received, not the one binned',
          set(msgs) == {'sent ' + MARK, 'got ' + MARK}, sorted(msgs))
    check('messages: direction, other party username and body',
          msgs.get('sent ' + MARK, {}).get('direction') == 'sent'
          and msgs.get('sent ' + MARK, {}).get('with') == OTHER
          and msgs.get('got ' + MARK, {}).get('direction') == 'received'
          and msgs.get('got ' + MARK, {}).get('body_bbcode') == 'got body', msgs)
    check('reactions given only', [r.get('post_id') for r in data.get('reactions', [])] == [opid], data.get('reactions'))
    check('alerts received', [a.get('detail') for a in data.get('alerts', [])] == ['alert ' + MARK], data.get('alerts'))
    check('drafts', [d.get('subject') for d in data.get('drafts', [])] == ['draft ' + MARK], data.get('drafts'))
    check('warnings against the member', [w.get('reason') for w in data.get('warnings', [])] == ['warn ' + MARK],
          data.get('warnings'))
    check('bans against the member', [b.get('reason') for b in data.get('bans', [])] == ['ban ' + MARK],
          data.get('bans'))
    check('reports the member filed, not reports about them',
          [r.get('reason') for r in data.get('reports', [])] == ['filed ' + MARK], data.get('reports'))

    hash_ = sql("SELECT password_hash FROM users WHERE id=%d" % uid)
    for label, needle in (('password hash', hash_), ('salt', SECRET), ('mfa secret', SECRET + 'totp'),
                          ('recovery code hash', 'deadbeef'), ('remember token', 'cafebabe'),
                          ('mod log', 'modlog ' + MARK), ('report about them', 'about me ' + MARK),
                          ('other member\'s email', OTHER + '@example.com'),
                          ('other member\'s post', 'other post ' + MARK), ('the binned message', 'binned')):
        check('never contains the %s' % label, needle not in body)
    check('no password_hash/secret keys', not any(k in body for k in ('password_hash', 'secret_ciphertext', 'code_hash')))

    # Plugin hook.
    check('plugin section included', data.get('plugins', {}).get('zz190_notes', {}).get('for_user') == uid
          and data.get('plugins', {}).get('zz190_after') is True, data.get('plugins'))
    skipped = data.get('skipped_plugins', [])
    check('throwing plugin is skipped and noted, without its message',
          len(skipped) == 1 and 'callback' in skipped[0], skipped)
    check('skipped note does not leak the exception text', ('boom-' + STAMP) not in body, skipped)

    # Rate limit: stored, and a second request within 24 hours is refused.
    check('last export time recorded', num("SELECT last_export_at IS NOT NULL FROM users WHERE id=%d" % uid) == 1)
    st, hd, body2 = export(op, PW)
    check('second request within 24 hours refused', 'json' not in (hd.get('Content-Type') or '').lower()
          and ('Topic ' + MARK) not in body2 and 'once every 24 hours' in body2, (st, hd.get('Content-Type')))
    sql("UPDATE users SET last_export_at='%s' WHERE id=%d" % (
        time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(time.time() - 23 * 3600)), uid))
    st, hd, body2 = export(op, PW)
    check('still refused 23 hours later', ('Topic ' + MARK) not in body2)
    sql("UPDATE users SET last_export_at='%s' WHERE id=%d" % (
        time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(time.time() - 25 * 3600)), uid))
    st, hd, body2 = export(op, PW)
    check('allowed again after 24 hours', st == 200 and MARK in body2
          and (hd.get('Content-Type') or '').lower().startswith('application/json'), st)

    # Someone else's limit is their own.
    other = session()
    login(other, OTHER, PW)
    st, hd, body3 = export(other, PW)
    check('another member is not limited by this one', st == 200 and 'bio ' + MARK in body3
          and ME + '@example.com' not in body3, st)
finally:
    clean()

finish()
