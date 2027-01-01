"""Moderation flows. Canonical fixture: admin=1 (super), PixelMod=2 (mod),
dialup_dan=3 (member/target), Guest_2003=4 (member/reporter)."""
import os, re, sys, time, urllib.request, urllib.parse, http.cookiejar, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import sql as _webtest_sql

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')

def sql(q):
    return _webtest_sql(q)


class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None

noredir = urllib.request.build_opener(NoRedir)

def status(path):
    """HTTP status for an emitted link, without following a redirect."""
    try:
        noredir.open(base + path)
        return 200
    except urllib.error.HTTPError as e:
        return e.code

def session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def csrf(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

def login(op, u, p):
    html = op.open(base + '/login').read().decode()
    op.open(urllib.request.Request(base + '/login',
        data=urllib.parse.urlencode({'csrf': csrf(html), 'login': u, 'password': p}).encode()))

def post(op, formpage, path, fields):
    """Fetch formpage for a CSRF token, then POST path. Returns (body, code)."""
    html = op.open(base + formpage).read().decode()
    fields['csrf'] = csrf(html)
    data = urllib.parse.urlencode(fields, doseq=True).encode()
    try:
        r = op.open(urllib.request.Request(base + path, data=data))
        return r.read().decode(), None
    except urllib.error.HTTPError as e:
        return e.read().decode(), e.code

admin, mod, reporter = session(), session(), session()
login(admin, 'admin', 'admin123')
login(mod, 'PixelMod', 'password123')
login(reporter, 'Guest_2003', 'password123')

# report a member's post (topic 2 is dialup_dan's; avoid reporting staff, which
# the staff shields block).
thtml = reporter.open(base + '/topic/what-was-your-first-forum.t2').read().decode()
pid = re.search(r'/post/(\d+)/report', thtml).group(1)
# Reports carry a unique (post, reporter, status) key. A previous run leaves a
# dismissed row for the same fixed fixture post, so clear our own rows first
# (this suite must be re-runnable without a DB rebuild).
sql("DELETE FROM reports WHERE post_id=%s AND reporter_id IN "
    "(SELECT id FROM users WHERE username IN ('Guest_2003','admin'))" % pid)
_, code = post(reporter, f'/post/{pid}/report', f'/post/{pid}/report', {'reason': 'modflow test report'})
check('member can report a post', code is None, code)
_, code2 = post(reporter, f'/post/{pid}/report', f'/post/{pid}/report', {'reason': 'second try'})
note('duplicate report code: %s' % code2)
_, code3 = post(admin, f'/post/{pid}/report', f'/post/{pid}/report', {'reason': 'admin view'})
check('admin can report same post', code3 is None, code3)

q = mod.open(base + '/mod/reports').read().decode()
check('queue shows report reason', 'modflow test report' in q)
ridm = re.search(r'/mod/report/(\d+)/resolve', q)
rid = ridm.group(1) if ridm else None
check('open report appears in queue', rid is not None)
qm = re.search(r'href="(/topic/[^"#]+\.t\d+)#p\d+"', q)
check('queue topic link is canonical', bool(qm) and status(qm.group(1)) == 200,
      '%s -> %s' % (qm.group(1), status(qm.group(1))) if qm else 'missing')

if rid:
    b, _ = post(mod, f'/mod/report/{rid}/resolve', f'/mod/report/{rid}/handle', {'status': 'resolved', 'note': ''})
    check('resolve without note bounces', 'what action you took' in b)
    w, _ = post(mod, f'/mod/report/{rid}/warn', f'/mod/report/{rid}/warn-author', {'reason': 'modflow warning'})
    check('warn-author from queue warns the author', 'Author warned' in w)

# the warning's context link must be the canonical topic URL, not a placeholder
prof = mod.open(base + '/members/dialup-dan.u3').read().decode()
wm = re.search(r'<a href="(/topic/[^"#]+\.t\d+(?:#p\d+)?)">view reported post</a>', prof)
check('warning context link is canonical',
      bool(wm) and status(wm.group(1).split('#')[0]) == 200,
      '%s -> %s' % (wm.group(1), status(wm.group(1).split('#')[0])) if wm else 'missing')

# Profile Warn/Ban forms follow the target policy (issue #35): a member is
# actionable, an admin never is.
prof = mod.open(base + '/members/dialup-dan.u3').read().decode()
check('mod sees Warn/Ban on a member profile', '/members/3/warn' in prof and '/members/3/ban' in prof)
adminprof = mod.open(base + '/members/admin.u1').read().decode()
check('mod sees no Warn/Ban on an admin profile',
      '/members/1/warn' not in adminprof and '/members/1/ban' not in adminprof)

# direct profile warn + ban of a member
prof = mod.open(base + '/members/dialup-dan.u3').read().decode()
check('profile shows member', 'dialup_dan' in prof)
_, bwc = post(mod, '/members/dialup-dan.u3', '/members/3/warn', {'reason': 'direct modflow warn'})
check('mod can warn a member directly', bwc is None, bwc)
_, bbc = post(mod, '/members/dialup-dan.u3', '/members/3/ban', {'reason': 'modflow temp ban', 'days': '1'})
check('mod can temp-ban a member', bbc is None, bbc)

# a banned member cannot log in, and sees why
blocked = session()
html = blocked.open(base + '/login').read().decode()
resp = blocked.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
    {'csrf': csrf(html), 'login': 'dialup_dan', 'password': 'password123'}).encode())).read().decode()
