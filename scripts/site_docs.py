#!/usr/bin/env python3
"""Docs section of the project website (spec #218, ticket #227).

Two jobs, both dependency-free (python3 stdlib):

  render_markdown(text, ...)  a small markdown subset -> HTML: headings, lists
                              (nested, ordered), fenced and indented code,
                              tables, blockquotes, rules, links, emphasis,
                              inline code. Raw HTML in the source is escaped.
  generate(root, Page)        the docs pages, built from an explicit ALLOWLIST
                              (DOCS, ADR_PATTERN and the README install
                              section). A doc that is not listed here is never
                              published; add it deliberately, with a title.

Hooked into scripts/build-site.py through GENERATORS. scripts/sitecheck.py
imports EXCLUDED/allowed_source to prove the output obeys the allowlist.
"""
import glob
import html
import os
import re
from urllib.parse import urlsplit

REPO_URL = 'https://github.com/techwiz18/retrobb'
BLOB = REPO_URL + '/blob/main/'

# (page url, source file, title). The allowlist: nothing else under docs/ is published.
DOCS = [
    ('docs/install.html', 'README.md', 'Install RetroBB'),
    ('docs/upgrade.html', 'docs/ops/upgrade.md', 'Upgrading'),
    ('docs/migrations.html', 'docs/ops/migrations.md', 'Database updates and migrations'),
    ('docs/reverse-proxy.html', 'docs/reverse-proxy.md', 'Running behind a reverse proxy'),
    ('docs/mfa.html', 'docs/ops/mfa.md', 'Multi-factor authentication'),
    ('docs/privacy.html', 'docs/privacy.md', 'Privacy: what the board keeps'),
    ('docs/security.html', 'docs/security/audit-1.0.md', 'Security audit summary'),
    ('docs/changelog.html', 'CHANGELOG.md', 'Admin changelog'),
    ('docs/developer-changelog.html', 'DEVELOPER_CHANGELOG.md', 'Developer changelog'),
]
DESCRIPTIONS = {
    'docs/install.html': 'Shared hosting, a local test drive, or the command line.',
    'docs/upgrade.html': 'Move an existing board to a new release safely.',
    'docs/migrations.html': 'What the Database update does and how to run it.',
    'docs/reverse-proxy.html': 'The proxy trust model and a worked nginx setup.',
    'docs/mfa.html': 'Authenticator apps, passkeys, recovery codes and admin resets.',
    'docs/privacy.html': 'What is kept about members, and what erasure and export do.',
    'docs/security.html': 'The 1.0 audit in brief: method, outcome and residual risk.',
    'docs/design-decisions.html': 'Why the board behaves the way it does (the ADRs).',
    'docs/changelog.html': 'What changed for board administrators, release by release.',
    'docs/developer-changelog.html': 'Internal changes for developers and contributors, release by release.',
    'docs/plugin-hooks.html': 'Where the plugin API and hooks are documented.',
}
SECURITY_URL = 'docs/security.html'
ADR_URL = 'docs/design-decisions.html'
ADR_PATTERN = re.compile(r'^docs/adr/(\d{4})-[a-z0-9-]+\.md$')
PLUGIN_URL = 'docs/plugin-hooks.html'
INDEX_URL = 'docs/index.html'

# Maintainer and agent material that must never reach the site, even if a link
# or an allowlist edit points at it. Prefixes of repo paths.
EXCLUDED = [
    'docs/agents/',
    'docs/ops/branch-recovery',
    'docs/ops/shallow-clone',
    'docs/ops/proxy-cutover',
    'docs/ops/ui-pass',
]


def is_excluded(path):
    return any(path.startswith(p) for p in EXCLUDED)


def allowed_source(path):
    """True when `path` may be named as the source of a published page."""
    if is_excluded(path):
        return False
    return path in {src for _, src, _ in DOCS} or bool(ADR_PATTERN.match(path))


# ---------------------------------------------------------------- inline

LINK_RE = re.compile(r'\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)|<(https?://[^>\s]+)>')
SAFE_SCHEME = re.compile(r'^(https?:|mailto:)', re.I)


def _emphasis(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'\*\*(?=\S)(.+?)(?<=\S)\*\*', r'<strong>\1</strong>', s)
    s = re.sub(r'(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])', r'<em>\1</em>', s)
    s = re.sub(r'(?<![\w])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w])', r'<em>\1</em>', s)
    return s


