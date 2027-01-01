"""Board statistics respect forum visibility (issue #302).

Board::stats() is asserted against database truth: a forum the viewer may not
see must not add its posts or topics to the scoped totals, while the explicit
board-wide call and a viewer who may see the forum must count them. The home
page and AdminCP dashboard wiring is checked by a static seam guard naming the
two call tokens; rendered count text is not asserted because other writers
would race it (AGENTS.md test discipline).
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import sql, ROOT

NAME = os.environ.get('RETROBB_TEST_NAME', 'retrobb-test')
STAMP = str(int(time.time()))
TAG = 'bst' + STAMP


def php(code):
    """Run PHP inside the test board's container, booted like the CLI."""
    r = subprocess.run(
        ['docker', 'exec', NAME, 'php', '-r',
         'require "/app/core/Bootstrap.php"; \\RetroBB\\Core\\Bootstrap::cli("/app"); ' + code],
        capture_output=True, text=True)
    return r.stdout.strip(), r.stderr.strip()


def num(query):
    try:
        return int(sql(query).split('\n')[0].split('\t')[0] or 0)
    except (ValueError, IndexError):
        return -1


def stats(viewer='null', all_forums=False):
    out, err = php('echo json_encode(\\RetroBB\\Models\\Board::stats(%s%s));' % (
        viewer, ', true' if all_forums else ''))
    try:
        return json.loads(out.split('\n')[-1])
    except ValueError:
        return {'posts': -1, 'topics': -1, 'error': (out + err)[-300:]}


def counts(s):
    return (s.get('topics'), s.get('posts'))


# Static seam guard: the rendered counts are not asserted (they race other
# writers); these tokens name the two call sites that choose the scope.
home_src = open(os.path.join(ROOT, 'controllers', 'HomeController.php'), encoding='utf-8').read()
dash_src = open(os.path.join(ROOT, 'controllers', 'Admin', 'MaintenanceAdminController.php'),
                encoding='utf-8').read()
check('the public home page asks for viewer-scoped stats',
      'Board::stats($me)' in home_src)
check('the AdminCP dashboard asks for board-wide stats',
      'Board::stats(null, true)' in dash_src)

admin_id = num("SELECT id FROM users WHERE username='admin'")
admin_viewer = '\\RetroBB\\Models\\User::find(%d)' % admin_id
check('admin fixture present', admin_id > 0, admin_id)

cat_name = 'zz302 hidden category ' + STAMP
forum_name = 'zz302 hidden forum ' + STAMP
# Remove rows a crashed earlier run may have left behind.
sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id "
    "JOIN forums f ON f.id=t.forum_id WHERE f.name='%s'" % forum_name)
sql("DELETE FROM topics WHERE forum_id IN (SELECT id FROM forums WHERE name='%s')" % forum_name)
sql("DELETE FROM forum_permissions WHERE forum_id IN (SELECT id FROM forums WHERE name='%s')" % forum_name)
sql("DELETE FROM forums WHERE name='%s'" % forum_name)
sql("DELETE FROM categories WHERE title='%s'" % cat_name)

before_guest = stats('null')
before_default = stats()
before_admin = stats(admin_viewer)
before_all = stats('null', True)

try:
    sql("INSERT INTO categories (title, sort) VALUES ('%s', 999)" % cat_name)
    cat = num("SELECT id FROM categories WHERE title='%s'" % cat_name)
    sql("INSERT INTO forums (category_id, name, slug, description, sort) "
        "VALUES (%d, '%s', 'zz302-hidden-%s', '', 999)" % (cat, forum_name, STAMP))
    fid = num("SELECT id FROM forums WHERE name='%s'" % forum_name)
    check('hidden-forum fixture created', fid > 0, fid)
    # Hidden from guests, visible to members and administrators (default).
    sql("INSERT INTO forum_permissions (forum_id, group_name, can_view, can_reply, can_start) "
        "VALUES (%d, 'guest', 0, NULL, NULL)" % fid)
    sql("INSERT INTO topics (forum_id,user_id,title,slug,views,posts_count,locked,"
        "created_at,last_post_at,last_post_user_id) "
        "VALUES (%d,%d,'Hidden stats topic %s','hidden-stats-%s',0,1,0,NOW(),NOW(),%d)"
        % (fid, admin_id, STAMP, STAMP, admin_id))
    tid = num("SELECT id FROM topics WHERE forum_id=%d ORDER BY id DESC LIMIT 1" % fid)
    sql("INSERT INTO posts (topic_id,user_id,body_bbcode,body_html,created_at) "
        "VALUES (%d,%d,'hidden','<p>hidden</p>',NOW())" % (tid, admin_id))

    db = (num("SELECT COUNT(*) FROM topics WHERE forum_id=%d AND deleted=0" % fid),
          num("SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id "
              "WHERE t.forum_id=%d AND p.deleted=0" % fid))
    check('hidden fixture has one topic and one post', db == (1, 1), db)

    after_guest = stats('null')
    after_default = stats()
    after_admin = stats(admin_viewer)
    after_all = stats('null', True)

    check('guest stats exclude hidden-forum content',
          counts(after_guest) == counts(before_guest),
          (counts(before_guest), counts(after_guest)))
    check('a default stats call is viewer-scoped like a guest',
          counts(after_default) == counts(before_default),
          (counts(before_default), counts(after_default)))
    check('a viewer allowed into the forum sees its counts grow by DB truth',
          counts(after_admin) == (counts(before_admin)[0] + db[0],
                                  counts(before_admin)[1] + db[1]),
          (counts(before_admin), counts(after_admin), db))
    check('the explicit board-wide stats call includes hidden content',
          counts(after_all) == (counts(before_all)[0] + db[0],
                                counts(before_all)[1] + db[1]),
          (counts(before_all), counts(after_all), db))
finally:
    sql("DELETE p FROM posts p JOIN topics t ON t.id=p.topic_id "
        "JOIN forums f ON f.id=t.forum_id WHERE f.name='%s'" % forum_name)
    sql("DELETE FROM topics WHERE forum_id IN (SELECT id FROM forums WHERE name='%s')" % forum_name)
    sql("DELETE FROM forum_permissions WHERE forum_id IN (SELECT id FROM forums WHERE name='%s')" % forum_name)
    sql("DELETE FROM forums WHERE name='%s'" % forum_name)
    sql("DELETE FROM categories WHERE title='%s'" % cat_name)

finish()