check('banned login shows reason', 'banned' in resp.lower())

# unban, then the member can log in again
bans = mod.open(base + '/mod/bans').read().decode()
m = re.search(r'/members/unban/(\d+)', bans)
check('ban listed in ModCP', m is not None)
_, ubc = post(mod, '/members/dialup-dan.u3', '/members/unban/' + (m.group(1) if m else '1'), {})
check('mod can unban', ubc is None, ubc)
back = session()
login(back, 'dialup_dan', 'password123')
check('member can log in after unban', 'dialup_dan' in back.open(base + '/').read().decode())

# --- shared post-action policy (issue #34) -------------------------------
# Buttons and endpoints must agree: inside/expired windows, locked topics,
# opening posts with replies, staff posts. Fixtures are written straight to the
# test DB (deterministic created_at/locked) and removed through the topic
# delete endpoint so forum/user counters stay consistent.
stamp = str(int(time.time()))
now = time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())
OLD = '2000-01-01 00:00:00'

def mk_post(tid, uid, created):
    sql("INSERT INTO posts (topic_id,user_id,body_bbcode,body_html,created_at) "
        "VALUES (%d,%d,'fixture','<p>fixture</p>','%s')" % (tid, uid, created))
    sql("UPDATE users SET posts_count=posts_count+1 WHERE id=%d" % uid)
    return int(sql("SELECT MAX(id) FROM posts WHERE topic_id=%d" % tid))

def mk_topic(uid, title, created, locked=0):
    slug = title.lower().replace(' ', '-')
    sql("INSERT INTO topics (forum_id,user_id,title,slug,views,posts_count,locked,created_at,last_post_at,last_post_user_id) "
        "VALUES (2,%d,'%s','%s',0,1,%d,'%s','%s',%d)" % (uid, title, slug, locked, created, created, uid))
    tid = int(sql("SELECT id FROM topics WHERE title='%s'" % title))
    pid = mk_post(tid, uid, created)
    return base + '/topic/%s.t%d' % (slug, tid), tid, pid

def seg(html, pid):
    start = html.find('id="p%s"' % pid)
    nxt = html.find('id="p', start + 10)
    return html[start:nxt if nxt != -1 else len(html)]

def can(html, pid, verb):
    return ('/post/%s/%s' % (pid, verb)) in seg(html, pid)

def blocks(html):
    return re.findall(r'id="p(\d+)" data-username="([^"]*)"', html)

# --- staff-topic shield on merge/split (issue #13 M1) ---------------------
# delete already reserves another staffer's topic for supers; merge/split must
# use the same rule or a mod can absorb/gut it.
s_url, s_tid, s_pid = mk_topic(1, 'Staff merge shield ' + stamp, now)
s_reply = mk_post(s_tid, 1, now)
sql("UPDATE topics SET posts_count=2 WHERE id=%d" % s_tid)
m_url, m_tid, m_pid = mk_topic(4, 'Member merge source ' + stamp, now)
t_url, t_tid, t_pid = mk_topic(4, 'Member merge target ' + stamp, now)

b, code = post(mod, s_url[len(base):], '/topic/%d/merge' % s_tid, {'target': str(t_tid)})
check('mod cannot merge another staffer\'s topic', code == 403 and 'super admins can merge staff topics' in b.lower(), code)
check('staff topic survives the refused merge', sql('SELECT COUNT(*) FROM topics WHERE id=%d' % s_tid) == '1')
b, code = post(mod, s_url[len(base):], '/topic/%d/split' % s_tid, {'title': 'Staff split ' + stamp, 'post_ids': [s_pid]})
check('mod cannot split another staffer\'s topic', code == 403 and 'super admins can split staff topics' in b.lower(), code)
check('staff topic keeps its posts after the refused split',
      sql('SELECT COUNT(*) FROM posts WHERE topic_id=%d' % s_tid) == '2')
