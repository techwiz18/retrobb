import os, re, sys, urllib.request, urllib.parse, http.cookiejar, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import sql

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
check('shared sql returns multiple rows', sql('SELECT 1 UNION SELECT 2 ORDER BY 1') == '1\n2')
check('shared sql survives a failed query',
      sql('SELECT * FROM retrobb_no_such_table') == '' and sql('SELECT 1') == '1')


html = op.open(base + '/login').read().decode()
m = re.search(r'name="csrf" value="([^"]+)"', html)
check('login form csrf present', bool(m))
op.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
    {'csrf': m.group(1), 'login': 'admin', 'password': 'admin123', 'next': '/'}).encode()))
admin = op.open(base + '/admin').read().decode()
check('admin page renders AdminCP + Settings', 'AdminCP' in admin and 'Settings' in admin)
resp = op.open(base + '/')
check('X-Powered-By is not exposed', resp.headers.get('X-Powered-By') is None,
      resp.headers.get('X-Powered-By'))

class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None
op2 = urllib.request.build_opener(NoRedir)

def all_canonical(paths, label):
    """Every emitted entity link must already be the canonical URL (no 301)."""
    bad = []
    for p in paths:
        try:
            op2.open(base + p.split('#')[0])
        except urllib.error.HTTPError as e:
            bad.append('%s -> %s' % (p, e.code))
    check(label, paths and not bad, '%d links%s' % (len(paths), '' if not bad else '; ' + '; '.join(bad[:3])))

def links(html, pattern):
    return sorted(set(re.findall(pattern, html)))

# discover a live topic (ids/slugs are fixture-defined but discover anyway)
home = op.open(base + '/').read().decode()
all_canonical(
    links(home, r'href="(/topic/[^"#]+\.t\d+)"')
    + links(home, r'href="(/forum/[^"#]+\.f\d+)"')
    + links(home, r'href="(/members/[^"#]+\.u\d+)"'),
    'board index links are canonical')
check('board index starts with a skip link to main',
      re.search(r'<body[^>]*>\s*<a class="skip-link" href="#main"', home) is not None
      and re.search(r'<main\b[^>]*id="main"', home) is not None)
fm = re.search(r'/forum/([a-z0-9\-]+)\.f(\d+)', home)
fhtml = op.open(base + '/forum/%s.f%s' % (fm.group(1), fm.group(2))).read().decode()
tm = re.search(r'/topic/([a-z0-9\-]+)\.t(\d+)', fhtml)
tslug, tid = tm.group(1), tm.group(2)
tpath = '/topic/%s.t%s' % (tslug, tid)

try:
    op2.open(base + '/topic/wrong-slug.t%s' % tid)
    check('canonical slug redirects', False, 'no redirect')
except urllib.error.HTTPError as e:
    check('canonical slug redirects', e.code == 301, '%s -> %s' % (e.code, e.headers.get('Location')))

# Numeric public segments are missing records, not a type error (issue #13 L1).
for path in ['/forum/123', '/topic/123', '/members/123']:
    try:
        op2.open(base + path)
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check('numeric slug 404s: ' + path, code == 404, code)

html2 = op.open(base + tpath).read().decode()
m2 = re.search(r'name="csrf" value="([^"]+)"', html2)
check('reply form csrf present', bool(m2))
rresp = op.open(urllib.request.Request(base + tpath + '/reply', data=urllib.parse.urlencode(
    {'csrf': m2.group(1), 'body': 'Automated test reply [b]works[/b] :)'}).encode()))
check('reply posted', 'Automated test reply' in op.open(base + tpath).read().decode())
profile = op.open(base + '/members/admin.u1').read().decode()
all_canonical(links(profile, r'href="(/topic/[^"#]+\.t\d+)"'), 'profile recent post links are canonical')

# --- one page address for every list (issue #117) -----------------------
# The shared pager emits ?page=N and nothing else. An emitted /page-N path or
# the dead modpage parameter in any anchor is the old address coming back.
def legacy_page_links(page_html):
    return sorted(set(re.findall(
        r'href="(?:[^"?#]*/page-\d+(?=[?#"])|[^"]*[?&](?:amp;)?modpage=)[^"]*"', page_html)))

