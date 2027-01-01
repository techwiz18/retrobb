"""Verify the importer re-run guard (issue #62).

Builds a throwaway phpBB + SMF + MyBB source database in the test MySQL and imports it
through the real AdminCP in POST chunks. Each importer is driven twice against
the same fixture: a second run must insert zero users, categories, forums,
topics and posts, and must leave the recount cells (topic/forum counts and
last-post columns) untouched. An interrupted run (only the first user chunk)
must resume without duplicating the users it already imported.

It also proves the Import placeholder (ADR 0010) is never adopted from a member
named Guest, that its user id is recorded internally, and that placeholder
names and addresses are reserved from registration, profile email changes and
imported members.
"""
import hashlib
import os
import re
import sys
import time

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
    setup_mybb()
    return check('source fixture created',
                 num('SELECT COUNT(*) FROM `%s`.phpbb_posts' % SRC) == 3
                 and num('SELECT COUNT(*) FROM `%s`.smf_messages' % SRC) == 3)


def setup_mybb():
    """MyBB 1.8 fixture, one builder per table family: structure, users,
    topics and posts."""
    sql("CREATE TABLE `%s`.mybb_users (uid INT PRIMARY KEY, username VARCHAR(255) NOT NULL,"
        " email VARCHAR(255) NOT NULL, password VARCHAR(120) NOT NULL, salt VARCHAR(10) NOT NULL,"
        " usergroup INT NOT NULL, regdate INT NOT NULL, postnum INT NOT NULL)" % SRC)
    sql("CREATE TABLE `%s`.mybb_threads (tid INT PRIMARY KEY, fid INT NOT NULL,"
        " subject VARCHAR(255) NOT NULL, uid INT NOT NULL, username VARCHAR(255) NOT NULL,"
        " dateline INT NOT NULL, views INT NOT NULL, sticky INT NOT NULL,"
        " closed VARCHAR(30) NOT NULL, visible INT NOT NULL)" % SRC)
    sql("CREATE TABLE `%s`.mybb_posts (pid INT PRIMARY KEY, tid INT NOT NULL, uid INT NOT NULL,"
        " username VARCHAR(255) NOT NULL, dateline INT NOT NULL, subject VARCHAR(255) NOT NULL,"
        " message MEDIUMTEXT NOT NULL, visible INT NOT NULL)" % SRC)
    mybb_structure()
    mybb_users()
    mybb_topics_posts()


MYBB_PASSWORD = 'oldpass1'
MYBB_SALT = 'abcdefgh'


def mybb_hash(password, salt):
    """MyBB 1.8's stored hash: md5(md5(salt) . md5(password)), hex digests."""
    return hashlib.md5((hashlib.md5(salt.encode()).hexdigest()
                        + hashlib.md5(password.encode()).hexdigest()).encode()).hexdigest()


def mybb_users():
    """Members by primary group (MyBB: 2 Registered, 3 Super Moderators,
    4 Administrators, 5 Awaiting Activation, 6 Moderators, 7 Banned). The
    importable members are uids 1-4 and 7 (admin, member, two mods, and gina,
    whose name is already taken on the board); uids 5 and 6 are skipped. Dave
    claims 5 posts in MyBB and authors exactly 5 imported posts."""
    pw = mybb_hash(MYBB_PASSWORD, MYBB_SALT)
    members = [(1, 'alice', 4, 7), (2, 'bob', 2, 0), (3, 'carol', 3, 1),
               (4, 'dave', 6, 5), (5, 'erin', 5, 0), (6, 'frank', 7, 0),
               (7, 'gina', 2, 0)]
    sql("INSERT INTO `%s`.mybb_users VALUES " % SRC + ",".join(
        "(%d,'%s-mb-%s','%s.mb-%s@example.invalid','%s','%s',%d,%d,%d)"
        % (uid, MARK, n, MARK, n, pw, MYBB_SALT, gid, 1000000000 + uid, posts)
        for uid, n, gid, posts in members))