b, code = post(mod, m_url[len(base):], '/topic/%d/merge' % m_tid, {'target': str(t_tid)})
check('mod can still merge a member topic', code is None, code)
check('member source merged away', sql('SELECT COUNT(*) FROM topics WHERE id=%d' % m_tid) == '0')
check('member posts moved to the target', sql('SELECT COUNT(*) FROM posts WHERE topic_id=%d' % t_tid) == '2')

# inside the window: author sees both actions
a_url, a_tid, a_pid = mk_topic(4, 'Policy window ' + stamp, now)
a_html = session()
login(a_html, 'Guest_2003', 'password123')
html = a_html.open(a_url).read().decode()
check('author sees Edit inside window', can(html, a_pid, 'edit'))
check('author sees Delete inside window', can(html, a_pid, 'delete'))

# after the window: neither action
b_url, b_tid, b_pid = mk_topic(4, 'Policy expired ' + stamp, OLD)
html = a_html.open(b_url).read().decode()
check('author sees no Edit after window', not can(html, b_pid, 'edit'))
check('author sees no Delete after window', not can(html, b_pid, 'delete'))

# locked: no author delete, moderator still deletes (edit stays open)
c_url, c_tid, c_pid = mk_topic(4, 'Policy locked ' + stamp, now, locked=1)
html = a_html.open(c_url).read().decode()
check('author sees no Delete in locked topic', not can(html, c_pid, 'delete'))
check('author still sees Edit in locked topic', can(html, c_pid, 'edit'))
check('moderator sees Delete in locked topic', can(mod.open(c_url).read().decode(), c_pid, 'delete'))

# opening post with a reply: author cannot remove it, moderator can
d_url, d_tid, d_pid = mk_topic(4, 'Policy opening ' + stamp, now)
d_reply = mk_post(d_tid, 3, now)
sql("UPDATE topics SET posts_count=2 WHERE id=%d" % d_tid)
html = a_html.open(d_url).read().decode()
check('author sees no Delete on opening post with replies', not can(html, d_pid, 'delete'))
check('moderator sees Delete on opening post with replies', can(mod.open(d_url).read().decode(), d_pid, 'delete'))

# another staffer's post: non-super mod gets nothing, the author and a super can
slug1 = sql("SELECT slug FROM topics WHERE id=1")
t1 = base + '/topic/%s.t1' % slug1
mhtml = mod.open(t1).read().decode()
by_name = {u: int(i) for i, u in blocks(mhtml)}
admin_pid, staff_pid = by_name.get('admin'), by_name.get('PixelMod')
check('staff-post fixture present', admin_pid is not None and staff_pid is not None)
if admin_pid and staff_pid:
    check('non-super mod sees no Edit on staff post', not can(mhtml, admin_pid, 'edit'))
    check('non-super mod sees no Delete on staff post', not can(mhtml, admin_pid, 'delete'))
    check('staff author keeps Edit on own post', can(mhtml, staff_pid, 'edit'))
    check('staff author keeps Delete on own post', can(mhtml, staff_pid, 'delete'))
    ahtml = admin.open(t1).read().decode()
    check('super admin sees Edit on staff post', can(ahtml, staff_pid, 'edit'))
    check('super admin sees Delete on staff post', can(ahtml, staff_pid, 'delete'))

# tampered POSTs are refused with the message the policy would have shown
b, _ = post(a_html, a_url[len(base):], '/post/%s/delete' % d_pid, {})
check('tampered delete of opening post refused', 'The opening post can only be removed by a moderator.' in b)
b, _ = post(a_html, a_url[len(base):], '/post/%s/edit' % d_reply, {'body': 'tampered'})
check('tampered edit of another post refused', 'You can only edit your own posts.' in b)
b, _ = post(a_html, a_url[len(base):], '/post/%s/delete' % c_pid, {})
check('tampered delete in locked topic refused', 'This topic is locked.' in b)
b, _ = post(a_html, a_url[len(base):], '/post/%s/edit' % b_pid, {'body': 'tampered'})
check('tampered edit after window refused', 'The edit window (30 min) has expired.' in b)
b, _ = post(a_html, a_url[len(base):], '/post/%s/delete' % b_pid, {})
check('tampered delete after window refused', 'The delete window (30 min) has expired.' in b)
b, _ = post(mod, t1[len(base):], '/post/%s/edit' % admin_pid, {'body': 'tampered'})
check('tampered edit of staff post refused', 'Only super admins can edit staff posts.' in b)