check('page-link sweep catches /page-N',
      legacy_page_links('<a href="/topic/x.t1/page-2">2</a>') != [])
check('page-link sweep catches ?modpage=',
      legacy_page_links('<a href="/admin/modlog?modpage=3">3</a>') != [])
check('page-link sweep accepts ?page=N',
      not legacy_page_links('<a href="/forum/x.f1?page=2">2</a>'))

check('page-link sweep accepts canonical page-like slugs',
      not legacy_page_links('<a href="/forum/page-2.f1?page=2">2</a>'))

swept = {}
errors = []
for path in ['/', '/forum/%s.f%s' % (fm.group(1), fm.group(2)), tpath, '/members',
             '/search?q=automated', '/mod/bans', '/admin/bans', '/admin/modlog',
             '/pm', '/pm/sent', '/pm/trash', '/pm/drafts', '/alerts',
             '/mod/reports', '/admin/reports', '/admin/security']:
    try:
        swept[path] = op.open(base + path).read().decode()
    except urllib.error.HTTPError as e:
        errors.append('%s: HTTP %s' % (path, e.code))
bad = errors + ['%s: %s' % (path, found[:3]) for path, page_html in swept.items()
       for found in [legacy_page_links(page_html)] if found]
check('no list emits a legacy page address',
      swept and not bad, '%d lists%s' % (len(swept), '' if not bad else '; ' + '; '.join(bad)))

# --- optional homepage nav link (issue #61) ------------------------------
def nav_of(page):
    m = re.search(r'<nav class="navrow">(.*?)</nav>', page, re.S)
    return m.group(1) if m else ''

def set_home(value):
    sql("INSERT INTO settings (`key`,`value`) VALUES ('homepage_url','%s') "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)" % value)

def switch_skin(skin):
    tok = re.search(r'name="anon_csrf" value="([^"]+)"',
                    op.open(base + '/').read().decode()).group(1)
    op.open(urllib.request.Request(base + '/skin/' + skin,
        data=urllib.parse.urlencode({'anon_csrf': tok}).encode()))

prior_home = sql("SELECT `value` FROM settings WHERE `key`='homepage_url'")
set_home('')
check('empty homepage setting renders no extra nav entry',
      '>Home</a>' not in nav_of(op.open(base + '/').read().decode()))

HOME_URL = 'https://example.org/portal'
set_home(HOME_URL)
try:
    for skin in ('classic', 'midnight', 'silver'):
        switch_skin(skin)
        page = op.open(base + '/').read().decode()
        nav = nav_of(page)
        check('homepage link renders once in skin %s' % skin,
              'skin-' + skin in page and nav.count('href="%s">Home</a>' % HOME_URL) == 1,
              'skin %s, Home x%d' % (skin, nav.count('href="%s">Home</a>' % HOME_URL)))
finally:
    set_home(prior_home)
    switch_skin('classic')
check('restoring the setting removes the Home link',
      '>Home</a>' not in nav_of(op.open(base + '/').read().decode()))

# --- sub-forums (issue #67) ---------------------------------------------
# A parent + child + grandchild built through the AdminCP; the index shows
# the tree, the parent page lists the child, breadcrumbs reach the root, and
# the parent's cells roll up from its children. Cycles and depth 4 are refused.
mark = 'zz67 %d' % os.getpid()
pname, cname, gname = mark + ' parent', mark + ' child', mark + ' grandchild'
cat = sql("SELECT id FROM categories ORDER BY id LIMIT 1")
struct = op.open(base + '/admin/structure').read().decode()
tok = re.search(r'name="csrf" value="([^"]+)"', struct).group(1)
pfor = cfor = gfor = 0

def apost(path, fields):
    fields = dict(fields, csrf=tok)
    return op.open(urllib.request.Request(
        base + path, data=urllib.parse.urlencode(fields).encode())).read().decode()

