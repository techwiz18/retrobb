"""Core erasure routine (issue #187, spec #184, ADR 0008).

Erasure::run(userId, actorId) re-attributes a member's contributions to the
Deleted user and removes their personal data in one transaction. This suite
drives the routine through PHP in the test board's container and asserts
database truth: nothing here reads the routine's own bookkeeping.

It also holds the schema coverage check: every column that references a member
must appear in Erasure::MEMBER_COLUMNS, and every re-point/delete/cascade
entry is exercised by the erasure below (rows exist before, none after).

Self-contained: it makes its own members, content and avatar files, and
removes all of it (and any trigger it plants) in `finally`.
"""
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql, ROOT

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
TAG = 'ert' + STAMP                      # marks every fixture row
VICTIM = 'erv' + STAMP
FORUM = 3
AVATARS = os.path.join(ROOT, 'public', 'avatars')

# A member column is one a migration names like a member reference. Kept in
# step with the issue text; Erasure::MEMBER_COLUMNS is the other half.
MEMBER_COL = re.compile(r'^(user_id|\w+_user_id|\w+_by|actor_id|sender_id|recipient_id|'
                        r'reporter_id|author_id|owner_id|member_id|uid|\w+_uid)$')


def q(v):
    if v is None:
        return 'NULL'
    if isinstance(v, int):
        return str(v)
    return "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"


def ins(table, **cols):
    """INSERT one row, return its auto id (0 for tables without one)."""
    out = sql('INSERT INTO `%s` (%s) VALUES (%s); SELECT LAST_INSERT_ID()' % (
        table, ','.join('`%s`' % c for c in cols), ','.join(q(v) for v in cols.values())))
    return int(out.split('\n')[-1] or 0)


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0])
    except (ValueError, IndexError):
        return -1


NOW = time.strftime('%Y-%m-%d %H:%M:%S')
PAST = '2001-01-01 00:00:00'


def php(code, user=None):
    """Run PHP inside the test board's container, booted like the CLI."""
    cmd = ['docker', 'exec'] + (['-u', user] if user else []) + [
        NAME, 'php', '-r',
        'require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app"); ' + code]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout.strip(), r.stderr.strip()


def erase(uid, actor, before='', user=None):
    """Erasure::run through PHP; returns the decoded result (or a stub on a crash)."""
    out, err = php(before + ' echo json_encode(\\RetroBB\\Core\\Erasure::run(%d, %d));' % (uid, actor), user)
    try:
        return json.loads(out.split('\n')[-1])
    except ValueError:
        return {'ran': None, 'refusal': 'CRASH: ' + (out + err)[-300:], 'pluginFailures': [], 'error': None}


def make_member(name, group='member', is_super=0, avatar=''):
    uid = ins('users', username=name, email=name + '@example.com', password_hash='x',
              user_group=group, is_super=is_super, email_verified=1, created_at=NOW,
              avatar_kind='upload' if avatar else 'none', avatar_file=avatar)
    return uid


def make_topic(owner, title, last_poster=None):
    tid = ins('topics', forum_id=FORUM, user_id=owner, title=title, slug='ert', created_at=NOW,
              last_post_at=NOW, last_post_user_id=last_poster or owner, posts_count=0)
    return tid


def make_post(tid, owner, body, **extra):
    pid = ins('posts', topic_id=tid, user_id=owner, body_bbcode=body, body_html=body, created_at=NOW, **extra)
    sql('UPDATE topics SET posts_count=posts_count+1 WHERE id=%d' % tid)
    return pid


def make_pm(sender, recipient, **extra):
    return ins('pms', sender_id=sender, recipient_id=recipient, subject=TAG, body_bbcode='dm ' + TAG,
               body_html='dm', created_at=NOW, **extra)


def snapshot_counts():
    return sql(
        "SELECT CONCAT_WS(',', (SELECT topics_count FROM forums WHERE id=%d), "
        "(SELECT posts_count FROM forums WHERE id=%d), "
        "(SELECT SUM(posts_count) FROM topics WHERE title LIKE '%s%%'))" % (FORUM, FORUM, TAG))


def sentinel():
    return num("SELECT id FROM users WHERE user_group='deleted' ORDER BY id LIMIT 1")