# the topic template must not re-derive the policy
src = open(os.path.join(ROOT, 'views/topic/show.php')).read()
check('topic view reads no window settings', 'edit_window_mins' not in src and 'delete_window_mins' not in src)
check('topic view reads no group check', 'Auth::isMod' not in src)

# --- staff replies in locked topics (issue #30) ---------------------------
# A locked topic stays locked for members (notice + refused POST) but
# moderators, administrators and the super admin can reply normally: the
# reply renders, bumps the topic, notifies the starter, fires mentions,
# leaves the lock on, and writes no moderation-log row.
e_url, e_tid, e_pid = mk_topic(4, 'Policy stafflocked ' + stamp, OLD, locked=1)
e_path = e_url[len(base):]
member = a_html

def reply_body(role):
    return 'Locked staff note %s %s @dialup_dan' % (stamp, role)

def topic_row():
    return sql("SELECT posts_count, last_post_user_id, locked, last_post_at FROM topics WHERE id=%d" % e_tid)

def forum_row():
    return sql("SELECT posts_count, last_topic_id FROM forums WHERE id=2")

# member: refused, exact flash, no post row, counter unchanged
n0 = sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % e_tid)
b, _ = post(member, e_path, e_path + '/reply', {'body': 'member attempt ' + stamp})
check('member reply in locked topic refused',
      'class="flash-error">This topic is locked.</div>' in b, b[:200])
check('member reply wrote no post',
      'member attempt %s' % stamp not in member.open(e_url).read().decode()
      and sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % e_tid) == n0)

# reply box states: member sees the notice, staff see the form
mhtml = member.open(e_url).read().decode()
check('member sees the locked notice', 'This topic is locked.' in mhtml)
check('member sees no reply form', 'Post a reply' not in mhtml)
for sess, role in [(mod, 'moderator'), (admin, 'super admin')]:
    shtml = sess.open(e_url).read().decode()
    check('%s sees no locked notice' % role, 'This topic is locked.' not in shtml)
    check('%s sees the reply form' % role, 'Post a reply' in shtml)

# staff replies are accepted and behave like ordinary replies
expected = int(n0) + 1
for sess, role, uid in [(mod, 'moderator', 2), (admin, 'super admin', 1)]:
    body = reply_body(role)
    b, _ = post(sess, e_path, e_path + '/reply', {'body': body})
    check('%s reply in locked topic accepted' % role,
          'class="flash-error">This topic is locked.</div>' not in b and body.split('@')[0].strip() in b, b[:200])
    check('%s reply stored by %s' % (role, role),
          sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d AND user_id=%d AND body_bbcode='%s'"
              % (e_tid, uid, body)) == '1')
    row = topic_row().split('\t')
    check('%s reply bumped the topic' % role,
          row[0] == str(expected) and row[1] == str(uid) and row[3] > OLD, row)
    expected += 1

# non-super administrator: promoted for the test, then demoted
post(admin, '/admin/users', '/admin/user/3/group', {'group': 'admin'})
admin2 = session()
login(admin2, 'dialup_dan', 'password123')
ahtml = admin2.open(e_url).read().decode()
check('administrator sees the reply form', 'Post a reply' in ahtml)
check('administrator sees no locked notice', 'This topic is locked.' not in ahtml)
abody = reply_body('administrator')
b, _ = post(admin2, e_path, e_path + '/reply', {'body': abody})
check('administrator reply in locked topic accepted',
      'class="flash-error">This topic is locked.</div>' not in b and abody.split('@')[0].strip() in b, b[:200])
row = topic_row().split('\t')
check('administrator reply bumped the topic',
      row[0] == str(expected) and row[1] == '3', row)
expected += 1
post(admin, '/admin/users', '/admin/user/3/group', {'group': 'member'})
b, _ = post(admin2, e_path, e_path + '/reply', {'body': 'demoted attempt ' + stamp})
check('demoted staffer refused again',
      'class="flash-error">This topic is locked.</div>' in b, b[:200])

# staff replies are visible, notify the starter, and fire mentions
page = admin.open(e_url).read().decode()
for role in ['moderator', 'super admin', 'administrator']:
    check('%s reply visible on the topic page' % role, ('Locked staff note %s %s' % (stamp, role)) in page)
