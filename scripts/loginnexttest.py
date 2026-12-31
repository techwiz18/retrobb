#!/usr/bin/env python3
"""A guest's post-action login redirect never leaks hidden-forum topic text (#295).

POST /post/{id}/delete and /post/{id}/react used to load the post/topic before
authentication and build the login `next` destination from the stored topic
slug. A guest could read a hidden forum's slug from the Location header and
tell an existing post id from a missing one. The guest redirect must be static
(no record data, same shape for missing ids), while authenticated reactions
stay in-place JSON and deletes still return to the topic.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE, session, get, post, csrf, login, request, sql

STAMP = str(int(time.time()))
NAME = 'loginnext ' + STAMP
TITLE = 'Secret Hidden Topic ' + STAMP
REPLY = 'login-next hidden reply ' + STAMP
forum_id = topic_id = post_id = reply_id = admin_id = 0


def num(query, default=0):
    out = sql(query)
    try:
        return int(out.split('\t')[0])
    except (ValueError, IndexError):
        return default


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post_noredirect(op, path, fields):
    """POST with the session's cookies but stop at the 302 so Location shows."""
    jar = next(h.cookiejar for h in op.handlers
               if isinstance(h, urllib.request.HTTPCookieProcessor))
    sub = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), _NoRedirect())
    data = urllib.parse.urlencode(fields, doseq=True).encode()
    try:
        r = sub.open(urllib.request.Request(BASE + path, data=data))
        return r.status, r.headers.get('Location', ''), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location', ''), e.read().decode()


def cleanup():
    if forum_id:
        if topic_id:
            sql("DELETE FROM post_reactions WHERE post_id IN "
                "(SELECT id FROM posts WHERE topic_id=%d)" % topic_id)
            sql("DELETE FROM notifications WHERE topic_id=%d" % topic_id)
            sql("DELETE FROM topic_reads WHERE topic_id=%d" % topic_id)
        ids = ','.join(str(x) for x in (post_id, reply_id) if x)
        if ids:
            sql("DELETE FROM modlog WHERE target_type='post' AND target_id IN (%s)" % ids)
            sql("DELETE FROM posts WHERE id IN (%s)" % ids)
        if topic_id:
            sql("DELETE FROM topics WHERE id=%d" % topic_id)
        sql("DELETE FROM forums WHERE id=%d" % forum_id)
    if admin_id:
        sql("UPDATE users u SET posts_count=(SELECT COUNT(*) FROM posts p "
            "JOIN topics t ON t.id=p.topic_id WHERE p.user_id=u.id "
            "AND p.deleted=0 AND t.deleted=0) WHERE u.id=%d" % admin_id)


