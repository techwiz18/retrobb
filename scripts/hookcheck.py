"""Page-level page_users hook (issue #23). A fixture plugin records what it
receives; every case compares that against the user ids the page actually
renders (stored truth), never against core internals.

Cases: topic (dedup, starter included), forum, board index, member list with
pagination (current page only), search, messages, an empty page firing once
with [], AdminCP firing nothing, and page_users landing before the first
per-row callback of the request.

The member posts and receives messages through a probe account this suite
creates and removes, never a shared seed user: a warning inherited from an
earlier suite renders the same `flash-error` banner and used to fail the
fixture reply (audit M5, issue #13)."""
import glob, json, os, re, shutil, subprocess, sys, urllib.parse, urllib.request, urllib.error, http.cookiejar

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8081')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
TESTCFG = os.path.join(ROOT, 'storage', 'test-config.php')
LOG = os.path.join(ROOT, 'storage', 'zz23-pageusers.jsonl')
MEMBER = 'zz23_pageuser'
MEMBER_PW = 'password123'


def session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def login(op, u, p):
    html = op.open(base + '/login').read().decode()
    op.open(urllib.request.Request(base + '/login',
        data=urllib.parse.urlencode({'csrf': csrf(html), 'login': u, 'password': p}).encode()))


def get(op, path):
    return op.open(base + path).read().decode()


def post(op, formpage, path, fields):
    html = op.open(base + formpage).read().decode()
    fields['csrf'] = csrf(html)
    return op.open(urllib.request.Request(base + path,
        data=urllib.parse.urlencode(fields).encode())).read().decode()


def post_ok(op, formpage, path, fields, name):
    """POST and fail loudly if the form re-rendered with a flash error."""
    body = post(op, formpage, path, fields)
    check(name, 'flash-error' not in body, [ln.strip() for ln in body.splitlines() if 'flash-error' in ln][:1])
    return body


def sql(q):
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', q], capture_output=True, text=True,
                       cwd=ROOT, env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()


def sql_ids(q):
    """Run a one-column query and return the ids as a sorted distinct int list."""
    return sorted({int(x) for x in sql(q).splitlines() if x.strip() and x.strip() != 'NULL'})


def drop_member(uid):
    """Remove the probe member and every row a reply/PM may have left."""
    uid = uid or int(sql("SELECT id FROM users WHERE username='%s'" % MEMBER) or 0)
    if not uid:
        return
    sql("DELETE FROM warnings WHERE user_id=%d" % uid)
    sql("DELETE FROM bans WHERE user_id=%d" % uid)
    sql("DELETE FROM notifications WHERE user_id=%d OR actor_id=%d" % (uid, uid))
    sql("DELETE FROM pm_drafts WHERE user_id=%d" % uid)
    sql("DELETE FROM pms WHERE sender_id=%d OR recipient_id=%d" % (uid, uid))
    sql("DELETE FROM post_reactions WHERE user_id=%d" % uid)
    sql("DELETE FROM users WHERE id=%d" % uid)


def recount_forums():
    """Put the counters back after a raw fixture delete."""
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM (SELECT id, forum_id, deleted, last_post_at FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0 ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1)")
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM (SELECT id, forum_id, deleted FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0)")
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM (SELECT p.id, p.topic_id, p.deleted, t.forum_id, t.deleted AS tdel FROM posts p JOIN topics t ON t.id=p.topic_id) v WHERE v.forum_id=f.id AND v.deleted=0 AND v.tdel=0)")


def preclean():
    """Remove what a previous run (or a crashed one) may have left behind."""
    drop_member(0)
    sql("DELETE FROM users WHERE username LIKE 'zz23u%'")
    sql("DELETE FROM pms WHERE subject='zz23 ping'")
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.title LIKE '%xylophone-zz23%'")
    sql("DELETE FROM topics WHERE title LIKE '%xylophone-zz23%'")
    sql("DELETE FROM plugins WHERE name LIKE 'zz23-pageusers-%'")
    for stale in glob.glob(os.path.join(ROOT, 'plugins', 'zz23-pageusers-*')):
        shutil.rmtree(stale, ignore_errors=True)
    recount_forums()


def make_member():
    """A fresh probe account: no inherited warning banner, no shared fixture."""
    drop_member(0)
    r = subprocess.run(
        ['docker', 'exec', NAME, 'php', '-r',
         'require "/app/core/helpers.php"; echo password_hash_safe("%s");' % MEMBER_PW],
        capture_output=True, text=True)
    h = (r.stdout or '').strip()
    if r.returncode != 0 or not h.startswith('$'):
        return 0
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES ('%s', '%s@example.com', '%s', 'member', 1, NOW())" % (MEMBER, MEMBER, h))
    return int(sql("SELECT id FROM users WHERE username='%s'" % MEMBER) or 0)


