"""A deleted topic never counts as unread (issue #246).

Topic delete is a soft delete. The unread queries must skip a hidden topic,
or a member who never read it stays "new" forever: the topic page is closed to
them, so nothing can ever mark it read. Restoring the topic brings it back as
unread if the member still has unseen posts.

Asserts the board's own rendering for a member: the home page's forum icon for
a throwaway forum made here, so no other suite's topics can light it.
Self-contained; the forum and its rows are removed at the end.
"""
import os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql

NAME_C = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
NAME = 'unreadtest ' + STAMP
admin, member = session(), session()


def forum_id():
    return int(sql("SELECT id FROM forums WHERE name='%s'" % NAME) or 0)


def icon_title(fid):
    """The 'New posts' / 'No new posts' title on this forum's home-page row."""
    html = get(member, '/')[2]
    m = re.search(r'forum-icon" title="([^"]+)"[^>]*>.{0,400}?/forum/[^"]*\.f%d"' % fid, html, re.S)
    return m.group(1) if m else None


def unread_map(uid, tid):
    """TopicRead::unreadMap through the board's own code: is the topic listed?"""
    code = ('require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app"); '
            'echo json_encode(array_keys(\\RetroBB\\Models\\TopicRead::unreadMap(%d, [%d])));' % (uid, tid))
    r = subprocess.run(['docker', 'exec', NAME_C, 'php', '-r', code], capture_output=True, text=True)
    return r.stdout.strip() or r.stderr.strip()


def cleanup():
    fid = forum_id()
    if fid:
        sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.forum_id=%d" % fid)
        sql("DELETE r FROM topic_reads r JOIN topics t ON t.id=r.topic_id WHERE t.forum_id=%d" % fid)
        sql("DELETE FROM topics WHERE forum_id=%d" % fid)
        sql("DELETE FROM forums WHERE id=%d" % fid)


def run():
    login(admin, 'admin', 'admin123')
    login(member, 'dialup_dan', 'password123')
    cat = sql("SELECT MIN(id) FROM categories")
    sql("INSERT INTO forums (category_id, name, slug, description, sort) VALUES (%s,'%s','unreadtest-%s','',99)"
        % (cat, NAME, STAMP))
    fid = forum_id()
    check('fixture forum created', fid > 0, fid)

    html = get(admin, '/new-topic/%d' % fid)[2]
    url, _ = post(admin, '/new-topic/%d' % fid, {'csrf': csrf(html), 'title': 'unreadtest topic ' + STAMP,
                                                  'body': 'never read by the member ' + STAMP})
    m = re.search(r'\.t(\d+)', url)
    tid = int(m.group(1)) if m else 0
    check('fixture topic created', tid > 0, url)

    uid = int(sql("SELECT id FROM users WHERE username='dialup_dan'"))
    check('unreadMap lists the unread topic', unread_map(uid, tid) == '[%d]' % tid, unread_map(uid, tid))
    check('an unread topic marks its forum new', icon_title(fid) == 'New posts', icon_title(fid))

    def staff(action):
        post(admin, '/topic/%d/%s' % (tid, action), {'csrf': csrf(get(admin, '/topic/x.t%d' % tid)[2])})

    staff('delete')
    check('the topic is soft-deleted', sql('SELECT deleted FROM topics WHERE id=%d' % tid) == '1')
    check('a deleted topic does not mark its forum new', icon_title(fid) == 'No new posts', icon_title(fid))

    check('unreadMap omits a deleted topic', unread_map(uid, tid) == '[]', unread_map(uid, tid))

    staff('restore')
    check('a restored topic with unseen posts marks its forum new again',
          icon_title(fid) == 'New posts', icon_title(fid))
    check('unreadMap lists a restored topic again', unread_map(uid, tid) == '[%d]' % tid, unread_map(uid, tid))


try:
    run()
finally:
    cleanup()
finish()
