"""Forms submit where they say they do (HTTP).

A POST form without an `action` goes to whatever URL rendered the page. Pages
here also render at other routes after a refusal, so the submission landed on
the wrong handler: "request a fresh one" on an expired reset link never sent a
mail. `submit()` resolves the target the way a browser does, so these checks
follow the form instead of naming the route. The static half (every POST form
has an action) is in hygienecheck.
"""
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE, get, login, session, sql

MEMBER = 'zz_formaction'
PASSWORD = 'zzform-pass1'
TITLE = 'zz formaction topic'
DEAD = 'f' * 64


class Forms(HTMLParser):
    """Every form on a page: its attributes and its default field values."""

    def __init__(self):
        super().__init__()
        self.forms = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'form':
            self.forms.append({'attrs': a, 'fields': {}, 'names': set()})
        elif self.forms and a.get('name'):
            form = self.forms[-1]
            form['names'].add(a['name'])
            if tag == 'input' and a.get('type') == 'hidden':
                form['fields'][a['name']] = a.get('value') or ''


def submit(op, page, names, fields):
    """Fill in the POST form holding `names` and send it where a browser would.

    `page` is (status, url, html). Returns the resulting (status, url, html)."""
    _, url, html = page
    parser = Forms()
    parser.feed(html)
    form = next((f for f in parser.forms if set(names) <= f['names']
                 and f['attrs'].get('method', '').lower() == 'post'), None)
    if form is None:
        return 0, url, 'no POST form with ' + ', '.join(names)
    target = urllib.parse.urljoin(url, form['attrs'].get('action') or url)
    data = urllib.parse.urlencode(dict(form['fields'], **fields), doseq=True).encode()
    try:
        r = op.open(urllib.request.Request(target, data=data))
        return r.status, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, target, e.read().decode()


def path_of(url):
    return urllib.parse.urlsplit(url).path


def member_id():
    return sql("SELECT id FROM users WHERE username='%s'" % MEMBER)


def live_links():
    return sql("SELECT COUNT(*) FROM password_resets WHERE used_at IS NULL"
               " AND user_id=%s" % member_id())


def topic_ids():
    return sql("SELECT id FROM topics WHERE title LIKE '%s%%' ORDER BY id" % TITLE).split()


def cleanup():
    for tid in topic_ids():
        sql('DELETE FROM reports WHERE topic_id=%s' % tid)
        sql('DELETE FROM posts WHERE topic_id=%s' % tid)
        sql('DELETE FROM topics WHERE id=%s' % tid)
    uid = member_id()
    if uid:
        sql("DELETE FROM pms WHERE recipient_id=%s" % uid)
        sql('DELETE FROM password_resets WHERE user_id=%s' % uid)
        sql('DELETE FROM users WHERE id=%s' % uid)


