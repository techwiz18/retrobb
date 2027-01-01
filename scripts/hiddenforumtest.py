#!/usr/bin/env python3
"""A forum the viewer may not view stays indistinguishable from a missing one
(#362, ADR 0003): destinations, breadcrumbs, old links and reactions."""
import time

from _harness import check, finish
from _webtest import csrf, get, login, no_redirect, post, request, session, sql

STAMP = str(int(time.time()))
PASS = 'password123'
MEMBER = 'hf_member_' + STAMP
MOD = 'hf_mod_' + STAMP
admin = session()
login(admin, 'admin', 'admin123')


def make_user(name, group=None):
    op = session()
    page = get(op, '/register')[2]
    post(op, '/register', {'csrf': csrf(page), 'username': name,
                           'email': name + '@example.test', 'password': PASS})
    sql("UPDATE users SET email_verified=1, user_group='%s' WHERE username='%s'"
        % (group or 'member', name))
    op = session()
    login(op, name, PASS)
    return op


def make_forum(name, parent=None):
    sql("INSERT INTO forums (category_id,parent_id,name,slug,description,sort) "
        "SELECT id,%s,'%s %s','%s-%s','',0 FROM categories ORDER BY id LIMIT 1"
        % (parent or 'NULL', name, STAMP, name, STAMP))
    return int(sql("SELECT id FROM forums WHERE slug='%s-%s'" % (name, STAMP)))


def deny(forum, group, view, reply, start):
    sql("INSERT INTO forum_permissions (forum_id,group_name,can_view,can_reply,can_start) "
        "VALUES (%d,'%s',%s,%s,%s)" % (forum, group, view, reply, start))


def make_topic(forum, title, author=None):
    author = author or admin
    page = get(author, '/new-topic/%d' % forum)[2]
    url, _ = post(author, '/new-topic/%d' % forum,
                  {'csrf': csrf(page), 'title': '%s %s' % (title, STAMP), 'body': title})
    return url[url.index('/topic/'):], int(sql("SELECT id FROM topics WHERE title='%s %s'"
                                               % (title, STAMP)))


member = make_user(MEMBER)
mod = make_user(MOD, 'mod')

parent = make_forum('hfparent')
child = make_forum('hfchild', parent)
hidden = make_forum('hfhidden')
plain = make_forum('hfplain')
deny(parent, 'member', 0, 'NULL', 'NULL')
deny(child, 'member', 1, 'NULL', 'NULL')

child_path, _ = make_topic(child, 'in child')
hidden_path, hidden_tid = make_topic(hidden, 'in hidden')
# A member's topic, so a moderator is otherwise free to move it.
plain_path, plain_tid = make_topic(plain, 'in plain', member)
hidden_pid = int(sql("SELECT MIN(id) FROM posts WHERE topic_id=%d" % hidden_tid))
# Reply and start allowed, view not: for members and for moderators.
deny(hidden, 'member', 0, 1, 1)
deny(hidden, 'mod', 0, 1, 1)

# --- hidden ancestor names -----------------------------------------------
for label, path in (('forum page', '/forum/hfchild-%s.f%d' % (STAMP, child)),
                    ('topic page', child_path),
                    ('new topic form', '/new-topic/%d' % child)):
    status, _, page = get(member, path)
    check('%s: child is visible' % label, status == 200 and 'hfchild ' + STAMP in page, status)
    check('%s: hidden parent is not named' % label, 'hfparent ' + STAMP not in page)

# --- hidden and missing answer the same ----------------------------------
quiet = no_redirect(member)
missing_status, _, missing = request(quiet, '/viewtopic.php?t=99999999')
hidden_status, _, shown = request(quiet, '/viewtopic.php?t=%d' % hidden_tid)
check('viewtopic.php: hidden and missing give the same status',
      missing_status == hidden_status == 404, (missing_status, hidden_status))
check('viewtopic.php: a visible topic still redirects',
      request(quiet, '/viewtopic.php?t=%d' % plain_tid)[0] == 301)
token = csrf(get(member, '/settings/profile')[2])
answers = [request(quiet, '/post/%d/react' % pid, {'csrf': token, 'reaction': 'like'})[0]
           for pid in (99999999, hidden_pid)]
check('react: hidden and missing give the same status', answers == [404, 404], answers)

# --- destinations the actor cannot view ----------------------------------
token = csrf(get(mod, '/settings/profile')[2])
actor = no_redirect(mod)


def plain_forum():
    return sql("SELECT forum_id FROM topics WHERE id=%d" % plain_tid)


status = request(actor, '/topic/%d/move' % plain_tid, {'csrf': token, 'forum_id': hidden})[0]
check('move into an unviewable forum is refused', status == 403 and plain_forum() == str(plain), status)
status = request(actor, '/mod/topics/bulk', {'csrf': token, 'action': 'move', 'forum_id': hidden,
                                             'topic_ids[]': [plain_tid]})[0]
check('bulk move into an unviewable forum is refused',
      status == 403 and plain_forum() == str(plain), status)
for target in (hidden_tid, 99999999):
    _, page = post(mod, '/topic/%d/merge' % plain_tid, {'csrf': token, 'target': str(target)})
    check('merge into %s says not found' % ('an unviewable forum' if target == hidden_tid else 'nothing'),
          'Topic not found.' in page)
check('and moves nothing', sql("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % hidden_tid) == '1')
page = get(mod, '/topic/%d/move' % plain_tid)[2]
check('the move picker does not list it', 'hfhidden ' + STAMP not in page)

finish()