check('topic starter notified of staff replies',
      sql("SELECT COUNT(*) FROM notifications WHERE user_id=4 AND type='reply' AND topic_id=%d AND actor_id IN (1,2,3)" % e_tid) == '3')
# The administrator's @dialup_dan is a self-mention, which the shared
# mention rule skips like any other reply: only the mod/super notes alert.
check('mention in staff reply alerted the member',
      sql("SELECT COUNT(*) FROM notifications WHERE user_id=3 AND type='mention' AND topic_id=%d" % e_tid) == '2')
frow = forum_row().split('\t')
check('forum counters followed staff replies', frow[1] == str(e_tid), frow)
check('lock flag still set after staff replies', topic_row().split('\t')[2] == '1')
check('member still sees the notice afterwards', 'This topic is locked.' in member.open(e_url).read().decode())
ml30 = admin.open(base + '/admin/modlog').read().decode()
check('no moderation log for staff replies', ('Locked staff note %s' % stamp) not in ml30)

# fixture cleanup through the endpoint so counters stay consistent
post(admin, e_path, '/topic/%d/delete' % e_tid, {})
sql("DELETE FROM notifications WHERE topic_id=%d" % e_tid)

for u, tid in [(a_url, a_tid), (b_url, b_tid), (c_url, c_tid), (d_url, d_tid),
               (s_url, s_tid), (t_url, t_tid)]:
    post(admin, u[len(base):], '/topic/%d/delete' % tid, {})

ml = admin.open(base + '/admin/modlog').read().decode()
check('modlog has warn', 'warn' in ml.lower())
check('modlog has ban', 'ban' in ml.lower())
check('modlog has unban', 'unban' in ml.lower())

# --- shared refusal seam (issue #37) -------------------------------------
def raw(op, path, fields, referer=None):
    """POST without following the outcome away; returns (body, code)."""
    req = urllib.request.Request(base + path, data=urllib.parse.urlencode(fields).encode())
    if referer:
        req.add_header('Referer', base + referer)
    try:
        r = op.open(req)
        return r.read().decode(), r.status
    except urllib.error.HTTPError as e:
        return e.read().decode(), e.code

def chrome(html):
    return '<nav' in html and 'class="footer"' in html

topic1 = mod.open(base + '/topic/welcome-to-retrobb.t1').read().decode()
tid = re.search(r'/topic/(\d+)/pinned', topic1).group(1)
staff_pid = None
for pid, who in re.findall(r'id="p(\d+)" data-username="([^"]+)"', topic1):
    if who == 'admin':
        staff_pid = pid
        break
check('found a post by another staffer', staff_pid is not None)

# A mod may not touch another staffer's post: one error page, not a bounce.
body, code = raw(mod, f'/post/{staff_pid}/delete', {'csrf': csrf(topic1)})
check('staff-post refusal is the 403 page', code == 403, code)
check('staff-post refusal keeps board chrome', chrome(body))
check('staff-post refusal says why', 'Only super admins' in body)
check('staff-post refusal is not a bare string', body.strip() != 'Forbidden')
check('staff post survived the refusal',
      f'id="p{staff_pid}"' in mod.open(base + '/topic/welcome-to-retrobb.t1').read().decode())

# A stale token renders the retry page with board chrome, never a bare 419.
body, code = raw(mod, f'/topic/{tid}/pinned', {'csrf': 'stale'})
check('topic csrf refusal is a rendered page', code != 419 and 'CSRF mismatch' not in body, code)
check('topic csrf refusal keeps board chrome', chrome(body))
check('topic csrf refusal explains itself', 'session expired' in body.lower(), body[:80])

# Members never reach a staff action, and still get the board's own page.
body, code = raw(reporter, f'/topic/{tid}/pinned', {'csrf': csrf(thtml)})
check('member topic action is the 403 page', code == 403 and chrome(body), code)
check('member topic action is not a bare string', body.strip() != 'Forbidden')

# A missing topic is the shared 404 page with chrome.
try:
    reporter.open(base + '/topic/nope.t999999')
    code, body = 200, ''
except urllib.error.HTTPError as e:
    code, body = e.code, e.read().decode()
check('missing topic is the shared 404 page', code == 404 and chrome(body), code)

try:
    reporter.open(base + '/mod/reports')
    check('member cannot reach mod queue', False, 'reached queue')
except urllib.error.HTTPError as e:
    check('member cannot reach mod queue', e.code == 403, e.code)

# A moderator reaching the shared queue via the AdminCP path gets chrome whose
# links they can open (issue #35): ModCP nav, no admin-only entries.
aq = mod.open(base + '/admin/reports').read().decode()
check('mod on the AdminCP queue gets ModCP nav', '/mod/bans' in aq)
check('mod on the AdminCP queue sees no admin-only nav',
      '/admin/structure' not in aq and '/admin/settings' not in aq)

