#!/usr/bin/env python3
"""Authorization matrix gate (issue #13 / audit M5).

Drives every POST route in public/index.php with five sessions — no session,
member, moderator, non-super administrator, super administrator — and asserts
the documented tier at the HTTP boundary, plus stored truth for the actions it
actually performs.

The tier rules (core/Guard.php and the controller guards):

    guest   no session
    member  Auth::check()
    mod     Auth::isMod()      (moderator or administrator)
    admin   Auth::isAdmin()    (administrator, super or not)
    super   Auth::isSuper()

A row is refused before it touches data: 403 for a tier page, or a 302 to
/login?next= for a member page. A closing section (issue #258) pins the Forum permission override
Member "Start topics" = Block per group: the button, the form and its submit.
The suite creates its own users, topics,
reports, bans and drafts, so it is order-independent; cleanup removes every
row it made in a finally block. Destructive super-only actions (migrate,
repair, reset-all, feature save) are driven with a stale token: the tier gate
must let the super through and Guard::csrf must stop the action, leaving the
database untouched.

The final static check reads the router and fails when a POST route has no
probe here, so a new state-changing route cannot ship without a matrix row.

    python3 scripts/authzcheck.py     # needs the isolated test board

Exit 0 = every tier boundary held. Exit 1 = a guard is missing or wrong.
"""
import http.cookiejar
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from html import unescape
from _harness import check, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8081')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
PW = 'password123'
os.environ.setdefault('RETROBB_TEST_BASE', base)  # _webtest reads it on import
import _webtest as web

TIERS = ['guest', 'member', 'mod', 'admin', 'super']
RANK = {'guest': 0, 'member': 1, 'mod': 2, 'admin': 3, 'super': 4}
REQUIRED = {'public': 0, 'member': 1, 'staff': 2, 'admin': 3, 'super': 4}
SESS = {}
TOKENS = {}
PROBED = set()
AUX = {}


# ---- plumbing -----------------------------------------------------------

def sql(q):
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', q], capture_output=True, text=True,
                       cwd=ROOT, env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()


def php(snippet):
    r = subprocess.run(['docker', 'exec', NAME, 'php', '-r', snippet],
                       capture_output=True, text=True)
    return (r.stdout or '').strip(), r.returncode


def die(msg):
    print('SETUP: ' + msg)
    cleanup()
    sys.exit(2)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


def make_session(user=None):
    cj = http.cookiejar.CookieJar()
    follow = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    noredir = urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(cj))
    op = {'cj': cj, 'follow': follow, 'noredir': noredir}
    if user is not None:
        login(op, user)
    return op


def login(op, user):
    html = op['follow'].open(base + '/login').read().decode()
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    if not m:
        die('login form has no CSRF token')
    body = urllib.parse.urlencode({'csrf': m.group(1), 'login': user, 'password': PW}).encode()
    op['follow'].open(urllib.request.Request(base + '/login', data=body)).read()
    home = op['follow'].open(base + '/').read().decode()
    if 'Log out' not in home:
        die('could not sign in ' + user)


def send(who, path, fields=None, csrf='valid'):
    """GET when fields is None, else POST. Never follows a redirect."""
    PROBED.add(path)
    op = SESS[who]['noredir']
    if fields is None:
        req = base + path
    else:
        data = dict(fields)
        if csrf == 'valid':
            data['csrf'] = token(who)
        elif csrf == 'stale':
            data['csrf'] = 'zz13-stale-token'
        req = urllib.request.Request(base + path,
                                     data=urllib.parse.urlencode(data, doseq=True).encode())
    try:
        r = op.open(req)
        return r.status, r.headers.get('Location', ''), r.read().decode(errors='replace')
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode(errors='replace')


def token(who):
    if who not in TOKENS:
        page = '/login' if who == 'guest' else '/'
        try:
            html = SESS[who]['follow'].open(base + page).read().decode()
        except urllib.error.HTTPError as e:
            html = e.read().decode(errors='replace')
        m = re.search(r'name="csrf" value="([^"]+)"', html)
        TOKENS[who] = m.group(1) if m else ''
    return TOKENS[who]


def anon_token(who):
    html = SESS[who]['follow'].open(base + '/').read().decode()
    m = re.search(r'name="anon_csrf" value="([^"]+)"', html)
    return m.group(1) if m else ''


def cookie(who, name):
    for c in SESS[who]['cj']:
        if c.name == name:
            return c.value
    return None


def drive(name, tier, path, fields=None, stale=False, status=(302,), loc=None,
          body_has=None, truth=None):
    """One route across the five sessions: refuse below the tier, then pass."""
    # A refused tier needs only a real-looking path: every guard runs before
    # the record lookup (or, for a post delete, still answers with the login
    # redirect), so borrow the first allowed tier's fixture.
    sample = {'member': 'member', 'staff': 'mod', 'admin': 'admin', 'super': 'super'}[tier]
    for who in TIERS:
        if RANK[who] < REQUIRED[tier]:
            p = path(sample) if callable(path) else path
            got = send(who, p, {}, csrf=None)
            if who == 'guest' and tier == 'member':
                check('%s: guest sent to login' % name,
                      got[0] == 302 and '/login?next=' in got[1],
                      '%s %s' % (got[0], got[1]))
            else:
                check('%s: %s refused' % (name, who), got[0] == 403, got[0])
            continue
        p = path(who) if callable(path) else path
        f = fields(who) if callable(fields) else fields
        got = send(who, p, f, csrf='stale' if stale else 'valid')
        if stale:
            check('%s: %s passes the tier gate, stale token refused' % (name, who),
                  got[0] == 200 and 'session expired' in got[2].lower(), got[0])
        else:
            check('%s: %s allowed' % (name, who), got[0] in status, got[0])
            if loc is not None:
                check('%s: %s redirects to %s' % (name, who, loc),
                      got[1].startswith(loc), got[1])
            if body_has is not None:
                check('%s: %s response says %r' % (name, who, body_has),
                      body_has.lower() in got[2].lower(), got[2][:120])
        if truth is not None:
            truth(who, got)


def int_sql(q, default=0):
    out = sql(q)
    return int(out) if out else default


# ---- fixtures -----------------------------------------------------------

def cleanup():
    uids = [int(x) for x in sql("SELECT id FROM users WHERE username LIKE 'zz13%'").splitlines() if x]
    inu = ','.join(str(i) for i in uids) or '0'
    sql("DELETE r FROM reports r LEFT JOIN posts p ON p.id=r.post_id "
        "LEFT JOIN topics t ON t.id=p.topic_id "
        "WHERE r.reporter_id IN (%s) OR r.handled_by IN (%s) OR t.title LIKE 'zz13 %%'" % (inu, inu))
    sql("DELETE FROM warnings WHERE user_id IN (%s) OR warned_by IN (%s)" % (inu, inu))
    sql("DELETE FROM bans WHERE user_id IN (%s) OR banned_by IN (%s)" % (inu, inu))
    sql("DELETE FROM notifications WHERE user_id IN (%s) OR actor_id IN (%s)" % (inu, inu))
    sql("DELETE FROM post_reactions WHERE user_id IN (%s) OR post_id IN "
        "(SELECT id FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.title LIKE 'zz13 %%')" % inu)
    sql("DELETE FROM pm_drafts WHERE user_id IN (%s)" % inu)
    sql("DELETE FROM pms WHERE sender_id IN (%s) OR recipient_id IN (%s)" % (inu, inu))
    sql("DELETE FROM password_resets WHERE user_id IN (%s)" % inu)
    sql("DELETE FROM remember_tokens WHERE user_id IN (%s)" % inu)
    sql("DELETE FROM login_attempts WHERE ip LIKE '%%zz13%%'")
    sql("DELETE FROM modlog WHERE actor_id IN (%s)" % inu)
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.title LIKE 'zz13 %'")
    sql("DELETE FROM topics WHERE title LIKE 'zz13 %'")
    sql("DELETE FROM forum_permissions WHERE forum_id IN "
        "(SELECT id FROM forums WHERE name LIKE 'zz13 %')")
    sql("DELETE FROM forums WHERE name LIKE 'zz13 %'")
    sql("DELETE FROM categories WHERE title LIKE 'zz13 %'")
    sql("DELETE FROM users WHERE username LIKE 'zz13%'")
    # Raw deletes bypass the model, so put the counters the templates read back.
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM "
        "(SELECT id, forum_id, deleted, last_post_at FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0 "
        "ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1)")
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM "
        "(SELECT id, forum_id, deleted FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0)")
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM "
        "(SELECT p.topic_id, p.id, p.deleted, t.deleted AS tdel FROM posts p JOIN topics t ON t.id=p.topic_id) p "
        "WHERE p.tdel=0 AND p.deleted=0 AND p.topic_id IN (SELECT id FROM topics WHERE forum_id=f.id))")


