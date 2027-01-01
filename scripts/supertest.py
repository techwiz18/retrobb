"""Super-admin tier checks. Canonical fixture ids: admin=1 (super),
PixelMod=2 (mod), dialup_dan=3 (member, the promoted one)."""
import os, re, sys, urllib.request, urllib.parse, http.cookiejar, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import sql as _webtest_sql
from _webtest import BOARD_CONFIG

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')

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
    try:
        return op.open(base + path).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code

def post(op, formpage, path, fields):
    html = op.open(base + formpage).read().decode()
    fields['csrf'] = csrf(html)
    try:
        return op.open(urllib.request.Request(base + path,
            data=urllib.parse.urlencode(fields).encode())).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code

super_s, admin2 = session(), session()
login(super_s, 'admin', 'admin123')
# promote a member to a NON-super admin so the tier gates are testable
post(super_s, '/admin/users', '/admin/user/3/group', {'group': 'admin'})
login(admin2, 'dialup_dan', 'password123')

_, c1 = get(admin2, '/admin/settings')
check('non-super admin blocked from settings', c1 == 403, c1)
_, c2 = get(admin2, '/admin/import')
check('non-super admin blocked from import', c2 == 403, c2)
_, c3 = post(admin2, '/admin/users', '/admin/user/2/group', {'group': 'member'})
check('non-super admin cannot set groups', c3 == 403, c3)
u, _ = get(admin2, '/admin/users')
check('users page hides super controls', 'Make super' not in u and 'name="group"' not in u)
d, _ = get(admin2, '/admin')
check('dashboard hides super cards', 'Run database updates' not in d and 'Import' not in d)
check('dashboard and nav hide Spam protection for non-super admins',
      'Spam protection' not in d and '/admin/spam' not in d)
_, c4 = get(admin2, '/admin/spam')
check('non-super admin still blocked from spam protection', c4 == 403, c4)
q, _ = get(admin2, '/mod/reports')
check('non-super admin keeps mod queue', 'Mod queue' in q)

# Warn/Ban buttons follow the same target shield as the endpoints (issue #35):
# never an admin, and staff targets need a super actor.
pm, _ = get(admin2, '/members/pixelmod.u2')
check('non-super admin sees no Warn/Ban on a mod profile',
      '/members/2/warn' not in pm and '/members/2/ban' not in pm)
gm, _ = get(admin2, '/members/guest-2003.u4')
check('non-super admin sees Warn/Ban on a member profile',
      '/members/4/warn' in gm and '/members/4/ban' in gm)
am, _ = get(admin2, '/members/admin.u1')
check('nobody is offered Warn/Ban on an admin profile',
      '/members/1/warn' not in am and '/members/1/ban' not in am)
sp, _ = get(super_s, '/members/pixelmod.u2')
check('super admin sees Warn/Ban on a mod profile',
      '/members/2/warn' in sp and '/members/2/ban' in sp)

# staff shields: only a super may warn/ban a mod
w, _ = post(admin2, '/members/pixelmod.u2', '/members/2/warn', {'reason': 'admin2 warn mod'})
check('non-super admin cannot warn a mod', 'super admins can warn staff' in w.lower())
_, wc = post(super_s, '/members/pixelmod.u2', '/members/2/warn', {'reason': 'super warn mod ok'})
check('super can warn a mod', wc == 200, wc)
bw, _ = post(admin2, '/members/pixelmod.u2', '/members/2/ban', {'reason': 'admin2 ban mod', 'days': '1'})
check('non-super admin cannot ban a mod', 'super admins can ban staff' in bw.lower())

# grant super + revoke + self-protection
_, gc = post(super_s, '/admin/users', '/admin/user/3/super', {})
check('super grants super', gc == 200, gc)
s, sc = get(admin2, '/admin/settings')
check('newly-super admin reaches settings', sc == 200 and 'Board name' in s, sc)
_, rc = post(super_s, '/admin/users', '/admin/user/3/super', {})
check('super revokes super', rc == 200, rc)
_, sc2 = get(admin2, '/admin/settings')
check('revoked admin blocked again', sc2 == 403, sc2)
post(super_s, '/admin/users', '/admin/user/1/super', {})
check('self super-revoke blocked', 'Board name' in super_s.open(base + '/admin/settings').read().decode())

# clean up the promoted admin
post(super_s, '/admin/users', '/admin/user/3/group', {'group': 'member'})

# --- Plugin lifecycle has one owner (issue #46) --------------------------
# A row-less plugin stages disabled after the backfill (issue #28): it must
# list as off and stay unloaded until a super admin enables it. The toggle is
# one atomic write (parallel flips land on the parity value); uninstall loads
# a disabled plugin's bootstrap through the same accessor so its hook still
# fires.
import glob, shutil, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
TESTCFG = BOARD_CONFIG

# Every AdminCP GET page still resolves after the split by area (issue #47).
# Ids come from the canonical seed, so a 404 would mean a lost route.
MODULES = {'StructureAdminController', 'UsersAdminController',
           'PluginsAdminController', 'ThemeAdminController',
           'SettingsAdminController', 'MaintenanceAdminController'}
pages, seen = [], set()
for line in open(os.path.join(ROOT, 'public', 'index.php')).read().splitlines():
    m = re.search(r"\$r->get\('#\^([^#]+)\$#', \[\\RetroBB\\Controllers\\Admin\\(\w+)::class", line)
    if m and m.group(2) in MODULES:
        path = re.sub(r'\(\\d\+\)', '1', m.group(1))
        if path not in seen:
            seen.add(path)
            pages.append(path)
check('route table covers every AdminCP module page', len(pages) == 17, len(pages))
for path in pages:
    body, code = get(super_s, path)
    check('AdminCP GET %s still renders' % path, code == 200, code)
