#!/usr/bin/env python3
"""UI defects from the 1.0.3 walkthrough (#347-#350), over real HTTP."""
import re
import time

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

finish()
