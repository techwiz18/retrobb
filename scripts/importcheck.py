"""Verify the importer re-run guard (issue #62).

Builds a throwaway phpBB + SMF source database in the test MySQL and imports it
through the real AdminCP in POST chunks. Each importer is driven twice against
the same fixture: a second run must insert zero users, categories, forums,
topics and posts, and must leave the recount cells (topic/forum counts and
last-post columns) untouched. An interrupted run (only the first user chunk)
must resume without duplicating the users it already imported.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import session, get, post, csrf, login, sql

MARK = 'imp%d' % os.getpid()
SRC = os.environ.get('RETROBB_TEST_DB', 'retrobb_test') + '_impsrc'
SRC_HOST = 'retrobb-mysql'


def num(query):
    """A COUNT/one-column query as an int; 0 when the query cannot run."""
    raw = sql(query)
    try:
        return int(raw.split('\t')[0])
    except (ValueError, IndexError):
        return -1


def rows():
    """Board row counts the guard must not inflate."""
    return tuple(num('SELECT COUNT(*) FROM ' + t) for t in
                 ('users', 'categories', 'forums', 'topics', 'posts'))


def why(html):
    """The stage title or error line, for a failing check's detail."""
    head = re.search(r'<h[12] class="maintitle">(.*?)</h[12]>', html, re.S)
    err = re.search(r'class="flash-error">(.*?)</div>', html, re.S)
    return (err.group(1) if err else (head.group(1) if head else 'no title')).strip()[:200]


