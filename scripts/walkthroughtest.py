#!/usr/bin/env python3
"""UI defects from the 1.0.3 walkthrough (#347-#350), over real HTTP."""
import re
import time
from html import unescape

from _harness import check, finish
from _webtest import csrf, get, login, post, session, sql

STAMP = str(int(time.time()))
admin = session()
login(admin, 'admin', 'admin123')
fid = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1"))
form = get(admin, '/new-topic/%d' % fid)[2]
topic_url, _ = post(admin, '/new-topic/%d' % fid, {
    'csrf': csrf(form), 'title': 'walkthrough ' + STAMP, 'body': 'first post ' + STAMP})
tid = int(sql("SELECT id FROM topics WHERE title='walkthrough %s'" % STAMP))
pid = int(sql("SELECT MIN(id) FROM posts WHERE topic_id=%d" % tid))


def named(page, tag, name):
    """True when the control has an accessible name: aria-label or a <label>."""
    m = re.search(r'<%s\b[^>]*\sname="%s"[^>]*>' % (tag, name), page)
    if m is None:
        return False
    if re.search(r'\saria-label="[^"]+"', m[0]):
        return True
    before = page[:m.start()]
    return before.rfind('<label') > before.rfind('</label>')


# --- #350 accessible names ----------------------------------------------
page = get(admin, topic_url[topic_url.index('/topic/'):])[2]
check('#350 reply box is named', named(page, 'textarea', 'body'))
page = get(admin, '/post/%d/edit' % pid)[2]
check('#350 edit box is named', named(page, 'textarea', 'body'))
page = get(admin, '/settings/profile')[2]
check('#350 avatar file input is named', named(page, 'input', 'avatar'))
check('#350 avatar URL input is named', named(page, 'input', 'avatar_url'))

# --- #349 a count of one is singular -------------------------------------
def text(path):
    """Visible text of a page, tags dropped and whitespace collapsed."""
    html = get(admin, path)[2]
    return ' '.join(re.sub(r'<[^>]+>', ' ', html.replace('<br>', ' ')).split())


cat = int(sql("SELECT category_id FROM forums WHERE id=%d" % fid))
sql("INSERT INTO forums (category_id,name,slug,description,sort) "
    "VALUES (%d,'solo %s','solo-%s','',0)" % (cat, STAMP, STAMP))
solo = int(sql("SELECT id FROM forums WHERE slug='solo-%s'" % STAMP))
saved = sql("SELECT posts_count FROM users WHERE username='admin'")
try:
    form = get(admin, '/new-topic/%d' % solo)[2]
    url, _ = post(admin, '/new-topic/%d' % solo, {
        'csrf': csrf(form), 'title': 'solo topic ' + STAMP, 'body': 'onlyword' + STAMP})
    one = int(sql("SELECT id FROM topics WHERE forum_id=%d" % solo))
    sql("UPDATE topics SET views=1 WHERE id=%d" % one)
    sql("UPDATE users SET posts_count=1 WHERE username='admin'")
    shown = text(url[url.index('/topic/'):])
    check('#349 topic header: 1 view', re.search(r'\b1 view\b', shown), re.findall(r'by admin.{0,40}', shown))
    check('#349 postbit: 1 post', re.search(r'\b1 post Joined', shown))
    shown = text('/forum/solo-%s.f%d' % (STAMP, solo))
    check('#349 forum page: 1 topic', re.search(r'\b1 topic ·', shown), re.findall(r'.{30}page 1.{20}', shown) or shown[200:500])
    check('#349 board index row', 'solo %s 1 post 1 topic' % STAMP in text('/'))
    check('#349 search result', re.search(r'\b1 post\b', text('/search?q=onlyword' + STAMP)))
    check('#349 members list', re.search(r'\b1 post\b', text('/members')))
    shown = text('/admin/structure')
    check('#349 admin structure', '1 topic / 1 post' in shown and '1 topics' not in shown)
finally:
    sql("UPDATE users SET posts_count=%d WHERE username='admin'" % int(saved))

# --- #347 quoting uses the post's source ---------------------------------
source = ('[quote=someone][quote=other]deeper[/quote]inner words %s[/quote]\n[b]bold[/b] [code]x = 1[/code]\n'
          '[list][*]one[/list] [url=https://example.com]link[/url] "<q>"' % STAMP)
view = get(admin, topic_url[topic_url.index('/topic/'):])[2]
post(admin, topic_url[topic_url.index('/topic/'):] + '/reply', {'csrf': csrf(view), 'body': source})
view = get(admin, topic_url[topic_url.index('/topic/'):])[2]
quotes = [unescape(q) for q in re.findall(r'data-quote="([^"]*)"', view)]
quoted = next((q for q in quotes if '[b]bold' in q), '')
check('#347 quote source keeps bold, code, lists and links',
      all(x in quoted for x in ('[b]bold[/b]', '[code]x = 1[/code]', '[list][*]one[/list]',
                                '[url=https://example.com]link[/url]', '"<q>"')), quoted)
check('#347 nested quote is collapsed', quoted.startswith('[\u2026]') and 'inner words' not in quoted and '[/quote]' not in quoted, quoted)
check('#347 guests get no source', 'data-quote' not in get(session(), topic_url[topic_url.index('/topic/'):])[2])

finish()
