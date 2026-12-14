"""Soft deletions (issue #65): hiding, restoring and purging posts and topics.

A delete hides the row instead of removing it. Hidden content disappears from
listings, topic pages, search and every stored counter; staff can still see it,
restore it, or purge it for good. This suite drives those paths over HTTP and
asserts the stored DB truth, so counts are checked where they live rather than
against rendered page text. Self-contained: every fixture is created here and
purged or hard-deleted at the end, and the flood setting it relaxes is put back.
"""
import os, re, sys, time, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import session, get, post, csrf, login, sql

FORUM = 3                      # Test Zone, seeded
FORUM_PATH = '/forum/test-zone.f3'
MEMBER_ID, MOD_ID, ADMIN_ID = 3, 2, 1
STAMP = str(int(time.time()))
TOKEN = 'deltok' + STAMP

admin, mod, member, guest = session(), session(), session(), session()


def num(query, default=-1):
    out = sql(query)
    try:
        return int(out.split('\t')[0])
    except (ValueError, IndexError):
        return default


def row(query):
    return sql(query).split('\t')


def post_flags(pid):
    """(deleted, deleted_by, has_timestamp)"""
    r = row("SELECT deleted, IFNULL(deleted_by,0), deleted_at IS NOT NULL FROM posts WHERE id=%d" % pid)
    return (int(r[0]), int(r[1]), r[2] == '1') if len(r) == 3 else (-1, -1, False)


def topic_flags(tid):
    r = row("SELECT deleted, IFNULL(deleted_by,0), deleted_at IS NOT NULL FROM topics WHERE id=%d" % tid)
    return (int(r[0]), int(r[1]), r[2] == '1') if len(r) == 3 else (-1, -1, False)


def forum_counts():
    return (num("SELECT posts_count FROM forums WHERE id=%d" % FORUM),
            num("SELECT topics_count FROM forums WHERE id=%d" % FORUM))


def user_posts(uid):
    return num("SELECT posts_count FROM users WHERE id=%d" % uid)


def topic_posts(tid):
    return num("SELECT posts_count FROM topics WHERE id=%d" % tid)


def counts(tid):
    """Every counter one hide, restore or purge may move."""
    return (user_posts(MEMBER_ID),) + forum_counts() + (topic_posts(tid),)


def token(sess, path):
    return csrf(get(sess, path)[2])


def new_topic(sess, title, body):
    html = get(sess, '/new-topic/%d' % FORUM)[2]
    url, _ = post(sess, '/new-topic/%d' % FORUM, {'csrf': csrf(html), 'title': title, 'body': body})
    m = re.search(r'\.t(\d+)', url)
    return int(m.group(1)) if m else 0


def reply(sess, tid, body):
    html = get(sess, '/topic/x.t%d' % tid)[2]
    post(sess, '/topic/x.t%d/reply' % tid, {'csrf': csrf(html), 'body': body})
    return num("SELECT id FROM posts WHERE topic_id=%d AND body_bbcode='%s'" % (tid, body))


def act(sess, path, tid):
    """POST a moderation action with a token scraped from the topic page."""
    return post(sess, path, {'csrf': token(sess, '/topic/x.t%d' % tid)})


def forbidden(sess, path, tid):
    try:
        act(sess, path, tid)
        return False
    except urllib.error.HTTPError as e:
        return e.code == 403


def found(sess, q):
    return get(sess, '/search?q=' + q)[2]