def avatar_file(uid):
    return 'u%d_%s.png' % (uid, STAMP)


def write_avatar(uid):
    name = avatar_file(uid)
    with open(os.path.join(AVATARS, name), 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n')
    return name


admin = session()
login(admin, 'admin', 'admin123')
fixtures = []
admin_id = num("SELECT id FROM users WHERE username='admin'")
demoted = []

try:
    sid = sentinel()
    check('the Deleted user exists (ticket #186)', sid > 0)

    # --- the map: loaded from the routine, checked against the live schema ---
    out, err = php('echo json_encode(\\RetroBB\\Core\\Erasure::MEMBER_COLUMNS);')
    try:
        colmap = json.loads(out)
    except ValueError:
        colmap = {}
    check('Erasure::MEMBER_COLUMNS loads', len(colmap) > 0, err or out[-200:])
    check('every verdict is re-point, delete, cascade or keep',
          all(v[0] in ('repoint', 'delete', 'cascade', 'keep') for v in colmap.values()))

    tables = set()
    for fn in os.listdir(os.path.join(ROOT, 'migrations')):
        if fn.endswith('.sql'):
            with open(os.path.join(ROOT, 'migrations', fn)) as f:
                tables.update(re.findall(r'CREATE TABLE IF NOT EXISTS `?(\w+)`?', f.read()))
    live = [ln.split('\t') for ln in sql(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema=DATABASE() AND table_name IN (%s)" % ','.join(q(t) for t in sorted(tables))
    ).split('\n') if ln]

    def unmapped(columns):
        return ['%s.%s' % (t, c) for t, c in columns if MEMBER_COL.match(c) and '%s.%s' % (t, c) not in colmap]

    def stale(columns):
        have = {'%s.%s' % (t, c) for t, c in columns}
        return [k for k in colmap if k not in have]

    gap = unmapped(live)
    check('every member column in the schema is in the erasure map', not gap,
          'add %s to Erasure::MEMBER_COLUMNS (core/Erasure.php) and, if it is personal data, to core/DataExport.php' % ', '.join(gap))
    check('every map entry names a real column', not stale(live), ', '.join(stale(live)))
    # A migration adding an unmapped member column must turn this red.
    sql('ALTER TABLE warnings ADD COLUMN zz_reviewed_by INT NULL')
    try:
        probe = [ln.split('\t') for ln in sql(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema=DATABASE() AND table_name='warnings'").split('\n')]
        check('the coverage check flags a newly added member column', unmapped(probe) == ['warnings.zz_reviewed_by'], unmapped(probe))
    finally:
        sql('ALTER TABLE warnings DROP COLUMN zz_reviewed_by')

    # --- refusals: nothing changes -------------------------------------------
    modlog_before = num('SELECT COUNT(*) FROM modlog')
    res = erase(sid, admin_id)
    check('refuses the Deleted user', res['ran'] is False and res['refusal'] == 'deleted_user', res)
    super_id = num('SELECT id FROM users WHERE is_super=1 ORDER BY id LIMIT 1')
    check('a super admin exists to probe', super_id > 0)
    res = erase(super_id, admin_id)
    check('refuses a super admin', res['ran'] is False and res['refusal'] == 'super_admin', res)
    check('the super admin row is untouched', num('SELECT COUNT(*) FROM users WHERE id=%d' % super_id) == 1)
    res = erase(999999999, admin_id)
    check('refuses an unknown member', res['ran'] is False and res['refusal'] == 'not_found', res)

    lone = make_member('erl' + STAMP, group='admin')
    fixtures.append(lone)
    for row in sql("SELECT id FROM users WHERE user_group='admin' AND id<>%d" % lone).split('\n'):
        if row:
            demoted.append(int(row))
            sql("UPDATE users SET user_group='mod' WHERE id=%s" % row)
    res = erase(lone, admin_id)
    check('refuses the last remaining admin', res['ran'] is False and res['refusal'] == 'last_admin', res)
    check('the last admin row is untouched', num('SELECT COUNT(*) FROM users WHERE id=%d' % lone) == 1)
    for d in demoted:
        sql("UPDATE users SET user_group='admin' WHERE id=%d" % d)
    demoted.clear()
    check('refusals wrote nothing to the modlog', num('SELECT COUNT(*) FROM modlog') == modlog_before)
    sql('DELETE FROM users WHERE id=%d' % lone)
    fixtures.remove(lone)

    # --- the fixture: one member with a footprint in every table ------------
    victim = make_member(VICTIM)
    fixtures.append(victim)
    avatar_name = write_avatar(victim)
    sql("UPDATE users SET avatar_file=%s, avatar_kind='upload' WHERE id=%d" % (q(avatar_name), victim))
    other = make_member('ero' + STAMP)
    fixtures.append(other)
    partner = make_member('erw' + STAMP)           # erased second: DMs with both sides gone
    fixtures.append(partner)
    # A long email makes the "<ip>|<email>" throttle key hit the 191 cap.
    email = VICTIM + '@' + 'a' * 60 + '.' + 'b' * 60 + '.' + 'c' * 40 + '.example.com'
    sql('UPDATE users SET email=%s WHERE id=%d' % (q(email), victim))

    t1 = make_topic(victim, TAG + ' victim topic')
    p1 = make_post(t1, victim, 'first post by the victim ' + TAG)
    t2 = make_topic(other, TAG + ' other topic', last_poster=victim)
    p2 = make_post(t2, other, 'opener by other ' + TAG)
    p3 = make_post(t2, victim, 'reply by the victim ' + TAG)
    p4 = make_post(t2, other, '[quote=%s]reply by the victim[/quote] kept %s' % (VICTIM, TAG))
    p5 = make_post(t2, other, 'hidden ' + TAG, deleted=1, deleted_by=victim, deleted_at=NOW)
    t3 = make_topic(other, TAG + ' hidden topic')
    make_post(t3, other, 'x ' + TAG)
    sql('UPDATE topics SET deleted=1, deleted_by=%d, deleted_at=%s WHERE id=%d' % (victim, q(NOW), t3))

    ins('reports', post_id=p2, topic_id=t2, reporter_id=victim, reason='reported by %s %s' % (VICTIM, TAG),
        status='open', created_at=NOW)
    ins('reports', post_id=p3, topic_id=t2, reporter_id=other, reason='spam ' + TAG, status='closed',
        created_at=NOW, handled_by=victim, handled_at=NOW, handle_note='handled by %s %s' % (VICTIM, TAG))
    ins('warnings', user_id=victim, warned_by=admin_id, reason='warned %s: %s' % (VICTIM, TAG), created_at=NOW)
    ins('warnings', user_id=other, warned_by=victim, reason='by %s %s' % (VICTIM, TAG), created_at=NOW)
    active_ban = ins('bans', user_id=victim, banned_by=admin_id, reason='%s evading %s' % (VICTIM, TAG),
                     expires_at=None, created_at=NOW)
    lifted_ban = ins('bans', user_id=victim, banned_by=admin_id, reason='old ' + TAG, created_at=NOW, lifted_at=NOW)
    expired_ban = ins('bans', user_id=victim, banned_by=admin_id, reason='expired ' + TAG,
                      expires_at=PAST, created_at=PAST)
    ins('bans', user_id=other, banned_by=victim, reason='by victim ' + TAG, expires_at=PAST, created_at=PAST)
    ins('modlog', actor_id=victim, action='warn', target_type='user', target_id=other, detail='act ' + TAG, created_at=NOW)
    ins('modlog', actor_id=admin_id, action='ban', target_type='user', target_id=victim,
        detail='ban %s ' % VICTIM + TAG, created_at=NOW)
    coincidence = ins('modlog', actor_id=admin_id, action='delete', target_type='topic', target_id=victim,
                      detail='topic whose id equals the victim ' + TAG, created_at=NOW)
    ins('notifications', user_id=victim, actor_id=other, type='reply', topic_id=t2, post_id=p2, created_at=NOW)
    ins('notifications', user_id=other, actor_id=victim, type='warning', topic_id=t2, post_id=p3,
        created_at=NOW, detail='warned %s %s' % (VICTIM, TAG))
    ins('post_reactions', post_id=p2, user_id=victim, reaction='like', created_at=NOW)
    ins('post_reactions', post_id=p3, user_id=other, reaction='like', created_at=NOW)
    pm_out = make_pm(victim, other)                                   # other keeps it
    pm_in = make_pm(other, victim)                                    # other keeps their sent copy
    pm_gone_out = make_pm(victim, other, recipient_deleted=1)         # other already removed it
    pm_gone_in = make_pm(other, victim, sender_deleted=1)             # other already removed it
    pm_self = make_pm(victim, victim)                                 # sent to oneself: both sides are the victim
    pm_both = make_pm(partner, victim)                                # victim erased, then partner
    ins('pm_drafts', user_id=victim, to_name='x', subject=TAG, body_bbcode='draft ' + TAG,
        created_at=NOW, updated_at=NOW)
    ins('topic_reads', user_id=victim, topic_id=t2, last_post_id=p4, updated_at=NOW)
    ins('password_resets', user_id=victim, token_hash='a' * 64, expires_at=NOW, created_at=NOW)
    ins('remember_tokens', user_id=victim, selector='e' * 31 + '1', validator_hash='b' * 64,
        expires_at='2099-01-01 00:00:00', created_at=NOW)
    ins('mfa_credentials', user_id=victim, factor_type='totp', created_at=NOW)
    ins('mfa_recovery_codes', user_id=victim, code_hash='c' * 64, created_at=NOW)
    ins('email_verifications', user_id=victim, token_hash='d' * 64, expires_at=NOW, created_at=NOW)
    ins('erasure_cancels', user_id=victim, token_hash='e' * 64, expires_at=NOW, created_at=NOW)
    ins('import_links', source='ert' + STAMP, entity='user', source_id=1, local_id=victim)
    ins('login_attempts', ip='127.0.0.1|' + VICTIM.lower(), attempts=3, last_at=NOW)
    ins('login_attempts', ip=('127.0.0.1|' + email.lower())[:191], attempts=2, last_at=NOW)   # as throttleKey caps it
    ins('login_attempts', ip='127.0.0.1|erase-password:' + VICTIM.lower(), attempts=1, last_at=NOW)
    ins('login_attempts', ip='127.0.0.1|confirm-password:' + VICTIM.lower(), attempts=1, last_at=NOW)
    ins('login_attempts', ip='127.0.0.1|mfa-verify:' + VICTIM.lower(), attempts=1, last_at=NOW)
    ins('login_attempts', ip='127.0.0.1|mfa-enroll:' + VICTIM.lower(), attempts=1, last_at=NOW)
    ins('login_attempts', ip='127.0.0.1|mfa-verify:someoneelse' + STAMP, attempts=1, last_at=NOW)
    ins('login_attempts', ip='127.0.0.1|someoneelse' + STAMP, attempts=1, last_at=NOW)

    def refs(key, uid):
        table, col = key.split('.')
        where = colmap[key][2] if len(colmap[key]) > 2 and colmap[key][2] else None
        if col == 'ip':
            return None
        return num('SELECT COUNT(*) FROM `%s` WHERE `%s`=%d%s' % (table, col, uid, ' AND ' + where if where else ''))

    exercised = {k: refs(k, victim) for k in colmap
                 if colmap[k][0] in ('repoint', 'delete', 'cascade') and not k.endswith('.ip')}
    missing = [k for k, n in exercised.items() if n == 0]
    check('the fixture exercises every re-point, delete and cascade entry', not missing, ', '.join(missing))

    counts_before = snapshot_counts()
    sent_posts_before = num('SELECT posts_count FROM users WHERE id=%d' % sid)
    bodies_before = sql("SELECT MD5(GROUP_CONCAT(body_bbcode ORDER BY id)) FROM posts WHERE topic_id IN (%d,%d,%d)" % (t1, t2, t3))
    modlog_before = num('SELECT COUNT(*) FROM modlog')
    hook_args = ('\\RetroBB\\Core\\Hooks::add_action("member_erased", function () { throw new \\RuntimeException("boom-%s"); });'
                 '\\RetroBB\\Core\\Hooks::add_action("member_erased", function ($id) { '
                 '\\RetroBB\\Core\\Db::pdo()->prepare("INSERT INTO settings (`key`,`value`) VALUES (?,?)")'
                 '->execute(["zz_erased_%s", (string) $id]); });') % (STAMP, STAMP)

    res = erase(victim, admin_id, hook_args)
    check('erasure ran', res['ran'] is True and res['refusal'] is None, res)
    modlog_after = num('SELECT COUNT(*) FROM modlog')

    # --- contributions re-pointed, nothing else about them changes ----------
    check('the user row is gone', num('SELECT COUNT(*) FROM users WHERE id=%d' % victim) == 0)
    check('the email is gone from users', num("SELECT COUNT(*) FROM users WHERE email=%s" % q(email)) == 0)
    check('topic authorship re-pointed', num('SELECT user_id FROM topics WHERE id=%d' % t1) == sid)
    check('last poster re-pointed', num('SELECT last_post_user_id FROM topics WHERE id=%d' % t2) == sid)
    check('post authorship re-pointed',
          num('SELECT COUNT(*) FROM posts WHERE id IN (%d,%d) AND user_id=%d' % (p1, p3, sid)) == 2)
    check("other members' posts are untouched",
          num('SELECT COUNT(*) FROM posts WHERE id IN (%d,%d) AND user_id=%d' % (p2, p4, other)) == 2)
    check('post and topic bodies are untouched',
          sql("SELECT MD5(GROUP_CONCAT(body_bbcode ORDER BY id)) FROM posts WHERE topic_id IN (%d,%d,%d)" % (t1, t2, t3)) == bodies_before)
    check('quotes of the erased member stay in other posts',
          VICTIM in sql('SELECT body_bbcode FROM posts WHERE id=%d' % p4))
    check('forum and topic counters do not change', snapshot_counts() == counts_before,
          '%s -> %s' % (counts_before, snapshot_counts()))
    check('the Deleted user keeps a post count',
          num('SELECT posts_count FROM users WHERE id=%d' % sid) == sent_posts_before + 2)

    # --- the map is asserted against behaviour ------------------------------
    for key, n in sorted(exercised.items()):
        after = refs(key, victim)
        check('map %s (%s): no rows reference the erased member' % (key, colmap[key][0]), after == 0, after)
    for key, n in sorted(exercised.items()):
        if colmap[key][0] == 'repoint' and not key.startswith('pms.'):
            table, col = key.split('.')
            where = colmap[key][2] if len(colmap[key]) > 2 and colmap[key][2] else None
            check('map %s: rows now point at the Deleted user' % key,
                  num('SELECT COUNT(*) FROM `%s` WHERE `%s`=%d%s' % (table, col, sid, ' AND ' + where if where else '')) >= n)
    check('a modlog row that only coincides with the id is not re-pointed',
          num('SELECT target_id FROM modlog WHERE id=%d' % coincidence) == victim)
    check('throttle rows keyed to the username and email are gone',
          num("SELECT COUNT(*) FROM login_attempts WHERE ip LIKE %s OR ip LIKE %s" % (
              q('%|' + VICTIM.lower()), q('%|' + VICTIM.lower() + '@%'))) == 0)
    check('the confirmation throttle rows are gone',
          num("SELECT COUNT(*) FROM login_attempts WHERE ip LIKE %s OR ip LIKE %s" % (
              q('%|erase-password:' + VICTIM.lower()),
              q('%|confirm-password:' + VICTIM.lower()))) == 0)
    check('the MFA throttle rows are gone',
          num("SELECT COUNT(*) FROM login_attempts WHERE ip LIKE %s OR ip LIKE %s" % (
              q('%|mfa-verify:' + VICTIM.lower()),
              q('%|mfa-enroll:' + VICTIM.lower()))) == 0)
    check("another member's MFA throttle row stays",
          num("SELECT COUNT(*) FROM login_attempts WHERE ip=%s" % q('127.0.0.1|mfa-verify:someoneelse' + STAMP)) == 1)
    check("another login's throttle row stays",
          num("SELECT COUNT(*) FROM login_attempts WHERE ip=%s" % q('127.0.0.1|someoneelse' + STAMP)) == 1)

    # --- direct messages ----------------------------------------------------
    def pm(pid):
        return sql('SELECT CONCAT_WS(",", sender_id, recipient_id, sender_deleted, recipient_deleted) FROM pms WHERE id=%d' % pid)

    check('a DM the victim sent survives for its recipient, sender side gone',
          pm(pm_out) == '%d,%d,1,0' % (sid, other), pm(pm_out))
    check('a DM the victim received survives for its sender, recipient side gone',
          pm(pm_in) == '%d,%d,0,1' % (other, sid), pm(pm_in))
    check('a sent DM the other party had removed is deleted', pm(pm_gone_out) == '')
    check('a received DM the other party had removed is deleted', pm(pm_gone_in) == '')
    check('a DM the victim sent to themselves is deleted', pm(pm_self) == '', pm(pm_self))
    check('a DM from a third member waits for its sender', pm(pm_both) == '%d,%d,0,1' % (partner, sid), pm(pm_both))
    out, _ = php('echo json_encode(\\RetroBB\\Models\\Pm::resolveRecipient(%s));' % q('Deleted user'))
    check('a DM cannot be addressed to the Deleted user', out == 'null', out[:80])
    check("the victim's drafts are deleted", num('SELECT COUNT(*) FROM pm_drafts WHERE user_id=%d' % victim) == 0)
    # The other member's views keep working with the Deleted user on one side:
    # these are the joins Pm::inbox() and Pm::outbox() run.
    check('inbox query still joins the Deleted user as sender',
          num('SELECT COUNT(*) FROM pms p JOIN users u ON u.id=p.sender_id WHERE p.recipient_id=%d AND p.recipient_deleted=0 AND p.sender_id=%d' % (other, sid)) == 1)
    check('outbox query still joins the Deleted user as recipient',
          num('SELECT COUNT(*) FROM pms p JOIN users u ON u.id=p.recipient_id WHERE p.sender_id=%d AND p.sender_deleted=0 AND p.recipient_id=%d' % (other, sid)) == 1)

    # --- free text ----------------------------------------------------------
    scrub = [
        ('modlog.detail', "SELECT detail FROM modlog WHERE detail LIKE '%%%s%%'" % TAG),
        ('reports.reason', "SELECT reason FROM reports WHERE reason LIKE '%%%s%%'" % TAG),
        ('reports.handle_note', "SELECT handle_note FROM reports WHERE handle_note LIKE '%%%s%%'" % TAG),
        ('warnings.reason', "SELECT reason FROM warnings WHERE reason LIKE '%%%s%%'" % TAG),
        ('bans.reason', "SELECT reason FROM bans WHERE reason LIKE '%%%s%%'" % TAG),
        ('notifications.detail', "SELECT detail FROM notifications WHERE detail LIKE '%%%s%%'" % TAG),
    ]
    for name, query in scrub:
        text = sql(query)
        check('erased username absent from %s' % name, text != '' and VICTIM not in text, text)
    check('the rest of the free text survives the scrub',
          'evading' in sql('SELECT reason FROM bans WHERE id=%d' % active_ban))

    # --- ban fingerprint ----------------------------------------------------
    fp = sql('SELECT email_fingerprint FROM bans WHERE id=%d' % active_ban)
    check('the active ban keeps a 64-hex fingerprint', re.fullmatch(r'[0-9a-f]{64}', fp) is not None, fp)
    check('the fingerprint is not the email or a plain hash of it',
          email not in fp and fp != __import__('hashlib').sha256(email.encode()).hexdigest())
    check('lifted and expired bans keep no fingerprint',
          num('SELECT COUNT(*) FROM bans WHERE id IN (%d,%d) AND email_fingerprint IS NOT NULL' % (lifted_ban, expired_ban)) == 0)
    check('lifted and expired bans are re-pointed',
          num('SELECT COUNT(*) FROM bans WHERE id IN (%d,%d) AND user_id=%d' % (lifted_ban, expired_ban, sid)) == 2)
    check('the email appears in no ban or moderation text',
          num("SELECT (SELECT COUNT(*) FROM bans WHERE CONCAT_WS(' ', reason, email_fingerprint) LIKE %s) + "
              "(SELECT COUNT(*) FROM modlog WHERE detail LIKE %s)" % (q('%' + email + '%'), q('%' + email + '%'))) == 0)

    reg = session()

    def register(username, mail):
        html = get(reg, '/register')[2]
        post(reg, '/register', {'csrf': csrf(html), 'username': username, 'email': mail, 'password': 'zzpass1234'})
        return num('SELECT COUNT(*) FROM users WHERE email=%s' % q(mail.strip()))

    check('the banned email cannot register', register('errg1' + STAMP, email) == 0)
    check('the banned email cannot register in other letter case', register('errg2' + STAMP, email.upper()) == 0)
    check('another email still registers', register('errg3' + STAMP, 'errg3%s@example.com' % STAMP) == 1)
    out, _ = php('echo json_encode(\\RetroBB\\Models\\User::updateProfile(%d, %s, "")["ok"]);' % (other, '"%s"' % email))
    check('the banned email cannot be set by an email change', out == 'false', out)
    out, _ = php('echo \\RetroBB\\Models\\Moderation::unban(%d, %d);' % (active_ban, admin_id))
    check('an admin can still lift the re-pointed ban', out == str(sid), out)
    check('once lifted, the email registers again', register('errg4' + STAMP, email) == 1)

    # --- one modlog entry, no username --------------------------------------
    entry = sql("SELECT CONCAT_WS('|', actor_id, target_type, target_id, detail) FROM modlog WHERE action='erase_member' ORDER BY id DESC LIMIT 1")
    check('one modlog entry for the erasure, by the actor, without the username',
          modlog_after == modlog_before + 1
          and entry.startswith('%d|user|' % admin_id) and VICTIM not in entry, entry)

    # --- plugin hook --------------------------------------------------------
    check('member_erased callbacks received the old id',
          sql("SELECT `value` FROM settings WHERE `key`='zz_erased_%s'" % STAMP) == str(victim))
    check('a throwing callback is reported and did not stop the next',
          len(res['pluginFailures']) == 1 and 'boom-' + STAMP in json.dumps(res['pluginFailures']), res['pluginFailures'])

    # --- avatar file ---------------------------------------------------------
    check('the avatar file is removed after commit', not os.path.exists(os.path.join(AVATARS, avatar_name)))

    # --- both sides gone: the DM is deleted ----------------------------------
    res = erase(partner, admin_id)
    check('second erasure ran', res['ran'] is True, res)
    check('a DM is deleted once neither side holds it', pm(pm_both) == '')
    check('the other party keeps their copies of the first member\'s DMs',
          pm(pm_out) != '' and pm(pm_in) != '')

    # --- report conflicts are deduplicated before repointing (#294) ---------
    rep1 = make_member('erre1' + STAMP)
    rep2 = make_member('erre2' + STAMP)
    fixtures.extend([rep1, rep2])
    tr = make_topic(other, TAG + ' report dedupe topic')
    pr = make_post(tr, other, 'reported post ' + TAG)
    ins('reports', post_id=pr, topic_id=tr, reporter_id=rep1, reason='dup report 1 ' + TAG,
        status='open', created_at=NOW)
    ins('reports', post_id=pr, topic_id=tr, reporter_id=rep2, reason='dup report 2 ' + TAG,
        status='open', created_at=NOW)
    res = erase(rep1, admin_id)
    check('first reporter on a contested post erases', res['ran'] is True and res['refusal'] is None, res)
    res = erase(rep2, admin_id)
    check('second reporter on the same post and status erases', res['ran'] is True and res['refusal'] is None, res)
    check('one sentinel report remains for the post and status',
          num("SELECT COUNT(*) FROM reports WHERE post_id=%d AND reporter_id=%d AND status='open'" % (pr, sid)) == 1)
    check('no conflicting reporter rows remain for the post and status',
          num("SELECT COUNT(*) FROM reports WHERE post_id=%d AND status='open'" % pr) == 1)
    fixtures.remove(rep1)
    fixtures.remove(rep2)

    # --- core failure rolls everything back ----------------------------------
    doomed = make_member('err' + STAMP)
    fixtures.append(doomed)
    td = make_topic(doomed, TAG + ' doomed topic')
    make_post(td, doomed, 'doomed ' + TAG)
    ins('pm_drafts', user_id=doomed, to_name='x', subject=TAG, body_bbcode='d', created_at=NOW, updated_at=NOW)
    ins('notifications', user_id=doomed, actor_id=other, type='reply', topic_id=td, post_id=0, created_at=NOW)
    doomed_av = write_avatar(doomed)
    sql('UPDATE users SET avatar_file=%s, avatar_kind="upload" WHERE id=%d' % (q(doomed_av), doomed))
    modlog_n = num('SELECT COUNT(*) FROM modlog')
    sql("CREATE TRIGGER zz_erasure_fail BEFORE DELETE ON pm_drafts FOR EACH ROW "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='erasure test failure'")
    try:
        res = erase(doomed, admin_id, hook_args.replace('zz_erased_', 'zz_rolledback_'))
    finally:
        sql('DROP TRIGGER IF EXISTS zz_erasure_fail')
    check('a core failure is reported, not thrown', res['ran'] is False and res['refusal'] is None and res['error'], res)
    check('a core failure leaves the member row', num('SELECT COUNT(*) FROM users WHERE id=%d' % doomed) == 1)
    check('a core failure leaves authorship as it was', num('SELECT user_id FROM topics WHERE id=%d' % td) == doomed)
    check('a core failure leaves alerts and drafts', num('SELECT COUNT(*) FROM notifications WHERE user_id=%d' % doomed) == 1
          and num('SELECT COUNT(*) FROM pm_drafts WHERE user_id=%d' % doomed) == 1)
    check('a core failure writes no modlog entry', num('SELECT COUNT(*) FROM modlog') == modlog_n)
    check('a core failure keeps the avatar file and fires no hook',
          os.path.exists(os.path.join(AVATARS, doomed_av))
          and num("SELECT COUNT(*) FROM settings WHERE `key`='zz_rolledback_%s'" % STAMP) == 0)

    # --- retry succeeds; unlink failure never fails the erasure; self-erase --
    res = erase(doomed, doomed, user='65534')      # nobody cannot unlink from public/avatars
    check('an avatar that cannot be unlinked does not fail the erasure', res['ran'] is True, res)
    check('the unlink really failed in this run', os.path.exists(os.path.join(AVATARS, doomed_av)))
    check('a member erasing themself is logged as the Deleted user',
          sql("SELECT actor_id FROM modlog WHERE action='erase_member' ORDER BY id DESC LIMIT 1") == str(sid))
    check('the doomed member is gone after the retry', num('SELECT COUNT(*) FROM users WHERE id=%d' % doomed) == 0)
    fixtures.remove(doomed)
    fixtures.remove(victim)
    fixtures.remove(partner)
    check('the sentinel was never selected for deletion', num('SELECT COUNT(*) FROM users WHERE id=%d' % sid) == 1)
finally:
    for d in demoted:
        sql("UPDATE users SET user_group='admin' WHERE id=%d" % d)
    sql('DROP TRIGGER IF EXISTS zz_erasure_fail')
    for fn in os.listdir(AVATARS):
        if fn.endswith('_%s.png' % STAMP):
            os.remove(os.path.join(AVATARS, fn))
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.title LIKE '%s%%'" % TAG)
    sql("DELETE FROM topics WHERE title LIKE '%s%%'" % TAG)
    sql("DELETE FROM reports WHERE reason LIKE '%%%s%%' OR handle_note LIKE '%%%s%%'" % (TAG, TAG))
    sql("DELETE FROM warnings WHERE reason LIKE '%%%s%%'" % TAG)
    sql("DELETE FROM bans WHERE reason LIKE '%%%s%%'" % TAG)
    sql("DELETE FROM modlog WHERE detail LIKE '%%%s%%' OR action='erase_member'" % TAG)
    sql("DELETE FROM notifications WHERE detail LIKE '%%%s%%'" % TAG)
    sql("DELETE FROM pms WHERE subject=%s" % q(TAG))
    sql("DELETE FROM pm_drafts WHERE subject=%s" % q(TAG))
    sql("DELETE FROM import_links WHERE source=%s" % q(TAG))
    sql("DELETE FROM login_attempts WHERE ip LIKE %s" % q('%|%' + STAMP + '%'))
    sql("DELETE FROM settings WHERE `key` LIKE 'zz_%%%s'" % STAMP)
    for f in fixtures:
        sql('DELETE FROM users WHERE id=%d' % f)
    sql("DELETE FROM users WHERE username LIKE 'errg%%%s'" % STAMP)
    sql("DELETE FROM users WHERE username LIKE 'er_%s'" % STAMP)
finish()