def record():
    """Read what the fixture plugin recorded, oldest first."""
    if not os.path.exists(LOG):
        return []
    with open(LOG) as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def fresh_log():
    if os.path.exists(LOG):
        os.remove(LOG)


def page_events(op, path):
    """GET a page and return the fixture's events for that one request."""
    fresh_log()
    get(op, path)
    return record()


def ev_page_users(events):
    return [e for e in events if e['h'] == 'page_users']


def ev_row(events):
    return [e for e in events if e['h'] in ('puh', 'postbit')]


def expect_page(name, op, path, context, expected_ids):
    """The whole page contract in one place: fired once, right context, the
    same user set the page renders, before the first per-row callback."""
    events = page_events(op, path)
    fired = ev_page_users(events)
    check('%s: page_users fired exactly once' % name, len(fired) == 1,
          '%d fires: %r' % (len(fired), fired))
    if not fired:
        return
    check('%s: context is %s' % (name, context), fired[0]['context'] == context,
          fired[0]['context'])
    check('%s: ids are distinct ints' % name,
          all(isinstance(i, int) for i in fired[0]['ids'])
          and len(fired[0]['ids']) == len(set(fired[0]['ids'])),
          fired[0]['ids'])
    check('%s: ids match the rows the page renders' % name,
          set(fired[0]['ids']) == set(expected_ids),
          'got %r want %r' % (sorted(fired[0]['ids']), sorted(expected_ids)))
    check('%s: guest id 0 excluded' % name, 0 not in fired[0]['ids'])
    rows = ev_row(events)
    if rows:
        check('%s: page_users fires before the first row callback' % name,
              events.index(fired[0]) < events.index(rows[0]))


plugname = 'zz23-pageusers-%d' % os.getpid()
pdir = os.path.join(ROOT, 'plugins', plugname)
admin, member = session(), session()
login(admin, 'admin', 'admin123')
probe_id = 0
admin_id = 0
forum_id = 0
tid = 0
flood_before = sql("SELECT `value` FROM settings WHERE `key`='flood_seconds'") or '30'
per_page = int(sql("SELECT `value` FROM settings WHERE `key`='topics_per_page'") or 25)