def inline(text, resolve=None):
    codes = []

    def stash(m):
        codes.append('<code>' + html.escape(m.group(2).strip(), quote=False) + '</code>')
        return '\x00%d\x00' % (len(codes) - 1)
    text = re.sub(r'(`+)(.+?)\1', stash, text)
    out, pos = [], 0
    for m in LINK_RE.finditer(text):
        out.append(_emphasis(text[pos:m.start()]))
        pos = m.end()
        label, href = (m.group(1), m.group(2)) if m.group(2) else (m.group(3), m.group(3))
        new = href
        if resolve is not None and not href.startswith('#'):
            new = resolve(href)
        elif not href.startswith('#') and not SAFE_SCHEME.match(href):
            new = None
        if new is not None and not new.startswith('#') and not SAFE_SCHEME.match(new) \
                and re.match(r'^[a-z][a-z0-9+.-]*:', new, re.I):
            new = None
        if new is None:
            out.append('<span class="deadlink">%s</span>' % _emphasis(label))
        else:
            out.append('<a href="%s">%s</a>' % (html.escape(new, quote=True), _emphasis(label)))
    out.append(_emphasis(text[pos:]))
    return re.sub(r'\x00(\d+)\x00', lambda m: codes[int(m.group(1))], ''.join(out))


# ----------------------------------------------------------------- blocks

FENCE = re.compile(r'^\s*(```|~~~)')
HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')
HRULE = re.compile(r'^\s*([-*_])(\s*\1){2,}\s*$')
ITEM = re.compile(r'^(\s*)([-*+]|\d+[.)])\s+(.*)$')
TABLE_SEP = re.compile(r'^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$')


def slug(text):
    text = re.sub(r'\]\([^)]*\)', '', text)
    text = re.sub(r'[`\[\]*]', '', text).lower()
    text = re.sub(r'[^a-z0-9 _-]', '', text).strip()
    return re.sub(r'[\s]+', '-', text) or 'section'


def _indent(line):
    return len(line) - len(line.lstrip(' '))


def _starts_block(line, nxt):
    return bool(FENCE.match(line) or HEADING.match(line) or HRULE.match(line)
                or ITEM.match(line) or line.lstrip().startswith('>')
                or (nxt is not None and '|' in line and TABLE_SEP.match(nxt)))