def cleanup():
    """Purge leftovers by their title key and put the counters the raw deletes
    bypass back where the board reads them."""
    for hidden_tid in [int(x) for x in sql("SELECT id FROM topics WHERE title LIKE 'deltest %%'").splitlines() if x]:
        try:
            act(admin, '/topic/%d/purge' % hidden_tid, hidden_tid)
        except urllib.error.HTTPError:
            pass
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.title LIKE 'deltest %%'")
    sql("DELETE FROM topics WHERE title LIKE 'deltest %%'")
    sql("UPDATE forums f SET last_topic_id = (SELECT t.id FROM (SELECT id, forum_id, deleted, "
        "last_post_at FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0 "
        "ORDER BY t.last_post_at DESC, t.id DESC LIMIT 1) WHERE f.id=%d" % FORUM)
    sql("UPDATE forums f SET posts_count = (SELECT COUNT(*) FROM (SELECT p.id, p.deleted, t.forum_id, "
        "t.deleted AS tdel FROM posts p JOIN topics t ON t.id=p.topic_id) v "
        "WHERE v.forum_id=f.id AND v.deleted=0 AND v.tdel=0) WHERE f.id=%d" % FORUM)
    sql("UPDATE forums f SET topics_count = (SELECT COUNT(*) FROM (SELECT id, forum_id, deleted "
        "FROM topics) t WHERE t.forum_id=f.id AND t.deleted=0) WHERE f.id=%d" % FORUM)
    sql("UPDATE users u SET posts_count = (SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id "
        "WHERE p.user_id=u.id AND p.deleted=0 AND t.deleted=0) WHERE u.id IN (%d,%d,%d)"
        % (MEMBER_ID, MOD_ID, ADMIN_ID))