# --- bulk moderation actions (issue #66) ---------------------------------
# Staff get checkbox selection on the forum view; the confirm step lists the
# chosen topics and the POST applies the whole batch in one transaction.
forum_slug = sql('SELECT slug FROM forums WHERE id=2')
forum_path = '/forum/%s.f2' % forum_slug
cap = int(sql("SELECT `value` FROM settings WHERE `key`='topics_per_page'"))

l1_url, l1_tid, _ = mk_topic(4, 'Bulk lock one ' + stamp, now)
l2_url, l2_tid, _ = mk_topic(4, 'Bulk lock two ' + stamp, now)
sql('UPDATE topics SET locked=1 WHERE id=%d' % l2_tid)

fhtml = mod.open(base + forum_path).read().decode()
check('staff see bulk selection on a forum page',
      'data-bulk-all' in fhtml and 'name="topic_ids[]"' in fhtml and '/mod/topics/bulk' in fhtml)
check('members see no bulk selection',
      'data-bulk-all' not in a_html.open(base + forum_path).read().decode())

confirm = '/mod/topics/bulk?action=lock&topic_ids[]=%d&topic_ids[]=%d' % (l1_tid, l2_tid)
cm = mod.open(base + confirm).read().decode()
check('bulk confirm step lists the selected topics',
      'Bulk lock one ' + stamp in cm and 'Bulk lock two ' + stamp in cm)
check('bulk confirm step is a CSRF-guarded form', 'name="csrf"' in cm and '/mod/topics/bulk' in cm)

b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'lock', 'topic_ids[]': [l1_tid, l2_tid], 'return': forum_path})
check('bulk lock accepted', code is None, code)
check('bulk lock applies to every selected topic, mixed prior states included',
      sql('SELECT locked FROM topics WHERE id=%d' % l1_tid) == '1'
      and sql('SELECT locked FROM topics WHERE id=%d' % l2_tid) == '1')
check('bulk lock logs the topic it changed',
      sql("SELECT COUNT(*) FROM modlog WHERE action='lock' AND target_id=%d AND actor_id=2" % l1_tid) == '1')
check('bulk lock logs nothing for an already-locked topic',
      sql("SELECT COUNT(*) FROM modlog WHERE action='lock' AND target_id=%d" % l2_tid) == '0')
check('bulk result reports every topic outcome',
      ('Bulk lock one %s: locked' % stamp) in b and ('Bulk lock two %s: unchanged' % stamp) in b, b[:300])

sql('UPDATE topics SET pinned=1 WHERE id=%d' % l1_tid)
b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'unpin', 'topic_ids[]': [l1_tid, l2_tid], 'return': forum_path})
check('bulk unpin clears the flag on every selected topic',
      sql('SELECT pinned FROM topics WHERE id=%d' % l1_tid) == '0'
      and sql('SELECT pinned FROM topics WHERE id=%d' % l2_tid) == '0')
check('bulk unpin logged the pinned topic only',
      sql("SELECT COUNT(*) FROM modlog WHERE action='unpin' AND target_id IN (%d,%d) AND actor_id=2"
          % (l1_tid, l2_tid)) == '1')

x1_url, x1_tid, _ = mk_topic(4, 'Bulk delete one ' + stamp, now)
x2_url, x2_tid, _ = mk_topic(4, 'Bulk delete two ' + stamp, now)
b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'delete', 'topic_ids[]': [x1_tid, x2_tid], 'return': forum_path})
check('bulk delete accepted', code is None, code)
check('bulk delete hides every selected topic',
      sql('SELECT deleted FROM topics WHERE id=%d' % x1_tid) == '1'
      and sql('SELECT deleted FROM topics WHERE id=%d' % x2_tid) == '1')
check('bulk delete keeps the rows (soft delete)',
      sql('SELECT COUNT(*) FROM topics WHERE id IN (%d,%d)' % (x1_tid, x2_tid)) == '2')
check('bulk delete logged each affected topic',
      sql("SELECT COUNT(*) FROM modlog WHERE action='delete' AND target_id IN (%d,%d) AND actor_id=2"
          % (x1_tid, x2_tid)) == '2')

