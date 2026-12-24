"""The Deleted user sentinel (issue #186, spec #184).

Erasure re-attributes content to one shared, locked account. This suite proves
the foundation over HTTP and the database: the Database update creates exactly
one such row (idempotent), renames a real member who already holds the name,
registration refuses the reserved name in any case, and the account is absent
from every member listing, cannot be signed in to, banned or promoted.

Self-contained: it restores the board to a migrated state and removes every
fixture it makes, including the topic it posts for the mention probe.
"""
import os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql, migrate

NAME = 'Deleted user'
STAMP = str(int(time.time()))
FORUM = 3

admin, member, guest = session(), session(), session()
login(admin, 'admin', 'admin123')


def num(query):
    try:
        return int(sql(query).split('\t')[0])
    except (ValueError, IndexError):
        return -1


def sentinel_id():
    return num("SELECT id FROM users WHERE user_group='deleted' ORDER BY id LIMIT 1")


def sentinel_rows():
    return num("SELECT COUNT(*) FROM users WHERE LOWER(username)=LOWER('%s')" % NAME)


def register(username, email):
    op = session()
    html = get(op, '/register')[2]
    return post(op, '/register', {'csrf': csrf(html), 'username': username,
                                  'email': email, 'password': 'zzpass1234'})[1]


fixtures = []
try:
    # --- the Database update creates it, once ------------------------------
    migrate(admin)
    check('update creates the sentinel', sentinel_rows() == 1)
    sid = sentinel_id()
    check('sentinel sits in the non-signing group', sid > 0)
    check('sentinel group is not a staff group',
          num("SELECT COUNT(*) FROM users WHERE id=%d AND user_group IN ('admin','mod','member')" % sid) == 0)
    check('sentinel has an unusable password',
          sql("SELECT password_hash FROM users WHERE id=%d" % sid) != ''
          and not sql("SELECT password_hash FROM users WHERE id=%d" % sid).startswith('$'))
    migrate(admin)
    check('second update leaves exactly one sentinel', sentinel_rows() == 1)
    check('sentinel keeps its id across updates', sentinel_id() == sid)

    # --- a pre-existing member holding the name is renamed -----------------
    sql("DELETE FROM users WHERE id=%d" % sid)
    sql("INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) "
        "VALUES ('deleted USER', 'dutest%s@example.com', 'x', 'member', 1, NOW())" % STAMP)
    squatter = num("SELECT id FROM users WHERE username='deleted USER'")
    fixtures.append(squatter)
    migrate(admin)
    check('squatter is renamed with a random number',
          re.fullmatch(r'(?i)deleted user \d+', sql("SELECT username FROM users WHERE id=%d" % squatter)) is not None,
          sql("SELECT username FROM users WHERE id=%d" % squatter))
    check('squatter keeps member group',
          sql("SELECT user_group FROM users WHERE id=%d" % squatter) == 'member')
    check('sentinel still created after the rename', sentinel_rows() == 1 and sentinel_id() > 0)
    sid = sentinel_id()
    sql("DELETE FROM users WHERE id=%d" % squatter)
    fixtures.remove(squatter)

    # --- registration refuses the reserved name, any case ------------------
    # With the sentinel absent, only the reserved-name rule can refuse it.
    sql("DELETE FROM users WHERE id=%d" % sid)
    for i, variant in enumerate((NAME, 'DELETED USER', 'deleted user', 'dElEtEd UsEr')):
        email = 'dureg%s%d@example.com' % (STAMP, i)
        register(variant, email)
        check('register "%s" refused' % variant,
              num("SELECT COUNT(*) FROM users WHERE email='%s'" % email) == 0)
    migrate(admin)
    sid = sentinel_id()
    check('sentinel restored', sid > 0 and sentinel_rows() == 1)

    # --- absent from every listing -----------------------------------------
    check('members list omits the sentinel', NAME not in get(guest, '/members')[2])
    check('AdminCP Users list omits the sentinel', NAME not in get(admin, '/admin/users')[2])
    check('search results link no sentinel profile', '.u%d"' % sid not in get(guest, '/search?q=' + NAME.replace(' ', '+'))[2])
    check('board index stats omit the sentinel', NAME not in get(guest, '/')[2])

    # --- mention autocomplete never resolves it ----------------------------
    login(member, 'dialup_dan', 'password123')
    html = get(member, '/new-topic/%d' % FORUM)[2]
    before = num("SELECT COUNT(*) FROM notifications WHERE user_id=%d" % sid)
    url, page = post(member, '/new-topic/%d' % FORUM,
                     {'csrf': csrf(html), 'title': 'dutest mention ' + STAMP,
                      'body': 'hello @%s from dutest %s' % (NAME, STAMP)})
    check('mention of the sentinel notifies nobody',
          num("SELECT COUNT(*) FROM notifications WHERE user_id=%d" % sid) == before)
    check('mention of the sentinel is not linked',
          ('>%s</a>' % NAME) not in page and ('>%s</a>' % NAME) not in get(guest, url)[2])

    # --- cannot be signed in to --------------------------------------------
    attempt = session()
    for secret in ('password123', 'admin123', ''):
        page = post(attempt, '/login', {'csrf': csrf(get(attempt, '/login')[2]),
                                        'login': NAME, 'password': secret})[1]
    check('sign-in as the sentinel is refused', 'Log out' not in get(attempt, '/')[2])

    # --- cannot be banned, edited or promoted ------------------------------
    pid = '/members/%d' % sid
    token = csrf(get(admin, '/admin/users')[2])
    post(admin, pid + '/ban', {'csrf': token, 'reason': 'dutest ban', 'days': ''})
    check('a ban on the sentinel is refused',
          num("SELECT COUNT(*) FROM bans WHERE user_id=%d" % sid) == 0)
    post(admin, '/admin/user/%d/group' % sid, {'csrf': token, 'group': 'admin'})
    check('promoting the sentinel is refused',
          sql("SELECT user_group FROM users WHERE id=%d" % sid) == 'deleted')
    post(admin, '/admin/user/%d/super' % sid, {'csrf': token})
    check('making the sentinel super is refused',
          num("SELECT is_super FROM users WHERE id=%d" % sid) == 0)
    post(admin, pid + '/warn', {'csrf': token, 'reason': 'dutest warn'})
    check('a warning on the sentinel is refused',
          num("SELECT COUNT(*) FROM warnings WHERE user_id=%d" % sid) == 0)
finally:
    for f in fixtures:
        sql("DELETE FROM users WHERE id=%d" % f)
    sql("DELETE FROM topics WHERE title='dutest mention %s'" % STAMP)
    sql("DELETE FROM bans WHERE reason='dutest ban'")
    sql("DELETE FROM users WHERE email LIKE 'dureg%@example.com' OR email LIKE 'dutest%@example.com'")
    migrate(admin)
finish()
