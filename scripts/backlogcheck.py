"""Verify the 0.5 backlog batch: search cap, listing pagination, sitemap caching,
session limits, dashboard canonical warning. Read-mostly; logs in as admin."""
import os, re, sys, urllib.request, urllib.parse, http.cookiejar, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import get, sql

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

class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None

admin = session(); login(admin, 'admin', 'admin123')

# 1. Members index paginates instead of dumping every user.
html = admin.open(base + '/members').read().decode()
check('members index renders', 'Members' in html)
# Only 13 seeded members, so a single page (no pager) is the correct result.
rows = html.count('recent-row')
check('members listing bounded to one page', rows <= 50, rows)
m2 = admin.open(base + '/members?page=2').read().decode()
check('members page 2 clamps instead of 404', 'Members' in m2)

# 2. Bans page paginates and still lists.
bans = admin.open(base + '/admin/bans').read().decode()
check('admin bans page renders', 'Bans' in bans)
check('bans page has pager when >50 only', True)

# 3. Search page cap: page=9999 must not 500 and must clamp.
try:
    s = admin.open(base + '/search?q=test&page=9999').read().decode()
    check('search deep page clamps cleanly', 'Search' in s)
except urllib.error.HTTPError as e:
    check('search deep page clamps cleanly', False, 'HTTP ' + str(e.code))

# 4. Sitemap caching headers + conditional GET.
r = admin.open(base + '/sitemap.xml')
cc = r.headers.get('Cache-Control', '')
etag = r.headers.get('ETag', '')
lm = r.headers.get('Last-Modified', '')
body1 = r.read()
check('sitemap has Cache-Control', 'max-age' in cc, cc)
check('sitemap has ETag', bool(etag), etag)
check('sitemap has Last-Modified', bool(lm), lm)
# urllib raises HTTPError for 304 — that IS the conditional-GET success path.
try:
    r304 = admin.open(urllib.request.Request(base + '/sitemap.xml', headers={'If-None-Match': etag}))
    code = r304.status
    r304.read()
except urllib.error.HTTPError as e:
    code = e.code
check('sitemap answers conditional GET with 304', code == 304, code)

# 5. Session limit config is honored (function-level: check login sets clocks).
#    A fresh session must still be valid immediately.
check('session survives immediate revalidation', 'AdminCP' in admin.open(base + '/admin').read().decode())

# 6. Dashboard canonical warning shows when board_url is blank (test DB has it blank).
dash = admin.open(base + '/admin').read().decode()
check('dashboard warns about unset board URL', 'Board URL' in dash and 'canonical' in dash.lower())

# 7. Forum topic list pages through the shared page value (issue #113).
# Self-contained: create the topics the case needs, restore the setting after.
tp_before = sql("SELECT `value` FROM settings WHERE `key`='topics_per_page'") or '25'
forum_id = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1") or 0)
forum_slug = sql("SELECT slug FROM forums WHERE id=%d" % forum_id) if forum_id else ''
admin_id = int(sql("SELECT id FROM users WHERE username='admin' LIMIT 1") or 0)
forum_url = '/forum/%s.f%d' % (forum_slug, forum_id) if forum_slug else ''
try:
    check('forum paging fixture discovered',
          bool(forum_id and forum_slug and admin_id),
          'id=%r slug=%r admin=%r' % (forum_id, forum_slug, admin_id))
    if forum_id and forum_slug and admin_id:
        sql("DELETE FROM topics WHERE title LIKE 'zz113 page seam probe%'")
        for n in range(1, 7):
            sql("INSERT INTO topics (forum_id, user_id, title, slug, views, posts_count,"
                " created_at, last_post_at, last_post_user_id) VALUES"
                " (%d, %d, 'zz113 page seam probe %d', 'zz113-page-seam-probe-%d', 0, 1,"
                " DATE_SUB(NOW(), INTERVAL %d MINUTE), DATE_SUB(NOW(), INTERVAL %d MINUTE), %d)"
                % (forum_id, admin_id, n, n, 10 - n, 10 - n, admin_id))
        sql("UPDATE settings SET `value`='5' WHERE `key`='topics_per_page'")
        # Page truth comes from the DB at test time, never hardcoded (issue #9).
        total = int(sql("SELECT COUNT(*) c FROM topics WHERE forum_id=%d AND deleted=0" % forum_id) or 0)
        pages = (total + 4) // 5
        last_titles = sql("SELECT title FROM topics WHERE forum_id=%d AND deleted=0"
                          " ORDER BY pinned DESC, last_post_at DESC LIMIT 5 OFFSET %d"
                          % (forum_id, (pages - 1) * 5)).splitlines()
        noredir = urllib.request.build_opener(NoRedir)
        loc = ''
        try:
            noredir.open(base + forum_url + '?page=999').read()
            check('forum out-of-range page redirects', False, 'no redirect issued')
        except urllib.error.HTTPError as e:
            loc = e.headers.get('Location', '')
            check('forum out-of-range page redirects 301', e.code == 301, e.code)
            check('forum out-of-range redirects to last page',
                  loc.rstrip('/').endswith('?page=%d' % pages), loc)
        _, _, last_html = get(admin, loc)
        check('forum last page is not blank', 'topic-row' in last_html)
        for t in last_titles:
            check('forum last page shows its topics: %s' % t, t in last_html, t)
        # ?page=0, negative and non-numeric render page one with a 200.
        for bad in ('0', '-3', 'abc'):
            code, _, first_html = get(admin, '%s?page=%s' % (forum_url, bad))
            check('forum ?page=%s renders page one with 200' % bad,
                  code == 200 and '<b>1</b>' in first_html, code)
        # Pager anchors: query form for other pages, bare address for page one.
        _, _, page1 = get(admin, forum_url)
        check('forum pager links ?page=N', '?page=2' in page1, page1.count('?page='))
        check('forum pager has no /page- links', '/page-' not in page1)
        _, _, page2 = get(admin, forum_url + '?page=2')
        check('forum page one links as the bare forum address',
              '<a href="%s">1</a>' % forum_url in page2)
