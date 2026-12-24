"""A temporary ban's expiry names its timezone, and the browser shows it in the
reader's own.

Stored stamps carry no zone; they are in the board's PHP timezone. Each page
that shows one must give the instant unambiguously (<time datetime>, UTC) and
readable text naming the zone for a reader without JavaScript. forum.js then
rewrites that text; it is run under node here with TZ set to stand in for the
reader's browser.
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish, note
from _webtest import ROOT, csrf, get, login, post, session, sql

REASON = 'expiry <b>probe</b>'
ESCAPED = 'expiry &lt;b&gt;probe&lt;/b&gt;'
TIME = re.compile(r'<time datetime="([^"]+)" data-local-time>([^<]+)</time>')
# Far enough ahead to be in force; the test board's PHP runs in UTC.
STORED = '2099-07-04 18:30:00'
INSTANT = '2099-07-04T18:30:00Z'
FALLBACK = 'Jul 4, 2099, 6:30 PM UTC'

admin = session()
login(admin, 'admin', 'admin123')


def clear():
    sql("DELETE FROM bans WHERE reason LIKE 'expiry %probe%'")


def ban(days):
    _, _, html = get(admin, '/members/dialup-dan.u3')
    post(admin, '/members/3/ban', {'csrf': csrf(html), 'reason': REASON, 'days': days})
    if days:
        sql("UPDATE bans SET expires_at='%s' WHERE reason LIKE 'expiry %%probe%%'" % STORED)


def refusal():
    """The page a banned member gets for a correct password."""
    op = session()
    _, _, html = get(op, '/login')
    return post(op, '/login', {'csrf': csrf(html), 'login': 'dialup_dan',
                               'password': 'password123'})[1]


def shows_expiry(where, html):
    check('%s: gives the exact instant and names the timezone' % where,
          (INSTANT, FALLBACK) in TIME.findall(html), TIME.findall(html))
    check('%s: the raw stored stamp is gone' % where, STORED not in html)
    check('%s: the ban reason stays escaped' % where,
          ESCAPED in html and REASON not in html)


def text_of(html):
    return re.sub(r'<[^>]+>', '', html)


try:
    clear()
    member = session()
    login(member, 'dialup_dan', 'password123')
    ban('1')
    booted = get(member, '/')[2]
    shows_expiry('signed-out notice', booted)
    check('signed-out notice reads as one sentence',
          'Your account has been banned until %s. Reason: %s' % (FALLBACK, ESCAPED) in text_of(booted))
    check('signed-out notice shows once', FALLBACK not in get(member, '/')[2])
    page = refusal()
    shows_expiry('sign-in refusal', page)
    check('sign-in refusal reads as one sentence',
          'This account is banned until %s. Reason: %s' % (FALLBACK, ESCAPED) in text_of(page))
    shows_expiry('profile', get(admin, '/members/dialup-dan.u3')[2])
    shows_expiry('AdminCP bans', get(admin, '/admin/bans')[2])
    shows_expiry('ModCP bans', get(admin, '/mod/bans')[2])

    clear()
    member = session()
    login(member, 'dialup_dan', 'password123')
    ban('')
    check('permanent ban: signed-out wording unchanged',
          'Your account has been banned permanently. Reason: ' + ESCAPED in get(member, '/')[2])
    check('permanent ban: sign-in wording unchanged',
          'This account is banned permanently. Reason: ' + ESCAPED in refusal())
finally:
    clear()

# --- the fallback names whatever zone the board's PHP uses -------------------


def rendered(zone, stamp):
    r = subprocess.run(['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', '-w', '/app', 'retrobb-php',
                        'php', '-d', 'date.timezone=' + zone, '-r',
                        "require 'core/helpers.php'; echo local_time_html($argv[1]);", '--', stamp],
                       capture_output=True, text=True)
    return r.stdout or r.stderr[-300:]


for zone, instant, text in (
        ('America/New_York', '2099-07-04T22:30:00Z', 'Jul 4, 2099, 6:30 PM EDT'),
        ('Asia/Dubai', '2099-07-04T14:30:00Z', 'Jul 4, 2099, 6:30 PM UTC+04')):
    html = rendered(zone, STORED)
    check('a board in %s names its own zone' % zone, (instant, text) in TIME.findall(html), html)
check('stray text in the column is escaped, not dated',
      rendered('UTC', '<i>NULL') == '&lt;i&gt;NULL', rendered('UTC', '<i>NULL'))

# --- the browser half: forum.js rewrites the element in the reader's zone ----
RUN = """
const fs = require('fs'), vm = require('vm');
const el = { dateTime: process.argv[2], textContent: 'server text' };
const document = { addEventListener() {}, querySelector: () => null,
  querySelectorAll: (s) => (s === 'time[data-local-time]' ? [el] : []) };
const window = { addEventListener() {} };
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), { document, window, Intl, Date });
console.log(JSON.stringify(el.textContent));
"""


def browser_text(zone, instant):
    r = subprocess.run(['node', '-e', RUN, os.path.join(ROOT, 'public/assets/forum.js'), instant],
                       capture_output=True, text=True,
                       env=dict(os.environ, TZ=zone, LC_ALL='en_US.UTF-8'))
    return json.loads(r.stdout) if r.returncode == 0 else r.stderr[-300:]


if shutil.which('node'):
    ny = browser_text('America/New_York', INSTANT)
    check('New York reader sees their own time and zone',
          '2:30' in ny and 'EDT' in ny and '2099' in ny, ny)
    tokyo = browser_text('Asia/Tokyo', INSTANT)
    check('Tokyo reader sees the next day', 'Jul 5' in tokyo and '3:30' in tokyo, tokyo)
    bad = browser_text('Asia/Tokyo', 'garbage')
    check('an unreadable instant keeps the server text', bad == 'server text', bad)
else:
    note('node not found: the browser half was not run')

finish()