try:
    apost('/admin/add-forum', {'category_id': cat, 'name': pname,
                               'description': 'parent', 'parent_id': '0'})
    pfor = int(sql("SELECT id FROM forums WHERE name='%s'" % pname) or 0)
    apost('/admin/add-forum', {'category_id': cat, 'name': cname,
                               'description': 'child', 'parent_id': str(pfor)})
    cfor = int(sql("SELECT id FROM forums WHERE name='%s'" % cname) or 0)
    apost('/admin/add-forum', {'category_id': cat, 'name': gname,
                               'description': 'grandchild', 'parent_id': str(cfor)})
    gfor = int(sql("SELECT id FROM forums WHERE name='%s'" % gname) or 0)
    check('AdminCP creates a three-level forum chain',
          pfor > 0 and cfor > 0 and gfor > 0
          and sql("SELECT parent_id FROM forums WHERE id=%d" % cfor) == str(pfor)
          and sql("SELECT parent_id FROM forums WHERE id=%d" % gfor) == str(cfor), (pfor, cfor, gfor))

    title = mark + ' topic'
    apost('/new-topic/%d' % cfor, {'title': title, 'body': 'nested body'})
    tid = int(sql("SELECT id FROM topics WHERE title='%s'" % title) or 0)
    check('topic created in the child forum', tid > 0, tid)
    check('parent cells roll up from the child',
          sql("SELECT topics_count,posts_count FROM forums WHERE id=%d" % pfor) == '1\t1'
          and sql("SELECT last_topic_id FROM forums WHERE id=%d" % pfor) == str(tid),
          sql("SELECT topics_count,posts_count,last_topic_id FROM forums WHERE id=%d" % pfor))

    home = op.open(base + '/').read().decode()
    check('index renders the parent forum', pname in home)
    check('index renders the child and grandchild', cname in home and gname in home)

    pseg = '/forum/%s.f%d' % (re.sub(r'[^a-z0-9]+', '-', pname.lower()).strip('-'), pfor)
    cseg = '/forum/%s.f%d' % (re.sub(r'[^a-z0-9]+', '-', cname.lower()).strip('-'), cfor)
    parent_page = op.open(base + pseg).read().decode()
    child_page = op.open(base + cseg).read().decode()
    check('parent page lists its sub-forums', cname in parent_page and gname in parent_page)
    check('child breadcrumb resolves the parent link', pseg in child_page)
    check('child page lists its topics', title in child_page)

    # A cycle and a fourth level are refused server-side, not only hidden.
    apost('/admin/forum/%d/rename' % pfor, {'name': pname, 'description': 'parent',
                                            'category_id': cat, 'parent_id': str(cfor)})
    check('parent cannot become its own descendant',
          sql("SELECT COALESCE(parent_id,0) FROM forums WHERE id=%d" % pfor) == '0')
    apost('/admin/add-forum', {'category_id': cat, 'name': mark + ' too deep',
                               'description': '', 'parent_id': str(gfor)})
    check('a fourth nesting level is refused',
          sql("SELECT COUNT(*) FROM forums WHERE name='%s'" % (mark + ' too deep')) == '0')

    # Re-parenting a subtree must count its whole height: moving the parent
    # (with child and grandchild below it) under a depth-2 forum would put the
    # grandchild at level 4, so the move is refused (review fix).
    xname, tname = mark + ' other root', mark + ' depth two'
    apost('/admin/add-forum', {'category_id': cat, 'name': xname,
                               'description': '', 'parent_id': '0'})
    xfor = int(sql("SELECT id FROM forums WHERE name='%s'" % xname) or 0)
    apost('/admin/add-forum', {'category_id': cat, 'name': tname,
                               'description': '', 'parent_id': str(xfor)})
    tfor = int(sql("SELECT id FROM forums WHERE name='%s'" % tname) or 0)
    check('the depth-2 target forum was created',
          xfor > 0 and tfor > 0
          and sql("SELECT parent_id FROM forums WHERE id=%d" % tfor) == str(xfor), (xfor, tfor))
    apost('/admin/forum/%d/rename' % pfor, {'name': pname, 'description': 'parent',
                                            'category_id': cat, 'parent_id': str(tfor)})
    check('a subtree that would pass depth 3 is refused',
          sql("SELECT COALESCE(parent_id,0) FROM forums WHERE id=%d" % pfor) == '0')