def _cells(line):
    line = line.strip()
    if line.startswith('|'):
        line = line[1:]
    if line.endswith('|') and not line.endswith('\\|'):
        line = line[:-1]
    return [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', line)]


class _Ctx:
    def __init__(self, resolve, level_offset, ids):
        self.resolve, self.level_offset, self.ids = resolve, level_offset, ids

    def heading_id(self, text):
        base = slug(text)
        n, cand = 1, base
        while cand in self.ids:
            n += 1
            cand = '%s-%d' % (base, n)
        self.ids.add(cand)
        return cand


def _blocks(lines, ctx, tight=False):
    out, i, n = [], 0, len(lines)
    while i < n:
        line = lines[i]
        nxt = lines[i + 1] if i + 1 < n else None
        if not line.strip():
            i += 1
            continue
        if FENCE.match(line):
            fence = FENCE.match(line).group(1)
            ind = _indent(line)
            body, i = [], i + 1
            while i < n and not lines[i].lstrip().startswith(fence):
                body.append(lines[i][ind:] if lines[i][:ind].strip() == '' else lines[i])
                i += 1
            i += 1
            out.append('<pre><code>' + html.escape('\n'.join(body) + '\n', quote=False) + '</code></pre>')
            continue
        m = HEADING.match(line)
        if m:
            level = min(6, len(m.group(1)) + ctx.level_offset)
            out.append('<h%d id="%s">%s</h%d>' % (level, ctx.heading_id(m.group(2)),
                                                 inline(m.group(2), ctx.resolve), level))
            i += 1
            continue
        if HRULE.match(line):
            out.append('<hr>')
            i += 1
            continue
        if nxt is not None and '|' in line and TABLE_SEP.match(nxt):
            head = _cells(line)
            i += 2
            rows = []
            while i < n and lines[i].strip() and '|' in lines[i]:
                rows.append(_cells(lines[i]))
                i += 1
            t = ['<table><thead><tr>'] + ['<th>%s</th>' % inline(c, ctx.resolve) for c in head]
            t.append('</tr></thead><tbody>')
            for r in rows:
                t.append('<tr>' + ''.join('<td>%s</td>' % inline(c, ctx.resolve) for c in r) + '</tr>')
            t.append('</tbody></table>')
            out.append(''.join(t))
            continue
        if line.lstrip().startswith('>'):
            body = []
            while i < n and lines[i].lstrip().startswith('>'):
                body.append(re.sub(r'^\s*>\s?', '', lines[i]))
                i += 1
            out.append('<blockquote>' + _blocks(body, ctx) + '</blockquote>')
            continue
        if ITEM.match(line):
            html_, i = _list(lines, i, ctx)
            out.append(html_)
            continue
        if _indent(line) >= 4:
            body = []
            while i < n and (not lines[i].strip() or _indent(lines[i]) >= 4):
                body.append(lines[i][4:])
                i += 1
            out.append('<pre><code>' + html.escape('\n'.join(body).rstrip('\n') + '\n', quote=False) + '</code></pre>')
            continue
        para = [line.strip()]
        i += 1
        while i < n and lines[i].strip() and not _starts_block(lines[i], lines[i + 1] if i + 1 < n else None):
            para.append(lines[i].strip())
            i += 1
        text = inline(' '.join(para), ctx.resolve)
        out.append(text if tight else '<p>%s</p>' % text)
    return '\n'.join(out)


def _list(lines, i, ctx):
    n = len(lines)
    first = ITEM.match(lines[i])
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    items, loose = [], False
    while i < n:
        m = ITEM.match(lines[i])
        if not m or len(m.group(1)) != base or m.group(2)[0].isdigit() != ordered:
            break
        offset = base + len(m.group(2)) + 1
        item = [m.group(3)]
        i += 1
        while i < n:
            line = lines[i]
            if not line.strip():
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j < n and _indent(lines[j]) > base:
                    item.extend([''] * (j - i))
                    loose = True
                    i = j
                    continue
                break
            if _indent(line) > base:
                item.append(line[min(_indent(line), offset):])
                i += 1
                continue
            mm = ITEM.match(line)
            if mm and len(mm.group(1)) <= base:
                break
            if item and item[-1].strip() and not _starts_block(line, None):
                item.append(line.strip())   # lazy continuation of the paragraph
                i += 1
                continue
            break
        items.append(item)
        if i < n and not lines[i].strip():
            j = i
            while j < n and not lines[j].strip():
                j += 1
            nm = ITEM.match(lines[j]) if j < n else None
            if nm and len(nm.group(1)) == base and nm.group(2)[0].isdigit() == ordered:
                i = j
            else:
                break
    tag = 'ol' if ordered else 'ul'
    body = ''.join('<li>%s</li>' % _blocks(it, ctx, tight=not loose) for it in items)
    return '<%s>%s</%s>' % (tag, body, tag), i


def render_markdown(text, resolve=None, level_offset=0, ids=None):
    """Markdown subset -> HTML. `resolve(href)` maps every non-fragment link
    target to a new href, or None to render the label as plain text. Placeholder
    braces are neutralised so a doc cannot reach build-site's `{{name}}` filler."""
    ctx = _Ctx(resolve, level_offset, set() if ids is None else ids)
    out = _blocks(text.replace('\r\n', '\n').split('\n'), ctx)
    return out.replace('{{', '&#123;&#123;')


# --------------------------------------------------------------- generator

def _read(root, rel):
    with open(os.path.join(root, rel), encoding='utf-8') as f:
        return f.read()


def _strip_h1(text):
    lines = text.split('\n')
    for k, ln in enumerate(lines):
        if ln.strip():
            if re.match(r'^#\s', ln):
                return '\n'.join(lines[k + 1:])
            break
    return text


def _install_section(readme):
    lines, out, on = readme.split('\n'), [], False
    for ln in lines:
        if not on:
            on = bool(re.match(r'^##\s.*Install it', ln))
            continue
        if ln.strip() == '---' or re.match(r'^##\s', ln):
            break
        out.append(ln)
    if not out:
        raise SystemExit('site_docs: README.md has no "## ... Install it" section')
    return '\n'.join(out)


def _link_map(root):
    """Repo path -> published page url (with #fragment for ADRs)."""
    m = {src: url for url, src, _ in DOCS if src != 'README.md'}
    for path in _adr_files(root):
        m[path] = '%s#adr-%s' % (ADR_URL, ADR_PATTERN.match(path).group(1))
    return m


def _adr_files(root):
    found = sorted(os.path.relpath(p, root).replace(os.sep, '/')
                   for p in glob.glob(os.path.join(root, 'docs', 'adr', '*.md')))
    return [p for p in found if ADR_PATTERN.match(p)]


def _resolver(root, source, link_map):
    def resolve(href):
        if SAFE_SCHEME.match(href):
            return href
        parts = urlsplit(href)
        if parts.scheme or parts.netloc:
            return None
        path = parts.path
        if not path:
            return '#' + parts.fragment if parts.fragment else None
        if os.path.isabs(path) or path.startswith(('/', '\\')):
            return None          # never resolve outside the repo, nor probe the host filesystem
        target = os.path.normpath(os.path.join(os.path.dirname(source), path)).replace(os.sep, '/')
        if target.startswith('..') or is_excluded(target) or is_excluded(target + '/'):
            return None
        if target in link_map:
            url = os.path.basename(link_map[target])
            if '#' not in url and parts.fragment:
                url += '#' + parts.fragment
            return url
        if target.endswith('.md') and target.startswith('docs/'):
            return None          # a doc that is not on the allowlist degrades to text
        if os.path.exists(os.path.join(root, target)) and not os.path.isdir(os.path.join(root, target)):
            return BLOB + target + ('#' + parts.fragment if parts.fragment else '')
        return None
    return resolve


def _esc(text):
    """HTML-escape a title, and keep `{{` away from build-site's placeholder filler."""
    return html.escape(text).replace('{{', '&#123;&#123;')


def _wrap(title, inner, source=None):
    attr = ' data-source="%s"' % html.escape(source) if source else ''
    return ('<h1 class="maintitle">%s</h1>\n<div class="doc panel"%s>\n%s\n</div>\n'
            % (_esc(title), attr, inner))


def _plugin_page():
    inner = (
        '<p>RetroBB has a small plugin API: hooks (actions and filters), routes, '
        'lifecycle and uninstall handling, and a plugin-kept settings area in the '
        'AdminCP. The reference lives with the code so it cannot drift from it; '
        'this page only points you there.</p>\n'
        '<ul>\n'
        '<li><a href="%(r)s#readme">The README</a>: what plugins can do and how to enable one.</li>\n'
        '<li><a href="%(r)s/tree/main/plugins/hello-world">The hello-world example plugin</a>: '
        'a complete, minimal plugin to copy from (it is not shipped in release zips).</li>\n'
        '<li><a href="%(r)s/tree/main/plugins">The plugins directory</a>: the plugin docs and '
        'catalogs are published there as they land.</li>\n'
        '</ul>\n' % {'r': REPO_URL})
    return _wrap('Plugins and hooks', inner)


def _index_page(urls):
    names = {url: title for url, _, title in DOCS}
    names[ADR_URL] = 'Design decisions'
    names[PLUGIN_URL] = 'Plugins and hooks'
    groups = [
        ('Run a board', ['docs/install.html', 'docs/upgrade.html', 'docs/migrations.html',
                         'docs/reverse-proxy.html']),
        ('Members and security', ['docs/mfa.html', 'docs/privacy.html', 'docs/security.html']),
        ('About the project', [ADR_URL, 'docs/changelog.html', 'docs/developer-changelog.html', PLUGIN_URL]),
    ]
    grouped = {url for _, members in groups for url in members}
    # A DOCS row nobody grouped must still be listed, never silently dropped.
    leftover = [url for url, _, _ in DOCS if url not in grouped]
    if leftover:
        groups.append(('Other', leftover))
    out = ['<h1 class="maintitle">Documentation</h1>']
    for heading, members in groups:
        out.append('<div class="cat-row">%s</div>\n<div class="panel"><ul>' % heading)
        for url in members:
            if url in urls:
                out.append('<li><a href="{{root}}%s">%s</a> &ndash; %s</li>'
                           % (url, _esc(names[url]), _esc(DESCRIPTIONS.get(url, ''))))
        out.append('</ul></div>')
    return '\n'.join(out) + '\n'


AUDIT_URL = BLOB + 'docs/security/audit-1.0.md'
AUDIT_ROW = re.compile(r'^\|\s*(?:H|M|L|NEW-|R-)\d+\s*\|\s*(High|Medium|Low)[^|]*\|\s*\**(\w+)\**\s*\|', re.M)


def audit_counts(audit):
    """{(severity, status): n} from the audit's findings tables. Only counts leave
    the audit: no identifiers, titles or details."""
    counts = {}
    for sev, status in AUDIT_ROW.findall(audit):
        counts[(sev, status)] = counts.get((sev, status), 0) + 1
    return counts


def _security_page(audit):
    """A summary of the audit, deliberately not the audit: finding-level detail
    (exploit descriptions, open items, code references) stays on GitHub."""
    counts = audit_counts(audit)
    if not counts:
        raise SystemExit('site_docs: no findings table rows found in the security audit')
    sevs, statuses = ('High', 'Medium', 'Low'), ('Fixed', 'Accepted', 'Open', 'Informational')
    head = ''.join('<th>%s</th>' % st for st in statuses)
    rows = ''.join('<tr><td>%s</td>%s</tr>' % (sv, ''.join(
        '<td>%d</td>' % counts.get((sv, st), 0) for st in statuses)) for sv in sevs)
    serious_open = sum(n for (sv, st), n in counts.items() if sv in ('High', 'Medium') and st != 'Fixed')
    outcome = ('No Critical issue was found, and every High and Medium finding was fixed.' if not serious_open else
               'No Critical issue was found. %d High or Medium finding(s) are not yet fixed; see the '
               'full audit.' % serious_open)
    inner = (
        '<p>Before 1.0, RetroBB was reviewed end to end for security by reviewers working from '
        'a fresh context, and the review was repeated after the 1.0 feature work landed. This '
        'page is a summary; the full audit, with the finding-by-finding record, is published '
        'in the repository: <a href="%(url)s">the full 1.0 security audit on GitHub</a>.</p>\n'
        '<h2 id="method">Scope and method</h2>\n'
        '<p>The review covered the application code and every route, sign-in and sessions, '
        'authorisation, output encoding, input handling, CSRF protection, host and proxy trust, '
        'secrets, abuse controls, response headers, the installer and upgrade path, and the '
        'shipped example plugin. It was done by reading the code, and an independent reviewer '
        'then retested the fixes. '
        'Out of scope: your server and PHP setup, third-party plugins, load testing, and a '
        'paid penetration test.</p>\n'
        '<h2 id="outcome">Outcome</h2>\n'
        '<p>%(outcome)s Findings by severity and status:</p>\n'
        '<table><thead><tr><th>Severity</th>%(head)s</tr></thead><tbody>%(rows)s</tbody></table>\n'
        '<p>Findings marked Accepted are recorded in the audit with the reason they were '
        'accepted. Any that remain Open are Low severity and are tracked in the repository.</p>\n'
        '<h2 id="residual-risk">Residual risk</h2>\n'
        '<ul>\n'
        '<li>Plugins run with the full privileges of the board. Install only plugins you trust.</li>\n'
        '<li>The board trusts its database and its host. Securing the server, file permissions '
        'and backups is the operator\'s job.</li>\n'
        '<li>Some defence-in-depth choices are deliberate, and documented, trade-offs rather '
        'than gaps.</li>\n'
        '</ul>\n'
        '<p>Related pages: '
        '<a href="privacy.html">Privacy</a> and <a href="reverse-proxy.html">Running behind a '
        'reverse proxy</a>.</p>\n'
        % {'url': AUDIT_URL, 'outcome': outcome, 'head': head, 'rows': rows})
    return inner


def generate(root, Page):
    link_map = _link_map(root)
    pages = []
    for url, src, title in DOCS:
        text = _read(root, src)
        if url == SECURITY_URL:
            body = _security_page(text)
            pages.append(Page(url, title, _wrap(title, body, src)))
            continue
        text = _install_section(text) if src == 'README.md' else _strip_h1(text)
        body = render_markdown(text, resolve=_resolver(root, src, link_map))
        pages.append(Page(url, title, _wrap(title, body, src)))
    ids, sections = set(), []
    for path in _adr_files(root):
        text = _read(root, path)
        m = re.match(r'\s*#\s+(.*)', text)
        title = m.group(1).strip() if m else path
        num = ADR_PATTERN.match(path).group(1)
        ids.add('adr-' + num)
        body = render_markdown(_strip_h1(text), resolve=_resolver(root, path, link_map),
                               level_offset=2, ids=ids)
        sections.append('<section data-source="%s">\n<h2 id="adr-%s">%s. %s</h2>\n%s\n</section>'
                        % (path, num, num, _esc(title), body))
    intro = ('<p>Short records of the decisions that shape how RetroBB behaves, with the '
             'alternative each one rejected.</p>\n')
    pages.append(Page(ADR_URL, 'Design decisions', _wrap('Design decisions', intro + '\n'.join(sections))))
    pages.append(Page(PLUGIN_URL, 'Plugins and hooks', _plugin_page()))
    urls = {p.url for p in pages}
    pages.append(Page(INDEX_URL, 'Documentation', _index_page(urls | {INDEX_URL}), nav='Docs', order=60))
    return pages