def setup_source():
    phpbb_users = """
    CREATE TABLE `%s`.phpbb_users (
      user_id INT PRIMARY KEY, username VARCHAR(255) NOT NULL,
      user_email VARCHAR(255) NOT NULL, user_password VARCHAR(120) NOT NULL,
      group_id INT NOT NULL DEFAULT 1, user_regdate INT NOT NULL DEFAULT 0,
      user_posts INT NOT NULL DEFAULT 0, user_type INT NOT NULL DEFAULT 0
    )""" % SRC
    sql(phpbb_users)
    sql("INSERT INTO `%s`.phpbb_users VALUES "
        "(1,'%s-alice','%s.alice@example.invalid','$H$9imp',4,1000000000,2,0),"
        "(2,'%s-bob','%s.bob@example.invalid','$2y$10$imp',1,1000000001,0,0)"
        % (SRC, MARK, MARK, MARK, MARK))
    sql("CREATE TABLE `%s`.phpbb_forums (forum_id INT PRIMARY KEY, parent_id INT NOT NULL,"
        " forum_type INT NOT NULL, forum_name VARCHAR(255) NOT NULL, forum_desc TEXT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.phpbb_forums VALUES "
        "(1,0,0,'%s category',''),(2,1,1,'%s forum','desc'),(3,1,2,'%s link',''),"
        "(4,2,1,'%s sub forum','subdesc')"
        % (SRC, MARK, MARK, MARK, MARK))
    sql("CREATE TABLE `%s`.phpbb_topics (topic_id INT PRIMARY KEY, forum_id INT NOT NULL,"
        " topic_title VARCHAR(255) NOT NULL, topic_poster INT NOT NULL, topic_time INT NOT NULL,"
        " topic_views INT NOT NULL, topic_type INT NOT NULL, topic_status INT NOT NULL,"
        " topic_approved INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.phpbb_topics VALUES "
        "(1,2,'%s topic A',1,1000000100,10,0,0,1),(2,2,'%s topic B',2,1000000200,0,0,1,1),"
        "(3,4,'%s sub topic',1,1000000300,0,0,0,1)"
        % (SRC, MARK, MARK, MARK))
    sql("CREATE TABLE `%s`.phpbb_posts (post_id INT PRIMARY KEY, topic_id INT NOT NULL,"
        " poster_id INT NOT NULL, post_time INT NOT NULL, post_subject VARCHAR(255) NOT NULL,"
        " post_text MEDIUMTEXT NOT NULL, bbcode_uid VARCHAR(8) NOT NULL,"
        " post_username VARCHAR(255) NOT NULL, post_approved INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.phpbb_posts VALUES "
        "(1,1,1,1000000100,'re: A','[b:abc123]hello[/b:abc123]','abc123','',1),"
        "(2,1,2,1000000150,'re: A','second','abc123','',1),"
        "(3,2,2,1000000200,'B','third','abc123','',1)" % SRC)

    sql("CREATE TABLE `%s`.smf_members (id_member INT PRIMARY KEY, member_name VARCHAR(255) NOT NULL,"
        " email_address VARCHAR(255) NOT NULL, passwd VARCHAR(64) NOT NULL,"
        " password_salt VARCHAR(64) NOT NULL, id_group INT NOT NULL,"
        " date_registered INT NOT NULL, posts INT NOT NULL, is_activated INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.smf_members VALUES "
        "(1,'%s-sam','%s.sam@example.invalid','hash1','salt1',1,1000000000,0,1),"
        "(2,'%s-sue','%s.sue@example.invalid','hash2','salt2',0,1000000001,0,1)"
        % (SRC, MARK, MARK, MARK, MARK))
    sql("CREATE TABLE `%s`.smf_categories (id_cat INT PRIMARY KEY, name VARCHAR(255) NOT NULL,"
        " cat_order INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.smf_categories VALUES (1,'%s smf cat',1)" % (SRC, MARK))
    sql("CREATE TABLE `%s`.smf_boards (id_board INT PRIMARY KEY, id_cat INT NOT NULL,"
        " id_parent INT NOT NULL, name VARCHAR(255) NOT NULL, description TEXT NOT NULL,"
        " redirect VARCHAR(255) NOT NULL, board_order INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.smf_boards VALUES "
        "(1,1,0,'%s smf board','desc','',1),(2,1,1,'%s smf redirect','','http://x',2),"
        "(3,1,1,'%s smf subboard','subdesc','',3)"
        % (SRC, MARK, MARK, MARK))
    sql("CREATE TABLE `%s`.smf_topics (id_topic INT PRIMARY KEY, id_board INT NOT NULL,"
        " id_member_started INT NOT NULL, num_views INT NOT NULL, locked INT NOT NULL,"
        " is_sticky INT NOT NULL, approved INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.smf_topics VALUES (1,1,1,5,0,0,1),(2,3,1,5,0,0,1)" % SRC)
    sql("CREATE TABLE `%s`.smf_messages (id_msg INT PRIMARY KEY, id_topic INT NOT NULL,"
        " id_member INT NOT NULL, poster_time INT NOT NULL, subject VARCHAR(255) NOT NULL,"
        " body MEDIUMTEXT NOT NULL, poster_name VARCHAR(255) NOT NULL,"
        " approved INT NOT NULL)" % SRC)
    sql("INSERT INTO `%s`.smf_messages VALUES "
        "(1,1,1,1000000300,'%s smf topic','hi there','%s-sam',1),"
        "(2,1,2,1000000350,'re: smf topic','second','%s-sue',1),"
        "(3,2,1,1000000400,'%s smf sub topic','sub body','%s-sam',1)"
        % (SRC, MARK, MARK, MARK, MARK, MARK))
    return check('source fixture created',
                 num('SELECT COUNT(*) FROM `%s`.phpbb_posts' % SRC) == 3
                 and num('SELECT COUNT(*) FROM `%s`.smf_messages' % SRC) == 3)


def start(op, source, prefix):
    """Open the wizard and submit the source credentials. Returns the counts page."""
    _, _, form = get(op, '/admin/import')
    _, html = post(op, '/admin/import/test', {
        'csrf': csrf(form), 'source': source, 'host': SRC_HOST, 'port': '3306',
        'db': SRC, 'user': 'retrobb', 'pass': 'retrobb', 'prefix': prefix})
    return html


