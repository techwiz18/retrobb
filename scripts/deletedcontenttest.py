#!/usr/bin/env python3
"""Soft-deleted posts and topics stay out of reach of members (#363)."""
import time

from _harness import check, finish
from _webtest import csrf, get, login, no_redirect, post, request, session, sql

STAMP = str(int(time.time()))
PASS = 'password123'
MEMBER = 'dc_member_' + STAMP
admin = session()
login(admin, 'admin', 'admin123')
member = session()
page = get(member, '/register')[2]
post(member, '/register', {'csrf': csrf(page), 'username': MEMBER,
                           'email': MEMBER + '@example.test', 'password': PASS})
sql("UPDATE users SET email_verified=1 WHERE username='%s'" % MEMBER)
member = session()
login(member, MEMBER, PASS)
actor = no_redirect(member)
fid = int(sql('SELECT id FROM forums ORDER BY id LIMIT 1'))
flood = sql("SELECT `value` FROM settings WHERE `key`='flood_seconds'")
sql("INSERT INTO settings (`key`,`value`) VALUES ('flood_seconds','0') "
    "ON DUPLICATE KEY UPDATE `value`='0'")


def make_topic(author, title):
    form = get(author, '/new-topic/%d' % fid)[2]
    url, _ = post(author, '/new-topic/%d' % fid,
                  {'csrf': csrf(form), 'title': '%s %s' % (title, STAMP), 'body': title})
    tid = int(sql("SELECT id FROM topics WHERE title='%s %s'" % (title, STAMP)))
    return url[url.index('/topic/'):], tid


def reply(who, path, body):
    form = get(who, path)[2]
    post(who, path + '/reply', {'csrf': csrf(form), 'body': body})
    return int(sql("SELECT id FROM posts WHERE body_bbcode='%s'" % body))


try:
    live_path, live = make_topic(member, 'dc live')
    gone_path, gone = make_topic(member, 'dc gone')
    gone_post = reply(member, live_path, 'dc deleted reply ' + STAMP)
    in_gone = reply(member, gone_path, 'dc reply in gone ' + STAMP)
    theirs = reply(admin, live_path, 'dc admin reply ' + STAMP)
    # Alerts for the member about the topic that is about to be deleted.
    reply(admin, gone_path, 'dc admin in gone ' + STAMP)
    sql('UPDATE posts SET deleted=1 WHERE id IN (%d,%d)' % (gone_post, theirs))
    sql('UPDATE topics SET deleted=1 WHERE id=%d' % gone)

    token = csrf(get(member, '/settings/profile')[2])
    for label, pid in (('deleted post', gone_post), ('post in a deleted topic', in_gone)):
        status = request(actor, '/post/%d/edit' % pid)[0]
        check('%s: edit form is not found' % label, status == 404, status)
        status = request(actor, '/post/%d/edit' % pid,
                         {'csrf': token, 'body': 'rewritten', 'title': 'renamed'})[0]
        check('%s: edit is refused' % label,
              status == 404 and sql("SELECT COUNT(*) FROM posts WHERE id=%d AND body_bbcode='rewritten'" % pid)
              == '0', status)
        status = request(actor, '/post/%d/react' % pid, {'csrf': token, 'reaction': 'like'})[0]
        check('%s: reaction is refused' % label,
              status == 404 and sql('SELECT COUNT(*) FROM post_reactions WHERE post_id=%d' % pid) == '0', status)
    status = request(actor, '/post/%d/report' % theirs)[0]
    check('deleted post: report form is not found', status == 404, status)
    status = request(actor, '/post/%d/report' % theirs, {'csrf': token, 'reason': 'spam spam'})[0]
    check('deleted post: report is refused',
          status == 404 and sql('SELECT COUNT(*) FROM reports WHERE post_id=%d' % theirs) == '0', status)

    status, headers, _ = request(actor, '/topic/x.t%d/reply' % gone, {'csrf': token, 'body': 'late'})
    check('replying to a deleted topic answers as missing, naming nothing',
          status == 404 and 'dc-gone' not in headers.get('Location', ''), status)

    page = get(member, '/alerts')[2]
    check('alerts do not name a deleted topic to its member',
          'a deleted topic' in page and 'dc gone ' + STAMP not in page)
    check('staff may still edit a deleted post',
          get(admin, '/post/%d/edit' % gone_post)[0] == 200)

    # --- merging a hidden topic must not un-hide its posts -----------------
    token = csrf(get(admin, '/settings/profile')[2])
    post(admin, '/topic/%d/merge' % gone, {'csrf': token, 'target': str(live)})
    check('a hidden topic is not merged into a visible one',
          sql('SELECT topic_id FROM posts WHERE id=%d' % in_gone) == str(gone))
    post(admin, '/topic/%d/split' % gone,
         {'csrf': token, 'post_ids[]': [in_gone], 'title': 'dc split ' + STAMP})
    check('a hidden topic is not split into a visible one',
          sql('SELECT topic_id FROM posts WHERE id=%d' % in_gone) == str(gone))
finally:
    if flood:
        sql("UPDATE settings SET `value`='%s' WHERE `key`='flood_seconds'" % flood)
    else:
        sql("DELETE FROM settings WHERE `key`='flood_seconds'")

finish()