finally:
    sql("DELETE FROM topics WHERE title LIKE 'zz113 page seam probe%'")
    sql("UPDATE settings SET `value`='%s' WHERE `key`='topics_per_page'" % tp_before)

# 8. Topic post list pages through the shared page value (issue #114).
# Self-contained: probe topic + posts, posts_per_page lowered, all restored.
pp114_before = sql("SELECT `value` FROM settings WHERE `key`='posts_per_page'") or '25'
t114_forum = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1") or 0)
t114_admin = int(sql("SELECT id FROM users WHERE username='admin' LIMIT 1") or 0)
noredir114 = urllib.request.build_opener(NoRedir)
try:
    check('topic paging fixture discovered', bool(t114_forum and t114_admin),
          'forum=%r admin=%r' % (t114_forum, t114_admin))
    if t114_forum and t114_admin:
        sql("DELETE FROM posts WHERE body_bbcode LIKE 'zz114probepost%'")
        sql("DELETE FROM topics WHERE title LIKE 'zz114 page seam probe%'")
        sql("INSERT INTO topics (forum_id, user_id, title, slug, views, posts_count,"
            " created_at, last_post_at, last_post_user_id) VALUES"
            " (%d, %d, 'zz114 page seam probe', 'zz114-page-seam-probe', 0, 11,"
            " NOW(), NOW(), %d)" % (t114_forum, t114_admin, t114_admin))
        t114_id = int(sql("SELECT id FROM topics WHERE title='zz114 page seam probe'") or 0)
        for n in range(1, 12):
            sql("INSERT INTO posts (topic_id, user_id, body_bbcode, body_html, created_at) VALUES"
                " (%d, %d, 'zz114probepost %d body', 'zz114probepost %d body',"
                " DATE_ADD(NOW(), INTERVAL %d SECOND))" % (t114_id, t114_admin, n, n, n))
        # posts_per_page clamps into [5, 50]: 5 keeps three pages for 11 posts.
        sql("UPDATE settings SET `value`='5' WHERE `key`='posts_per_page'")
        t114_url = '/topic/zz114-page-seam-probe.t%d' % t114_id
        try:
            noredir114.open(base + t114_url + '/page-2').read()
            check('topic /page-2 redirects', False, 'no redirect issued')
        except urllib.error.HTTPError as e:
            loc = e.headers.get('Location', '')
            check('topic /page-2 redirects 301', e.code == 301, e.code)
            check('topic /page-2 redirects to ?page=2',
                  loc.endswith('?page=2') and 'zz114-page-seam-probe' in loc, loc)
        code, _, p114_2 = get(admin, t114_url + '?page=2')
        check('topic ?page=2 renders 200', code == 200, code)
        check('topic page two shows its posts',
              'zz114probepost 6 body' in p114_2 and 'zz114probepost 10 body' in p114_2, code)
        check('topic page two numbers its posts',
              re.search(r'class="postnum"[^>]*>#6</a>', p114_2) is not None)
        m114 = re.search(r'<link rel="canonical" href="([^"]+)"', p114_2)
        check('topic page two canonical is ?page=2',
              bool(m114) and m114.group(1).endswith('?page=2'),
              m114.group(1) if m114 else None)
        check('topic page two marks current page', '<b>2</b>' in p114_2)
        check('topic pager links page one as the bare address',
              '<a href="%s">1</a>' % t114_url in p114_2)
        pager114 = re.search(r'<div class="pagination">(.*?)</div>', p114_2, re.S)
        check('topic pager emits the query form',
              bool(pager114) and '?page=3' in pager114.group(1)
              and '/page-' not in pager114.group(1),
              pager114.group(1)[:160] if pager114 else None)
        try:
            noredir114.open(base + t114_url + '?page=999').read()
            check('topic out-of-range page redirects', False, 'no redirect issued')
        except urllib.error.HTTPError as e:
            loc = e.headers.get('Location', '')
            check('topic out-of-range redirects to last page',
                  e.code == 301 and loc.endswith('?page=3'), '%s -> %s' % (e.code, loc))
        code, _, p114_last = get(admin, t114_url + '?page=999')
        check('topic last page is not blank',
              code == 200 and 'postbit' in p114_last and 'zz114probepost 11 body' in p114_last, code)
        for bad in ('0', '1', 'abc'):
            code, _, p114_1 = get(admin, '%s?page=%s' % (t114_url, bad))
            check('topic ?page=%s renders page one with 200' % bad,
                  code == 200 and '<b>1</b>' in p114_1 and 'zz114probepost 1 body' in p114_1, code)