def run_step(op, html):
    """POST the step/offset/token the current page carries, once."""
    def hidden(name):
        return re.search(r'name="%s" value="([^"]*)"' % name, html)
    _, html = post(op, '/admin/import/run', {
        'csrf': csrf(html), 'step': hidden('step').group(1),
        'offset': hidden('offset').group(1), 't': hidden('t').group(1)})
    return html


def drive(op, html):
    """Follow the importer's own continuation until it reports done."""
    for _ in range(40):
        if 'Import finished.' in html:
            return html
        if 'Import stopped with an error' in html:
            return html
        html = run_step(op, html)
    return html


def cleanup():
    sql("DELETE FROM posts WHERE topic_id IN (SELECT id FROM topics WHERE title LIKE '%%%s%%' OR title LIKE '%%smf topic%%')" % MARK)
    sql("DELETE FROM topics WHERE title LIKE '%%%s%%' OR title LIKE '%%smf topic%%'" % MARK)
    sql("DELETE FROM forums WHERE name LIKE '%%%s%%'" % MARK)
    sql("DELETE FROM categories WHERE title LIKE '%%%s%%'" % MARK)
    sql("DELETE FROM users WHERE username LIKE '%s%%'" % MARK)
    sql("DELETE FROM users WHERE email='guest@example.invalid'")
    sql("DELETE FROM import_links WHERE source LIKE '%%%s%%'" % SRC)
    sql("DROP DATABASE IF EXISTS `%s`" % SRC)


