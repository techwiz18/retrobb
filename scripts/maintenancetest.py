"""Board-wide closed state (#63): non-staff get a 503 notice on every board
route; staff browse normally; sign-in and static assets stay reachable and
reopening takes effect on the next request."""
import os, re, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import BASE as base, session, get, post, csrf, login, sql

MSG = 'Back after the nightly rebuild — sorry for the pause.'

def fetch(op, path):
    """(status, headers, body): HTTP errors return their code, not an exception."""
    try:
        r = op.open(base + path)
        return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()

def save_settings(op, fields):
    _, _, page = get(op, '/admin/settings')
    post(op, '/admin/settings', dict(fields, csrf=csrf(page), **{'return': 'settings'}))

def setting(key):
    return sql("SELECT `value` FROM settings WHERE `key`='%s'" % key)

admin = session()
login(admin, 'admin', 'admin123')
member = session()
login(member, 'Guest_2003', 'password123')
mod = session()
login(mod, 'PixelMod', 'password123')

_, _, page = get(admin, '/admin/settings')
prior_closed = re.search(r'name="board_closed"[^>]*checked', page) is not None
prior_msg = (re.search(r'<textarea name="board_closed_message"[^>]*>(.*?)</textarea>', page, re.S) or [None, ''])[1]
check('settings page carries the close toggle and message',
      'name="board_closed"' in page and 'name="board_closed_message"' in page)

status, _, home = fetch(admin, '/')
check('board starts open', status == 200, status)
tm = re.search(r'/topic/([a-z0-9\-]+)\.t(\d+)', home)
fm = re.search(r'/forum/([a-z0-9\-]+)\.f(\d+)', home)
check('board has a topic and a forum to probe', bool(tm and fm))
topic = '/topic/%s.t%s' % (tm.group(1), tm.group(2)) if tm else '/'
forum = '/forum/%s.f%s' % (fm.group(1), fm.group(2)) if fm else '/'

try:
    save_settings(admin, {'board_closed': '1', 'board_closed_message': MSG})
    check('closing stores the flag', setting('board_closed') == '1', setting('board_closed'))
    check('closing is modlogged', sql('SELECT action FROM modlog ORDER BY id DESC LIMIT 1') == 'board_closed',
          sql('SELECT action FROM modlog ORDER BY id DESC LIMIT 1'))

    guest = session()
    status, headers, body = fetch(guest, '/')
    check('guest gets the notice with 503', status == 503, status)
    check('notice sends Retry-After', (headers.get('Retry-After') or '') != '', headers.get('Retry-After'))
    check('notice shows the configured message', MSG in body)
    check('notice leaks no board content', not re.search(r'href="[^"]*/topic/', body))
    status, _, login_page = fetch(guest, '/login')
    check('sign-in stays reachable', status == 200 and 'name="password"' in login_page, status)
    for path, label in [(topic, 'topic'), (forum, 'forum'), ('/members/admin.u1', 'profile'),
                        ('/search', 'search'), ('/pm', 'PM'), ('/some-plugin/route', 'plugin route')]:
        status = fetch(guest, path)[0]
        check('guest notice on %s route' % label, status == 503, status)
    status, _, css = fetch(guest, '/assets/style-retro.css')
    check('static assets are unaffected', status == 200 and '--' in css, status)

    status, _, body = fetch(member, '/')
    check('member gets the notice', status == 503 and MSG in body, status)
    check('member cannot reach AdminCP', fetch(member, '/admin/settings')[0] == 503)

    status, _, mod_home = fetch(mod, '/')
    check('moderator browses normally', status == 200 and re.search(r'/topic/', mod_home), status)
    check('moderator opens a topic', fetch(mod, topic)[0] == 200)
    status, _, admin_home = fetch(admin, '/')
    check('administrator browses normally', status == 200 and re.search(r'/topic/', admin_home), status)
    check('administrator reaches AdminCP', fetch(admin, '/admin/settings')[0] == 200)

    save_settings(admin, {'board_closed_message': MSG})
    check('reopening clears the flag', setting('board_closed') == '0', setting('board_closed'))
    check('reopening is modlogged',
          sql('SELECT detail FROM modlog ORDER BY id DESC LIMIT 1').find('reopened') >= 0,
          sql('SELECT detail FROM modlog ORDER BY id DESC LIMIT 1'))
    status, _, body = fetch(guest, '/')
    check('guest board is back with no redirect or stale cache', status == 200, status)

    # Closing needs the form token and a super admin: neither a tokenless POST
    # nor a member POST may flip the flag.
    _, refused = post(admin, '/admin/settings',
                      {'return': 'settings', 'board_closed': '1', 'board_closed_message': MSG})
    check('closing without a token is refused', setting('board_closed') == '0', setting('board_closed'))
    check('a refused close explains itself', 'Session expired' in refused)
    _, _, member_page = get(member, '/admin/settings')
    check('member still cannot reach the settings form', 'name="board_closed"' not in member_page)
    try:
        post(member, '/admin/settings', {'return': 'settings', 'board_closed': '1'})
        member_status = 200
    except urllib.error.HTTPError as e:
        member_status = e.code
    check('member POST cannot close the board', member_status == 403 and setting('board_closed') == '0',
          member_status)
finally:
    # Leave the board exactly as this suite found it for later suites.
    save_settings(admin, dict({'board_closed_message': prior_msg},
                              **({'board_closed': '1'} if prior_closed else {})))

finish()