try:
    preclean()
    # Discover the fixture forum and admin from the board itself: never depend
    # on the seed layout (AGENTS.md, issue #9). The admin id comes from the
    # topic this suite creates, further down.
    forum_id = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1") or 0)
    forum_slug = sql("SELECT slug FROM forums WHERE id=%d" % forum_id) if forum_id else ''
    check('fixture forum discovered', forum_id > 0 and forum_slug != '',
          'id=%r slug=%r' % (forum_id, forum_slug))
    if not forum_id or not forum_slug:
        finish()
    probe_id = make_member()
    check('fixture member created', probe_id > 0)
    if not probe_id:
        finish()
    login(member, MEMBER, MEMBER_PW)
    check('fixture member signed in', 'Log out' in get(member, '/'))

    # The seed's own posts trip flood control on a just-built board (the fixture
    # posts land seconds after seeding). Disable for this suite, restore in finally.
    sql("UPDATE settings SET `value`='0' WHERE `key`='flood_seconds'")

    # Fixture plugin: observes only, changes no output (issue #23 test rig).
    os.makedirs(pdir)
    with open(os.path.join(pdir, 'plugin.json'), 'w') as f:
        f.write('{"id":"%s","name":"%s","version":"0","description":"page_users probe","author":"test"}'
                % (plugname, plugname))
    with open(os.path.join(pdir, 'bootstrap.php'), 'w') as f:
        f.write("""<?php
declare(strict_types=1);
// Test fixture (scripts/hookcheck.py): records hook order to storage/. Never ship.
use RetroBB\\Core\\Hooks;
define('ZZ23_LOG', dirname(__DIR__, 2) . '/storage/zz23-pageusers.jsonl');
$rec = function (array $row): void {
    file_put_contents(ZZ23_LOG, json_encode($row) . "\\n", FILE_APPEND | LOCK_EX);
};
Hooks::add_action('page_users', function (string $context, array $ids) use ($rec): void {
    $rec(['h' => 'page_users', 'context' => $context, 'ids' => array_map('intval', array_values($ids))]);
});
Hooks::add_filter('post_username_html', function ($html, $user) use ($rec) {
    $rec(['h' => 'puh']);
    return $html;
});
Hooks::add_template_hook('postbit_user', __DIR__ . '/postbit.php');
""")
    with open(os.path.join(pdir, 'postbit.php'), 'w') as f:
        f.write("<?php $rec = fn(array $row) => file_put_contents(ZZ23_LOG, json_encode($row) . \"\\n\", FILE_APPEND | LOCK_EX); $rec(['h' => 'postbit']);\n")
    # Issue #28 stages new plugin dirs disabled, so the fixture needs its row.
    sql("INSERT INTO plugins (name, enabled) VALUES ('%s', 1) ON DUPLICATE KEY UPDATE enabled=1" % plugname)

    # Fixture loads and a page with a no-listener plugin still renders: the
    # fixture echoes nothing, so the page HTML is exactly core's.
    fresh_log()
    check('fixture records without changing the page', 'Board Index' in get(admin, '/'))

    # --- topic page: starter + post authors, repeat authors deduplicated ----
    post_ok(admin, '/new-topic/%d' % forum_id, '/new-topic/%d' % forum_id,
            {'title': 'page_users fixture xylophone-zz23', 'body': 'First post about xylophone-zz23.'},
            'fixture topic created')
    tid = int(sql("SELECT id FROM topics WHERE title='page_users fixture xylophone-zz23'"
                  " ORDER BY id DESC LIMIT 1") or 0)
    check('fixture topic discovered', tid > 0)
    if not tid:
        finish()
    admin_id = int(sql("SELECT user_id FROM topics WHERE id=%d" % tid) or 0)
    check('fixture admin id discovered from its own topic', admin_id > 0, admin_id)
    slug = sql("SELECT slug FROM topics WHERE id=%d" % tid)
    post_ok(member, '/topic/%s.t%d' % (slug, tid), '/topic/%s.t%d/reply' % (slug, tid),
            {'body': 'Reply from the probe member.'}, 'fixture reply by the member')
    post_ok(admin, '/topic/%s.t%d' % (slug, tid), '/topic/%s.t%d/reply' % (slug, tid),
            {'body': 'Second admin post — same author as the starter.'}, 'fixture reply by admin')
    topic_authors = sql_ids("SELECT DISTINCT p.user_id FROM posts p WHERE p.topic_id=%d" % tid)
    starter = sql_ids("SELECT user_id FROM topics WHERE id=%d" % tid)
    expect_page('topic', admin, '/topic/%s.t%d' % (slug, tid), 'topic', topic_authors + starter)
    check('fixture topic has its three posts',
          int(sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % tid)) == 3,
          sql("SELECT id, user_id FROM posts WHERE topic_id=%d" % tid))

    # --- forum page: topic starters and last-post authors -------------------
    forum_rows = sql_ids(
        "SELECT t.user_id FROM topics t WHERE t.forum_id=%d ORDER BY t.pinned DESC, t.last_post_at DESC LIMIT %d"
        % (forum_id, per_page)) + sql_ids(
        "SELECT t.last_post_user_id FROM topics t WHERE t.forum_id=%d ORDER BY t.pinned DESC, t.last_post_at DESC LIMIT %d"
        % (forum_id, per_page))
    forum_url = '%s.f%d' % (forum_slug, forum_id)
    expect_page('forum', admin, '/forum/%s' % forum_url, 'forum', forum_rows)

    # --- board index: last-post authors of the listed forums -----------------
    index_ids = sql_ids(
        "SELECT (SELECT p.user_id FROM posts p WHERE p.topic_id=f.last_topic_id ORDER BY p.id DESC LIMIT 1)"
        " FROM forums f WHERE f.last_topic_id IS NOT NULL")
    expect_page('home', admin, '/', 'home', index_ids)

    # --- member list with pagination: only the current page -----------------
    for i in range(55):
        sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
            "VALUES ('zz23u%d', 'zz23u%d@example.com', 'x', 'member', 1, NOW())" % (i, i))
    total_users = int(sql("SELECT COUNT(*) FROM users WHERE user_group<>'deleted'"))
    pages = max(1, -(-total_users // 50))
    page1 = sql_ids("SELECT id FROM users WHERE user_group<>'deleted' ORDER BY id ASC LIMIT 50")
    expect_page('members p1', admin, '/members', 'members', page1)
    page2 = sql_ids("SELECT id FROM users WHERE user_group<>'deleted' ORDER BY id ASC LIMIT 50 OFFSET 50")
    expect_page('members p2', admin, '/members?page=2', 'members', page2)
    fresh_log()
    over_response = admin.open(base + '/members?page=%d' % (pages + 5))
    over = record()
    clamped = sql_ids("SELECT id FROM users WHERE user_group<>'deleted' ORDER BY id ASC LIMIT 50 OFFSET %d" % ((pages - 1) * 50))
    fired = ev_page_users(over)
    check('members beyond last page clamps to the last page',
          fired and set(fired[0]['ids']) == set(clamped), fired[0]['ids'] if fired else 'no fire')
    check('members beyond last page lands on the last page address',
          over_response.url.rstrip('/').endswith('/members?page=%d' % pages),
          over_response.url)

    # --- search results: the result authors ---------------------------------
    hits = sql_ids("SELECT DISTINCT t.user_id FROM topics t WHERE t.title LIKE '%%xylophone-zz23%%'")
    expect_page('search', member, '/search?q=xylophone-zz23', 'search', hits)

    # --- messages: conversation list and thread ------------------------------
    post(admin, '/pm/new', '/pm/new',
         {'to': MEMBER, 'subject': 'zz23 ping', 'body': 'page_users fixture message'})
    pm_id = int(sql("SELECT MAX(id) FROM pms"))
    expect_page('pm inbox', member, '/pm', 'messages',
                sql_ids("SELECT sender_id FROM pms WHERE recipient_id=%d AND recipient_deleted=0 ORDER BY id DESC LIMIT 25" % probe_id))
    expect_page('pm sent', admin, '/pm/sent', 'messages',
                sql_ids("SELECT recipient_id FROM pms WHERE sender_id=%d AND sender_deleted=0 ORDER BY id DESC LIMIT 25" % admin_id))
    expect_page('pm thread', member, '/pm/%d' % pm_id, 'messages',
                sql_ids("SELECT sender_id FROM pms WHERE id=%d" % pm_id)
                + sql_ids("SELECT recipient_id FROM pms WHERE id=%d" % pm_id))

    # --- an empty page still fires, once, with an empty list -----------------
    expect_page('empty search', member, '/search?q=zz23nothingmatches', 'search', [])

    # --- AdminCP fires nothing ------------------------------------------------
    events = page_events(admin, '/admin/plugins')
    check('AdminCP fires no page_users', ev_page_users(events) == [], ev_page_users(events))

    # --- per-row hooks keep firing with their signatures intact --------------
    fresh_log()
    topic_html = get(admin, '/topic/%s.t%d' % (slug, tid))
    events = record()
    check('post_username_html still fires per row', len(ev_row(events)) >= 3, len(ev_row(events)))
    check('postbit_user still fires per post', len([e for e in events if e['h'] == 'postbit']) == 3)
    check('row hook output unchanged (fixture returned $html untouched)',
          '>admin</a>' in topic_html)

    # --- structural guard: the action fires only on the six page controllers --
    fired_in = []
    for scope in ('core', 'controllers', 'models', 'views', 'bin', 'public'):
        for root, dirs, files in os.walk(os.path.join(ROOT, scope)):
            for fn in files:
                if fn.endswith('.php'):
                    p = os.path.join(root, fn)
                    body = open(p, encoding='utf-8', errors='replace').read()
                    if "page_users'" in body or 'page_users(' in body.replace('function page_users', ''):
                        rel = os.path.relpath(p, ROOT).replace(os.sep, '/')
                        fired_in.append(rel)
    allowed = {'core/helpers.php', 'controllers/HomeController.php', 'controllers/ForumController.php',
               'controllers/TopicController.php', 'controllers/SearchController.php',
               'controllers/ProfileController.php', 'controllers/PmController.php'}
    check("do_action('page_users') only on the documented page controllers",
          set(fired_in) <= allowed, sorted(set(fired_in) - allowed))
finally:
    sql("UPDATE settings SET `value`='%s' WHERE `key`='flood_seconds'" % flood_before)
    sql("DELETE FROM users WHERE username LIKE 'zz23u%'")
    sql("DELETE FROM pms WHERE subject='zz23 ping'")
    if tid:
        sql("DELETE t, p FROM topics t JOIN posts p ON p.topic_id=t.id WHERE t.id=%d" % tid)
    recount_forums()
    sql("DELETE FROM plugins WHERE name='%s'" % plugname)
    drop_member(probe_id)
    shutil.rmtree(pdir, ignore_errors=True)
    fresh_log()

finish()