plugname = 'zz46-lifecycle-%d' % os.getpid()
marker = 'zz46-marker-%d' % os.getpid()
pdir = os.path.join(ROOT, 'plugins', plugname)
unmark = os.path.join(ROOT, 'storage', plugname + '.uninstalled')


def sql(q):
    return _webtest_sql(q)


def toggle(name):
    return post(super_s, '/admin/plugins', '/admin/plugin/' + name, {})


def row_state(name):
    return sql("SELECT COUNT(*), COALESCE(MAX(enabled), -1) FROM plugins WHERE name='%s'" % name)


def listing_says(page, word):
    pos = page.find('<b>%s</b>' % plugname)
    return pos >= 0 and word in page[pos:pos + 600]


for stale in glob.glob(os.path.join(ROOT, 'plugins', 'zz46-lifecycle-*')):
    shutil.rmtree(stale, ignore_errors=True)
try:
    os.makedirs(pdir)
    with open(os.path.join(pdir, 'plugin.json'), 'w') as f:
        f.write('{"id":"%s","name":"%s","version":"0","description":"lifecycle probe","author":"test"}'
                % (plugname, plugname))
    with open(os.path.join(pdir, 'bootstrap.php'), 'w') as f:
        f.write("""<?php
declare(strict_types=1);
use RetroBB\\Core\\Hooks;
Hooks::add_action('footer', function () { echo '<span id="%s">%s</span>'; });
Hooks::add_action('plugin_uninstalled', function ($name) {
    file_put_contents(dirname(__DIR__, 2) . '/storage/%s.uninstalled', (string) $name);
});
""" % (marker, marker, plugname))

    home, _ = get(super_s, '/')
    page, _ = get(super_s, '/admin/plugins')
    check('row-less plugin stays off after the backfill', marker not in home)
    check('row-less plugin lists as off', listing_says(page, '[off]'))
    check('row-less plugin has no stored row', row_state(plugname) == '0\t-1', row_state(plugname))

    body, _ = toggle(plugname)
    check('first toggle of a row-less plugin stores on', row_state(plugname) == '1\t1', row_state(plugname))
    check('toggle did not error', 'Could not save plugin state.' not in body)
    page, _ = get(super_s, '/admin/plugins')
    home, _ = get(super_s, '/')
    check('listing agrees with the stored on state', listing_says(page, '[on]'))
    check('enabled plugin loads on the next request', marker in home)

    body, _ = toggle(plugname)
    check('second toggle stores off', row_state(plugname) == '1\t0', row_state(plugname))
    check('toggle back did not error', 'Could not save plugin state.' not in body)
    home, _ = get(super_s, '/')
    check('disabled plugin no longer loads', marker not in home)

    # Disabled plugins do not load, so uninstall must fetch the bootstrap itself.
    check('fixture disabled before uninstall', row_state(plugname) == '1\t0', row_state(plugname))
    post(super_s, '/admin/plugins', '/admin/plugin/%s/uninstall' % plugname, {})
    check('uninstall fires the disabled plugin hook', os.path.exists(unmark))
    check('uninstall forgets the row and files', row_state(plugname) == '0\t-1' and not os.path.isdir(pdir),
          row_state(plugname))

    # Eight parallel flips from "no row" under the post-backfill default (off)
    # land on off: the atomic insert stores the first flip (on) and the seven
    # updates flip the same row, leaving one intact row.
    php = ('require "/app/core/Db.php"; require "/app/core/Plugins.php";'
           '\\RetroBB\\Core\\Plugins::toggle("%s");' % plugname)
    procs = [subprocess.Popen(
        ['docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', TESTCFG + ':/app/config.php',
         '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php', '-r', php],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(8)]
    codes = []
    for p in procs:
        out, err = p.communicate()
        codes.append(p.returncode if p.returncode == 0 else (err or out).strip().splitlines()[-1:])
    check('eight concurrent toggles all succeed', all(c == 0 for c in codes), codes)
    check('concurrent toggles leave one intact row at even parity',
          row_state(plugname) == '1\t0', row_state(plugname))
finally:
    sql("DELETE FROM plugins WHERE name='%s'" % plugname)
    shutil.rmtree(pdir, ignore_errors=True)
    if os.path.exists(unmark):
        os.remove(unmark)

# --- per-forum permissions by group (issue #64) --------------------------
# One private (staff-only) forum, driven through the AdminCP matrix, then
# observed at every tier: index, forum page, topic page, search, sitemap,
# posting, and moving a topic in after the fact.
pid = os.getpid()
pname = 'zz64 private %d' % pid
try:
    cat = sql("SELECT id FROM categories ORDER BY id LIMIT 1")
    post(super_s, '/admin/structure', '/admin/add-forum',
         {'category_id': cat, 'name': pname, 'description': 'staff only'})
    pfor = int(sql("SELECT id FROM forums WHERE name='%s' ORDER BY id DESC LIMIT 1" % pname) or 0)
    check('permission fixture forum created', pfor > 0, pfor)

    # The matrix route: guest and member may not view; mod/admin inherit (allow).
    mbody, mcode = post(super_s, '/admin/forum/%d/permissions' % pfor,
                        '/admin/forum/%d/permissions' % pfor,
                        {'perm_guest_view': '0', 'perm_member_view': '0'})
    check('admin matrix page saves overrides', mcode == 200 and sql(
        "SELECT can_view FROM forum_permissions WHERE forum_id=%d AND group_name='member'" % pfor) == '0', mcode)
    check('matrix save stores only overrides',
          sql("SELECT COUNT(*) FROM forum_permissions WHERE forum_id=%d" % pfor) == '2',
          sql("SELECT COUNT(*) FROM forum_permissions WHERE forum_id=%d" % pfor))

    guest2, member2, mod2 = session(), session(), session()
    login(member2, 'dialup_dan', 'password123')
    login(mod2, 'PixelMod', 'password123')

    def page(op, path):
        return get(op, path)

    home, _ = page(guest2, '/')
    check('guest index hides a private forum', pname not in home)
    mhome, _ = page(member2, '/')
    check('member index hides a private forum', pname not in mhome)
    for who, op in (('mod', mod2), ('admin', super_s)):
        home, _ = page(op, '/')
        check('%s index shows a staff-only forum' % who, pname in home)

    forum_seg = re.sub(r'[^a-z0-9]+', '-', pname.lower()).strip('-') + '.f%d' % pfor
    for who, op in (('guest', guest2), ('member', member2)):
        _, code = page(op, '/forum/' + forum_seg)
        check('%s gets 404 on a forum it may not view' % who, code == 404, code)
    for who, op in (('mod', mod2), ('admin', super_s)):
        _, code = page(op, '/forum/' + forum_seg)
        check('%s may open a staff-only forum' % who, code == 200, code)

    # Posting into a hidden forum: refused server-side, not just hidden in HTML.
    # A viewer who may not see the forum gets the 404 of a forum that does not
    # exist; a guest is sent to login before any forum lookup.
    _, code = post(member2, '/settings/profile', '/new-topic/%d' % pfor, {'title': 'zz64 member leak', 'body': 'nope'})
    check('member cannot post to a hidden forum', code == 404, code)
    check('refused posts created no topics',
          sql("SELECT COUNT(*) FROM topics WHERE title LIKE 'zz64 %% leak'") == '0')

    # A topic moved into the private forum is unreachable and un-postable.
    title = 'zz64 moved %d' % pid
    mark = 'zz64marker%d' % pid
    # A mod's own topic (staff bypass the posting flood throttle), so the move
    # exercises the forum permission rather than the #301 staff-topic shield,
    # which modflow covers.
    post(mod2, '/new-topic/2', '/new-topic/2', {'title': title, 'body': 'zz64 body ' + mark})
    tid = int(sql("SELECT id FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % title) or 0)
    seg = sql("SELECT CONCAT(slug, '.t', id) FROM topics WHERE id=%d" % tid)
    check('move fixture topic created', tid > 0 and seg != '', '%s %s' % (tid, seg))
    _, mcode = post(mod2, '/topic/%s' % seg, '/topic/%d/move' % tid, {'forum_id': str(pfor)})
    check('mod may move a topic into a staff-only forum', mcode == 200, mcode)
    check('moved topic landed in the private forum',
          sql("SELECT forum_id FROM topics WHERE id=%d" % tid) == str(pfor))
    for who, op in (('guest', guest2), ('member', member2)):
        _, code = page(op, '/topic/' + seg)
        check('%s gets 404 on a topic in a hidden forum' % who, code == 404, code)
    _, code = post(member2, '/settings/profile', '/topic/%s/reply' % seg, {'body': 'zz64 sneak reply'})
    check('member cannot reply to a topic in a hidden forum', code == 404, code)
    check('refused replies stored nothing',
          sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d AND body_bbcode='zz64 sneak reply'" % tid) == '0')

    # Search and the sitemap must not leak the private forum's content. The
    # query is a body-only marker, so a hit can only appear in the result list.
    for who, op in (('guest', guest2), ('member', member2)):
        s, _ = page(op, '/search?q=' + mark)
        check('%s search hides a hidden forum' % who, title not in s)
    s, _ = page(mod2, '/search?q=' + mark)
    check('mod search still finds the topic', title in s)
    sm, _ = page(guest2, '/sitemap.xml')
    check('sitemap hides the private forum', pname not in sm and '.f%d<' % pfor not in sm)

    # Move targets are filtered by what the actor may use: block the mod in this
    # forum, and the picker drops it while the admin's keeps it.
    post(super_s, '/admin/forum/%d/permissions' % pfor, '/admin/forum/%d/permissions' % pfor,
         {'perm_guest_view': '0', 'perm_member_view': '0', 'perm_mod_start': '0'})
    form, _ = page(mod2, '/topic/%d/move' % tid)
    check('move picker omits a forum the mod may not post in', pname not in form)
    form, _ = page(super_s, '/topic/%d/move' % tid)
    check('move picker keeps a forum the admin may post in', pname in form)
    other = 'zz64 target %d' % pid
    post(mod2, '/new-topic/2', '/new-topic/2', {'title': other, 'body': 'zz64 body'})
    otid = int(sql("SELECT id FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % other) or 0)
    _, code = post(mod2, '/topic/%d/move' % otid, '/topic/%d/move' % otid, {'forum_id': str(pfor)})
    check('move into a forbidden forum is refused server-side', code == 403, code)
    check('refused move left the topic where it was',
          sql("SELECT forum_id FROM topics WHERE id=%d" % otid) == '2')
finally:
    # Remove every fixture by its zz64 key, so an aborted run still cleans up.
    uid = sql("SELECT id FROM forums WHERE name LIKE 'zz64 private %'")
    if uid:
        sql('DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.forum_id=%s' % uid)
        sql('DELETE FROM topics WHERE forum_id=%s' % uid)
        sql('DELETE FROM forums WHERE id=%s' % uid)
    sql("DELETE FROM topics WHERE title LIKE 'zz64 %'")
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM "
        "(SELECT id, forum_id, deleted, last_post_at FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0 "
        "ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1)")
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM "
        "(SELECT id, forum_id, deleted FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0)")
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM "
        "(SELECT p.topic_id, p.id, p.deleted, t.deleted AS tdel FROM posts p JOIN topics t ON t.id=p.topic_id) p "
        "WHERE p.tdel=0 AND p.deleted=0 AND p.topic_id IN (SELECT id FROM topics WHERE forum_id=f.id))")

# --- sub-forums inherit the parent's matrix (issue #67) -----------------
# A private parent with a public-ish child: the child stores no rows of its
# own, so it inherits view/reply blocks from the parent; an explicit child
# override wins. Observed at the forum page and the reply endpoint.
pid2 = os.getpid()
pname = 'zz67p parent %d' % pid2
cname = 'zz67p child %d' % pid2
cat = sql("SELECT id FROM categories ORDER BY id LIMIT 1")
pfor = cfor = 0
try:
    post(super_s, '/admin/structure', '/admin/add-forum',
         {'category_id': cat, 'name': pname, 'description': 'nest parent', 'parent_id': '0'})
    pfor = int(sql("SELECT id FROM forums WHERE name='%s' ORDER BY id DESC LIMIT 1" % pname) or 0)
    post(super_s, '/admin/structure', '/admin/add-forum',
         {'category_id': cat, 'name': cname, 'description': 'nest child', 'parent_id': str(pfor)})
    cfor = int(sql("SELECT id FROM forums WHERE name='%s' ORDER BY id DESC LIMIT 1" % cname) or 0)
    check('nested permission fixture created',
          pfor > 0 and cfor > 0 and sql("SELECT parent_id FROM forums WHERE id=%d" % cfor) == str(pfor),
          (pfor, cfor))

    post(super_s, '/admin/forum/%d/permissions' % pfor, '/admin/forum/%d/permissions' % pfor,
         {'perm_guest_view': '0', 'perm_member_view': '0', 'perm_member_reply': '0'})
    check('child stores no permission rows of its own',
          sql("SELECT COUNT(*) FROM forum_permissions WHERE forum_id=%d" % cfor) == '0')

    guest3, member3 = session(), session()
    login(member3, 'dialup_dan', 'password123')
    cseg = re.sub(r'[^a-z0-9]+', '-', cname.lower()).strip('-') + '.f%d' % cfor
    for who, op in (('guest', guest3), ('member', member3)):
        _, code = get(op, '/forum/' + cseg)
        check('%s gets 404 on a child of a hidden parent' % who, code == 404, code)

    # The child overrides view for members only; guest still inherits the block.
    post(super_s, '/admin/forum/%d/permissions' % cfor, '/admin/forum/%d/permissions' % cfor,
         {'perm_member_view': '1'})
    check('child keeps only its own override',
          sql("SELECT can_view FROM forum_permissions WHERE forum_id=%d AND group_name='member'" % cfor) == '1'
          and sql("SELECT COUNT(*) FROM forum_permissions WHERE forum_id=%d" % cfor) == '1')
    _, code = get(member3, '/forum/' + cseg)
    check('member reaches the child through its own override', code == 200, code)
    _, code = get(guest3, '/forum/' + cseg)
    check('guest still inherits the parent view block', code == 404, code)

    # Reply is not overridden on the child, so the parent's block decides.
    title = pname + ' topic'
    post(super_s, '/new-topic/%d' % cfor, '/new-topic/%d' % cfor,
         {'title': title, 'body': 'nested permission body'})
    tid = int(sql("SELECT id FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % title) or 0)
    tseg = sql("SELECT CONCAT(slug, '.t', id) FROM topics WHERE id=%d" % tid)
    _, code = post(member3, '/topic/%s' % tseg, '/topic/%s/reply' % tseg, {'body': 'inherited block'})
    check('member reply inherits the parent reply block', code == 403, code)
    check('refused reply stored nothing',
          sql("SELECT COUNT(*) FROM posts WHERE body_bbcode='inherited block'") == '0')
finally:
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.forum_id IN (%d,%d)" % (pfor, cfor))
    sql("DELETE FROM topics WHERE forum_id IN (%d,%d)" % (pfor, cfor))
    sql("DELETE FROM forums WHERE id=%d" % cfor)
    sql("DELETE FROM forums WHERE id=%d" % pfor)
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM "
        "(SELECT id, forum_id, last_post_at FROM topics) t WHERE t.forum_id=f.id "
        "ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1)")
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM "
        "(SELECT id, forum_id FROM topics) t WHERE t.forum_id=f.id)")
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM "
        "(SELECT p.topic_id, p.id FROM posts) p JOIN "
        "(SELECT id, forum_id FROM topics) t ON t.id=p.topic_id WHERE t.forum_id=f.id)")

# --- forum-visibility leaks (review of #64/#67) --------------------------
# A child forum hidden from members and guests, holding one recent topic.
# The parent stays visible, so its rolled-up last-post cell, the author's
# recent-post list, the report form, the reaction endpoint and an alert that
# already points at the topic must all treat that topic as invisible.
rf = 'zzrf%d' % os.getpid()
pname, cname = rf + ' parent', rf + ' child'
pfor = cfor = tid = fpid = vtid = vtid2 = gone_tid = 0
wdetail = ''
member_id = 0
before_url = None


def post_with_token(op, path, fields, token):
    fields = dict(fields, csrf=token)
    try:
        r = op.open(urllib.request.Request(base + path,
            data=urllib.parse.urlencode(fields).encode()))
        return r.read().decode(), r.status
    except urllib.error.HTTPError as e:
        return e.read().decode(), e.code


try:
    cat = sql("SELECT id FROM categories ORDER BY id LIMIT 1")
    post(super_s, '/admin/structure', '/admin/add-forum',
         {'category_id': cat, 'name': pname, 'description': '', 'parent_id': '0'})
    pfor = int(sql("SELECT id FROM forums WHERE name='%s'" % pname) or 0)
    post(super_s, '/admin/structure', '/admin/add-forum',
         {'category_id': cat, 'name': cname, 'description': '', 'parent_id': str(pfor)})
    cfor = int(sql("SELECT id FROM forums WHERE name='%s'" % cname) or 0)
    title = rf + ' secret title'
    post(super_s, '/new-topic/%d' % cfor, '/new-topic/%d' % cfor,
         {'title': title, 'body': 'secret body ' + rf})
    tid = int(sql("SELECT id FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % title) or 0)
    fpid = int(sql("SELECT id FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % tid) or 0)
    check('visibility leak fixtures created',
          pfor > 0 and cfor > 0 and tid > 0 and fpid > 0, (pfor, cfor, tid, fpid))

    post(super_s, '/admin/forum/%d/permissions' % cfor,
         '/admin/forum/%d/permissions' % cfor,
         {'perm_guest_view': '0', 'perm_member_view': '0'})
    check('the child forum is hidden from members and guests',
          sql("SELECT can_view FROM forum_permissions WHERE forum_id=%d AND group_name='member'" % cfor) == '0')

    member, guest = session(), session()
    login(member, 'dialup_dan', 'password123')
    member_id = int(sql("SELECT id FROM users WHERE username='dialup_dan'") or 0)
    token = csrf(get(member, '/')[0])

    # S4: the parent is visible; its rolled-up last post came from the child.
    for who, op in (('member', member), ('guest', guest)):
        home, _ = get(op, '/')
        check('%s index keeps the visible parent' % who, pname in home)
        check('%s index hides the hidden child\'s last post' % who, title not in home)
    home, _ = get(super_s, '/')
    check('staff index still shows the hidden child\'s last post', title in home)
    pseg = re.sub(r'[^a-z0-9]+', '-', pname.lower()).strip('-') + '.f%d' % pfor
    ppage, _ = get(member, '/forum/' + pseg)
    check('parent forum page hides the hidden child\'s last post', title not in ppage)
    ppage, _ = get(super_s, '/forum/' + pseg)
    check('parent forum page keeps it for staff', title in ppage)

    # S1: the topic author's public profile must not list it.
    prof, _ = get(member, '/members/admin.u1')
    check('profile hides a post in a forum the viewer may not view', title not in prof)
    prof, _ = get(super_s, '/members/admin.u1')
    check('profile still lists it for a viewer who may view the forum', title in prof)

    # S2: the report form and the submit endpoint are both invisible.
    _, code = get(member, '/post/%d/report' % fpid)
    check('report form is 404 for a post in a hidden forum', code == 404, code)
    _, rcode = post_with_token(member, '/post/%d/report' % fpid, {'reason': rf}, token)
    check('report submit is 404 for a post in a hidden forum', rcode == 404, rcode)
    check('refused report stored nothing',
          sql("SELECT COUNT(*) FROM reports WHERE post_id=%d AND reporter_id=%d" % (fpid, member_id)) == '0')

    # S3: a reaction neither writes a row nor notifies the author.
    _, xcode = post_with_token(member, '/post/%d/react' % fpid, {'reaction': 'like'}, token)
    check('reaction on a post in a hidden forum is 404', xcode == 404, xcode)
    check('refused reaction stored nothing',
          sql("SELECT COUNT(*) FROM post_reactions WHERE post_id=%d AND user_id=%d" % (fpid, member_id)) == '0')

    # S5: an alert that already points at the topic must not reveal its title.
    if tid > 0:
        sql("INSERT INTO notifications (user_id, actor_id, type, topic_id, post_id, created_at) "
            "VALUES (%d, 1, 'reply', %d, %d, NOW())" % (member_id, tid, fpid))
        alerts, _ = get(member, '/alerts')
        check('alert hides the title of a topic in a hidden forum', title not in alerts)

    # --- #100: the bell badge equals the alerts list, and every listing is
    # viewer-scoped --------------------------------------------------------
    # board_url is unset on the test board and the sitemap omits locs without
    # it; point it at the test board for the sitemap checks and restore it.
    before_url = sql("SELECT `value` FROM settings WHERE `key`='board_url'")
    sql("INSERT INTO settings (`key`,`value`) VALUES ('board_url','%s') "
        "ON DUPLICATE KEY UPDATE `value`='%s'" % (base, base))
    # Two visible topics in the parent forum: one carries a visible-topic
    # alert, the other is the merge picker's positive control.
    vtitle1, vtitle2 = rf + ' visible topic', rf + ' merge target'
    post(super_s, '/new-topic/%d' % pfor, '/new-topic/%d' % pfor,
         {'title': vtitle1, 'body': 'visible body ' + rf})
    vtid = int(sql("SELECT id FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % vtitle1) or 0)
    post(super_s, '/new-topic/%d' % pfor, '/new-topic/%d' % pfor,
         {'title': vtitle2, 'body': 'visible body ' + rf})
    vtid2 = int(sql("SELECT id FROM topics WHERE title='%s' ORDER BY id DESC LIMIT 1" % vtitle2) or 0)
    check('badge fixture topics created', vtid > 0 and vtid2 > 0, (vtid, vtid2))

    # An all-unread alert set the suite fully controls: mark the member's
    # existing alerts read, then insert four. The list may show only three —
    # the hidden forum's alert is filtered — and the badge must agree.
    gone_tid = int(sql("SELECT COALESCE(MAX(id), 0) + 1000 FROM topics") or 0)
    wdetail = rf + ' badge warning'
    sql("UPDATE notifications SET read_at=NOW() WHERE user_id=%d" % member_id)
    for aid, atyp, adet in ((tid, 'reply', ''), (0, 'warning', wdetail),
                            (vtid, 'reply', ''), (gone_tid, 'mention', '')):
        sql("INSERT INTO notifications (user_id, actor_id, type, topic_id, post_id, created_at, detail) "
            "VALUES (%d, 1, '%s', %d, 0, NOW(), '%s')" % (member_id, atyp, aid, adet))
    check('badge fixture stores four unread alerts',
          sql("SELECT COUNT(*) FROM notifications WHERE user_id=%d AND read_at IS NULL" % member_id) == '4')

    # The badge is read from a page other than /alerts: that page marks
    # everything read after rendering.
    idx, _ = get(member, '/')
    badge = re.search(r'Alerts <span class="pill">(\d+)</span>', idx)
    check('bell badge counts only the alerts the list will show',
          badge is not None and badge.group(1) == '3', badge and badge.group(1))
    al, _ = get(member, '/alerts')
    arows = al.count('class="recent-row"')
    check('alerts list shows exactly the badge\'s rows', arows == 3, arows)
    check('alerts list keeps a topic-less warning', wdetail in al)
    check('alerts list keeps an alert whose topic row is gone', 'a deleted topic' in al)
    check('alerts list keeps a visible-topic alert', vtitle1 in al)
    check('alerts list omits a hidden-forum alert', title not in al)

    # --- #97 review: viewer-scoped validators and warning links -----------
    # The sitemap body is per-viewer, so a cached copy from a viewer with more
    # visibility must never be revalidated and replayed as 304.
    hseg = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-') + '.t%d' % tid

    def sitemap_fetch(op, etag=None):
        req = urllib.request.Request(base + '/sitemap.xml')
        if etag is not None:
            req.add_header('If-None-Match', etag)
        try:
            r = op.open(req)
            return r.status, r.headers.get('ETag', ''), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get('ETag', ''), e.read().decode()

    _, staff_etag, staff_sm = sitemap_fetch(super_s)
    _, member_etag, _ = sitemap_fetch(member)
    check('sitemap ETag follows the viewer scope',
          staff_etag != '' and staff_etag != member_etag, (staff_etag, member_etag))
    check('staff sitemap carries the hidden topic (scopes really differ)', hseg in staff_sm)
    mcode, _, mbody = sitemap_fetch(member, staff_etag)
    check('stale sitemap ETag from a wider viewer is not answered 304', mcode == 200, mcode)
    check('scope-mismatched sitemap body still omits the hidden topic', hseg not in mbody)

    # A warning row keeps the account notice, but must not name a topic in a
    # forum the viewer may not see. Positive control: the mod may view it now.
    wreason = rf + ' hidden topic warning'
    w_author_id = int(sql("SELECT id FROM users WHERE username='admin'") or 0)
    w_mod_id = int(sql("SELECT id FROM users WHERE username='PixelMod'") or 0)
    sql("INSERT INTO warnings (user_id, warned_by, reason, created_at, post_id, topic_id) "
        "VALUES (%d, %d, '%s', NOW(), %d, %d)" % (w_author_id, w_mod_id, wreason, fpid, tid))
    aw, _ = get(mod2, '/members/admin.u1')
    check('warning link shows for a viewer who may view the forum',
          w_author_id > 0 and wreason in aw and hseg in aw)

    # --- #99: report queue and the legacy redirect ------------------------
    reason = rf + ' queue reason'
    sql("INSERT INTO reports (post_id, topic_id, reporter_id, reason, status, created_at) "
        "VALUES (%d, %d, %d, '%s', 'open', NOW())" % (fpid, tid, member_id, reason))
    rep_id = int(sql("SELECT id FROM reports WHERE post_id=%d AND reporter_id=%d AND reason='%s'"
                     % (fpid, member_id, reason)) or 0)
    admin_id = int(sql("SELECT id FROM users WHERE username='admin'") or 0)
    warn_before = int(sql("SELECT COUNT(*) FROM warnings WHERE user_id=%d" % admin_id) or 0)

    # A viewer who may view the forum still gets the report (no empty-queue fib).
    q, _ = get(super_s, '/mod/reports')
    check('queue shows a report the viewer may view', title in q and reason in q)

    # Deny the moderator and administrator groups too: no staff bypass. Reply
    # goes with it — the merge picker is reply-scoped, so a reply-allowed but
    # view-blocked forum would still list there.
    post(super_s, '/admin/forum/%d/permissions' % cfor,
         '/admin/forum/%d/permissions' % cfor,
         {'perm_guest_view': '0', 'perm_member_view': '0',
          'perm_mod_view': '0', 'perm_admin_view': '0', 'perm_mod_reply': '0'})
    check('staff groups are denied view on the fixture forum',
          sql("SELECT can_view FROM forum_permissions WHERE forum_id=%d AND group_name='mod'" % cfor) == '0'
          and sql("SELECT can_view FROM forum_permissions WHERE forum_id=%d AND group_name='admin'" % cfor) == '0')

    def queue_shows_no_trace(op, who):
        page, code = get(op, '/mod/reports')
        check('%s queue omits a hidden report title' % who,
              code == 200 and title not in page and reason not in page and ('/mod/report/%d/' % rep_id) not in page, code)
        total = re.search(r'Mod queue — (\d+) open report', page)
        badge = re.search(r'class="queuebadge"[^>]*>(\d+)<', page)
        rows = page.count('class="recent-row"')
        total = int(total.group(1)) if total else -1
        check('%s queue count matches the rows shown' % who,
              total == min(rows, 25), (total, rows))
        check('%s queue badge matches its count' % who,
              (badge.group(1) if badge else '0') == str(total), (badge and badge.group(1), total))
        dash, _ = get(op, '/mod')
        dcount = re.search(r'Mod queue \((\d+) open\)', dash)
        check('%s ModCP queue card matches the queue count' % who,
              (dcount.group(1) if dcount else '0') == str(total), (dcount and dcount.group(1), total))

    def locked_actions_refuse(op, who, token):
        for path in ('/mod/report/%d/resolve' % rep_id, '/mod/report/%d/warn' % rep_id):
            _, code = get(op, path)
            check('%s %s is 404 for a hidden report' % (who, path.rsplit('/')[-1]), code == 404, code)
        for path, fields in (
            ('/mod/report/%d/handle' % rep_id, {'status': 'dismissed'}),
            ('/mod/report/%d/delete-post' % rep_id, {}),
            ('/mod/report/%d/warn-author' % rep_id, {'reason': rf + ' do not warn'}),
        ):
            _, code = post_with_token(op, path, fields, token)
            check('%s %s is 404 for a hidden report' % (who, path.rsplit('/')[-1]), code == 404, code)
        check('%s refused actions left the report open' % who,
              sql("SELECT CONCAT(status,'-',IFNULL(handled_by,'x')) FROM reports WHERE id=%d" % rep_id) == 'open-x')
        check('%s refused actions left the post visible' % who,
              sql("SELECT deleted FROM posts WHERE id=%d" % fpid) == '0')
        check('%s refused actions warned nobody' % who,
              int(sql("SELECT COUNT(*) FROM warnings WHERE user_id=%d" % admin_id) or 0) == warn_before)

    queue_shows_no_trace(mod2, 'moderator denied view')
    locked_actions_refuse(mod2, 'moderator denied view', csrf(get(mod2, '/mod/reports')[0]))
    queue_shows_no_trace(super_s, 'admin denied view')
    locked_actions_refuse(super_s, 'admin denied view', csrf(get(super_s, '/mod/reports')[0]))

    # S6 (#97 review): the warning reason survives, the topic link does not —
    # for a moderator and for the warned author reading their own profile.
    for who, op in (('moderator denied view', mod2), ('author denied view', super_s)):
        prof2, _ = get(op, '/members/admin.u1')
        row = next((b for b in prof2.split('class="recent-row"') if wreason in b), '')
        check('%s keeps the warning reason' % who, wreason in prof2)
        check('%s gets no hidden-topic slug or link on the warning' % who,
              row != '' and hseg not in row and 'view reported post' not in row, row[:200])

    # The merge picker is reply-scoped: a moderator denied view cannot merge
    # into a topic in the hidden forum, and a title search cannot surface it.
    mform, mcode = get(mod2, '/topic/%d/merge' % vtid)
    check('merge picker keeps a topic the mod may reply in',
          mcode == 200 and vtitle2 in mform, mcode)
    check('merge picker omits a topic in a forum the mod may not view', title not in mform)
    mq, _ = get(mod2, '/topic/%d/merge?q=%s' % (vtid, urllib.parse.quote('secret')))
    check('merge picker search finds nothing in a hidden forum',
          title not in mq and 'No other topics found' in mq)

    # A signed-in viewer denied view gets the same sitemap omissions as a guest.
    # The XML carries slugs, not titles.
    vseg = re.sub(r'[^a-z0-9]+', '-', vtitle1.lower()).strip('-') + '.t%d' % vtid
    smem, _ = get(member, '/sitemap.xml')
    check('member sitemap omits a forum the viewer may not view',
          cname not in smem and hseg not in smem and ('.f%d<' % cfor) not in smem)
    check('member sitemap keeps a topic the viewer may view', vseg in smem)

    # `/viewtopic.php?t=` must not redirect a hidden topic to a URL with its title.
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    def raw_get(op, path):
        cj = next((h.cookiejar for h in op.handlers
                   if isinstance(h, urllib.request.HTTPCookieProcessor)), None)
        o = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPCookieProcessor(cj))
        try:
            r = o.open(base + path)
            return r.status, r.headers.get('Location', '')
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get('Location', '')

    code, loc = raw_get(mod2, '/viewtopic.php?t=%d' % tid)
    check('legacy topic link 404s for a hidden topic', code == 404, code)
    check('legacy topic link leaks no title in its redirect', title not in loc, loc)
    vid = int(sql("SELECT id FROM topics WHERE deleted=0 AND forum_id NOT IN (%d,%d) ORDER BY id LIMIT 1"
                  % (pfor, cfor)) or 0)
    vcode, vloc = raw_get(mod2, '/viewtopic.php?t=%d' % vid)
    check('legacy topic link still 301s a visible topic', vcode == 301 and '/topic/' in vloc,
          (vcode, vloc))
finally:
    if before_url is not None:
        if before_url == '':
            sql("DELETE FROM settings WHERE `key`='board_url'")
        else:
            sql("UPDATE settings SET `value`='%s' WHERE `key`='board_url'" % before_url)
    if member_id > 0:
        sql("DELETE FROM notifications WHERE user_id=%d AND (topic_id IN (%d,%d,%d) OR detail='%s')"
            % (member_id, tid, vtid, gone_tid, wdetail))
    if tid > 0:
        sql("DELETE FROM warnings WHERE topic_id=%d" % tid)
    if fpid > 0:
        sql("DELETE FROM post_reactions WHERE post_id=%d" % fpid)
        sql("DELETE FROM reports WHERE post_id=%d" % fpid)
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.forum_id IN (%d,%d)" % (pfor, cfor))
    sql("DELETE FROM topics WHERE forum_id IN (%d,%d)" % (pfor, cfor))
    sql("DELETE FROM forums WHERE id=%d" % cfor)
    sql("DELETE FROM forums WHERE id=%d" % pfor)

# --- empty visible set: a member who may view no forum (issue #101) --------
# Deny the member group view on every forum, then prove search, alerts and
# the profile render empty with a 200, the bell badge agrees (no pill for a
# user whose alerts all point at topics), no response carries a PHP fatal,
# and every permission is restored in `finally` so the suite stays
# order-independent. Fixture ids are discovered, never hardcoded.
def no_fatal(body):
    return 'Fatal error' not in body and 'Uncaught' not in body


emember = session()
login(emember, 'dialup_dan', 'password123')
e_member_id = int(sql("SELECT id FROM users WHERE username='dialup_dan'") or 0)
# All-ASCII discovery: slugs are transliterated, while titles may carry bytes
# the mysql client cannot decode to UTF-8. The rendered title is read back
# from the profile HTML instead, so assertions compare exact page strings.
e_seed = sql("SELECT CONCAT(id, '|', slug, '|', user_id) FROM topics WHERE deleted=0 ORDER BY id LIMIT 1")
e_tid_s, _, e_rest = e_seed.partition('|')
e_tid = int(e_tid_s or 0)
e_slug, _, e_author_s = e_rest.partition('|')
e_author_id = int(e_author_s or 0)
e_author = sql("SELECT username FROM users WHERE id=%d" % e_author_id)
e_seg = re.sub(r'[^a-z0-9]+', '-', e_author.lower()).strip('-') + '.u%d' % e_author_id
e_term = next((w for w in e_slug.split('-') if len(w) >= 2), '')
e_fpid = int(sql("SELECT id FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % e_tid) or 0)
e_perm_snapshot = sql("SELECT COALESCE(GROUP_CONCAT(CONCAT(forum_id, ':', COALESCE(can_view, -1), ',', COALESCE(can_reply, -1), ',', COALESCE(can_start, -1)) SEPARATOR ';'), '') FROM forum_permissions WHERE group_name='member'")
e_forums = sql("SELECT COALESCE(GROUP_CONCAT(id SEPARATOR ','), '') FROM forums")
e_notif_snapshot = sql("SELECT COALESCE(GROUP_CONCAT(CONCAT(id, ':', IFNULL(UNIX_TIMESTAMP(read_at), -1)) SEPARATOR ';'), '') FROM notifications WHERE user_id=%d" % e_member_id)
check('empty-set fixtures discovered', e_member_id > 0 and e_tid > 0 and e_term != '' and e_fpid > 0,
      (e_member_id, e_tid, e_term, e_fpid))
e_pre_search, e_pre_code = get(emember, '/search?q=' + urllib.parse.quote(e_term))
e_pre_prof, e_pre_pcode = get(emember, '/members/' + e_seg)
import html as e_html
e_m = re.search(r'\.t%d">([^<]*)</a>' % e_tid, e_pre_prof)
e_title = e_html.unescape(e_m.group(1)) if e_m else ''
check('sanity: member search finds the seed topic before denial',
      e_pre_code == 200 and e_title != '' and e_title in e_pre_search, e_pre_code)
check('sanity: author profile lists the seed topic before denial',
      e_pre_pcode == 200 and e_title in e_pre_prof, e_pre_pcode)
try:
    sql("UPDATE notifications SET read_at=NOW() WHERE user_id=%d AND read_at IS NULL" % e_member_id)
    for e_atype in ('reply', 'mention'):
        sql("INSERT INTO notifications (user_id, actor_id, type, topic_id, post_id, created_at, detail) "
            "VALUES (%d, 1, '%s', %d, %d, NOW(), 'zz101empty')" % (e_member_id, e_atype, e_tid, e_fpid))
    e_fids = [f for f in e_forums.split(',') if f.strip().isdigit()]
    if e_fids:
        e_vals = ','.join("(%s,'member',0)" % f for f in e_fids)
        sql("INSERT INTO forum_permissions (forum_id, group_name, can_view) VALUES %s "
            "ON DUPLICATE KEY UPDATE can_view=0" % e_vals)
    check('member group denied view on every forum',
          sql("SELECT COUNT(*) FROM forums f LEFT JOIN forum_permissions p "
              "ON p.forum_id=f.id AND p.group_name='member' "
              "WHERE COALESCE(p.can_view, 1) != 0") == '0')

    e_idx, e_idx_code = get(emember, '/')
    check('empty set: board index renders 200 with no alert pill',
          e_idx_code == 200 and 'Alerts <span class="pill">' not in e_idx and no_fatal(e_idx), e_idx_code)
    e_search, e_search_code = get(emember, '/search?q=' + urllib.parse.quote(e_term))
    check('empty set: search renders 200 with no topic title',
          e_search_code == 200 and e_title not in e_search and no_fatal(e_search), e_search_code)
    e_alerts, e_alerts_code = get(emember, '/alerts')
    check('empty set: alerts render 200 with no alert topic title',
          e_alerts_code == 200 and e_title not in e_alerts and e_alerts.count('class="recent-row"') == 0
          and no_fatal(e_alerts), e_alerts_code)
    e_prof, e_prof_code = get(emember, '/members/' + e_seg)
    check('empty set: profile renders 200 with no recent-post title',
          e_prof_code == 200 and e_title not in e_prof and no_fatal(e_prof), e_prof_code)
    check('empty set: seed rows still exist to be hidden',
          sql("SELECT COUNT(*) FROM topics WHERE deleted=0") != '0'
          and sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d AND deleted=0" % e_tid) != '0')
finally:
    sql("DELETE FROM notifications WHERE user_id=%d AND detail='zz101empty'" % e_member_id)
    for e_item in (e_notif_snapshot.split(';') if e_notif_snapshot else []):
        e_nid, _, e_read = e_item.partition(':')
        if e_nid.strip().isdigit():
            if e_read.strip() == '-1':
                sql("UPDATE notifications SET read_at=NULL WHERE id=%s" % e_nid.strip())
            else:
                sql("UPDATE notifications SET read_at=FROM_UNIXTIME(%s) WHERE id=%s"
                    % (int(e_read.strip()), e_nid.strip()))
    sql("DELETE FROM forum_permissions WHERE group_name='member'")
    if e_perm_snapshot:
        e_restore = []
        for e_item in e_perm_snapshot.split(';'):
            e_parts = e_item.split(':')
            if len(e_parts) == 2 and e_parts[0].strip().isdigit():
                e_vals3 = [(None if v == '-1' else int(v)) for v in e_parts[1].split(',')]
                e_restore.append('(%s,\'member\',%s,%s,%s)' % (
                    e_parts[0].strip(),
                    'NULL' if e_vals3[0] is None else e_vals3[0],
                    'NULL' if e_vals3[1] is None else e_vals3[1],
                    'NULL' if e_vals3[2] is None else e_vals3[2]))
        if e_restore:
            sql("INSERT INTO forum_permissions (forum_id, group_name, can_view, can_reply, can_start) VALUES "
                + ','.join(e_restore))
    check('empty-set permissions restored',
          sql("SELECT COALESCE(GROUP_CONCAT(CONCAT(forum_id, ':', COALESCE(can_view, -1), ',', COALESCE(can_reply, -1), ',', COALESCE(can_start, -1)) SEPARATOR ';'), '') FROM forum_permissions WHERE group_name='member'") == e_perm_snapshot)

finish()