def mybb_structure():
    """Categories and forums: 1 category plus the Imported one, and 6 forums
    (fid 2,3,5,6,7,8). fid 4 is a link forum (skipped); fid 7 sits past the
    depth limit (flattened); fid 8 hangs under the link; fid 5 has no
    category."""
    sql("CREATE TABLE `%s`.mybb_forums (fid INT PRIMARY KEY, name VARCHAR(255) NOT NULL,"
        " description TEXT NOT NULL, linkto VARCHAR(180) NOT NULL, type CHAR(1) NOT NULL,"
        " pid INT NOT NULL, disporder INT NOT NULL)" % SRC)
    rows = [(1, 'cat', '', '', 'c', 0), (2, 'forum', 'desc', '', 'f', 1),
            (3, 'subforum', 'subdesc', '', 'f', 2), (4, 'link', '', 'http://x', 'f', 1),
            (5, 'loose', '', '', 'f', 0), (6, 'deep3', '', '', 'f', 3),
            (7, 'deep4', '', '', 'f', 6), (8, 'under link', '', '', 'f', 4)]
    sql("INSERT INTO `%s`.mybb_forums VALUES " % SRC + ",".join(
        "(%d,'%s mybb %s','%s','%s','%s',%d,%d)" % (fid, MARK, n, d, link, t, pid, fid)
        for fid, n, d, link, t, pid in rows))


# pid -> (stored MyBB body, body once converted to our quote dialect)
MYBB_QUOTE_CASES = {
    9: ("[quote='O'Brien' pid='5' dateline='1000000050']x[/quote]a", "[quote=O'Brien]x[/quote]a"),
    10: ('[quote="Mary Jane" pid="6" dateline="1000000051"]y[/quote]b', '[quote=Mary Jane]y[/quote]b'),
    11: ("[quote='Say \"hi\" now' pid='7']z[/quote]c", '[quote=Say "hi" now]z[/quote]c'),
    12: ("[quote='a]b' pid='8']w[/quote]d", '[quote=ab]w[/quote]d'),
    13: ('[quote]bare[/quote]e', '[quote]bare[/quote]e'),
}
MYBB_QUOTES = {pid: body for pid, (body, _) in MYBB_QUOTE_CASES.items()}


def mybb_topics_posts():
    """Topics and posts. Authors 0 (guest) and 99 (not imported) post as Guest.
    Imported: tid 1 (forum 2, sticky + locked, pid 1-2), tid 2 (sub-forum,
    pid 3), tid 6 (member bob's topic: his pid 7 and a banned member's pid 8,
    which falls to Guest) and tid 7 (member dave's topic: pid 9-13, one quote
    dialect each). Not imported: tid 3 (moved stub), tid 4 (unapproved), tid 5
    (soft-deleted), pid 4 (unapproved), pid 6 (soft-deleted), tid 8 (in the
    link forum 4) and tid 9 (in the category 1), which have no forum to land
    in. Totals: 4 topics, 10 posts."""
    sql("INSERT INTO `%s`.mybb_threads VALUES "
        "(1,2,'%s mybb topic A',0,'Visitor',1000000100,10,1,'1',1),"
        "(2,3,'%s mybb sub topic',99,'Gone',1000000300,0,0,'0',1),"
        "(3,2,'%s mybb moved stub',0,'Visitor',1000000400,0,0,'moved|1',1),"
        "(4,2,'%s mybb unapproved',0,'Visitor',1000000500,0,0,'0',0),"
        "(5,2,'%s mybb deleted',0,'Visitor',1000000600,0,0,'0',-1),"
        "(6,2,'%s mybb member topic',2,'bob',1000000700,0,0,'0',1),"
        "(7,2,'%s mybb quote topic',4,'dave',1000000800,0,0,'0',1),"
        "(8,4,'%s mybb link topic',0,'Visitor',1000000900,0,0,'0',1),"
        "(9,1,'%s mybb category topic',0,'Visitor',1000001000,0,0,'0',1)"
        % ((SRC,) + (MARK,) * 9))
    sql("INSERT INTO `%s`.mybb_posts VALUES "
        "(1,1,0,'Visitor',1000000100,'topic A',"
        "'[quote=''Bob'' pid=''7'' dateline=''1000000050'']earlier[/quote]hello',1),"
        "(2,1,99,'Gone',1000000150,'re: A','second',1),"
        "(3,2,99,'Gone',1000000300,'sub topic','sub body',1),"
        "(4,1,0,'Visitor',1000000160,'hidden','unapproved post',0),"
        "(5,4,0,'Visitor',1000000500,'unapproved','post in hidden topic',1),"
        "(6,1,0,'Visitor',1000000170,'deleted','deleted post',-1),"
        "(7,6,2,'bob',1000000700,'member topic','member post',1),"
        "(8,6,6,'frank',1000000750,'re: member','banned reply',1)," % SRC
        + ",".join("(%d,7,4,'dave',%d,'quotes','%s',1)" % (pid, 1000000800 + pid, body.replace("'", "''"))
                   for pid, body in sorted(MYBB_QUOTES.items()))
        + ",(14,8,0,'Visitor',1000000900,'link','post in link forum',1)"
        ",(15,9,0,'Visitor',1000001000,'cat','post in category',1)")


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


