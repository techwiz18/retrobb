"""Shared HTTP and DB helpers for the RetroBB suites (issue #9).

Suites drive the disposable board over real HTTP with a cookie jar and scrape
the CSRF token from the form they post. Import these instead of copying the
same functions into each suite:

    from _webtest import session, get, post, csrf, login, sql

`RETROBB_TEST_BASE` and `RETROBB_TEST_DB` come from the caller; `gate.sh` and
`runtests.py` export them.
"""
import http.cookiejar
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
# The config.php this run's board mounts. One per board (scripts/testenv.sh
# names it), so a suite that rewrites it cannot repoint another board.
BOARD_CONFIG = os.environ.get('RETROBB_TEST_CONFIG') or os.path.join(
    ROOT, 'storage', 'test-config.%s.php' % os.environ.get('RETROBB_TEST_NAME', 'retrobb-test'))


def session():
    """A fresh cookie jar / opener: one logged-in browser."""
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def get(op, path):
    """GET and follow redirects. Returns (status, final_url, html); an HTTP
    error returns its code and body instead of raising."""
    url = path if path.startswith('http') else BASE + path
    try:
        r = op.open(url)
        return r.status, r.url, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, url, e.read().decode()


def post(op, path, fields):
    """POST form fields (doseq for repeated names). Returns (final_url, html)."""
    r = op.open(urllib.request.Request(BASE + path,
        data=urllib.parse.urlencode(fields, doseq=True).encode()))
    return r.url, r.read().decode()


def csrf(html):
    """The form token from a rendered page."""
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def login(op, user, password):
    """Log in through the real form, scraping its token."""
    _, _, html = get(op, '/login')
    post(op, '/login', {'csrf': csrf(html), 'login': user, 'password': password})


def migrate(admin):
    """Run Database updates through AdminCP as a logged-in admin session."""
    _, _, page = get(admin, '/admin/maintenance')
    post(admin, '/admin/migrate', {'csrf': csrf(page)})


def sql(query):
    """Run a read/assert query against this run's DB; returns trimmed output."""
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', query], cwd=ROOT,
                       capture_output=True, text=True,
                       env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()
