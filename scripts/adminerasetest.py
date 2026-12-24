"""AdminCP: erase a member on request (issue #188, spec #184, ADR 0008).

An admin erases a member from AdminCP Users: a confirmation page, a typed
username, then the core routine runs at once. Staff targets need a super admin;
a super admin, yourself and the Deleted user are never erasable here.

Self-contained: every fixture carries the zzera188 prefix and is removed in the
finally block, along with the modlog rows the erasures wrote.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import session, get, post, csrf, login, sql

P = 'zzera188'
FORUM = sql("SELECT id FROM forums ORDER BY id LIMIT 1")


def num(query):
    try:
        return int(sql(query).split('\t')[0])
    except (ValueError, IndexError):
        return -1


def mkuser(name, group, is_super=0):
    sql("INSERT INTO users (username, email, password_hash, user_group, is_super, email_verified, created_at) "
        "SELECT '%s', '%s@example.com', password_hash, '%s', %d, 1, NOW() FROM users WHERE username='dialup_dan'"
        % (name, name, group, is_super))
    return num("SELECT id FROM users WHERE username='%s'" % name)


def exists(uid):
    return num("SELECT COUNT(*) FROM users WHERE id=%d" % uid) == 1


def erase_logs():
    return num("SELECT COUNT(*) FROM modlog WHERE action='erase_member'")


def confirm_form(op, uid):
    return get(op, '/admin/user/%d/erase' % uid)


def submit(op, uid, typed):
    """POST the erase form with a fresh token; returns (final url, html)."""
    page = confirm_form(op, uid)[2]
    return post(op, '/admin/user/%d/erase' % uid, {'csrf': csrf(page), 'username': typed})


def cleanup():
    uids = [x for x in sql("SELECT id FROM users WHERE username LIKE '%s%%'" % P).splitlines() if x]
    inu = ','.join(uids) or '0'
    sql("DELETE FROM topics WHERE title LIKE '%s %%'" % P)
    sql("DELETE FROM modlog WHERE action='erase_member' AND created_at > NOW() - INTERVAL 1 HOUR")
    sql("DELETE FROM modlog WHERE actor_id IN (%s)" % inu)
    sql("DELETE FROM users WHERE username LIKE '%s%%'" % P)


cleanup()
try:
    admin = mkuser(P + '_admin', 'admin')
    boss = mkuser(P + '_super', 'admin', 1)
    victim = mkuser(P + '_victim', 'member')
    victim2 = mkuser(P + '_victim2', 'member')
    staff_mod = mkuser(P + '_mod', 'mod')
    staff_mod2 = mkuser(P + '_mod2', 'mod')
    other_admin = mkuser(P + '_admin2', 'admin')
    sentinel = num("SELECT id FROM users WHERE user_group='deleted' LIMIT 1")
    sql("INSERT INTO topics (forum_id, user_id, title, created_at, last_post_at) "
        "VALUES (%s, %d, '%s topic', NOW(), NOW())" % (FORUM, victim, P))
    topic = num("SELECT id FROM topics WHERE title='%s topic'" % P)

    a, s, m, g = session(), session(), session(), session()
    login(a, P + '_admin', 'password123')
    login(s, P + '_super', 'password123')
    login(m, P + '_mod', 'password123')

    # --- who can reach it ---------------------------------------------------
    check('guest cannot open the confirmation page',
          get(g, '/admin/user/%d/erase' % victim)[0] in (302, 403)
          and 'Erase' not in get(g, '/admin/user/%d/erase' % victim)[2])
    check('moderator is refused the confirmation page', confirm_form(m, victim)[0] == 403)

    # --- Users list offers the action ----------------------------------------
    users = get(a, '/admin/users')[2]
    check('Users list links to the confirmation page for a member',
          '/admin/user/%d/erase' % victim in users)
    check('Users list has no erase link for yourself', '/admin/user/%d/erase' % admin not in users)
    check('Users list has no erase link for a super admin', '/admin/user/%d/erase' % boss not in users)
    check('non-super admin sees no erase link for a moderator',
          '/admin/user/%d/erase' % staff_mod not in users)
    check('super admin sees an erase link for a moderator',
          '/admin/user/%d/erase' % staff_mod in get(s, '/admin/users')[2])

    # --- the confirmation page ----------------------------------------------
    st, _, page = confirm_form(a, victim)
    check('confirmation page renders', st == 200)
    check('confirmation names the member', P + '_victim' in page)
    check('confirmation says content stays under Deleted user', 'Deleted user' in page)
    check('confirmation says it cannot be undone', 'cannot be undone' in page)
    check('confirmation asks for the username', 'name="username"' in page)

    # --- wrong username does nothing ----------------------------------------
    logs = erase_logs()
    for typed in ('', 'someone else', P + '_VICTIM2', P + '_victimx'):
        submit(a, victim, typed)
    check('wrong username leaves the member', exists(victim))
    check('wrong username keeps their topic', num("SELECT user_id FROM topics WHERE id=%d" % topic) == victim)
    check('wrong username logs nothing', erase_logs() == logs)
    check('wrong username explains itself and stays on the confirmation page',
          'did not match' in submit(a, victim, 'nope')[1])

    # --- stale token ---------------------------------------------------------
    r = post(a, '/admin/user/%d/erase' % victim, {'csrf': 'stale', 'username': P + '_victim'})
    check('stale token erases nothing', exists(victim), r[0])

    # --- the right username erases at once -----------------------------------
    url, html = submit(a, victim, P + '_victim')
    check('erase returns to the Users list', url.endswith('/admin/users'), url)
    check('the member is gone', not exists(victim))
    check('their topic now belongs to the Deleted user',
          num("SELECT user_id FROM topics WHERE id=%d" % topic) == sentinel)
    check('success is flashed', 'Deleted user' in html and 'erased' in html.lower())
    check('the erasure is logged against the acting admin',
          num("SELECT COUNT(*) FROM modlog WHERE action='erase_member' AND actor_id=%d" % admin) == 1)
    check('the log entry holds no username',
          num("SELECT COUNT(*) FROM modlog WHERE action='erase_member' AND detail LIKE '%%%s%%'" % P) == 0)
    st, gone_url, gone_html = confirm_form(a, victim)
    check('the confirmation page for a gone member returns to the list',
          st == 200 and gone_url.endswith('/admin/users') and 'no longer exists' in gone_html, gone_url)

    # --- protections ----------------------------------------------------------
    check('yourself: no confirmation page', confirm_form(a, admin)[1].endswith('/admin/users'))
    res = submit(a, admin, P + '_admin')
    check('yourself: POST erases nothing', exists(admin))
    check('yourself: points at self-service', 'own account' in res[1])

    check('super admin target: no confirmation page for an admin', confirm_form(a, boss)[1].endswith('/admin/users'))
    check('super admin target: no confirmation page for a super admin', confirm_form(s, boss)[1].endswith('/admin/users'))
    res = submit(a, boss, P + '_super')
    check('super admin target: POST erases nothing', exists(boss))
    check('super admin target: reason shown', 'super admin' in res[1].lower())

    sentinel_logs = erase_logs()
    submit(a, sentinel, 'Deleted user')
    check('the Deleted user cannot be erased', exists(sentinel) and erase_logs() == sentinel_logs)

    # --- staff targets --------------------------------------------------------
    submit(a, staff_mod, P + '_mod')
    res = submit(a, staff_mod, P + '_mod')
    check('non-super admin cannot erase a moderator', exists(staff_mod))
    check('non-super admin refusal says a super admin is needed', 'needs a super admin' in res[1])
    sql("INSERT INTO topics (forum_id, user_id, title, created_at, last_post_at) "
        "VALUES (%s, %d, '%s modtopic', NOW(), NOW())" % (FORUM, staff_mod2, P))
    submit(s, staff_mod2, P + '_mod2')
    check('super admin can erase a moderator', not exists(staff_mod2))
    submit(s, other_admin, P + '_admin2')
    check('super admin can erase a (non-super) admin', not exists(other_admin))
finally:
    cleanup()

finish()