cleanup()
provider = sql("SELECT `value` FROM settings WHERE `key`='captcha_provider'")
sql("DELETE FROM settings WHERE `key`='captcha_provider'")
try:
    # --- registration keeps the page it should return to -------------------
    visitor = session()
    page = get(visitor, '/register?next=' + urllib.parse.quote('/members'))
    bad = submit(visitor, page, ['username', 'email'],
                 {'username': MEMBER, 'email': 'zzform@example.com', 'password': 'short'})
    check('a refused registration creates nobody', not member_id())
    done = submit(visitor, bad, ['username', 'email'],
                  {'username': MEMBER, 'email': 'zzform@example.com', 'password': PASSWORD})
    check('registration still works after a refusal', member_id() != '', done[1])
    check('registration returns to next, even after a refusal',
          path_of(done[1]) == path_of(BASE + '/members'), done[1])

    # --- the reset flow ----------------------------------------------------
    guest = session()
    expired = get(guest, '/reset-password?token=' + DEAD)
    check('an expired link offers a fresh one', 'request a fresh one' in expired[2])
    sent = submit(guest, expired, ['login'], {'login': MEMBER})
    check('asking for a fresh link from an expired one issues it', live_links() == '1', live_links())
    check('asking for a fresh link says it is on its way', 'on its way' in sent[2], sent[1])

    # The same page renders again when the link dies between opening and saving.
    dying = session()
    raw = 'e' * 64
    sql("UPDATE password_resets SET token_hash=SHA2('%s',256) WHERE user_id=%s AND used_at IS NULL"
        % (raw, member_id()))
    page = get(dying, '/reset-password?token=' + raw)
    mismatch = submit(dying, page, ['password', 'password2'],
                      {'password': PASSWORD + 'x', 'password2': 'different-pass'})
    check('a mismatched password keeps the reset form', 'do not match' in mismatch[2])
    sql('UPDATE password_resets SET used_at=NOW() WHERE user_id=%s' % member_id())
    dead = submit(dying, mismatch, ['password', 'password2'],
                  {'password': PASSWORD + 'x', 'password2': PASSWORD + 'x'})
    check('a link that died while open offers a fresh one', 'request a fresh one' in dead[2])
    submit(dying, dead, ['login'], {'login': MEMBER})
    check('asking again from there issues a link', live_links() == '1', live_links())

    sql("UPDATE password_resets SET token_hash=SHA2('%s',256) WHERE user_id=%s AND used_at IS NULL"
        % (raw, member_id()))
    page = get(dying, '/reset-password?token=' + raw)
    done = submit(dying, page, ['password', 'password2'],
                  {'password': PASSWORD + 'x', 'password2': PASSWORD + 'x'})
    check('a live link sets the password', 'log in with the new one' in done[2], done[1])

    # --- forms on pages keyed by an id reach the right record --------------
    admin = session()
    login(admin, 'admin', 'admin123')
    forum = sql('SELECT forum_id FROM topics ORDER BY id LIMIT 1')
    for suffix in (' one', ' two'):
        submit(admin, get(admin, '/new-topic/' + forum), ['title', 'body'],
               {'title': TITLE + suffix, 'body': 'first body'})
    made = topic_ids()
    if check('the new-topic form creates topics', len(made) == 2, made):
        one, two = made
        first = sql('SELECT MIN(id) FROM posts WHERE topic_id=' + one)
        submit(admin, get(admin, '/post/%s/edit' % first), ['title', 'body'],
               {'title': TITLE + ' edited', 'body': 'edited body'})
        check('the edit form saves that post',
              sql('SELECT body_bbcode FROM posts WHERE id=' + first) == 'edited body')

        # A reply by the member, so there is something to split off and report.
        sql("INSERT INTO posts (topic_id, user_id, body_bbcode, body_html, created_at)"
            " VALUES (%s, %s, 'zz reply body', 'zz reply body', NOW())" % (one, member_id()))
        reply = sql("SELECT id FROM posts WHERE topic_id=%s AND user_id=%s" % (one, member_id()))
        submit(admin, get(admin, '/post/%s/report' % reply), ['reason'], {'reason': 'zz probe'})
        check('the report form reports that post',
              sql('SELECT COUNT(*) FROM reports WHERE post_id=' + reply) == '1')

        submit(admin, get(admin, '/topic/%s/split' % one), ['post_ids[]', 'title'],
               {'title': TITLE + ' split', 'post_ids[]': reply})
        moved = sql('SELECT topic_id FROM posts WHERE id=' + reply)
        check('the split form moves the ticked post out', moved not in ('', one), moved)

        other = sql('SELECT forum_id FROM topics WHERE forum_id<>%s ORDER BY id LIMIT 1' % forum)
        submit(admin, get(admin, '/topic/%s/move' % two), ['forum_id'], {'forum_id': other})
        check('the move form moves that topic',
              sql('SELECT forum_id FROM topics WHERE id=' + two) == other)

        query = '/topic/%s/merge?q=%s' % (moved, urllib.parse.quote(TITLE))
        submit(admin, get(admin, query), ['target'], {'target': one})
        check('the merge form works from a search',
              sql('SELECT topic_id FROM posts WHERE id=' + reply) == one)

    # --- messages and the profile page -------------------------------------
    page = get(admin, '/pm/new?to=nobody_zz')
    refused = submit(admin, page, ['to', 'subject'],
                     {'to': 'nobody_zz', 'subject': 'zz', 'body': 'zz body'})
    check('an unknown recipient is refused', 'Recipient not found' in refused[2])
    submit(admin, refused, ['to', 'subject'], {'to': MEMBER, 'subject': 'zz', 'body': 'zz body'})
    check('the corrected message is sent',
          sql('SELECT COUNT(*) FROM pms WHERE recipient_id=' + member_id()) == '1')

    member = session()
    login(member, MEMBER, PASSWORD + 'x')
    submit(member, get(member, '/settings/profile'), ['email', 'bio'],
           {'email': 'zzform@example.com', 'bio': 'zz bio'})
    check('the profile form saves',
          sql('SELECT bio FROM users WHERE id=' + member_id()) == 'zz bio')
    submit(member, get(member, '/settings/profile'), ['current', 'new', 'new2'],
           {'current': PASSWORD + 'x', 'new': PASSWORD, 'new2': PASSWORD})
    again = session()
    login(again, MEMBER, PASSWORD)
    check('the password form saves', 'Log out' in get(again, '/')[2])
finally:
    cleanup()
    if provider:
        sql("INSERT INTO settings (`key`, `value`) VALUES ('captcha_provider','%s')"
            " ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)" % provider)

check('the probe leaves nothing behind', not member_id() and not topic_ids())
finish()