dest = int(sql('SELECT id FROM forums WHERE id <> 2 ORDER BY id LIMIT 1'))
mv1_url, mv1_tid, _ = mk_topic(4, 'Bulk move one ' + stamp, now)
mv2_url, mv2_tid, _ = mk_topic(4, 'Bulk move two ' + stamp, now)
mvconf = mod.open(base + '/mod/topics/bulk?action=move&topic_ids[]=%d&topic_ids[]=%d'
                  % (mv1_tid, mv2_tid)).read().decode()
check('bulk move offers a destination picker',
      'name="forum_id"' in mvconf and '<option value="%d"' % dest in mvconf)
b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'move', 'forum_id': dest, 'topic_ids[]': [mv1_tid, mv2_tid],
                'return': forum_path})
check('bulk move accepted', code is None, code)
check('bulk move moved every selected topic',
      sql('SELECT forum_id FROM topics WHERE id=%d' % mv1_tid) == str(dest)
      and sql('SELECT forum_id FROM topics WHERE id=%d' % mv2_tid) == str(dest))
check('bulk move logged each affected topic',
      sql("SELECT COUNT(*) FROM modlog WHERE action='move' AND target_id IN (%d,%d) AND actor_id=2"
          % (mv1_tid, mv2_tid)) == '2')

# A destination the actor may not start topics in is neither offered nor taken.
sql("INSERT INTO forum_permissions (forum_id, group_name, can_view, can_reply, can_start) "
    "VALUES (%d,'mod',NULL,NULL,0) ON DUPLICATE KEY UPDATE can_start=0" % dest)
try:
    mvconf = mod.open(base + '/mod/topics/bulk?action=move&topic_ids[]=%d'
                      % mv1_tid).read().decode()
    check('bulk move omits a destination the actor may not use',
          '<option value="%d"' % dest not in mvconf)
    b, code = post(mod, forum_path, '/mod/topics/bulk',
                   {'action': 'move', 'forum_id': dest, 'topic_ids[]': [mv1_tid],
                    'return': forum_path})
    check('bulk move into a forbidden destination is refused',
          code == 403 and 'cannot move topics into that forum' in b.lower(), code)
    check('refused bulk move left the topic where it was',
          sql('SELECT forum_id FROM topics WHERE id=%d' % mv1_tid) == str(dest))
finally:
    sql("DELETE FROM forum_permissions WHERE forum_id=%d AND group_name='mod'" % dest)

# A refusal inside the batch rolls the whole batch back, modlog rows included.
r1_url, r1_tid, _ = mk_topic(4, 'Bulk rollback member ' + stamp, now)
r2_url, r2_tid, _ = mk_topic(1, 'Bulk rollback staff ' + stamp, now)
b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'delete', 'topic_ids[]': [r1_tid, r2_tid], 'return': forum_path})
check('refused bulk delete says why',
      'super admins can delete staff topics' in b.lower(), b[:300])
check('refused batch rolled the first topic back',
      sql('SELECT deleted FROM topics WHERE id=%d' % r1_tid) == '0')
check('refused batch rolled its modlog row back',
      sql("SELECT COUNT(*) FROM modlog WHERE action='delete' AND target_id=%d" % r1_tid) == '0')
check('refused batch left the staff topic alone',
      sql('SELECT deleted FROM topics WHERE id=%d' % r2_tid) == '0')

# The request itself is bounded, member-proof and token-guarded.
spam = [str(i) for i in range(1, cap + 6)]
b, _ = post(mod, forum_path, '/mod/topics/bulk',
            {'action': 'lock', 'topic_ids[]': spam, 'return': forum_path})
check('oversized bulk request refused', 'at most %d' % cap in b, b[:200])
b, _ = post(mod, forum_path, '/mod/topics/bulk',
            {'action': 'obliterate', 'topic_ids[]': [mv2_tid], 'return': forum_path})
check('unknown bulk action refused', 'pick an action' in b.lower(), b[:200])
check('refused bulk action changed nothing',
      sql('SELECT locked FROM topics WHERE id=%d' % mv2_tid) == '0')
b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'lock', 'topic_ids[]': ['99999999'], 'return': forum_path})
check('bulk request naming an unknown topic is refused', code == 404, code)
b, code = raw(mod, '/mod/topics/bulk', {'action': 'lock', 'topic_ids[]': [mv2_tid]})
check('bulk POST without a token is refused', 'session expired' in b.lower(), code)
check('refused bulk POST changed nothing',
      sql('SELECT locked FROM topics WHERE id=%d' % mv2_tid) == '0')
b, code = post(a_html, forum_path, '/mod/topics/bulk',
               {'action': 'lock', 'topic_ids[]': [mv2_tid], 'return': forum_path})