finally:
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.title LIKE 'zz67 %'")
    sql("DELETE FROM topics WHERE title LIKE 'zz67 %'")
    sql("DELETE FROM forums WHERE name LIKE 'zz67 %' AND parent_id IS NOT NULL")
    sql("DELETE FROM forums WHERE name LIKE 'zz67 %'")
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM "
        "(SELECT id, forum_id, last_post_at FROM topics) t WHERE t.forum_id=f.id "
        "ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1)")
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM "
        "(SELECT id, forum_id FROM topics) t WHERE t.forum_id=f.id)")
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM "
        "(SELECT p.topic_id, p.id FROM posts) p JOIN "
        "(SELECT id, forum_id FROM topics) t ON t.id=p.topic_id WHERE t.forum_id=f.id)")

# --- hidden-forum board statistics (issue #302) --------------------------
# The public home page counts only what the viewer may see; the AdminCP
# dashboard keeps the board-wide totals for administrators.
def home_counts(page):
    m = re.search(r'<b>(\d+)</b> posts in <b>(\d+)</b> topics', page)
    return (int(m.group(1)), int(m.group(2))) if m else None

def dash_counts(page):
    m = re.search(r'<b>(\d+)</b> topics · <b>(\d+)</b> posts', page)
    return (int(m.group(1)), int(m.group(2))) if m else None

guest = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
guest_before = home_counts(guest.open(base + '/').read().decode())
member_before = home_counts(op.open(base + '/').read().decode())
dash_before = dash_counts(op.open(base + '/admin').read().decode())

hname = 'zz302 hidden %d' % os.getpid()
tok = re.search(r'name="csrf" value="([^"]+)"',
                op.open(base + '/admin/structure').read().decode()).group(1)
apost('/admin/add-forum', {'category_id': cat, 'name': hname,
                           'description': 'hidden stats', 'parent_id': '0'})
hfor = int(sql("SELECT id FROM forums WHERE name='%s'" % hname) or 0)
try:
    check('hidden-forum fixture created', hfor > 0, hfor)
    for group in ('guest', 'member', 'mod', 'admin'):
        sql("INSERT INTO forum_permissions (forum_id, group_name, can_view, can_reply, can_start) "
            "VALUES (%d, '%s', 0, NULL, NULL)" % (hfor, group))
    sql("INSERT INTO topics (forum_id,user_id,title,slug,views,posts_count,locked,"
        "created_at,last_post_at,last_post_user_id) "
        "VALUES (%d,1,'Hidden stats topic %d','hidden-stats-topic-%d',0,1,0,NOW(),NOW(),1)"
        % (hfor, os.getpid(), os.getpid()))
    htid = int(sql("SELECT id FROM topics WHERE forum_id=%d ORDER BY id DESC LIMIT 1" % hfor))
    sql("INSERT INTO posts (topic_id,user_id,body_bbcode,body_html,created_at) "
        "VALUES (%d,1,'hidden','<p>hidden</p>',NOW())" % htid)
    guest_after = home_counts(guest.open(base + '/').read().decode())
    member_after = home_counts(op.open(base + '/').read().decode())
    dash_after = dash_counts(op.open(base + '/admin').read().decode())
    check('guest home stats exclude hidden-forum content',
          guest_before is not None and guest_after == guest_before,
          (guest_before, guest_after))
    check('signed-in home stats exclude hidden-forum content',
          member_before is not None and member_after == member_before,
          (member_before, member_after))
    check('AdminCP dashboard keeps unscoped board totals',
          dash_before is not None
          and dash_after == (dash_before[0] + 1, dash_before[1] + 1),
          (dash_before, dash_after))
finally:
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.forum_id=%d" % hfor)
    sql("DELETE FROM topics WHERE forum_id=%d" % hfor)
    sql("DELETE FROM forum_permissions WHERE forum_id=%d" % hfor)
    sql("DELETE FROM forums WHERE id=%d" % hfor)

finish()