try:
    admin = session()
    login(admin, 'admin', 'admin123')
    admin_id = num("SELECT id FROM users WHERE username='admin'")
    cat = num("SELECT MIN(id) FROM categories")
    sql("INSERT INTO forums (category_id, name, slug, description, sort) "
        "VALUES (%d, '%s', 'loginnext-%s', '', 99)" % (cat, NAME, STAMP))
    forum_id = num("SELECT id FROM forums WHERE name='%s'" % NAME)
    check('hidden-forum fixture created', forum_id > 0, forum_id)

    new_html = get(admin, '/new-topic/%d' % forum_id)[2]
    new_url, _ = post(admin, '/new-topic/%d' % forum_id,
                      {'csrf': csrf(new_html), 'title': TITLE, 'body': 'opening body ' + STAMP})
    m = re.search(r'\.t(\d+)', new_url)
    topic_id = int(m.group(1)) if m else 0
    slug = sql("SELECT slug FROM topics WHERE id=%d" % topic_id).strip() if topic_id else ''
    post_id = num("SELECT id FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % topic_id)
    topic_url = '/topic/%s.t%d' % (slug, topic_id)
    check('hidden-forum topic fixture created',
          topic_id > 0 and post_id > 0 and bool(slug), (new_url, slug))

    # A reply lets the authenticated delete check the non-opening-post return.
    topic_html = get(admin, topic_url)[2]
    post(admin, '/topic/x.t%d/reply' % topic_id,
         {'csrf': csrf(topic_html), 'body': REPLY})
    reply_id = num("SELECT id FROM posts WHERE topic_id=%d AND body_bbcode='%s'"
                   % (topic_id, REPLY))
    check('hidden-forum reply fixture created', reply_id > 0, reply_id)

    sql("INSERT INTO forum_permissions (forum_id, group_name, can_view) VALUES "
        "(%d, 'guest', 0), (%d, 'member', 0) "
        "ON DUPLICATE KEY UPDATE can_view=VALUES(can_view)" % (forum_id, forum_id))
    check('fixture forum is hidden from guests', get(session(), topic_url)[0] == 404)

    # --- guest redirects carry no hidden-forum text and no id oracle -------
    guest = session(follow=False)
    missing_id = num("SELECT MAX(id) FROM posts") + 100000
    cases = [
        ('post delete', '/post/%d/delete', {}),
        ('reaction toggle', '/post/%d/react', {'reaction': 'like'}),
    ]
    for label, template, fields in cases:
        st_e, hd_e, _ = request(guest, template % post_id, fields)
        st_m, hd_m, _ = request(guest, template % missing_id, fields)
        loc_e = hd_e.get('Location', '')
        loc_m = hd_m.get('Location', '')
        check('%s: guest sent to login' % label,
              st_e == 302 and st_m == 302
              and loc_e.startswith('/login?next=') and loc_m.startswith('/login?next='),
              (st_e, loc_e, st_m, loc_m))
        check('%s: guest redirect leaks no hidden slug or title' % label,
              slug not in urllib.parse.unquote(loc_e)
              and TITLE not in urllib.parse.unquote(loc_e), loc_e)

        def shape(loc, pid):
            return urllib.parse.unquote(loc).replace(str(pid), '{id}')

        check('%s: existing and missing ids give the same redirect shape' % label,
              shape(loc_e, post_id) == shape(loc_m, missing_id), (loc_e, loc_m))

    # --- authenticated behaviour stays unchanged ---------------------------
    st, _, body = post_noredirect(admin, '/post/%d/react' % post_id,
                                  {'csrf': 'stale-token', 'reaction': 'like'})
    check('authenticated reaction: stale token refusal keeps topic destination',
          st == 200 and 'Session expired' in body and slug in body, (st, slug in body))
    check('authenticated reaction: stale token stores nothing',
          num("SELECT COUNT(*) FROM post_reactions WHERE post_id=%d" % post_id) == 0)

    token = csrf(get(admin, topic_url)[2])
    st, hd, body = request(admin, '/post/%d/react' % post_id,
                           {'csrf': token, 'reaction': 'like', 'inplace': '1'})
    try:
        parsed = json.loads(body)
    except ValueError:
        parsed = None
    check('authenticated reaction: in-place response is JSON counts',
          st == 200 and 'application/json' in (hd.get('Content-Type') or '')
          and isinstance(parsed, dict) and parsed.get('counts', {}).get('like') == 1,
          (st, hd.get('Content-Type'), body[:120]))
    check('authenticated reaction: row stored',
          num("SELECT COUNT(*) FROM post_reactions WHERE post_id=%d" % post_id) == 1)

    st, _, body = post_noredirect(admin, '/post/%d/delete' % reply_id,
                                  {'csrf': 'stale-token'})
    check('authenticated delete: stale token refusal keeps topic destination',
          st == 200 and 'Session expired' in body and slug in body, (st, slug in body))
    check('authenticated delete: stale token leaves the reply visible',
          sql("SELECT deleted FROM posts WHERE id=%d" % reply_id) == '0')

    st, loc, _ = post_noredirect(admin, '/post/%d/delete' % reply_id, {'csrf': token})
    check('authenticated delete: returns to the topic #reply',
          st == 302 and loc == topic_url + '#reply', (st, loc))
    check('authenticated delete: reply hidden',
          sql("SELECT deleted FROM posts WHERE id=%d" % reply_id) == '1')
finally:
    cleanup()

finish()