def mybb_name(n):
    return '%s-mb-%s' % (MARK, n)


def mybb_taken_name():
    """A board member already holding source member gina's username."""
    sql("INSERT INTO users (username, email, password_hash, user_group, posts_count,"
        " email_verified, created_at) VALUES ('%s','%s.taken@example.invalid','x','member',0,1,"
        "'2020-01-01 00:00:00')" % (mybb_name('gina'), MARK))


def mybb_interrupted_run(op, users_before):
    """Only the first user chunk runs; the full run must resume on it."""
    run_step(op, start(op, 'mybb', 'mybb_'))
    check('mybb interrupted run imported its user chunk',
          rows()[0] == users_before + 5, rows())


def mybb_user_checks(op, counts, users_before):
    check('mybb preview counts only the importable members',
          re.search(r'Users</span><b>5</b>', counts) is not None, why(counts))
    check('mybb import adds exactly the 5 importable members (no duplicates after resume)',
          rows()[0] == users_before + 5
          and num("SELECT COUNT(*) FROM users WHERE username LIKE '%s-mb-%%'" % MARK) == 6)
    check('mybb awaiting-activation and banned members are not imported',
          num("SELECT COUNT(*) FROM users WHERE username IN ('%s','%s')"
              % (mybb_name('erin'), mybb_name('frank'))) == 0)

    def group(n):
        return sql("SELECT user_group FROM users WHERE username='%s'" % mybb_name(n))

    check('mybb groups map: admin, super mod and mod to staff, rest to member',
          (group('alice'), group('carol'), group('dave'), group('bob'))
          == ('admin', 'mod', 'mod', 'member'),
          (group('alice'), group('carol'), group('dave'), group('bob')))
    check('mybb member keeps email and registration date',
          sql("SELECT email,created_at FROM users WHERE username='%s'" % mybb_name('alice'))
          == '%s.mb-alice@example.invalid\t2001-09-09 01:46:41' % MARK)
    check('mybb member post count is exactly their imported posts, not the source tally added on top',
          sql("SELECT posts_count FROM users WHERE username='%s'" % mybb_name('dave')) == '5'
          and sql("SELECT posts_count FROM users WHERE username='%s'" % mybb_name('alice')) == '0')
    check('mybb name taken on the board is suffixed, the existing account untouched',
          sql("SELECT email FROM users WHERE username='%s'" % mybb_name('gina'))
          == '%s.taken@example.invalid' % MARK
          and sql("SELECT email FROM users WHERE username='%s_imported'" % mybb_name('gina'))
          == 'imported-7@example.invalid')
    check('mybb members arrive with the mybb scheme and their salt',
          sql("SELECT auth_scheme,passwd_salt FROM users WHERE username='%s'" % mybb_name('bob'))
          == 'mybb\t' + MYBB_SALT)
    check('mybb guard mapped every imported user',
          num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%mybb%%' AND entity='user'" % SRC) == 5)

    bob = mybb_name('bob')
    login(session(), bob, 'wrong-password')
    check('mybb wrong password fails and leaves the hash alone',
          sql("SELECT auth_scheme FROM users WHERE username='%s'" % bob) == 'mybb')
    ok = session()
    login(ok, bob, MYBB_PASSWORD)
    _, _, home = get(ok, '/')
    check('mybb old password logs in', '/logout' in home or 'Log out' in home)
    check('mybb login upgrades the hash to modern',
          sql("SELECT auth_scheme,passwd_salt FROM users WHERE username='%s'" % bob) == 'modern')
    mybb_hash_fail_closed()


def mybb_hash_fail_closed():
    """A mybb-scheme account whose salt is empty or whose hash is not 32 hex
    digits can never log in, whatever password is tried."""
    good = mybb_hash(MYBB_PASSWORD, MYBB_SALT)
    cases = [('nosalt', good, ''), ('shorthash', good[:31], MYBB_SALT),
             ('nonhex', 'z' * 32, MYBB_SALT), ('emptyhash', '', MYBB_SALT),
             ('hashasplain', MYBB_PASSWORD, MYBB_SALT)]
    for n, hashed, salt in cases:
        sql("INSERT INTO users (username, email, password_hash, auth_scheme, passwd_salt, user_group,"
            " posts_count, email_verified, created_at) VALUES ('%s-fc-%s','%s.fc-%s@example.invalid',"
            "'%s','mybb','%s','member',0,1,'2020-01-01 00:00:00')" % (MARK, n, MARK, n, hashed, salt))
        for pw in (MYBB_PASSWORD, hashed, ''):
            s = session()
            login(s, '%s-fc-%s' % (MARK, n), pw)
            _, _, home = get(s, '/')
            check('mybb %s account cannot log in with %r' % (n, pw[:8]),
                  '/logout' not in home and 'Log out' not in home)
        check('mybb %s account keeps its stored hash' % n,
              sql("SELECT auth_scheme FROM users WHERE username='%s-fc-%s'" % (MARK, n)) == 'mybb')
    sql("DELETE FROM users WHERE username LIKE '%s-fc-%%'" % MARK)


def cleanup():
    sql("DELETE FROM categories WHERE id IN (SELECT local_id FROM import_links"
        " WHERE source LIKE '%%%s%%' AND entity='category')" % SRC)
    sql("DELETE FROM posts WHERE topic_id IN (SELECT id FROM topics WHERE title LIKE '%%%s%%' OR title LIKE '%%smf topic%%')" % MARK)
    sql("DELETE FROM topics WHERE title LIKE '%%%s%%' OR title LIKE '%%smf topic%%'" % MARK)
    sql("DELETE FROM forums WHERE name LIKE '%%%s%%'" % MARK)
    sql("DELETE FROM categories WHERE title LIKE '%%%s%%'" % MARK)
    sql("DELETE FROM email_verifications WHERE user_id IN"
        " (SELECT id FROM users WHERE username LIKE '%s%%' OR email LIKE '%s%%')" % (MARK, MARK))
    sql("DELETE FROM users WHERE username LIKE '%s%%'" % MARK)
    sql("DELETE FROM users WHERE email LIKE '%s%%'" % MARK)
    placeholder = num("SELECT `value` FROM settings WHERE `key`='import_placeholder_user_id'")
    if placeholder > 0:
        sql("DELETE FROM users WHERE id=%d" % placeholder)
    sql("DELETE FROM settings WHERE `key`='import_placeholder_user_id'")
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
    # The dashboard card must promise the same sources the wizard offers.
    _, _, dash = get(op, '/admin')
    card = re.search(r'<a class="dash-card" href="[^"]*/admin/import">(.*?)</a>', dash, re.S)
    offered = [re.sub(r' [\d.x]+$', '', o) for o in
               re.findall(r'<option value="[^"]*" data-prefix[^>]*>([^<]*)</option>', form)]
    check('the dashboard Import card names every source the wizard offers',
          bool(card) and len(offered) >= 3 and all(o in card.group(1) for o in offered),
          (offered, card.group(1) if card else 'no card'))
    check('import page documents safe retries',
          "Don't run twice" not in form and 'safe' in form.lower())

    for key, label in (('phpbb', 'phpBB 3.x'), ('smf', 'SMF 2.x'), ('mybb', 'MyBB 1.8')):
        option = re.search(r'<option\b[^>]*value=["\']%s["\'][^>]*>\s*%s\s*</option>'
                           % (key, re.escape(label)), form)
        check('source dropdown lists %s with its %s_ prefix' % (label, key),
              option is not None
              and re.search(r'data-prefix=["\']%s_["\']' % key, option.group(0)) is not None)
    check('unknown source is rejected',
          'Pick phpBB, SMF or MyBB.' in start(op, 'nosuch', 'x_'))

    # --- placeholder identities are reserved before any import runs --------
    reg = session()
    _, _, rform = get(reg, '/register')
    post(reg, '/register', {'csrf': csrf(rform), 'username': 'Guest',
                            'email': '%sregname@example.invalid' % MARK, 'password': 'zzpass1234'})
    check('registration refuses the Guest placeholder name before an import',
          num("SELECT COUNT(*) FROM users WHERE email='%sregname@example.invalid'" % MARK) == 0)
    sql("DELETE FROM users WHERE email='%sregname@example.invalid'" % MARK)
    reg = session()
    _, _, rform = get(reg, '/register')
    post(reg, '/register', {'csrf': csrf(rform), 'username': '%sregmail' % MARK,
                            'email': 'guest@example.invalid', 'password': 'zzpass1234'})
    check('registration refuses the Guest placeholder email before an import',
          num("SELECT COUNT(*) FROM users WHERE username='%sregmail'" % MARK) == 0)
    sql("DELETE FROM users WHERE username='%sregmail'" % MARK)
    profile_name = 'zzph%smail' % MARK
    profile_email = '%smail@example.invalid' % MARK
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "SELECT '%s', '%s', password_hash, 'member', 1, NOW() FROM users WHERE username='dialup_dan'"
        % (profile_name, profile_email))
    profile_op = session()
    login(profile_op, profile_name, 'password123')
    _, _, prof = get(profile_op, '/settings/profile')
    post(profile_op, '/settings/profile',
         {'csrf': csrf(prof), 'form': 'profile', 'email': 'guest@example.invalid',
          'email_password': 'password123', 'bio': ''})
    check('profile email change to the Guest placeholder email refused',
          sql("SELECT email FROM users WHERE username='%s'" % profile_name)
          == profile_email)

    # --- a member who claimed the Guest name before this release -----------
    squatter_email = '%sguest-squat@example.invalid' % MARK
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES ('Guest', '%s', 'x', 'member', 1, NOW())" % squatter_email)
    guest_squatter = num("SELECT id FROM users WHERE email='%s'" % squatter_email)

    # --- phpBB: interrupted run, then resume -------------------------------
    before = rows()
    run_step(op, start(op, 'phpbb', 'phpbb_'))
    check('interrupted run imported its user chunk',
          rows()[0] == before[0] + 3, rows())  # 2 members + the Guest placeholder
    check('interrupted run stopped before forums', rows()[2] == before[2])

    run1 = drive(op, start(op, 'phpbb', 'phpbb_'))
    check('phpbb import finished', 'Import finished.' in run1, why(run1))
    placeholder = num("SELECT `value` FROM settings WHERE `key`='import_placeholder_user_id'")
    placeholder_name = (sql("SELECT username FROM users WHERE id=%d" % placeholder)
                        if placeholder > 0 else '')
    placeholder_email = (sql("SELECT email FROM users WHERE id=%d" % placeholder)
                         if placeholder > 0 else '')
    check('importer creates its own placeholder instead of adopting the Guest member',
          placeholder > 0 and placeholder != guest_squatter)
    check('the Guest squatter is left untouched',
          sql("SELECT email FROM users WHERE id=%d" % guest_squatter) == squatter_email)
    check('the placeholder gets a unique name and a generated non-deliverable email',
          placeholder_name != '' and placeholder_name != 'Guest'
          and placeholder_email.endswith('@retrobb.invalid')
          and placeholder_email not in ('guest@example.invalid', squatter_email),
          (placeholder_name, placeholder_email))
    probe = session()
    if placeholder_name != '':
        login(probe, placeholder_name, 'password123')
    check('the import placeholder cannot be signed in to',
          'Log out' not in get(probe, '/')[2])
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

    # --- an email squatter does not block a fresh placeholder --------------
    old_placeholder = placeholder
    sql("DELETE FROM users WHERE id=%d" % old_placeholder)
    sql("DELETE FROM settings WHERE `key`='import_placeholder_user_id'")
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES ('zzph%sesquat', 'guest@example.invalid', 'x', 'member', 1, NOW())" % MARK)
    run2c = drive(op, start(op, 'phpbb', 'phpbb_'))
    check('phpbb re-run with a Guest email squatter finished',
          'Import finished.' in run2c, why(run2c))
    placeholder = num("SELECT `value` FROM settings WHERE `key`='import_placeholder_user_id'")
    check('an email squatter does not block a fresh placeholder',
          placeholder > 0 and placeholder != old_placeholder)
    check('the fresh placeholder ignores the squatted canonical email',
          sql("SELECT email FROM users WHERE id=%d" % placeholder) != 'guest@example.invalid'
          and sql("SELECT email FROM users WHERE id=%d" % placeholder).endswith('@retrobb.invalid'))

    # --- a source member may not claim a placeholder identity --------------
    # With both squatters gone the canonical names are free; the placeholder
    # keeps its own generated identity, so only the reservation rule can stop
    # the source member from taking the canonical values.
    sql("DELETE FROM users WHERE id=%d" % guest_squatter)
    sql("DELETE FROM users WHERE username='zzph%sesquat'" % MARK)
    sql("INSERT INTO `%s`.phpbb_users VALUES "
        "(3,'Guest','%s-guestname@example.invalid','$H$9imp',1,1000000002,0,0),"
        "(4,'%s-carl','deleted-user@retrobb.invalid','$H$9imp',1,1000000003,0,0),"
        "(5,'%s-guestmail','guest@example.invalid','$H$9imp',1,1000000004,0,0)"
        % (SRC, MARK, MARK, MARK))
    run2b = drive(op, start(op, 'phpbb', 'phpbb_'))
    check('phpbb re-run with reserved-identity members finished',
          'Import finished.' in run2b, why(run2b))
    c3 = num("SELECT local_id FROM import_links WHERE source LIKE '%%%s%%'"
             " AND entity='user' AND source_id=3" % SRC)
    c4 = num("SELECT local_id FROM import_links WHERE source LIKE '%%%s%%'"
             " AND entity='user' AND source_id=4" % SRC)
    c5 = num("SELECT local_id FROM import_links WHERE source LIKE '%%%s%%'"
             " AND entity='user' AND source_id=5" % SRC)
    check('importer does not create a member named Guest',
          num("SELECT COUNT(*) FROM users WHERE username='Guest' AND id<>%d" % placeholder) == 0
          and c3 > 0 and c3 != placeholder)
    check('importer suffixes the Guest source name',
          c3 > 0 and sql("SELECT username FROM users WHERE id=%d" % c3) != 'Guest')
    check('importer does not give a member the reserved Deleted-user email',
          c4 > 0 and sql("SELECT email FROM users WHERE id=%d" % c4) != 'deleted-user@retrobb.invalid')
    check('importer does not give a member the reserved Guest email',
          c5 > 0 and sql("SELECT email FROM users WHERE id=%d" % c5) != 'guest@example.invalid')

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

    # --- MyBB: connect, preview, nested structure ----------------------------
    wrong = start(op, 'mybb', 'nope_')
    check('mybb wrong prefix names the missing tables',
          'nope_forums' in wrong and 'nope_users' in wrong, why(wrong))
    mybb_taken_name()
    users_before_my = rows()[0]
    mybb_interrupted_run(op, users_before_my)
    before_my = rows()
    counts = start(op, 'mybb', 'mybb_')
    preview = re.search(r'Categories \+ forums</span><b>(\d+)</b>', counts)
    check('mybb preview shows the counts page', preview is not None, why(counts))
    modlog_before = num("SELECT COUNT(*) FROM modlog WHERE action='import' AND detail='mybb import finished'")
    run5 = drive(op, counts)
    check('mybb import finished', 'Import finished.' in run5, why(run5))
    check('mybb import is written to the mod log',
          num("SELECT COUNT(*) FROM modlog WHERE action='import' AND detail='mybb import finished'")
          == modlog_before + 1)
    SKIPPED = 'polls, attachments, PMs, bans, avatars, permissions'
    _, _, wizard = get(op, '/admin/import')
    check('wizard form names MyBB and what is skipped',
          'MyBB 1.8' in wizard and SKIPPED in wizard, why(wizard))
    check('mybb completion text lists what was not imported',
          SKIPPED in run5 and 'MyBB passwords' in run5, why(run5))
    after_my = rows()
    check('mybb preview count matches inserted categories + forums',
          preview is not None and int(preview.group(1)) == (after_my[1] - before_my[1]) + (after_my[2] - before_my[2]),
          (preview and preview.group(1), before_my, after_my))
    check('mybb import adds 2 categories and 6 forums',
          after_my[1] == before_my[1] + 2 and after_my[2] == before_my[2] + 6, (before_my, after_my))

    def child_of(child, parent):
        return num("SELECT COUNT(*) FROM forums c JOIN forums p ON p.id=c.parent_id"
                   " WHERE c.name='%s mybb %s' AND p.name='%s mybb %s'" % (MARK, child, MARK, parent))

    check('mybb sub-forum stays under its forum', child_of('subforum', 'forum') == 1)
    check('mybb forum past the depth limit is flattened, not dropped',
          num("SELECT COUNT(*) FROM forums c JOIN forums p ON p.id=c.parent_id"
              " WHERE c.name='%s mybb deep4'" % MARK) == 1
          and num("SELECT COUNT(*) FROM forums WHERE name='%s mybb deep4'" % MARK) == 1)
    check('mybb link forum is skipped',
          num("SELECT COUNT(*) FROM forums WHERE name='%s mybb link'" % MARK) == 0)
    check('mybb forum under a link forum is kept as a top-level forum',
          num("SELECT COUNT(*) FROM forums f JOIN categories c ON c.id=f.category_id"
              " WHERE f.name='%s mybb under link' AND f.parent_id IS NULL AND c.title='%s mybb cat'" % (MARK, MARK)) == 1)
    check('mybb category-less forum lands in Imported',
          num("SELECT COUNT(*) FROM forums f JOIN categories c ON c.id=f.category_id"
              " WHERE f.name='%s mybb loose' AND c.title='Imported'" % MARK) == 1)
    check('mybb guard mapped every category and forum',
          num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%mybb%%' AND entity='forum'" % SRC) == 6
          and num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%mybb%%' AND entity='category'" % SRC) == 2)

    check('mybb import adds only the visible topics and posts',
          after_my[3] == before_my[3] + 4 and after_my[4] == before_my[4] + 10, (before_my, after_my))
    check('mybb preview topic and post counts match the run',
          re.search(r'Topics</span><b>%d</b>' % (after_my[3] - before_my[3]), counts) is not None
          and re.search(r'Posts</span><b>%d</b>' % (after_my[4] - before_my[4]), counts) is not None,
          why(counts))
    check('mybb threads in a link forum or a category are not imported',
          num("SELECT COUNT(*) FROM topics WHERE title IN ('%s mybb link topic','%s mybb category topic')"
              % (MARK, MARK)) == 0)
    check('mybb sub-forum topic stayed in the child forum',
          num("SELECT COUNT(*) FROM topics t JOIN forums f ON f.id=t.forum_id"
              " WHERE t.title='%s mybb sub topic' AND f.name='%s mybb subforum'" % (MARK, MARK)) == 1)
    check('mybb sticky and closed carried with views',
          sql("SELECT pinned,locked,views FROM topics WHERE title='%s mybb topic A'" % MARK)
          == '1\t1\t10')
    check('mybb moved, unapproved and deleted topics are absent',
          num("SELECT COUNT(*) FROM topics WHERE title IN ('%s mybb moved stub','%s mybb unapproved',"
              "'%s mybb deleted')" % (MARK, MARK, MARK)) == 0)
    check('mybb hidden and deleted posts are absent',
          num("SELECT COUNT(*) FROM posts WHERE body_bbcode IN ('unapproved post','post in hidden topic',"
              "'deleted post')") == 0)
    check('mybb quote names convert in every dialect',
          all(num("SELECT COUNT(*) FROM posts WHERE topic_id IN (SELECT id FROM topics WHERE title='%s mybb quote topic')"
                  " AND body_bbcode='%s'" % (MARK, want.replace("'", "''"))) == 1
              for _, want in MYBB_QUOTE_CASES.values()))
    check('mybb quote converted to our dialect',
          num("SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id"
              " WHERE t.title='%s mybb topic A' AND p.body_bbcode='[quote=Bob]earlier[/quote]hello'" % MARK) == 1)
    guest = num("SELECT `value` FROM settings WHERE `key`='import_placeholder_user_id'")
    bob_id = num("SELECT id FROM users WHERE username='%s'" % mybb_name('bob'))
    check('mybb guest and non-imported authors post as Guest',
          guest > 0 and bob_id > 0
          and num("SELECT COUNT(*) FROM topics WHERE title LIKE '%s mybb%%' AND title NOT IN ('%s mybb member topic','%s mybb quote topic')"
                  " AND user_id<>%d" % (MARK, MARK, MARK, guest)) == 0
          and num("SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id"
                  " WHERE t.title LIKE '%s mybb%%' AND t.title NOT IN ('%s mybb member topic','%s mybb quote topic')"
                  " AND p.body_bbcode NOT IN ('member post') AND p.user_id<>%d" % (MARK, MARK, MARK, guest)) == 0)
    check('mybb imported member authors their topic and post',
          num("SELECT COUNT(*) FROM topics WHERE title='%s mybb member topic' AND user_id=%d" % (MARK, bob_id)) == 1
          and num("SELECT COUNT(*) FROM posts WHERE body_bbcode='member post' AND user_id=%d" % bob_id) == 1)
    check('mybb post by a banned member falls to Guest',
          num("SELECT COUNT(*) FROM posts WHERE body_bbcode='banned reply' AND user_id=%d" % guest) == 1)
    check('mybb recount gives the member their post count',
          sql("SELECT posts_count FROM users WHERE id=%d" % bob_id) == '1')
    check('mybb recount filled the topic cells',
          sql("SELECT posts_count FROM topics WHERE title='%s mybb topic A'" % MARK) == '2')
    check('mybb guard mapped every topic and post',
          num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%mybb%%' AND entity='topic'" % SRC) == 4
          and num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%mybb%%' AND entity='post'" % SRC) == 10)
    my_cells = sql("SELECT posts_count,last_post_at,last_post_user_id FROM topics WHERE title LIKE '%s mybb%%' ORDER BY id" % MARK)
    my_forum_cells = sql("SELECT topics_count,posts_count,last_topic_id FROM forums WHERE name LIKE '%s mybb%%' ORDER BY id" % MARK)
    my_member_cells = sql("SELECT id,posts_count FROM users WHERE id IN (%d,%d) ORDER BY id" % (guest, bob_id))
    mybb_user_checks(op, counts, users_before_my)

    run6 = drive(op, start(op, 'mybb', 'mybb_'))
    check('mybb re-run finished', 'Import finished.' in run6, why(run6))
    check('mybb re-run inserts zero rows', rows() == after_my, (after_my, rows()))
    check('mybb re-run adds no guard rows',
          num("SELECT COUNT(*) FROM import_links WHERE source LIKE '%%%s%%mybb%%'" % SRC) == 27)
    check('mybb re-run leaves topic, forum and member cells alone',
          sql("SELECT posts_count,last_post_at,last_post_user_id FROM topics WHERE title LIKE '%s mybb%%' ORDER BY id" % MARK) == my_cells
          and sql("SELECT topics_count,posts_count,last_topic_id FROM forums WHERE name LIKE '%s mybb%%' ORDER BY id" % MARK) == my_forum_cells
          and sql("SELECT id,posts_count FROM users WHERE id IN (%d,%d) ORDER BY id" % (guest, bob_id)) == my_member_cells)
    # --- the connection string and stored credentials (#365) ----------------
    def attempt(host, port='3306', password='retrobb'):
        _, _, form = get(op, '/admin/import')
        _, html = post(op, '/admin/import/test', {
            'csrf': csrf(form), 'source': 'mybb', 'host': host, 'port': port,
            'db': SRC, 'user': 'retrobb', 'pass': password, 'prefix': 'mybb_'})
        return why(html)

    for host in (SRC_HOST + ';dbname=mysql', SRC_HOST + ';unix_socket=/tmp/x', 'a b'):
        said = attempt(host)
        check('a host of %r is refused before connecting' % host, 'host' in said and 'invalid' in said, said)
    closed, denied = attempt(SRC_HOST, port='1'), attempt(SRC_HOST, password='wrong')
    check('a closed port and a refused login read the same',
          closed == denied and 'Could not connect' in closed, (closed, denied))

    counts_page = start(op, 'mybb', 'mybb_')
    get(op, '/admin/import')  # walked away: back at the start
    after = run_step(op, counts_page)
    check('returning to the start drops the source credentials',
          'name="host"' in after and 'Import finished' not in after, why(after))

    counts_page = start(op, 'mybb', 'mybb_')
    sql("INSERT INTO settings (`key`,`value`) VALUES ('import_credential_seconds','1') "
        "ON DUPLICATE KEY UPDATE `value`='1'")
    try:
        time.sleep(2)
        after = run_step(op, counts_page)
        check('expired source credentials are dropped', 'name="host"' in after, why(after))
    finally:
        sql("DELETE FROM settings WHERE `key`='import_credential_seconds'")
    after = run_step(op, counts_page)
    check('and stay dropped', 'name="host"' in after, why(after))

    note('import rows now: users=%d categories=%d forums=%d topics=%d posts=%d' % rows())
finally:
    cleanup()
finish()