def mkuser(name, group, is_super=0):
    h, code = php('require "/app/core/helpers.php"; echo password_hash_safe("%s");' % PW)
    if code != 0 or not h.startswith('$'):
        die('could not hash a probe password')
    sql("INSERT INTO users (username, email, password_hash, user_group, is_super, email_verified, created_at) "
        "VALUES ('%s', '%s@example.com', '%s', '%s', %d, 1, NOW())"
        % (name, name, h, group, is_super))
    uid = int_sql("SELECT id FROM users WHERE username='%s'" % name)
    if not uid:
        die('could not create user ' + name)
    return uid


def new_topic(who, title, body='zz13 fixture body'):
    st, loc, html = send(who, '/new-topic/%d' % FORUM, {'title': title, 'body': body})
    if st not in (302, 303):
        die('fixture topic %r failed: %s %s' % (title, st, html[:160]))
    row = sql("SELECT id, slug FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % title)
    if not row:
        die('fixture topic %r has no row' % title)
    tid, slug = row.split('\t')
    return {'id': int(tid), 'slug': slug, 'seg': '%s.t%s' % (slug, tid)}


def add_reply(who, topic, body):
    st, _loc, _html = send(who, '/topic/%s/reply' % topic['seg'], {'body': body})
    if st not in (302, 303):
        die('fixture reply failed: %s' % st)


def post_id(topic_id):
    return int_sql("SELECT id FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % topic_id)


def make_report(who, post_id_, reason):
    st, _loc, _html = send(who, '/post/%d/report' % post_id_, {'reason': reason})
    if st not in (302, 303):
        text = ' '.join(re.sub(r'<[^>]+>', ' ', _html).split())
        die('fixture report failed: %s %s' % (st, text[-400:]))
    return int_sql("SELECT id FROM reports WHERE post_id=%d AND reporter_id=%d "
                   "AND status='open' ORDER BY id DESC LIMIT 1"
                   % (post_id_, SESS[who]['id']))


# ---- forum permission fixtures (issue #258) -----------------------------

def mkforum(name):
    """A forum in its own category, with no overrides. `name` starts 'zz13 '."""
    sql("INSERT INTO categories (title, sort) VALUES ('%s', 99)" % name)
    cat = int_sql("SELECT id FROM categories WHERE title='%s'" % name)
    sql("INSERT INTO forums (category_id, name, slug, description, sort) "
        "VALUES (%d, '%s', '%s', '', 99)" % (cat, name, name.replace(' ', '-')))
    fid = int_sql("SELECT id FROM forums WHERE name='%s'" % name)
    if not fid:
        die('could not create forum ' + name)
    return fid


def web_login(user=None):
    """A follow-redirects browser from _webtest, signed in unless a guest."""
    op = web.session()
    if user is not None:
        web.login(op, user, PW)
        if 'Log out' not in web.get(op, '/')[2]:
            die('could not sign in ' + user)
    return op


def post_permissions(admin, fid, fields, action=''):
    """Take the token from a forum's permissions page and post one of its
    forms; returns what submit() does."""
    path = '/admin/forum/%d/permissions' % fid
    token = web.csrf(web.get(admin, path)[2])
    return submit(admin, path + action, dict(fields, csrf=token))


def set_overrides(admin, fid, fields):
    """Save a forum's permission matrix through the AdminCP form. `fields` is
    perm_<group>_<action>: '0'; every cell left out is Inherit."""
    post_permissions(admin, fid, fields)


def submit(op, path, fields):
    """Like web.post, but a refusal comes back as (status, url, html)."""
    try:
        url, html = web.post(op, path, fields)
        return 200, url, html
    except urllib.error.HTTPError as e:
        return e.code, e.url, e.read().decode()


def blocked_start_checks(label, slug, apply_block):
    """Member "Start topics" = Block: what each group sees and may do.
    `apply_block(admin, fid)` is how the admin sets it: the matrix form
    (issue #258) or the Staff-only posting preset (issue #260). `slug` keys
    this run's forum ('zz13 <slug>') and users."""
    closed = 'New topics are closed in this forum.'
    fid = mkforum('zz13 %s' % slug)
    forum_page = '/forum/zz13-%s.f%d' % (slug, fid)
    new_path = '/new-topic/%d' % fid
    button = 'new-topic/%d"' % fid
    ops = {}
    for who in ('member', 'mod', 'admin'):
        mkuser('zz13_%s_%s' % (slug, who), who)
        ops[who] = web_login('zz13_%s_%s' % (slug, who))
    ops['guest'] = web_login()

    def topics(who):
        return int_sql("SELECT COUNT(*) FROM topics WHERE forum_id=%d "
                       "AND title='zz13 %s %s'" % (fid, slug, who))

    def post_topic(who):
        # A real token, so only the permission can be what refuses it.
        token = web.csrf(web.get(ops[who], '/login' if who == 'guest' else '/')[2])
        return submit(ops[who], new_path, {'csrf': token, 'title': 'zz13 %s %s' % (slug, who),
                                           'body': 'zz13 staff only body'})

    st, _url, html = web.get(ops['member'], forum_page)
    check(label + ': member has the button before the override',
          st == 200 and button in html, st)

    apply_block(ops['admin'], fid)
    rows = sql("SELECT group_name, IFNULL(can_view,'-'), IFNULL(can_reply,'-'), "
               "IFNULL(can_start,'-') FROM forum_permissions WHERE forum_id=%d" % fid)
    check(label + ': the only override is Member start = Block',
          rows == 'member\t-\t-\t0', repr(rows))

    st, _url, html = web.get(ops['member'], forum_page)
    check(label + ': member reads the forum, no New Topic button',
          st == 200 and button not in html and '+ New Topic' not in html, st)
    st, _url, html = web.get(ops['member'], new_path)
    check(label + ': member GET is 403 with the reason',
          st == 403 and closed in html, st)
    st, _url, html = post_topic('member')
    check(label + ': member POST is 403 with the reason',
          st == 403 and closed in html, st)
    check(label + ': member POST stored no topic', topics('member') == 0,
          topics('member'))

    # Guests: current behaviour is a log-in prompt and a redirect to sign in.
    st, _url, html = web.get(ops['guest'], forum_page)
    check(label + ': guest gets the log-in prompt, no New Topic button',
          st == 200 and 'Log in to post' in html and '+ New Topic' not in html
          and button not in html, st)
    _st, url, _html = post_topic('guest')
    check(label + ': guest POST sent to log in', '/login?next=' in url, url)
    check(label + ': guest POST stored no topic', topics('guest') == 0,
          topics('guest'))

    for who in ('mod', 'admin'):
        st, _url, html = web.get(ops[who], forum_page)
        check(label + ': %s has the New Topic button' % who,
              st == 200 and '+ New Topic' in html and button in html, st)
        st, _url, html = web.get(ops[who], new_path)
        check(label + ': %s GET shows the form' % who,
              st == 200 and 'name="title"' in html, st)
        st, url, _html = post_topic(who)
        check(label + ': %s POST opens the new topic' % who,
              st == 200 and '/topic/' in url, '%s %s' % (st, url))
        check(label + ': %s POST stored the topic' % who, topics(who) == 1,
              topics(who))


def apply_preset(admin, fid):
    """Press the permissions page's Staff-only posting button. Returns the
    (success, error) messages the landing page shows, '' for none."""
    html = post_permissions(admin, fid, {}, '/staff-only')[2]
    found = [re.search(r'<div class="flash-%s">(.*?)</div>' % kind, html, re.S)
             for kind in ('ok', 'error')]
    return tuple(unescape(m.group(1)) if m else '' for m in found)


def cells(fid):
    """A forum's stored overrides: group:view,reply,start ('-' = inherit)."""
    return sql("SELECT CONCAT(group_name, ':', IFNULL(can_view,'-'), ',', "
               "IFNULL(can_reply,'-'), ',', IFNULL(can_start,'-')) "
               "FROM forum_permissions WHERE forum_id=%d ORDER BY group_name" % fid).split()


def preset_cell_checks():
    """What the preset writes beyond Member start = Block (issue #260)."""
    mkuser('zz13_preset_admin', 'admin')
    admin = web_login('zz13_preset_admin')

    fid = mkforum('zz13 preset cells')
    set_overrides(admin, fid, {'perm_guest_view': '0', 'perm_member_view': '1',
                               'perm_member_reply': '0', 'perm_member_start': '1',
                               'perm_mod_reply': '1'})
    said = apply_preset(admin, fid)
    check('preset: with staff free to post it reports plain success',
          said == ('Staff-only posting set.', ''), said)
    check('preset: View, Reply and other groups are untouched',
          cells(fid) == ['guest:0,-,-', 'member:1,0,0', 'mod:-,1,-'], cells(fid))

    parent = mkforum('zz13 preset parent')
    child = mkforum('zz13 preset child')
    sql("UPDATE forums SET parent_id=%d WHERE id=%d" % (parent, child))
    set_overrides(admin, parent, {'perm_mod_start': '0', 'perm_admin_start': '0'})
    set_overrides(admin, child, {'perm_admin_view': '1'})
    apply_preset(admin, child)
    check('preset: a parent block on staff becomes explicit Allow',
          cells(child) == ['admin:1,-,1', 'member:-,-,0', 'mod:-,-,1'], cells(child))
    check('preset: the parent is not changed',
          cells(parent) == ['admin:-,-,0', 'mod:-,-,0'], cells(parent))

    # A Block this forum already has on staff stays, so the preset says so.
    for slug, groups, named in (('mod', ['mod'], 'Mod'),
                                ('both', ['mod', 'admin'], 'Mod and Admin')):
        fid = mkforum('zz13 preset own %s' % slug)
        set_overrides(admin, fid, {'perm_%s_start' % g: '0' for g in groups})
        ok, warned = apply_preset(admin, fid)
        check('preset: own block on %s is reported, not plain success' % named,
              ok == '' and '%s still cannot start topics' % named in warned
              and 'to Allow' in warned, (ok, warned))
        check('preset: own block on %s is left as it was' % named,
              cells(fid) == sorted(['member:-,-,0'] + ['%s:-,-,0' % g for g in groups]),
              cells(fid))


# ---- setup --------------------------------------------------------------

cleanup()

saved = {}
for key in ('flood_seconds', 'feature_pms', 'feature_reactions',
            'skin_selector', 'theme_light', 'theme_dark', 'theme_auto'):
    saved[key] = sql("SELECT `value` FROM settings WHERE `key`='%s'" % key)
    sql("INSERT INTO settings (`key`, `value`) VALUES ('%s', '1') "
        "ON DUPLICATE KEY UPDATE `value`='1'" % key)
sql("UPDATE settings SET `value`='0' WHERE `key`='flood_seconds'")

try:
    USERS = {
        'member': mkuser('zz13_member', 'member'),
        'mod': mkuser('zz13_mod', 'mod'),
        'admin': mkuser('zz13_admin', 'admin'),
        'super': mkuser('zz13_super', 'admin', 1),
    }
    AUX['warn_target'] = mkuser('zz13_warn_target', 'member')
    AUX['ban_target'] = mkuser('zz13_ban_target', 'member')
    AUX['ban_admin'] = mkuser('zz13_ban_admin', 'member')
    AUX['ban_super'] = mkuser('zz13_ban_super', 'member')
    AUX['group_target'] = mkuser('zz13_group_target', 'member')
    AUX['admin_target'] = mkuser('zz13_admin_target', 'admin')
    AUX['report_author'] = mkuser('zz13_report_author', 'member')
    AUX['verify_target'] = mkuser('zz13_verify_target', 'member')
    AUX['erase_admin'] = mkuser('zz13_erase_admin', 'member')
    AUX['erase_super'] = mkuser('zz13_erase_super', 'member')
    sql("UPDATE users SET email_verified=0 WHERE id=%d" % AUX['verify_target'])

    FORUM = int_sql("SELECT id FROM forums ORDER BY id LIMIT 1")
    FORUM_IDS = [int(x) for x in sql("SELECT id FROM forums ORDER BY id").splitlines() if x]
    if not FORUM or len(FORUM_IDS) < 3:
        die('the seeded board needs at least three forums')

    SESS['guest'] = make_session()
    SESS['member'] = make_session('zz13_member')
    SESS['mod'] = make_session('zz13_mod')
    SESS['admin'] = make_session('zz13_admin')
    SESS['super'] = make_session('zz13_super')
    for who in TIERS:
        SESS[who]['id'] = USERS.get(who, 0)
    SESS['report_author'] = make_session('zz13_report_author')
    SESS['report_author']['id'] = AUX['report_author']

    # Fixture content. Titles are the cleanup key, so every one starts "zz13 ".
    main = new_topic('member', 'zz13 main topic')
    MAIN_POST = post_id(main['id'])
    flag_topic = new_topic('member', 'zz13 flag topic')
    move_topic = new_topic('member', 'zz13 move topic')
    report_target = new_topic('report_author', 'zz13 report target')
    REPORT_TARGET_POST = post_id(report_target['id'])

    delpost = {who: new_topic('member', 'zz13 delpost %s' % who)
               for who in ('member', 'mod', 'admin', 'super')}
    deltopic = {who: new_topic('member', 'zz13 deltopic %s' % who)
                for who in ('mod', 'admin', 'super')}
    split = {}
    for who in ('mod', 'admin', 'super'):
        split[who] = new_topic('member', 'zz13 split %s' % who)
        add_reply('member', split[who], 'zz13 split reply %s' % who)
    merge = {who: new_topic('member', 'zz13 merge %s' % who)
             for who in ('mod', 'admin', 'super')}
    handle = {who: new_topic('super', 'zz13 handle %s' % who)
              for who in ('mod', 'admin', 'super')}
    # Reported post author must be a member: the staff-post shield refuses
    # a non-super moderator deleting staff content, which /mod/report/... uses.
    reportdel = {who: new_topic('report_author', 'zz13 reportdel %s' % who)
                 for who in ('mod', 'admin', 'super')}
    warnauthor = {who: new_topic('report_author', 'zz13 warnauthor %s' % who)
                  for who in ('mod', 'admin', 'super')}

    report_ids = {}

    handle_reports = {}
    for who in ('mod', 'admin', 'super'):
        handle_reports[who] = make_report('member', post_id(handle[who]['id']),
                                          'zz13 handle %s' % who)
    reportdel_reports = {}
    for who in ('mod', 'admin', 'super'):
        reportdel_reports[who] = make_report('member', post_id(reportdel[who]['id']),
                                             'zz13 reportdel %s' % who)
    warnauthor_reports = {}
    for who in ('mod', 'admin', 'super'):
        warnauthor_reports[who] = make_report('member', post_id(warnauthor[who]['id']),
                                              'zz13 warnauthor %s' % who)

    # ---- member tier -----------------------------------------------------
    newtitles = {who: 'zz13 newtopic %s' % who for who in ('member', 'mod', 'admin', 'super')}

    def new_topic_truth(who, _got):
        check('new-topic: %s row stored' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE title='%s'" % newtitles[who]) == 1)

    drive('new-topic', 'member', '/new-topic/%d' % FORUM,
          lambda who: {'title': newtitles[who], 'body': 'zz13 new-topic body'},
          truth=new_topic_truth)

    before_posts = int_sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % main['id'])
    replies = {who: 'zz13 reply %s' % who for who in ('member', 'mod', 'admin', 'super')}

    def reply_truth(who, _got):
        check('reply: %s post stored' % who,
              int_sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d AND user_id=%d "
                      "AND body_bbcode='%s'" % (main['id'], SESS[who]['id'], replies[who])) == 1)

    drive('reply', 'member', '/topic/%s/reply' % main['seg'],
          lambda who: {'body': replies[who]}, truth=reply_truth)
    check('reply: four posts added',
          int_sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % main['id']) == before_posts + 4)

    edits = {who: 'zz13 edit %s' % who for who in ('member', 'mod', 'admin', 'super')}

    def edit_truth(who, _got):
        check('edit post: %s stored' % who,
              sql("SELECT body_bbcode FROM posts WHERE id=%d" % MAIN_POST) == edits[who])

    drive('edit post', 'member', '/post/%d/edit' % MAIN_POST,
          lambda who: {'body': edits[who]}, truth=edit_truth)

    delpost_posts = {who: post_id(delpost[who]['id']) for who in delpost}
    drive('delete post', 'member', lambda who: '/post/%d/delete' % delpost_posts[who],
          lambda who: {},
          truth=lambda who, _got: check(
              'delete post: %s hid the post/topic' % who,
              int_sql("SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id "
                      "WHERE p.id=%d AND (p.deleted=1 OR t.deleted=1)" % delpost_posts[who]) == 1))

    def report_truth(who, _got):
        report_ids[who] = int_sql(
            "SELECT id FROM reports WHERE post_id=%d AND reporter_id=%d AND status='open' "
            "ORDER BY id DESC LIMIT 1" % (REPORT_TARGET_POST, SESS[who]['id']))
        check('report: %s open report stored' % who, report_ids[who] > 0)

    drive('report post', 'member', '/post/%d/report' % REPORT_TARGET_POST,
          lambda who: {'reason': 'zz13 report %s' % who}, truth=report_truth)

    def react_truth(who, _got):
        check('react: %s reaction stored' % who,
              int_sql("SELECT COUNT(*) FROM post_reactions WHERE post_id=%d AND user_id=%d"
                      % (MAIN_POST, SESS[who]['id'])) == 1)

    drive('react', 'member', '/post/%d/react' % MAIN_POST,
          lambda who: {'reaction': 'like'}, truth=react_truth)

    # Email verification (#60): the resend page is member-only and answers the
    # same way for every account, so this asserts the tier, not a stored row.
    drive('resend verification', 'member', '/verify-email/resend',
          lambda who: {}, loc='/verify-email')

    # Self-service erasure (#189): the member route is driven with a wrong
    # password so no tier can start a real erasure; the refusal is the same
    # flash and redirect for every signed-in tier.
    def erase_truth(who, _got):
        check('erase account: %s wrong password starts nothing' % who,
              sql("SELECT COUNT(*) FROM users WHERE erasure_requested_at IS NOT NULL "
                  "AND id=%d" % SESS[who]['id']) == '0')

    drive('erase account (wrong password)', 'member', '/settings/erase',
          lambda who: {'password': 'zz13-wrong-password'}, loc='/settings/erase',
          truth=erase_truth)

    # PM compose + delete, drafts: shared fixtures per signed-in tier.
    for who in TIERS:
        subject = 'zz13 pm %s' % who
        if who == 'guest':
            st, loc, _ = send(who, '/pm/new', {'to': 'zz13_warn_target',
                                               'subject': subject, 'body': 'zz13 body'})
            check('pm new: guest sent to login', st == 302 and '/login?next=' in loc,
                  '%s %s' % (st, loc))
            st, loc, _ = send(who, '/pm/1/delete', {})
            check('pm delete: guest sent to login', st == 302 and '/login?next=' in loc,
                  '%s %s' % (st, loc))
            for path in ('/pm/draft/new', '/pm/draft/1', '/pm/draft/1/discard'):
                st, loc, _ = send(who, path, {'subject': 'zz13 draft', 'body': 'zz13 body'})
                check('%s: guest sent to login' % path, st == 302 and '/login?next=' in loc,
                      '%s %s' % (st, loc))
            continue

        st, loc, _ = send(who, '/pm/new', {'to': 'zz13_warn_target',
                                           'subject': subject, 'body': 'zz13 body'})
        check('pm new: %s allowed' % who, st in (302, 303), st)
        check('pm new: %s redirects to the message' % who, loc.startswith('/pm/'), loc)
        pmid = int(loc.rstrip('/').rsplit('/', 1)[-1]) if loc.startswith('/pm/') else 0
        check('pm new: %s row stored' % who,
              int_sql("SELECT COUNT(*) FROM pms WHERE sender_id=%d AND subject='%s'"
                      % (SESS[who]['id'], subject)) == 1)
        st, _loc, _ = send(who, '/pm/%d/delete' % pmid, {})
        check('pm delete: %s allowed' % who, st in (302, 303), st)
        check('pm delete: %s stored deletion' % who,
              int_sql("SELECT COUNT(*) FROM pms WHERE id=%d AND sender_deleted=1" % pmid) == 1)

        st, loc, _ = send(who, '/pm/draft/new',
                          {'to': 'zz13_warn_target', 'subject': 'zz13 draft %s' % who,
                           'body': 'zz13 draft body', 'save': '1'})
        check('pm draft new: %s allowed' % who, st in (302, 303), st)
        did = int(loc.rstrip('/').rsplit('/', 1)[-1]) if loc.startswith('/pm/draft/') else 0
        check('pm draft new: %s row stored' % who,
              int_sql("SELECT COUNT(*) FROM pm_drafts WHERE id=%d AND user_id=%d"
                      % (did, SESS[who]['id'])) == 1)
        st, _loc, _ = send(who, '/pm/draft/%d' % did,
                           {'to': 'zz13_warn_target', 'subject': 'zz13 draft edited %s' % who,
                            'body': 'zz13 draft edited body'})
        check('pm draft edit: %s allowed' % who, st in (302, 303), st)
        check('pm draft edit: %s body stored' % who,
              sql("SELECT body_bbcode FROM pm_drafts WHERE id=%d" % did) == 'zz13 draft edited body')
        st, _loc, _ = send(who, '/pm/draft/%d/discard' % did, {})
        check('pm draft discard: %s allowed' % who, st in (302, 303), st)
        check('pm draft discard: %s row gone' % who,
              int_sql("SELECT COUNT(*) FROM pm_drafts WHERE id=%d" % did) == 0)

    bios = {who: 'zz13 bio %s' % who for who in ('member', 'mod', 'admin', 'super')}
    emails = {who: 'zz13_%s@example.com' % who for who in ('member', 'mod', 'admin', 'super')}

    def profile_truth(who, _got):
        check('settings profile: %s bio stored' % who,
              sql("SELECT bio FROM users WHERE id=%d" % SESS[who]['id']) == bios[who])

    drive('settings profile', 'member', '/settings/profile',
          lambda who: {'form': 'profile', 'email': emails[who], 'bio': bios[who], 'email_password': PW},
          truth=profile_truth)

    def export_truth(who, got):
        check('data export: %s download is JSON for their own account' % who,
              '"username": "zz13_%s"' % who in got[2])
        check('data export: %s clock started' % who,
              sql("SELECT last_export_at IS NOT NULL FROM users WHERE id=%d" % SESS[who]['id']) == '1')

    drive('data export', 'member', '/settings/export', lambda who: {'password': PW},
          status=(200,), truth=export_truth)

    # MFA POSTs change credentials. Prove the tier gate with a stale token so
    # no probe enrolls a factor, spends a step-up window or rotates codes.
    for who in TIERS:
        st, _loc, body = send(who, '/login/mfa', {'code': '000000'}, csrf='stale')
        check('mfa challenge: %s stale token refused' % who,
              st == 200 and 'session expired' in body.lower(), st)
        st, _loc, body = send(who, '/login/passkey', {'passkey': '{}'}, csrf='stale')
        check('passkey sign-in: %s stale token refused' % who,
              st == 200 and 'session expired' in body.lower(), st)
    for name, path in (
        ('mfa start enrollment', '/settings/security/enroll'),
        ('mfa confirm enrollment', '/settings/security/enroll/confirm'),
        ('mfa step-up', '/settings/security/stepup'),
        ('mfa remove factor', '/settings/security/remove'),
        ('mfa regenerate codes', '/settings/security/regenerate'),
        ('mfa add passkey', '/settings/security/passkey/new'),
    ):
        drive(name + ' (tier only)', 'member', path, lambda who: {}, stale=True)

    # ---- staff tier ------------------------------------------------------
    flags = {'pinned': {}, 'locked': {}}
    for flag in ('pinned', 'locked'):
        initial = int_sql("SELECT %s FROM topics WHERE id=%d" % (flag, flag_topic['id']))
        expected = {'mod': 1 - initial, 'admin': initial, 'super': 1 - initial}
        flags[flag] = expected

        def flag_truth(who, _got, f=flag, exp=expected):
            check('%s: %s toggled' % (f, who),
                  int_sql("SELECT %s FROM topics WHERE id=%d" % (f, flag_topic['id'])) == exp[who])

        drive('%s topic' % flag, 'staff', '/topic/%d/%s' % (flag_topic['id'], flag),
              lambda who: {}, truth=flag_truth)

    drive('delete topic', 'staff', lambda who: '/topic/%d/delete' % deltopic[who]['id'],
          lambda who: {},
          truth=lambda who, _got: check(
              'delete topic: %s hid it' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE id=%d AND deleted=1" % deltopic[who]['id']) == 1))

    # ---- soft deletions (#65): restore and purge are staff actions -------
    # A hidden reply per staff tier is restored, re-hidden and purged; then a
    # hidden topic per tier gets the same treatment.
    soft = {}
    for who in ('mod', 'admin', 'super'):
        topic = new_topic('member', 'zz13 soft %s' % who)
        add_reply('member', topic, 'zz13 soft reply %s' % who)
        reply = int_sql("SELECT MAX(id) FROM posts WHERE topic_id=%d" % topic['id'])
        st, _loc, _body = send('member', '/post/%d/delete' % reply, {}, csrf='valid')
        if st not in (302, 303):
            die('fixture soft post delete failed: %s' % st)
        soft[who] = {'topic': topic, 'post': reply}

    drive('restore post', 'staff', lambda who: '/post/%d/restore' % soft[who]['post'],
          lambda who: {},
          truth=lambda who, _got: check(
              'restore post: %s cleared the hidden flag' % who,
              int_sql("SELECT COUNT(*) FROM posts WHERE id=%d AND deleted=0"
                      % soft[who]['post']) == 1))
    for who in soft:
        send('member', '/post/%d/delete' % soft[who]['post'], {}, csrf='valid')
    drive('purge post', 'staff', lambda who: '/post/%d/purge' % soft[who]['post'],
          lambda who: {},
          truth=lambda who, _got: check(
              'purge post: %s removed the row' % who,
              int_sql("SELECT COUNT(*) FROM posts WHERE id=%d" % soft[who]['post']) == 0))

    for who in soft:
        st, _loc, _body = send('admin', '/topic/%d/delete' % soft[who]['topic']['id'], {}, csrf='valid')
        if st not in (302, 303):
            die('fixture soft topic delete failed: %s' % st)
    drive('restore topic', 'staff', lambda who: '/topic/%d/restore' % soft[who]['topic']['id'],
          lambda who: {},
          truth=lambda who, _got: check(
              'restore topic: %s cleared the hidden flag' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE id=%d AND deleted=0"
                      % soft[who]['topic']['id']) == 1))
    for who in soft:
        send('admin', '/topic/%d/delete' % soft[who]['topic']['id'], {}, csrf='valid')
    drive('purge topic', 'staff', lambda who: '/topic/%d/purge' % soft[who]['topic']['id'],
          lambda who: {},
          truth=lambda who, _got: check(
              'purge topic: %s removed the row' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE id=%d" % soft[who]['topic']['id']) == 0))

    move_dest = {'mod': FORUM_IDS[1], 'admin': FORUM_IDS[2], 'super': FORUM_IDS[0]}
    drive('move topic', 'staff', '/topic/%d/move' % move_topic['id'],
          lambda who: {'forum_id': move_dest[who]},
          truth=lambda who, _got: check(
              'move topic: %s landed in forum %d' % (who, move_dest[who]),
              int_sql("SELECT forum_id FROM topics WHERE id=%d" % move_topic['id']) == move_dest[who]))

    # Bulk topic actions (#66): one request, one transaction. The confirm step
    # renders for staff; only staff reach the POST, and the batch really runs.
    bulk_each = {who: new_topic('member', 'zz13 bulk %s' % who)
                 for who in ('mod', 'admin', 'super')}
    bulk_get = new_topic('member', 'zz13 bulkget')
    st, _loc, html = send('mod', '/mod/topics/bulk?action=lock&topic_ids[]=%d'
                          % bulk_get['id'])
    check('bulk confirm step renders for staff',
          st == 200 and 'Confirm bulk lock' in html, '%s %s' % (st, html[:120]))
    check('bulk confirm step names the topic', 'zz13 bulkget' in html)

    def bulk_truth(who, _got):
        check('bulk delete: %s hid its topic' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE id=%d AND deleted=1"
                      % bulk_each[who]['id']) == 1)

    drive('bulk topic action', 'staff', '/mod/topics/bulk',
          lambda who: {'action': 'delete', 'topic_ids[]': bulk_each[who]['id'],
                       'return': '/'},
          truth=bulk_truth)

    split_post = {who: int_sql("SELECT id FROM posts WHERE topic_id=%d ORDER BY id DESC LIMIT 1"
                               % split[who]['id'])
                  for who in split}
    split_title = {who: 'zz13 split new %s' % who for who in split}

    def split_truth(who, _got):
        check('split topic: %s created the new topic' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE title='%s'" % split_title[who]) == 1)
        check('split topic: %s left one post behind' % who,
              int_sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % split[who]['id']) == 1)

    drive('split topic', 'staff', lambda who: '/topic/%d/split' % split[who]['id'],
          lambda who: {'title': split_title[who], 'post_ids[]': split_post[who]},
          truth=split_truth)

    def merge_truth(who, _got):
        check('merge topic: %s deleted the source' % who,
              int_sql("SELECT COUNT(*) FROM topics WHERE id=%d" % merge[who]['id']) == 0)
        check('merge topic: %s moved the post' % who,
              int_sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % main['id']) >= 1)

    drive('merge topic', 'staff', lambda who: '/topic/%d/merge' % merge[who]['id'],
          lambda who: {'target': str(main['id'])}, truth=merge_truth)

    warn_before = {'n': int_sql("SELECT COUNT(*) FROM warnings WHERE user_id=%d" % AUX['warn_target'])}

    def warn_truth(who, _got):
        warn_before['n'] += 1
        check('warn: %s stored warning' % who,
              int_sql("SELECT COUNT(*) FROM warnings WHERE user_id=%d" % AUX['warn_target'])
              == warn_before['n'])

    drive('warn member', 'staff', '/members/%d/warn' % AUX['warn_target'],
          lambda who: {'reason': 'zz13 warn %s' % who}, truth=warn_truth)

    ban_ids = {}
    drive('ban member', 'staff', '/members/%d/ban' % AUX['ban_target'],
          lambda who: {'reason': 'zz13 ban %s' % who, 'days': '1'},
          truth=lambda who, _got: ban_ids.__setitem__(
              who, int_sql("SELECT id FROM bans WHERE user_id=%d AND lifted_at IS NULL "
                           "AND reason='zz13 ban %s' ORDER BY id DESC LIMIT 1"
                           % (AUX['ban_target'], who))))

    check('ban: one active ban per allowed tier', len(ban_ids) == 3 and all(ban_ids.values()),
          ban_ids)

    def unban_truth(who, _got):
        check('unban member: %s lifted the ban' % who,
              sql("SELECT lifted_at FROM bans WHERE id=%d" % ban_ids[who]) not in ('', 'NULL'))

    drive('unban member', 'staff', lambda who: '/members/unban/%d' % ban_ids[who],
          lambda who: {'reason': 'zz13 unban %s' % who}, truth=unban_truth)

    def handle_truth(who, _got):
        check('report handle: %s dismissed' % who,
              sql("SELECT status FROM reports WHERE id=%d" % handle_reports[who]) == 'dismissed')

    drive('report handle', 'staff',
          lambda who: '/mod/report/%d/handle' % handle_reports[who],
          lambda who: {'status': 'dismissed', 'note': ''}, truth=handle_truth)

    reportdel_posts = {who: post_id(reportdel[who]['id']) for who in reportdel}

    def reportdel_truth(who, _got):
        check('report delete-post: %s hid the post/topic' % who,
              int_sql("SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id "
                      "WHERE p.id=%d AND (p.deleted=1 OR t.deleted=1)" % reportdel_posts[who]) == 1)
        check('report delete-post: %s resolved the report' % who,
              sql("SELECT status FROM reports WHERE id=%d" % reportdel_reports[who]) == 'resolved')

    drive('report delete-post', 'staff',
          lambda who: '/mod/report/%d/delete-post' % reportdel_reports[who],
          lambda who: {}, truth=reportdel_truth)

    warn_author_before = {'n': int_sql("SELECT COUNT(*) FROM warnings WHERE user_id=%d"
                                       % AUX['report_author'])}

    def warnauthor_truth(who, _got):
        warn_author_before['n'] += 1
        check('report warn-author: %s warned the author' % who,
              int_sql("SELECT COUNT(*) FROM warnings WHERE user_id=%d" % AUX['report_author'])
              == warn_author_before['n'])
        check('report warn-author: %s resolved the report' % who,
              sql("SELECT status FROM reports WHERE id=%d" % warnauthor_reports[who]) == 'resolved')

    drive('report warn-author', 'staff',
          lambda who: '/mod/report/%d/warn-author' % warnauthor_reports[who],
          lambda who: {'reason': 'zz13 warn-author %s' % who}, truth=warnauthor_truth)

    # ---- admin tier ------------------------------------------------------
    cats = {who: 'zz13 cat %s' % who for who in ('admin', 'super')}
    cat_ids = {}

    def cat_truth(who, _got):
        cat_ids[who] = int_sql("SELECT id FROM categories WHERE title='%s' ORDER BY id DESC LIMIT 1"
                               % cats[who])
        check('add category: %s row stored' % who, cat_ids[who] > 0)

    drive('add category', 'admin', '/admin/add-category',
          lambda who: {'title': cats[who]}, truth=cat_truth)

    forums = {who: 'zz13 forum %s' % who for who in ('admin', 'super')}
    forum_ids = {}

    def addforum_truth(who, _got):
        forum_ids[who] = int_sql("SELECT id FROM forums WHERE name='%s' ORDER BY id DESC LIMIT 1"
                                 % forums[who])
        check('add forum: %s row stored' % who, forum_ids[who] > 0)

    drive('add forum', 'admin', '/admin/add-forum',
          lambda who: {'category_id': cat_ids[who], 'name': forums[who],
                       'description': 'zz13 description'},
          truth=addforum_truth)

    def movecat_truth(who, _got):
        st, _loc, _ = send(who, '/admin/category/%d/move/down' % cat_ids[who], {})
        check('category move: %s restored order' % who, st in (302, 303), st)

    drive('category move', 'admin',
          lambda who: '/admin/category/%d/move/up' % cat_ids[who],
          lambda who: {}, truth=movecat_truth)

    renamed_cats = {who: 'zz13 cat %s renamed' % who for who in ('admin', 'super')}
    drive('category rename', 'admin', lambda who: '/admin/category/%d/rename' % cat_ids[who],
          lambda who: {'title': renamed_cats[who]},
          truth=lambda who, _got: check(
              'category rename: %s stored' % who,
              sql("SELECT title FROM categories WHERE id=%d" % cat_ids[who]) == renamed_cats[who]))

    def moveforum_truth(who, _got):
        st, _loc, _ = send(who, '/admin/forum/%d/move/up' % forum_ids[who], {})
        check('forum move: %s restored order' % who, st in (302, 303), st)

    drive('forum move', 'admin', lambda who: '/admin/forum/%d/move/down' % forum_ids[who],
          lambda who: {}, truth=moveforum_truth)

    renamed_forums = {who: 'zz13 forum %s renamed' % who for who in ('admin', 'super')}
    drive('forum rename', 'admin', lambda who: '/admin/forum/%d/rename' % forum_ids[who],
          lambda who: {'name': renamed_forums[who], 'description': 'zz13 renamed',
                       'category_id': cat_ids[who]},
          truth=lambda who, _got: check(
              'forum rename: %s stored' % who,
              sql("SELECT name FROM forums WHERE id=%d" % forum_ids[who]) == renamed_forums[who]))

    def perm_truth(who, _got):
        check('forum permissions: %s stored the guest block' % who,
              sql("SELECT can_view FROM forum_permissions "
                  "WHERE forum_id=%d AND group_name='guest'" % forum_ids[who]) == '0')
        check('forum permissions: %s stored only that override' % who,
              int_sql("SELECT COUNT(*) FROM forum_permissions "
                      "WHERE forum_id=%d" % forum_ids[who]) == 1)
        st, _loc, _ = send(who, '/admin/forum/%d/permissions' % forum_ids[who], {})
        check('forum permissions: %s restored the defaults' % who, st in (302, 303), st)
        check('forum permissions: %s removed the override' % who,
              int_sql("SELECT COUNT(*) FROM forum_permissions "
                      "WHERE forum_id=%d" % forum_ids[who]) == 0)

    drive('forum permissions', 'admin',
          lambda who: '/admin/forum/%d/permissions' % forum_ids[who],
          lambda who: {'perm_guest_view': '0'}, truth=perm_truth)

    def preset_truth(who, _got):
        check('staff-only preset: %s stored only Member start = Block' % who,
              cells(forum_ids[who]) == ['member:-,-,0'], cells(forum_ids[who]))
        st, _loc, _ = send(who, '/admin/forum/%d/permissions' % forum_ids[who], {})
        check('staff-only preset: %s restored the defaults' % who, st in (302, 303), st)

    def preset_path(who):
        return '/admin/forum/%d/permissions/staff-only' % forum_ids[who]

    for bad in (None, 'stale'):
        st, _loc, _ = send('admin', preset_path('admin'), {}, csrf=bad)
        check('staff-only preset: %s CSRF token writes nothing' % (bad or 'missing'),
              cells(forum_ids['admin']) == [], '%s %s' % (st, cells(forum_ids['admin'])))

    drive('staff-only preset', 'admin', preset_path, lambda who: {}, truth=preset_truth)

    drive('forum delete', 'admin', lambda who: '/admin/forum/%d/delete' % forum_ids[who],
          lambda who: {},
          truth=lambda who, _got: check(
              'forum delete: %s removed it' % who,
              int_sql("SELECT COUNT(*) FROM forums WHERE id=%d" % forum_ids[who]) == 0))

    drive('category delete', 'admin', lambda who: '/admin/category/%d/delete' % cat_ids[who],
          lambda who: {},
          truth=lambda who, _got: check(
              'category delete: %s removed it' % who,
              int_sql("SELECT COUNT(*) FROM categories WHERE id=%d" % cat_ids[who]) == 0))

    # Two bans created outside the ban route, so each admin-tier session can
    # lift one through /admin/unban (the route under test).
    sql("INSERT INTO bans (user_id, banned_by, reason, expires_at, created_at) "
        "VALUES (%d, %d, 'zz13 admin unban fixture', NULL, NOW())"
        % (AUX['ban_admin'], USERS['super']))
    admin_ban = int_sql("SELECT MAX(id) FROM bans WHERE user_id=%d" % AUX['ban_admin'])
    sql("INSERT INTO bans (user_id, banned_by, reason, expires_at, created_at) "
        "VALUES (%d, %d, 'zz13 super unban fixture', NULL, NOW())"
        % (AUX['ban_super'], USERS['super']))
    super_ban = int_sql("SELECT MAX(id) FROM bans WHERE user_id=%d" % AUX['ban_super'])
    admin_bans = {'admin': admin_ban, 'super': super_ban}

    drive('admin unban', 'admin', lambda who: '/admin/unban/%d' % admin_bans[who],
          lambda who: {'reason': 'zz13 admin unban %s' % who},
          truth=lambda who, _got: check(
              'admin unban: %s lifted the ban' % who,
              sql("SELECT lifted_at FROM bans WHERE id=%d" % admin_bans[who]) not in ('', 'NULL')))

    # ---- super tier ------------------------------------------------------
    board_name = sql("SELECT `value` FROM settings WHERE `key`='board_name'")
    drive('admin settings save', 'super', '/admin/settings',
          lambda who: {'return': 'settings', 'board_name': board_name},
          loc='/admin/settings?saved=1',
          truth=lambda who, _got: check(
              'admin settings save: board name unchanged',
              sql("SELECT `value` FROM settings WHERE `key`='board_name'") == board_name))

    # The test board already has an app key, so the super tier must land on the
    # refusal (no rotate, no log) — the write paths live in scripts/mfatest.py.
    drive('app key generate', 'super', '/admin/security/app-key',
          lambda who: {}, loc='/admin/security',
          truth=lambda who, _got: check(
              'app key generate: %s did not rotate the key' % who,
              sql("SELECT COUNT(*) FROM modlog WHERE action='mfa_app_key_generate'") == '0'))

    tagline = sql("SELECT `value` FROM settings WHERE `key`='board_tagline'")
    labels = {sk: sql("SELECT `value` FROM settings WHERE `key`='skin_label_%s'" % sk)
              for sk in ('classic', 'midnight', 'silver')}

    def theme_fields(_who):
        f = {'skin': 'classic', 'mode': 'light', 'board_tagline': tagline + ' zz280-hijack'}
        for sk, v in labels.items():
            f['label[%s]' % sk] = v
        return f

    drive('theme save', 'super', '/admin/theme/save', theme_fields,
          loc='/admin/theme?skin=classic&mode=light&saved=1',
          truth=lambda who, _got: check(
              'theme save: tagline unchanged',
              sql("SELECT `value` FROM settings WHERE `key`='board_tagline'") == tagline))

    drive('theme reset one skin', 'super', '/admin/theme/reset/classic',
          lambda who: {}, loc='/admin/theme?reset=classic')

    drive('theme reset all (tier only)', 'super', '/admin/theme/reset-all',
          lambda who: {}, stale=True)
    drive('features save (tier only)', 'super', '/admin/features',
          lambda who: {}, stale=True)
    drive('plugin toggle', 'super', '/admin/plugin/zz13-no-such-plugin',
          lambda who: {}, loc='/admin/plugins')
    drive('plugin uninstall', 'super', '/admin/plugin/zz13-no-such-plugin/uninstall',
          lambda who: {}, loc='/admin/plugins')
    drive('plugin catalog add', 'super', '/admin/plugins/catalog',
          lambda who: {'url': 'http://example.invalid/zz214.json'}, loc='/admin/plugins',
          truth=lambda who, _got: check(
              'plugin catalog add: %s stored nothing for a non-HTTPS URL' % who,
              sql("SELECT COUNT(*) FROM settings WHERE `key`='plugin_catalogs' AND `value` LIKE '%zz214%'") == '0'))
    drive('plugin catalog remove', 'super', '/admin/plugins/catalog/remove',
          lambda who: {'url': 'https://example.invalid/zz214.json'}, loc='/admin/plugins')
    drive('plugin catalog refresh', 'super', '/admin/plugins/catalog/refresh',
          lambda who: {}, loc='/admin/plugins')
    drive('plugin catalog install', 'super', '/admin/plugins/catalog/install',
          lambda who: {'url': 'https://example.invalid/zz215.json', 'id': 'zz215-none'}, loc='/admin/plugins',
          truth=lambda who, _got: check(
              'plugin catalog install: %s installed nothing from an unconfigured catalog' % who,
              not os.path.isdir(os.path.join(ROOT, 'plugins', 'zz215-none'))))
    drive('plugin catalog update', 'super', '/admin/plugins/catalog/update',
          lambda who: {'url': 'https://example.invalid/zz216.json', 'id': 'zz216-none'}, loc='/admin/plugins',
          truth=lambda who, _got: check(
              'plugin catalog update: %s changed nothing for an unconfigured catalog' % who,
              not os.path.isdir(os.path.join(ROOT, 'plugins', 'zz216-none'))))
    drive('plugin zip upload', 'super', '/admin/plugins/upload',
          lambda who: {}, loc='/admin/plugins')
    drive('import test', 'super', '/admin/import/test',
          lambda who: {'source': ''}, status=(200,), body_has='Pick phpBB, SMF or MyBB')
    drive('import run', 'super', '/admin/import/run',
          lambda who: {}, loc='/admin/import')

    def group_truth(who, _got):
        check('user group: %s set mod' % who,
              sql("SELECT user_group FROM users WHERE id=%d" % AUX['group_target']) == 'mod')
        st, _loc, _ = send(who, '/admin/user/%d/group' % AUX['group_target'],
                           {'group': 'member'})
        check('user group: %s restored member' % who, st in (302, 303), st)
        check('user group: %s stored member' % who,
              sql("SELECT user_group FROM users WHERE id=%d" % AUX['group_target']) == 'member')

    drive('user group', 'super', '/admin/user/%d/group' % AUX['group_target'],
          lambda who: {'group': 'mod'}, loc='/admin/users', truth=group_truth)

    def super_toggle_truth(who, _got):
        check('user super: %s granted super' % who,
              sql("SELECT is_super FROM users WHERE id=%d" % AUX['admin_target']) == '1')
        st, _loc, _ = send(who, '/admin/user/%d/super' % AUX['admin_target'], {})
        check('user super: %s revoked again' % who, st in (302, 303), st)
        check('user super: %s stored revoke' % who,
              sql("SELECT is_super FROM users WHERE id=%d" % AUX['admin_target']) == '0')

    drive('user super', 'super', '/admin/user/%d/super' % AUX['admin_target'],
          lambda who: {}, loc='/admin/users', truth=super_toggle_truth)

    def verify_truth(who, _got):
        check('verify member: %s stored the verified flag' % who,
              sql("SELECT email_verified FROM users WHERE id=%d" % AUX['verify_target']) == '1')
        sql("UPDATE users SET email_verified=0 WHERE id=%d" % AUX['verify_target'])

    drive('verify member', 'admin', '/admin/user/%d/verify' % AUX['verify_target'],
          lambda who: {}, loc='/admin/users', truth=verify_truth)

    # One erase target per allowed tier: the first erasure removes its row.
    erase_who = {'admin': ('erase_admin', 'zz13_erase_admin'),
                 'super': ('erase_super', 'zz13_erase_super')}

    def erase_truth(who, _got):
        check('erase member: %s removed the member' % who,
              sql("SELECT COUNT(*) FROM users WHERE id=%d" % AUX[erase_who[who][0]]) == '0')

    drive('erase member', 'admin',
          lambda who: '/admin/user/%d/erase' % AUX[erase_who[who][0]],
          lambda who: {'username': erase_who[who][1]}, loc='/admin/users', truth=erase_truth)

    drive('run erasure (tier only)', 'admin',
          '/admin/erasures/%d/run' % AUX['verify_target'], lambda who: {}, stale=True)

    drive('mfa reset (tier only)', 'super',
          '/admin/user/%d/mfa-reset' % AUX['group_target'], lambda who: {}, stale=True)

    drive('database migrate (tier only)', 'super', '/admin/migrate',
          lambda who: {}, stale=True)
    drive('repair html (tier only)', 'super', '/admin/repair-html',
          lambda who: {}, stale=True)

    # ---- public auth forms: CSRF for every session ----------------------
    # Tier is not the issue here; the form must refuse a stale token and run
    # nothing. Logged-in users are sent home from the guest-only forms before
    # the token is read, which is also a refusal with no side effect.
    resets_before = int_sql("SELECT COUNT(*) FROM password_resets")
    regs_before = int_sql("SELECT COUNT(*) FROM users WHERE username LIKE 'zz13_reg%'")
    for name, path, fields in (
        ('login', '/login', {'login': 'zz13_nobody', 'password': 'wrong-password'}),
        ('register', '/register', {'username': 'zz13_reg_probe',
                                   'email': 'zz13_reg_probe@example.com',
                                   'password': PW}),
        ('forgot password', '/forgot-password', {'login': 'zz13_member'}),
        ('reset password', '/reset-password', {'token': 'zz13-dead-token',
                                               'password': 'zz13-newpass',
                                               'password2': 'zz13-newpass'}),
        ('verify email', '/verify-email', {'token': 'f' * 64}),
        ('cancel erasure link', '/erase-account/cancel', {'token': 'f' * 64}),
        ('erase now link', '/erase-account/now', {'token': 'f' * 64}),
        ('cancel erasure sign-in', '/login/erasure', {}),
        ('logout', '/logout', {}),
    ):
        for who in TIERS:
            st, loc, body = send(who, path, fields, csrf='stale')
            if who != 'guest' and name in ('forgot password', 'reset password'):
                check('%s: %s sent home from a guest-only form' % (name, who),
                      st == 302 and loc == '/', '%s %s' % (st, loc))
            else:
                check('%s: %s stale token refused' % (name, who),
                      st == 200 and 'session expired' in body.lower(), st)
                if name == 'logout' and who != 'guest':
                    check('%s: %s session survived the refused logout' % (name, who),
                          'Log out' in SESS[who]['follow'].open(base + '/').read().decode())
    check('register: refused posts created no account',
          int_sql("SELECT COUNT(*) FROM users WHERE username LIKE 'zz13_reg%'") == regs_before)
    check('password reset forms: refused posts issued no token',
          int_sql("SELECT COUNT(*) FROM password_resets") == resets_before)

    # ---- anonymous preference switchers (public, sessionless CSRF) -------
    for who in TIERS:
        st, loc, _ = send(who, '/skin/midnight', {}, csrf=None)
        check('skin switcher: %s without a token refused' % who,
              st == 302 and loc == '/' and cookie(who, 'retrobb_skin') is None,
              '%s %s' % (st, loc))
        a = anon_token(who)
        check('skin switcher: %s page minted an anon token' % who, bool(a))
        st, loc, _ = send(who, '/skin/midnight', {'anon_csrf': a}, csrf=None)
        check('skin switcher: %s with a token works' % who,
              st == 302 and 'picked=skin' in loc and cookie(who, 'retrobb_skin') == 'midnight',
              '%s %s %r' % (st, loc, cookie(who, 'retrobb_skin')))

        st, loc, _ = send(who, '/theme/dark', {}, csrf=None)
        check('theme switcher: %s without a token refused' % who,
              st == 302 and loc == '/' and cookie(who, 'retrobb_theme') is None,
              '%s %s' % (st, loc))
        a = anon_token(who)
        st, loc, _ = send(who, '/theme/dark', {'anon_csrf': a}, csrf=None)
        check('theme switcher: %s with a token works' % who,
              st == 302 and 'picked=theme' in loc and cookie(who, 'retrobb_theme') == 'dark',
              '%s %s %r' % (st, loc, cookie(who, 'retrobb_theme')))

    # ---- Member "Start topics" = Block (issue #258) ----------------------
    blocked_start_checks('blocked start', 'staffonly',
                         lambda admin, fid: set_overrides(admin, fid, {'perm_member_start': '0'}))
    blocked_start_checks('preset', 'preset', apply_preset)
    preset_cell_checks()

    # ---- router coverage: a new POST route needs a probe -----------------
    router = open(os.path.join(ROOT, 'public', 'index.php'), encoding='utf-8').read()
    patterns = re.findall(r"\$r->post\('#\^(.+?)\$#',", router)
    missing = [p for p in patterns
               if not any(re.match(p, path) for path in PROBED)]
    check('every POST route in the router is driven by authzcheck',
          not missing, 'no probe for: ' + ', '.join(missing) if missing else
          '%d patterns' % len(patterns))

    # ---- matrix coverage: every route needs a row, GET included ----------
    # Markdown escapes the pipe inside a table cell; the router pattern has a
    # raw one, so normalise before comparing.
    matrix = open(os.path.join(ROOT, 'docs', 'security', 'route-matrix.md'),
                  encoding='utf-8').read().replace('\\|', '|')
    routes = re.findall(r"\$r->(?:get|post)\('#\^(.+?)\$#',", router)
    unmapped = [p for p in routes if '`%s`' % p not in matrix]
    check('every route in the router has a route-matrix row',
          not unmapped, 'no row for: ' + ', '.join(unmapped) if unmapped else
          '%d routes' % len(routes))

finally:
    cleanup()
    for key, value in saved.items():
        sql("UPDATE settings SET `value`='%s' WHERE `key`='%s'" % (value, key))

finish()