check('members cannot run a bulk action', code == 403, code)

# --- staff-topic shield on move, pin/lock and bulk actions (issue #301) ---
# Another staffer's topic is super-admin territory for these actions too, not
# only for delete/merge/split.
sf_url, sf_tid, _ = mk_topic(1, 'Staff action shield ' + stamp, now)
b, code = post(mod, '/topic/%d/move' % sf_tid, '/topic/%d/move' % sf_tid,
               {'forum_id': str(dest)})
check('mod cannot move another staffer\'s topic',
      code == 403 and 'super admins can move staff topics' in b.lower(), code)
check('staff topic stays in its forum after the refused move',
      sql('SELECT forum_id FROM topics WHERE id=%d' % sf_tid) == '2')
for flag, verb in [('locked', 'lock'), ('pinned', 'pin')]:
    b, code = post(mod, sf_url[len(base):], '/topic/%d/%s' % (sf_tid, flag), {})
    check('mod cannot %s another staffer\'s topic' % verb,
          code == 403 and ('super admins can %s staff topics' % verb) in b.lower(), code)
    check('staff topic keeps %s unset after the refused %s' % (flag, verb),
          sql('SELECT %s FROM topics WHERE id=%d' % (flag, sf_tid)) == '0')

b, code = post(mod, forum_path, '/mod/topics/bulk',
               {'action': 'move', 'forum_id': dest, 'topic_ids[]': [sf_tid],
                'return': forum_path})
check('bulk move of another staffer\'s topic is refused',
      'super admins can move staff topics' in b.lower() and 'nothing was changed' in b.lower(),
      b[:300])
check('refused bulk move left the staff topic in place',
      sql('SELECT forum_id FROM topics WHERE id=%d' % sf_tid) == '2')
for action, flag in [('lock', 'locked'), ('pin', 'pinned')]:
    b, code = post(mod, forum_path, '/mod/topics/bulk',
                   {'action': action, 'topic_ids[]': [sf_tid], 'return': forum_path})
    check('bulk %s of another staffer\'s topic is refused' % action,
          ('super admins can %s staff topics' % action) in b.lower()
          and 'nothing was changed' in b.lower(), b[:300])
    check('refused bulk %s left the staff topic unflagged' % action,
          sql('SELECT %s FROM topics WHERE id=%d' % (flag, sf_tid)) == '0')

# Fixtures leave through the single-topic delete so counters stay consistent.
for tid in (l1_tid, l2_tid, mv1_tid, mv2_tid, r1_tid, r2_tid, sf_tid):
    post(admin, forum_path, '/topic/%d/delete' % tid, {})

# Leave the shared queue empty for whichever suite runs next (order-independence).
for _ in range(10):
    q = mod.open(base + '/mod/reports').read().decode()
    ids = re.findall(r'/mod/report/(\d+)/handle', q)
    if not ids:
        break
    post(mod, '/mod/reports', '/mod/report/%s/handle' % ids[0], {'status': 'dismissed', 'note': ''})
check('queue left clean', 'Queue is clear' in mod.open(base + '/mod/reports').read().decode())

# --- super-issued staff bans cannot be lifted by another mod (issue #13 M2) --
# ban/warn already protect staff targets; unban must use the same rule. Leave
# PixelMod unbanned and Guest_2003 a member: both are fixtures for later suites.
body, code = post(admin, '/members/pixelmod.u2', '/members/2/ban',
                  {'reason': 'staff unban shield ' + stamp, 'days': '1'})
check('super can ban a mod', code is None, code)
ban_id = sql("SELECT id FROM bans WHERE user_id=2 AND reason='staff unban shield %s' ORDER BY id DESC LIMIT 1" % stamp)
check('super-issued mod ban recorded', ban_id != '')
post(admin, '/admin/users', '/admin/user/4/group', {'group': 'mod'})
mod2 = session()
login(mod2, 'Guest_2003', 'password123')
b, code = post(mod2, '/mod/bans', '/members/unban/%s' % ban_id, {})
check('another mod cannot lift a super-issued staff ban',
      'only super admins can lift staff bans' in b.lower(), code)
check('refused lift leaves the ban in force', sql('SELECT lifted_at FROM bans WHERE id=%s' % ban_id) == 'NULL')
post(admin, '/admin/bans', '/admin/unban/%s' % ban_id, {})
check('super can lift a staff ban', sql('SELECT lifted_at FROM bans WHERE id=%s' % ban_id) != 'NULL')
post(admin, '/admin/users', '/admin/user/4/group', {'group': 'member'})
finish()
