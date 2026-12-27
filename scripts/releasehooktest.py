"""HTTP contract for the live-only release-hook plugin (spec #14, ticket #15).

The plugin ships only on the generated `live` branch, so this suite
materialises `plugins/release-hook/` from `origin/live` into the test worktree
for the run, enables it, runs Database updates to apply its migration, drives
the route over HTTP, and removes the files and every row it made afterwards.
When `origin/live` does not yet carry the plugin it prints a visible SKIP and
exits 0 (the live-only commit precedes this main-branch suite in rollout).
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import BASE, BOARD_CONFIG, ROOT, csrf, get, login, migrate, post, session, sql

PLUGIN_DIR = os.path.join(ROOT, 'plugins', 'release-hook')
TABLE = 'release_hook_announcements'
SECRET = 'a' * 64
WRONG_SECRET = 'b' * 64
AUTHOR = 'rh_author_%d' % os.getpid()
MISSING_AUTHOR = 'rh_missing_%d' % os.getpid()
REPO = 'techwiz18/retrobb'
OTHER_REPO = 'techwiz18/unmapped-%d' % os.getpid()
BOARD_URL = 'https://forum.test/forum'
VALID_TAG = 'v0.0.15-test'
VALID_TITLE = 'Beta v0.0.15 - test release'
VALID_BBCODE = '[b]v0.0.15[/b] - test release notes and upgrade line.'


def live_ref_has_plugin():
    r = subprocess.run(
        ['git', 'ls-tree', '-r', '--name-only', 'origin/live', '--', 'plugins/release-hook'],
        cwd=ROOT, capture_output=True, text=True,
    )
    return r.returncode == 0 and any(
        line.startswith('plugins/release-hook/') for line in r.stdout.splitlines()
    )


if not live_ref_has_plugin():
    note('SKIP releasehooktest: origin/live does not contain plugins/release-hook yet')
    finish()


def q(value):
    return str(value).replace("'", "''")


def materialize():
    if os.path.exists(PLUGIN_DIR):
        shutil.rmtree(PLUGIN_DIR)
    arc = subprocess.run(
        ['git', 'archive', '--format=tar', 'origin/live', 'plugins/release-hook'],
        cwd=ROOT, capture_output=True,
    )
    if arc.returncode != 0:
        raise RuntimeError('git archive origin/live plugins/release-hook failed: '
                           + arc.stderr.decode(errors='replace'))
    untar = subprocess.run(['tar', '-x', '-C', ROOT], input=arc.stdout, capture_output=True)
    if untar.returncode != 0 or not os.path.isfile(os.path.join(PLUGIN_DIR, 'bootstrap.php')):
        raise RuntimeError('could not materialize plugins/release-hook: '
                           + untar.stderr.decode(errors='replace'))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


def header(headers, name):
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return ''


def hook(payload=None, raw=None, secret=None, method='POST'):
    headers = {'Content-Type': 'application/json'}
    if secret is not None:
        headers['X-Release-Hook-Secret'] = secret
    data = raw if raw is not None else json.dumps(payload).encode()
    if method == 'GET':
        data = None
    req = urllib.request.Request(BASE + '/release-hook', data=data, headers=headers, method=method)
    op = urllib.request.build_opener(NoRedirect)
    try:
        r = op.open(req, timeout=15)
        return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()


def json_call(payload=None, raw=None, secret=SECRET):
    status, headers, body = hook(payload, raw=raw, secret=secret)
    try:
        doc = json.loads(body)
    except ValueError:
        doc = None
    return status, headers, body, doc


def is_html_404(status, headers, body):
    return (status == 404 and 'text/html' in header(headers, 'Content-Type').lower()
            and '<html' in body.lower() and '404' in body)


def payload(tag=VALID_TAG, **overrides):
    body = {'repo': REPO, 'tag': tag, 'title': VALID_TITLE, 'bbcode': VALID_BBCODE}
    body.update(overrides)
    return body


def php_value(value):
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return "'" + value.replace('\\', '\\\\').replace("'", "\\'") + "'"
    if isinstance(value, list):
        return '[' + ', '.join(php_value(v) for v in value) + ']'
    if isinstance(value, dict):
        return '[' + ', '.join(
            php_value(str(k)) + ' => ' + php_value(v) for k, v in value.items()
        ) + ']'
    raise TypeError(type(value))


def write_config(release_hook=None, omit=False):
    text = BASE_CFG
    if not omit:
        text = BASE_CFG.replace('\n];', "\n    'release_hook' => " + php_value(release_hook) + ",\n];")
    with open(BOARD_CONFIG, 'w') as fh:
        fh.write(text)
    time.sleep(0.05)


def setting_state(key):
    row = sql("SELECT COUNT(*), COALESCE(MAX(`value`), '') FROM settings WHERE `key`='%s'" % q(key))
    count, _, value = row.partition('\t')
    return int(count or 0), value


def set_setting(key, value):
    sql("INSERT INTO settings (`key`, `value`) VALUES ('%s', '%s') "
        "ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)" % (q(key), q(value)))


def restore_setting(key, state):
    count, value = state
    if count:
        set_setting(key, value)
    else:
        sql("DELETE FROM settings WHERE `key`='%s'" % q(key))


def topic_count():
    return int(sql("SELECT COUNT(*) FROM topics"))


def record_count():
    return int(sql("SELECT COUNT(*) FROM %s" % TABLE))


def table_exists():
    return sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() "
               "AND table_name='%s'" % TABLE) == '1'


def enable_plugin(admin):
    _, _, page = get(admin, '/admin/plugins')
    post(admin, '/admin/plugin/release-hook', {'csrf': csrf(page)})


BASE_CFG = open(BOARD_CONFIG).read()
created_topics = []
before_board_url = setting_state('board_url')
before_flood = setting_state('flood_seconds')
admin = None

try:
    materialize()
    # Start from a clean plugin state so the suite is rerunnable on a kept board.
    sql("DROP TABLE IF EXISTS %s" % TABLE)
    sql("DELETE FROM plugin_migrations WHERE plugin='release-hook'")
    sql("DELETE FROM plugins WHERE name='release-hook'")
    sql("DELETE FROM users WHERE username='%s'" % q(AUTHOR))
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES ('%s', '%s', '!', 'member', 1, NOW())"
        % (q(AUTHOR), q(AUTHOR + '@example.test')))
    author_id = int(sql("SELECT id FROM users WHERE username='%s'" % q(AUTHOR)))
    forum_id = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1"))
    check('fixture author and forum discovered', author_id > 0 and forum_id > 0,
          'author=%s forum=%s' % (author_id, forum_id))

    valid_cfg = {'secret': SECRET, 'author': AUTHOR, 'forums': {REPO: forum_id}}
    set_setting('board_url', BOARD_URL)
    set_setting('flood_seconds', '30')
    write_config(valid_cfg)

    admin = session()
    login(admin, 'admin', 'admin123')

    # --- kill switch: plugin staged disabled -------------------------------
    before_topics = topic_count()
    status, headers, body = hook(payload(), secret=SECRET)
    check('disabled plugin returns 404 HTML', is_html_404(status, headers, body),
          '%s %s' % (status, body[:120]))
    check('disabled plugin leaves no topic', topic_count() == before_topics)

    enable_plugin(admin)
    check('plugin enabled in AdminCP',
          sql("SELECT enabled FROM plugins WHERE name='release-hook'") == '1')

    # --- missing record table: setup check before secret and body -----------
    before_topics = topic_count()
    status, headers, body, doc = json_call(raw=b'{broken', secret=WRONG_SECRET)
    check('missing record table returns 500 server_error',
          status == 500 and doc == {'ok': False, 'error': 'server_error'},
          '%s %s' % (status, body))
    check('setup failure happens before reading request or checking secret',
          status == 500)
    check('missing record table creates nothing', topic_count() == before_topics)

    # --- migration applies during Database updates --------------------------
    migrate(admin)
    check('Database updates creates the record table', table_exists())
    check('Database updates records the plugin migration',
          sql("SELECT COUNT(*) FROM plugin_migrations WHERE plugin='release-hook' "
              "AND file LIKE '%.sql'") == '1')
    columns = sql("SELECT COLUMN_NAME FROM information_schema.columns "
                  "WHERE table_schema=DATABASE() AND table_name='%s' "
                  "ORDER BY ORDINAL_POSITION" % TABLE).split()
    check('record table shape matches the contract',
          columns == ['id', 'repo', 'tag', 'topic_id', 'topic_url', 'created_at'], str(columns))
    index_cols = sql("SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) "
                     "FROM information_schema.statistics WHERE table_schema=DATABASE() "
                     "AND table_name='%s' AND NON_UNIQUE=0 AND INDEX_NAME<>'PRIMARY'" % TABLE)
    check('record table has unique (repo, tag)', index_cols in ('repo,tag', 'tag,repo'), index_cols)

    # --- kill switchers: missing config / blank secret -> 404 HTML ----------
    write_config(omit=True)
    status, headers, body = hook(payload(), secret=SECRET)
    check('missing release_hook config returns 404 HTML', is_html_404(status, headers, body),
          '%s %s' % (status, body[:120]))
    write_config({'secret': '', 'author': AUTHOR, 'forums': {REPO: forum_id}})
    status, headers, body = hook(payload(), secret=SECRET)
    check('blank release_hook secret returns 404 HTML', is_html_404(status, headers, body),
          '%s %s' % (status, body[:120]))
    write_config(valid_cfg)

    # --- setup-first checks (before body parse and secret compare) ----------
    write_config({'secret': SECRET, 'author': MISSING_AUTHOR, 'forums': {REPO: forum_id}})
    status, headers, body, doc = json_call(raw=b'{broken', secret=WRONG_SECRET)
    check('missing configured author returns 500 server_error',
          status == 500 and doc == {'ok': False, 'error': 'server_error'},
          '%s %s' % (status, body))

    write_config({'secret': SECRET, 'author': AUTHOR, 'forums': {REPO: 999999}})
    status, headers, body, doc = json_call(payload(), secret=WRONG_SECRET)
    check('missing configured forum returns 500 server_error',
          status == 500 and doc == {'ok': False, 'error': 'server_error'},
          '%s %s' % (status, body))

    write_config(valid_cfg)
    set_setting('board_url', '')
    status, headers, body, doc = json_call(payload(), secret=WRONG_SECRET)
    check('blank Board URL returns 500 server_error',
          status == 500 and doc == {'ok': False, 'error': 'server_error'},
          '%s %s' % (status, body))
    set_setting('board_url', '/forum')
    status, headers, body, doc = json_call(payload(), secret=WRONG_SECRET)
    check('non-absolute Board URL returns 500 server_error',
          status == 500 and doc == {'ok': False, 'error': 'server_error'},
          '%s %s' % (status, body))
    set_setting('board_url', BOARD_URL)
    check('setup failures leave no topic or record',
          topic_count() == before_topics and record_count() == 0)

    # --- secret auth ---------------------------------------------------------
    before_topics = topic_count()
    status, headers, body, doc = json_call(payload(), secret=WRONG_SECRET)
    check('wrong secret returns 403 forbidden JSON',
          status == 403 and doc == {'ok': False, 'error': 'forbidden'}
          and 'application/json' in header(headers, 'Content-Type').lower(),
          '%s %s' % (status, body))
    status, headers, body, doc = json_call(payload(), secret=None)
    check('missing secret header returns 403 forbidden JSON',
          status == 403 and doc == {'ok': False, 'error': 'forbidden'},
          '%s %s' % (status, body))
    check('auth failures create nothing',
          topic_count() == before_topics and record_count() == 0)

    # --- JSON validation -----------------------------------------------------
    for label, raw in [('broken JSON', b'{'), ('JSON array', b'[]'), ('JSON scalar', b'null')]:
        status, headers, body, doc = json_call(raw=raw, secret=SECRET)
        check('%s returns 400 bad_json' % label,
              status == 400 and doc == {'ok': False, 'error': 'bad_json'}
              and 'application/json' in header(headers, 'Content-Type').lower(),
              '%s %s' % (status, body))

    # --- field validation ----------------------------------------------------
    invalid_cases = [
        ('unmapped repo', payload(repo=OTHER_REPO), 'repo'),
        ('missing repo', {k: v for k, v in payload().items() if k != 'repo'}, 'repo'),
        ('missing tag', {k: v for k, v in payload().items() if k != 'tag'}, 'tag'),
        ('blank tag', payload(tag='   '), 'tag'),
        ('overlong tag', payload(tag='t' * 101), 'tag'),
        ('missing title', {k: v for k, v in payload().items() if k != 'title'}, 'title'),
        ('short title', payload(title='ab'), 'title'),
        ('overlong title', payload(title='t' * 121), 'title'),
        ('missing bbcode', {k: v for k, v in payload().items() if k != 'bbcode'}, 'bbcode'),
        ('short bbcode', payload(bbcode='x'), 'bbcode'),
        ('overlong bbcode', payload(bbcode='x' * 20001), 'bbcode'),
    ]
    before_topics = topic_count()
    for label, bad, field in invalid_cases:
        status, headers, body, doc = json_call(bad, secret=SECRET)
        check('%s returns 422 invalid_input naming %s' % (label, field),
              status == 422 and doc == {'ok': False, 'error': 'invalid_input', 'field': field},
              '%s %s' % (status, body))
    check('invalid input is never shortened, guessed, or recorded',
          topic_count() == before_topics and record_count() == 0)

    # --- success, record, and idempotency -----------------------------------
    before_topics = topic_count()
    before_records = record_count()
    status, headers, body, doc = json_call(payload(), secret=SECRET)
    check('valid call returns 201 {ok, topic_id, url}',
          status == 201 and isinstance(doc, dict) and doc.get('ok') is True
          and isinstance(doc.get('topic_id'), int) and doc['topic_id'] > 0
          and isinstance(doc.get('url'), str),
          '%s %s' % (status, body))
    topic_id = doc['topic_id'] if isinstance(doc, dict) else 0
    saved_url = doc.get('url', '') if isinstance(doc, dict) else ''
    if topic_id > 0:
        created_topics.append(topic_id)
    check('success returns absolute URL under configured Board URL',
          saved_url.startswith(BOARD_URL.rstrip('/') + '/topic/')
          and saved_url.endswith('.t%d' % topic_id), saved_url)
    path = urllib.parse.urlparse(saved_url).path
    if path.startswith('/forum/'):
        path = path[len('/forum'):]
    page_status, _, page = get(session(), path)
    check('returned topic URL renders', page_status == 200 and VALID_TITLE in page,
          '%s %s' % (page_status, path))

    topic_row = sql("SELECT forum_id, user_id, title FROM topics WHERE id=%d" % topic_id).split('\t')
    check('topic is in the mapped forum, configured author, exact title',
          topic_row == [str(forum_id), str(author_id), VALID_TITLE], str(topic_row))
    post_row = sql("SELECT body_bbcode FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % topic_id)
    check('topic body is the submitted BBCode unchanged', post_row == VALID_BBCODE, post_row)
    rec_row = sql("SELECT repo, tag, topic_id, topic_url FROM %s "
                  "WHERE repo='%s' AND tag='%s'" % (TABLE, q(REPO), q(VALID_TAG))).split('\t')
    check('one record row stores repo, tag, topic id and URL',
          rec_row == [REPO, VALID_TAG, str(topic_id), saved_url], str(rec_row))
    check('valid call created exactly one topic and one record',
          topic_count() == before_topics + 1 and record_count() == before_records + 1)

    # Immediate repeat with different copy: 409, no edit, no second topic.
    repeat = payload(title='A different title', bbcode='A different body')
    status, headers, body, doc = json_call(repeat, secret=SECRET)
    check('repeat with different copy returns 409 already_announced',
          status == 409 and doc == {'ok': False, 'error': 'already_announced',
                                    'topic_id': topic_id, 'url': saved_url},
          '%s %s' % (status, body))
    check('repeat creates no second topic or record and never edits the topic',
          topic_count() == before_topics + 1 and record_count() == before_records + 1
          and sql("SELECT title FROM topics WHERE id=%d" % topic_id) == VALID_TITLE
          and sql("SELECT body_bbcode FROM posts WHERE topic_id=%d ORDER BY id LIMIT 1" % topic_id) == VALID_BBCODE)

    # Different tag inside the flood window: 429 with Retry-After, no row.
    next_tag = VALID_TAG + '-next'
    status, headers, body, doc = json_call(payload(tag=next_tag), secret=SECRET)
    retry_after = header(headers, 'Retry-After')
    check('different tag during flood returns 429 rate_limited',
          status == 429 and isinstance(doc, dict) and doc.get('ok') is False
          and doc.get('error') == 'rate_limited'
          and isinstance(doc.get('retry_after'), int) and doc['retry_after'] > 0
          and retry_after == str(doc['retry_after']),
          '%s %s Retry-After=%s' % (status, body, retry_after))
    check('flood refusal creates no topic and no record',
          topic_count() == before_topics + 1 and record_count() == before_records + 1
          and sql("SELECT COUNT(*) FROM %s WHERE repo='%s' AND tag='%s'"
                  % (TABLE, q(REPO), q(next_tag))) == '0')
    status, headers, body, doc = json_call(payload(), secret=SECRET)
    check('repeat of the first tag still returns 409, not 429',
          status == 409 and doc == {'ok': False, 'error': 'already_announced',
                                    'topic_id': topic_id, 'url': saved_url},
          '%s %s' % (status, body))

    # Purged topic: record and stored URL still answer 409 with the link.
    sql("DELETE FROM posts WHERE topic_id=%d" % topic_id)
    sql("DELETE FROM topics WHERE id=%d" % topic_id)
    check('test topic is hard-purged', sql("SELECT COUNT(*) FROM topics WHERE id=%d" % topic_id) == '0')
    status, headers, body, doc = json_call(payload(), secret=SECRET)
    check('purged topic still returns 409 with the stored URL',
          status == 409 and doc == {'ok': False, 'error': 'already_announced',
                                    'topic_id': topic_id, 'url': saved_url},
          '%s %s' % (status, body))
    check('purged-topic repeat posts nothing',
          topic_count() == before_topics and sql("SELECT COUNT(*) FROM %s "
          "WHERE repo='%s' AND tag='%s'" % (TABLE, q(REPO), q(VALID_TAG))) == '1')

    # Pre-existing record for a tag: duplicate path returns 409, never 500.
    pre_tag = 'v0.0.0-preexisting'
    pre_id = 900015
    pre_url = BOARD_URL.rstrip('/') + '/topic/old-release.t%d' % pre_id
    sql("INSERT INTO %s (repo, tag, topic_id, topic_url, created_at) "
        "VALUES ('%s', '%s', %d, '%s', NOW())"
        % (TABLE, q(REPO), q(pre_tag), pre_id, q(pre_url)))
    status, headers, body, doc = json_call(payload(tag=pre_tag), secret=SECRET)
    check('pre-existing record returns 409 not 500',
          status == 409 and doc == {'ok': False, 'error': 'already_announced',
                                    'topic_id': pre_id, 'url': pre_url},
          '%s %s' % (status, body))
    check('pre-existing record posts no topic',
          topic_count() == before_topics)

    # POST only.
    status, headers, body = hook(method='GET')
    check('GET /release-hook returns 404 HTML', is_html_404(status, headers, body),
          '%s %s' % (status, body[:120]))
finally:
    try:
        with open(BOARD_CONFIG, 'w') as fh:
            fh.write(BASE_CFG)
    except OSError:
        pass
    try:
        restore_setting('board_url', before_board_url)
        restore_setting('flood_seconds', before_flood)
    except Exception:
        pass
    for tid in created_topics:
        try:
            sql("DELETE FROM posts WHERE topic_id=%d" % tid)
            sql("DELETE FROM topics WHERE id=%d" % tid)
        except Exception:
            pass
    try:
        sql("DROP TABLE IF EXISTS %s" % TABLE)
        sql("DELETE FROM plugin_migrations WHERE plugin='release-hook'")
        sql("DELETE FROM plugins WHERE name='release-hook'")
        sql("DELETE FROM users WHERE username='%s'" % q(AUTHOR))
    except Exception:
        pass
    shutil.rmtree(PLUGIN_DIR, ignore_errors=True)

finish()