def run():
    login(admin, 'admin', 'admin123')
    login(mod, 'PixelMod', 'password123')
    login(member, 'dialup_dan', 'password123')

    tid = new_topic(member, 'deltest topic ' + STAMP, 'opening body ' + STAMP)
    check('fixture topic created', tid > 0, tid)
    hidden_pid = reply(member, tid, 'deltest hidden body ' + TOKEN)
    kept_pid = reply(mod, tid, 'deltest kept body ' + STAMP)
    check('fixture replies created', hidden_pid > 0 and kept_pid > 0, (hidden_pid, kept_pid))

    check('search finds the topic while visible', 'deltest topic ' + STAMP in found(guest, TOKEN))
    check('forum icons present', 'topic-icon' in get(member, FORUM_PATH)[2])
    check('xsl served', 'xsl:stylesheet' in get(member, '/sitemap.xsl')[2])

    baseline = counts(tid)
    check('fixture has three posts', topic_posts(tid) == 3, topic_posts(tid))

    # --- a member hides their own reply -----------------------------------
    act(member, '/post/%d/delete' % hidden_pid, tid)
    flags = post_flags(hidden_pid)
    check('post delete hides the row', flags[0] == 1, flags)
    check('post delete records the actor and time', flags[1] == MEMBER_ID and flags[2], flags)
    check('hidden post refunds the author count', user_posts(MEMBER_ID) == baseline[0] - 1, counts(tid))
    check('hidden post refunds the forum post count', forum_counts()[0] == baseline[1] - 1, forum_counts())
    check('hidden post leaves the topic visible', topic_flags(tid)[0] == 0, topic_flags(tid))
    check('hidden post leaves the topic count', topic_posts(tid) == baseline[3] - 1, topic_posts(tid))
    check('author no longer sees the hidden post',
          ('id="p%d"' % hidden_pid) not in get(member, '/topic/x.t%d' % tid)[2])
    check('guest does not see the hidden post',
          ('id="p%d"' % hidden_pid) not in get(guest, '/topic/x.t%d' % tid)[2])
    check('staff sees the hidden post in place',
          ('id="p%d"' % hidden_pid) in get(mod, '/topic/x.t%d' % tid)[2])
    check('staff sees a restore control for it',
          ('/post/%d/restore' % hidden_pid) in get(mod, '/topic/x.t%d' % tid)[2])
    check('search no longer finds the hidden post', 'deltest topic ' + STAMP not in found(guest, TOKEN))
    check('modlog records the hide',
          num("SELECT COUNT(*) FROM modlog WHERE action='delete' AND target_type='post' "
              "AND target_id=%d AND actor_id=%d" % (hidden_pid, MEMBER_ID)) == 1)

    # --- staff restore it ---------------------------------------------------
    act(mod, '/post/%d/restore' % hidden_pid, tid)
    flags = post_flags(hidden_pid)
    check('restore clears the post flags', flags == (0, 0, False), flags)
    check('restore puts every counter back exactly once', counts(tid) == baseline, (counts(tid), baseline))
    check('restored post is visible again',
          ('id="p%d"' % hidden_pid) in get(member, '/topic/x.t%d' % tid)[2])
    check('search finds the restored post again', 'deltest topic ' + STAMP in found(guest, TOKEN))
    check('modlog records the restore',
          num("SELECT COUNT(*) FROM modlog WHERE action='restore' AND target_type='post' "
              "AND target_id=%d AND actor_id=%d" % (hidden_pid, MOD_ID)) == 1)

    # --- a moderator hides the whole topic ---------------------------------
    visible = counts(tid)
    act(mod, '/topic/%d/delete' % tid, tid)
    flags = topic_flags(tid)
    check('topic delete hides the row', flags[0] == 1, flags)
    check('topic delete records the actor and time', flags[1] == MOD_ID and flags[2], flags)
    check('hidden topic refunds the forum topic count', forum_counts()[1] == visible[2] - 1, forum_counts())
    check('hidden topic refunds the forum post count', forum_counts()[0] == visible[1] - 3, forum_counts())
    check('hidden topic refunds every author count', user_posts(MEMBER_ID) == visible[0] - 2, counts(tid))
    check('member gets a 404 for the hidden topic', get(member, '/topic/x.t%d' % tid)[0] == 404)
    check('guest gets a 404 for the hidden topic', get(guest, '/topic/x.t%d' % tid)[0] == 404)
    check('forum listing drops the hidden topic',
          'deltest topic ' + STAMP not in get(guest, FORUM_PATH)[2])
    check('search drops the hidden topic', 'deltest topic ' + STAMP not in found(guest, TOKEN))
    staff_html = get(admin, '/topic/x.t%d' % tid)[2]
    check('staff can still open the hidden topic', 'deltest topic ' + STAMP in staff_html)
    check('staff sees a restore control for the topic', ('/topic/%d/restore' % tid) in staff_html)
    check('staff sees a purge control for the topic', ('/topic/%d/purge' % tid) in staff_html)
    check('forum last-post cell does not point at the hidden topic',
          num("SELECT IFNULL(last_topic_id,0) FROM forums WHERE id=%d" % FORUM) != tid)
    check('modlog records the topic hide',
          num("SELECT COUNT(*) FROM modlog WHERE action='delete' AND target_type='topic' "
              "AND target_id=%d AND actor_id=%d" % (tid, MOD_ID)) == 1)

    # --- restore the topic, then hide and purge it -------------------------
    act(admin, '/topic/%d/restore' % tid, tid)
    check('topic restore clears the flags', topic_flags(tid) == (0, 0, False), topic_flags(tid))
    check('topic restore puts every counter back exactly once', counts(tid) == visible, (counts(tid), visible))
    check('restored topic renders for members',
          'deltest topic ' + STAMP in get(member, '/topic/x.t%d' % tid)[2])
    check('restored topic is back in the listing',
          'deltest topic ' + STAMP in get(guest, FORUM_PATH)[2])
    check('modlog records the topic restore',
          num("SELECT COUNT(*) FROM modlog WHERE action='restore' AND target_type='topic' "
              "AND target_id=%d AND actor_id=%d" % (tid, ADMIN_ID)) == 1)

    act(mod, '/topic/%d/delete' % tid, tid)
    hidden = counts(tid)
    act(admin, '/topic/%d/purge' % tid, tid)
    check('purge removes the topic row', num("SELECT COUNT(*) FROM topics WHERE id=%d" % tid) == 0)
    check('purge removes its posts', num("SELECT COUNT(*) FROM posts WHERE topic_id=%d" % tid) == 0)
    check('purge does not refund the counters twice',
          (user_posts(MEMBER_ID),) + forum_counts() == (hidden[0], hidden[1], hidden[2]),
          ((user_posts(MEMBER_ID),) + forum_counts(), hidden))
    check('modlog records the purge',
          num("SELECT COUNT(*) FROM modlog WHERE action='purge' AND target_type='topic' "
              "AND target_id=%d AND actor_id=%d" % (tid, ADMIN_ID)) == 1)

    # --- purging a hidden post keeps its topic alive -----------------------
    ftid = new_topic(member, 'deltest purge-post ' + STAMP, 'opening ' + STAMP)
    fpid = reply(member, ftid, 'deltest purge me ' + STAMP)
    before = counts(ftid)
    act(member, '/post/%d/delete' % fpid, ftid)
    hidden = counts(ftid)
    check('post hide refunds before a purge',
          hidden[0] == before[0] - 1 and hidden[3] == before[3] - 1, (hidden, before))
    check('member cannot purge hidden content', forbidden(member, '/post/%d/purge' % fpid, ftid))
    check('member cannot restore hidden content', forbidden(member, '/post/%d/restore' % fpid, ftid))
    act(admin, '/post/%d/purge' % fpid, ftid)
    check('post purge removes the row', num("SELECT COUNT(*) FROM posts WHERE id=%d" % fpid) == 0)
    check('post purge leaves the topic visible', topic_flags(ftid)[0] == 0, topic_flags(ftid))
    check('post purge does not refund twice', counts(ftid) == hidden, (counts(ftid), hidden))
    check('modlog records the post purge',
          num("SELECT COUNT(*) FROM modlog WHERE action='purge' AND target_type='post' "
              "AND target_id=%d AND actor_id=%d" % (fpid, ADMIN_ID)) == 1)

    # --- deleting the opening post hides the whole topic -------------------
    # A member may delete the opening post only while it is the topic's only post.
    opening = num("SELECT MIN(id) FROM posts WHERE topic_id=%d" % ftid)
    act(member, '/post/%d/delete' % opening, ftid)
    check('deleting the opening post hides the topic', topic_flags(ftid)[0] == 1, topic_flags(ftid))
    check('hiding via the opening post still refunds the author',
          user_posts(MEMBER_ID) == hidden[0] - 1, user_posts(MEMBER_ID))

    # A moderator deleting the opening post of a multi-post topic hides it too.
    gtid = new_topic(member, 'deltest opening ' + STAMP, 'opening ' + STAMP)
    reply(member, gtid, 'deltest follow-up ' + STAMP)
    act(mod, '/post/%d/delete' % num("SELECT MIN(id) FROM posts WHERE topic_id=%d" % gtid), gtid)
    check('moderator deleting the opening post hides the topic',
          topic_flags(gtid)[0] == 1, topic_flags(gtid))
    check('the topic page is gone for members', get(member, '/topic/x.t%d' % gtid)[0] == 404)
    check('staff can purge the topic it hid',
          ('/topic/%d/purge' % gtid) in get(admin, '/topic/x.t%d' % gtid)[2])

    # --- a locked topic refuses member deletes: buttons and endpoint (#162) -
    ltid = new_topic(member, 'deltest locked ' + STAMP, 'opening ' + STAMP)
    lpid = reply(member, ltid, 'deltest locked reply ' + STAMP)
    sql("UPDATE topics SET locked=1 WHERE id=%d" % ltid)
    page = get(member, '/topic/x.t%d' % ltid)[2]
    check('locked topic shows no delete button to its author',
          ('/post/%d/delete' % lpid) not in page)
    try:
        post(member, '/post/%d/delete' % lpid, {'csrf': csrf(get(member, '/')[2])})
        refused = False
    except urllib.error.HTTPError as e:
        refused = e.code in (403, 419)
    check('locked topic: member delete endpoint refuses', refused or post_flags(lpid)[0] == 0)
    check('locked topic: the post is still visible', post_flags(lpid)[0] == 0, post_flags(lpid))
    sql("UPDATE topics SET locked=0 WHERE id=%d" % ltid)
    check('unlocked again shows the delete button',
          ('/post/%d/delete' % lpid) in get(member, '/topic/x.t%d' % ltid)[2])


try:
    note('deltest stamp %s' % STAMP)
    flood = sql("SELECT `value` FROM settings WHERE `key`='flood_seconds'")
    sql("UPDATE settings SET `value`='0' WHERE `key`='flood_seconds'")
    run()
finally:
    cleanup()
    if flood not in ('', 'NULL'):
        sql("UPDATE settings SET `value`='%s' WHERE `key`='flood_seconds'" % flood)
finish()