op = session()
try:
    # --- the guard table is part of the schema ------------------------------
    check('import_links has source/entity/source_id/local_id',
          all(num("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()"
                  " AND TABLE_NAME='import_links' AND COLUMN_NAME='%s'" % c) == 1
              for c in ('source', 'entity', 'source_id', 'local_id')))
    check('import_links is unique on (source, entity, source_id)',
          num("SELECT COUNT(*) FROM (SELECT INDEX_NAME FROM information_schema.STATISTICS"
              " WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='import_links' AND NON_UNIQUE=0"
              " GROUP BY INDEX_NAME HAVING GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX)"
              "='source,entity,source_id') k") == 1)

    sql("DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4" % (SRC, SRC))
    sql("GRANT SELECT ON `%s`.* TO 'retrobb'@'%%'" % SRC)
    sql('FLUSH PRIVILEGES')
    setup_source()

    login(op, 'admin', 'admin123')
    _, _, form = get(op, '/admin/import')
    check('import page documents safe retries',
          "Don't run twice" not in form and 'safe' in form.lower())

    check('source dropdown lists each registered source',
          '<option value="phpbb">phpBB 3.x</option>' in form
          and '<option value="smf">SMF 2.x</option>' in form)
    check('unknown source is rejected',
          'Pick phpBB or SMF.' in start(op, 'nosuch', 'x_'))

    # --- phpBB: interrupted run, then resume -------------------------------
    before = rows()
    run_step(op, start(op, 'phpbb', 'phpbb_'))
    check('interrupted run imported its user chunk',
          rows()[0] == before[0] + 3, rows())  # 2 members + the Guest placeholder
    check('interrupted run stopped before forums', rows()[2] == before[2])

    run1 = drive(op, start(op, 'phpbb', 'phpbb_'))
    check('phpbb import finished', 'Import finished.' in run1, why(run1))
    after = rows()
    check('phpbb import adds members/category/forum/topics/posts',
          after[0] == before[0] + 3 and after[1] == before[1] + 1
          and after[2] == before[2] + 2 and after[3] == before[3] + 3
          and after[4] == before[4] + 3, (before, after))
    check('phpbb import preserved sub-forum nesting',
          num("SELECT COUNT(*) FROM forums c JOIN forums p ON p.id=c.parent_id"
              " WHERE c.name='%s sub forum' AND p.name='%s forum'" % (MARK, MARK)) == 1
          and num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%'"
                  " AND entity='forum' AND parent_local_id IS NOT NULL" % SRC) == 1)
    check('phpbb sub-forum topic stayed in the child forum',
          num("SELECT COUNT(*) FROM topics t JOIN forums f ON f.id=t.forum_id"
              " WHERE t.title='%s sub topic' AND f.name='%s sub forum'" % (MARK, MARK)) == 1)
    check('resume did not duplicate the already-imported users',
          num("SELECT COUNT(*) FROM users WHERE username LIKE '%s%%'" % MARK) == 2)
    check('guard mapped every phpBB entity',
          num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%' AND entity='post'" % SRC) == 3
          and num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%' AND entity='topic'" % SRC) == 3)

    topic_cells = sql("SELECT posts_count,last_post_at,last_post_user_id FROM topics"
                       " WHERE title='%s topic A'" % MARK)
    forum_cells = sql("SELECT topics_count,posts_count,last_topic_id FROM forums"
                       " WHERE name='%s forum'" % MARK)
    member_cells = sql("SELECT p.posts_count FROM users p WHERE p.username='%s-alice'" % MARK)
    check('recount filled the topic cells',
          topic_cells.startswith('2\t') and forum_cells.startswith('3\t3\t'),
          (topic_cells, forum_cells))

    run2 = drive(op, start(op, 'phpbb', 'phpbb_'))
    check('phpbb re-run finished', 'Import finished.' in run2, why(run2))
    check('phpbb re-run inserts zero rows', rows() == after, (after, rows()))
    check('phpbb re-run leaves topic cells alone',
          sql("SELECT posts_count,last_post_at,last_post_user_id FROM topics"
               " WHERE title='%s topic A'" % MARK) == topic_cells)
    check('phpbb re-run leaves forum cells alone',
          sql("SELECT topics_count,posts_count,last_topic_id FROM forums"
               " WHERE name='%s forum'" % MARK) == forum_cells)
    check('phpbb re-run leaves member post counts alone',
          sql("SELECT p.posts_count FROM users p WHERE p.username='%s-alice'" % MARK) == member_cells)

    # --- SMF: same guard, same two-run shape -------------------------------
    before_smf = rows()
    run3 = drive(op, start(op, 'smf', 'smf_'))
    check('smf import finished', 'Import finished.' in run3, why(run3))
    after_smf = rows()
    check('smf import adds members/category/forum/topic/posts',
          after_smf[0] == before_smf[0] + 2 and after_smf[1] == before_smf[1] + 1
          and after_smf[2] == before_smf[2] + 2 and after_smf[3] == before_smf[3] + 2
          and after_smf[4] == before_smf[4] + 3, (before_smf, after_smf))
    check('smf import preserved child-board nesting',
          num("SELECT COUNT(*) FROM forums c JOIN forums p ON p.id=c.parent_id"
              " WHERE c.name='%s smf subboard' AND p.name='%s smf board'" % (MARK, MARK)) == 1)
    check('smf child-board topic stayed in the child',
          num("SELECT COUNT(*) FROM topics t JOIN forums f ON f.id=t.forum_id"
              " WHERE t.title='%s smf sub topic' AND f.name='%s smf subboard'" % (MARK, MARK)) == 1)

    smf_cells = sql("SELECT posts_count,last_post_at FROM topics WHERE title='%s smf topic'" % MARK)
    run4 = drive(op, start(op, 'smf', 'smf_'))
    check('smf re-run finished', 'Import finished.' in run4, why(run4))
    check('smf re-run inserts zero rows', rows() == after_smf, (after_smf, rows()))
    check('smf re-run leaves the topic cells alone',
          sql("SELECT posts_count,last_post_at FROM topics WHERE title='%s smf topic'" % MARK) == smf_cells)
    note('import rows now: users=%d categories=%d forums=%d topics=%d posts=%d' % rows())
finally:
    cleanup()
finish()
