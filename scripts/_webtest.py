"""Shared HTTP and DB helpers for the RetroBB suites (issue #9).

Suites drive the disposable board over real HTTP with a cookie jar and scrape
the CSRF token from the form they post. Import these instead of copying the
same functions into each suite:

    from _webtest import session, get, post, csrf, login, request, sql,
                           field_value, input_attrs

`session(follow=False)` stops at redirects for status/Location assertions;
`no_redirect(op)` gives a logged-in session the same redirect-stopping copy;
`request()` sends one request with optional base/headers and returns
`(status, headers, body)`; `sql(query, db=None)` can target another test DB.
`field_value(html, name)` and `input_attrs(html, name)` read form inputs
order-independently, so tests assert observed values instead of markup
serialisation (CODING_STANDARDS.md "Tests observe behaviour").

`RETROBB_TEST_BASE` and `RETROBB_TEST_DB` come from the caller; `gate.sh` and
`runtests.py` export them.
"""
import atexit
import http.cookiejar
import os
import re
import subprocess
import threading
from html import unescape
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
DB_NAME_RE = re.compile(r'retrobb_[A-Za-z0-9_]+')


def safe_db_name(name):
    """Return a safe test database name, or refuse before any SQL uses it."""
    if not isinstance(name, str) or not DB_NAME_RE.fullmatch(name):
        raise ValueError('unsafe database name: %r' % (name,))
    return name


# The config.php this run's board mounts. One per board (scripts/testenv.sh
# names it), so a suite that rewrites it cannot repoint another board.
BOARD_CONFIG = os.environ.get('RETROBB_TEST_CONFIG') or os.path.join(
    ROOT, 'storage', 'test-config.%s.php' % os.environ.get('RETROBB_TEST_NAME', 'retrobb-test'))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None


def session(follow=True):
    """A fresh cookie jar / opener: one logged-in browser. follow=False stops
    at redirects so a suite can assert the Location header itself."""
    cj = http.cookiejar.CookieJar()
    handlers = [urllib.request.HTTPCookieProcessor(cj)]
    if not follow:
        handlers.append(_NoRedirect())
    return urllib.request.build_opener(*handlers)


def no_redirect(op):
    """A redirect-stopping opener sharing op's cookie jar."""
    jar = next(h.cookiejar for h in op.handlers
               if isinstance(h, urllib.request.HTTPCookieProcessor))
    return urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar), _NoRedirect())


def request(op, path, fields=None, method=None, base=None, headers=None):
    """One request through op (its redirect policy applies). Returns (status,
    headers, body); path is relative to base (default BASE)."""
    url = path if path.startswith('http') else (base or BASE) + path
    data = urllib.parse.urlencode(fields, doseq=True).encode() if fields is not None else None
    r = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        resp = op.open(r)
        return resp.status, resp.headers, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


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


_INPUT_ATTR = re.compile(
    r"""([A-Za-z_:][-A-Za-z0-9_:.]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+)))?"""
)


def input_attrs(html, name):
    """Attributes of the first <input name=...> tag, or None.

    The field is found by name, then its attributes are parsed into a dict,
    so the result does not depend on attribute order in the template.
    """
    tag = re.search(
        r'<input\b[^>]*\sname=(?:"%s"|\'%s\')[^>]*>'
        % (re.escape(name), re.escape(name)),
        html, re.I)
    if tag is None:
        return None
    attrs = {}
    for m in _INPUT_ATTR.finditer(tag.group(0)[len('<input'):]):
        attrs[m.group(1).lower()] = unescape(
            m.group(2) or m.group(3) or m.group(4) or '')
    return attrs


def field_value(html, name):
    """Value attribute of the first <input name=...> field, or None."""
    attrs = input_attrs(html, name)
    return None if attrs is None else attrs.get('value')


def csrf(html):
    """The form token from a rendered page."""
    token = field_value(html, 'csrf')
    if token is None:
        raise ValueError('csrf field missing')
    return token


def login(op, user, password):
    """Log in through the real form, scraping its token."""
    _, _, html = get(op, '/login')
    post(op, '/login', {'csrf': csrf(html), 'login': user, 'password': password})


def migrate(admin):
    """Run Database updates through AdminCP as a logged-in admin session."""
    _, _, page = get(admin, '/admin/maintenance')
    post(admin, '/admin/migrate', {'csrf': csrf(page)})


class _SqlClient:
    """One persistent mysql CLI per database: docker exec per query costs ~46ms."""

    def __init__(self, db):
        self.db = db
        self.proc = None
        self.counter = 0

    def _start(self):
        self.proc = subprocess.Popen(
            ['docker', 'exec', '-i', 'retrobb-mysql', 'mysql', '-uroot', '-proot',
             '-N', '-B', '--unbuffered', '--force', self.db],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, bufsize=1,
        )

    def query(self, query):
        text = query.strip()
        if not text:
            return ''
        if self.proc is None or self.proc.poll() is not None:
            self._start()
        self.counter += 1
        marker = '__retrobb_sql_%d_%d__' % (os.getpid(), self.counter)
        if not text.endswith(';'):
            text += ';'
        try:
            self.proc.stdin.write(text + "\nSELECT '" + marker + "';\n")
            self.proc.stdin.flush()
            lines = []
            while True:
                line = self.proc.stdout.readline()
                if line == '':
                    break
                line = line.rstrip('\n')
                if line == marker:
                    break
                lines.append(line)
            return '\n'.join(lines).strip()
        except OSError:
            self.close()
            return ''

    def close(self):
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.stdin.close()
                proc.wait(timeout=1)
            except Exception:
                proc.terminate()


_SQL_CLIENTS = {}
_SQL_LOCK = threading.Lock()


def _close_sql():
    for client in _SQL_CLIENTS.values():
        client.close()
    _SQL_CLIENTS.clear()


atexit.register(_close_sql)


def sql(query, db=None):
    """Run a read/assert query against this run's DB; returns trimmed output."""
    target = safe_db_name(DB if db is None else db)
    with _SQL_LOCK:
        client = _SQL_CLIENTS.get(target)
        if client is None:
            client = _SQL_CLIENTS[target] = _SqlClient(target)
        return client.query(query)