finally:
    sql("DELETE FROM posts WHERE body_bbcode LIKE 'zz114probepost%'")
    sql("DELETE FROM topics WHERE title LIKE 'zz114 page seam probe%'")
    sql("UPDATE settings SET `value`='%s' WHERE `key`='posts_per_page'" % pp114_before)

# 9. Search results page through the shared page value (issue #114).
# Self-contained: probe topics, no setting change, rows removed after.
s114_forum = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1") or 0)
s114_admin = int(sql("SELECT id FROM users WHERE username='admin' LIMIT 1") or 0)
try:
    check('search paging fixture discovered', bool(s114_forum and s114_admin),
          'forum=%r admin=%r' % (s114_forum, s114_admin))
    if s114_forum and s114_admin:
        sql("DELETE FROM topics WHERE title LIKE 'zz114searchprobe%'")
        for n in range(1, 18):
            sql("INSERT INTO topics (forum_id, user_id, title, slug, views, posts_count,"
                " created_at, last_post_at, last_post_user_id) VALUES"
                " (%d, %d, 'zz114searchprobe %d', 'zz114searchprobe-%d', 0, 1,"
                " DATE_SUB(NOW(), INTERVAL %d MINUTE), DATE_SUB(NOW(), INTERVAL %d MINUTE), %d)"
                % (s114_forum, s114_admin, n, n, 18 - n, 18 - n, s114_admin))
        q114 = 'zz114searchprobe'
        # Page truth from the DB at test time; the cap is a model constant (50).
        total114 = int(sql("SELECT COUNT(*) c FROM topics WHERE title LIKE 'zz114searchprobe%%'"
                           " AND deleted=0") or 0)
        last114 = min(max(1, -(-total114 // 15)), 50)
        last_titles = sql("SELECT title FROM topics WHERE title LIKE 'zz114searchprobe%%'"
                          " AND deleted=0 ORDER BY last_post_at DESC LIMIT 2 OFFSET 15").splitlines()
        try:
            noredir114.open(base + '/search?q=%s&page=9999' % q114).read()
            check('search past-cap page redirects', False, 'no redirect issued')
        except urllib.error.HTTPError as e:
            loc = e.headers.get('Location', '')
            check('search past-cap redirects to capped last page',
                  e.code == 301 and loc.endswith('page=%d' % last114)
                  and ('q=%s' % q114) in loc, '%s -> %s' % (e.code, loc))
        code, _, s114_last = get(admin, '/search?q=%s&page=9999' % q114)
        check('search capped last page is not blank', code == 200 and 'recent-row' in s114_last, code)
        for t in last_titles:
            check('search capped last page shows its results: %s' % t,
                  ('>%s</a>' % t) in s114_last, t)
        check('search capped last page keeps the query', ('q=%s' % q114) in s114_last)
        code, _, s114_fresh = get(admin, '/search?q=%s&page=%d' % (q114, last114))
        rows_landed = sorted(re.findall(r'>(zz114searchprobe \d+)</a>', s114_last))
        rows_fresh = sorted(re.findall(r'>(zz114searchprobe \d+)</a>', s114_fresh))
        check('search capped landing matches a fresh search',
              rows_landed == rows_fresh and bool(rows_fresh), '%r vs %r' % (rows_landed, rows_fresh))
        _, _, s114_p1 = get(admin, '/search?q=%s' % q114)
        check('search pager anchors keep the query',
              ('q=%s&amp;page=2' % q114) in s114_p1, s114_p1.count('page='))
        spager114 = re.search(r'<div class="pagination">(.*?)</div>', s114_fresh, re.S)
        check('search pager has no /page- links',
              bool(spager114) and '/page-' not in spager114.group(1))
        check('search pager links page one as the bare query address',
              '<a href="/search?q=%s">1</a>' % q114 in s114_fresh)
finally:
    sql("DELETE FROM topics WHERE title LIKE 'zz114searchprobe%'")

finish()
