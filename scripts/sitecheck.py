#!/usr/bin/env python3
"""Check the built project website (spec #218). Exits non-zero on any problem.

    python3 scripts/sitecheck.py [--dir dist/site]

  - every internal link/resource resolves to a file (and #fragment to an id);
  - the version on every page is RETROBB_VERSION from core/helpers.php;
  - nothing loads from another origin (img, script, stylesheet, iframe, css
    url()/@import, ...). Plain <a href="https://..."> navigation is allowed.

  - the docs section obeys its allowlist: no page under docs/ except the
    generated ones, and no page sourced from an excluded or unlisted doc.

  - nav orders are unique (two pages sharing one is an unstable nav), read
    from the page sources (--site, default site/);
  - every page is reachable from the home page by following links.

Run it through `sh scripts/sitecheck.sh`, which builds first. Not part of the
board gate (scripts/gate.sh, runtests.py): it needs no board.
"""
import argparse
import importlib.util
import os
import re
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_docs  # noqa: E402
from site_common import ROOT, board_version, read_text  # noqa: E402

# A link that runs script or inlines a document is never acceptable, even though
# plain external navigation is.
ACTIVE_SCHEME = re.compile(r'^\s*(?:javascript|data|vbscript):', re.I)
EXTERNAL = re.compile(r'^(?:[a-z][a-z0-9+.-]*:|//)', re.I)
# Attributes that fetch something (as opposed to <a href>, which navigates).
LOADING = {('img', 'src'), ('script', 'src'), ('iframe', 'src'), ('source', 'src'),
           ('video', 'src'), ('audio', 'src'), ('embed', 'src'), ('object', 'data'),
           ('video', 'poster'), ('form', 'action'), ('img', 'srcset'), ('source', 'srcset')}


class Scan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.loads, self.ids, self.version = [], [], set(), None
        self.sources = []
        self.styles = []
        self._in_style = False
        self.body_class = None
        self.inline_script = False
        self._script_src = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        if a.get('id'):
            self.ids.add(a['id'])
        if a.get('data-source'):
            self.sources.append(a['data-source'])
        if a.get('name') and tag == 'a':
            self.ids.add(a['name'])
        if tag == 'meta' and a.get('name') == 'retrobb-version':
            self.version = a.get('content')
        if tag == 'style':
            self._in_style = True
        if tag == 'body':
            self.body_class = a.get('class', '')
        if tag == 'script':
            self._script_src = bool(a.get('src'))
            self.inline_script = self.inline_script or not self._script_src
        if tag == 'link' and a.get('href'):
            self.loads.append(a['href'])
        elif tag == 'a' and a.get('href') is not None:
            self.links.append(a['href'])
        for (t, attr) in LOADING:
            if tag == t and a.get(attr):
                self.loads.append(a[attr])
        if a.get('style'):
            self.styles.append(a['style'])

    def handle_endtag(self, tag):
        if tag == 'style':
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            self.styles.append(data)


# Forbidden in the page and in every script: cookies, and any storage that is
# not localStorage. A static scan of source text, so each rule names its token.
FORBIDDEN_JS = [
    (re.compile(r'document\s*\.\s*cookie|cookieStore|Set-Cookie', re.I), 'cookie access'),
    (re.compile(r'sessionStorage|indexedDB|openDatabase|caches\s*\.'), 'storage other than localStorage'),
]


def forbidden_in(text):
    return [why for rx, why in FORBIDDEN_JS if rx.search(text)]


def css_refs(css):
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    refs = [m.strip('\'" ') for m in re.findall(r'url\(\s*([^)]*?)\s*\)', css)]
    refs += re.findall(r'@import\s+[\'"]([^\'"]+)[\'"]', css)
    return refs


def target_file(base_dir, from_file, ref):
    path = unquote(urlsplit(ref).path)
    if path == '':
        return from_file
    full = os.path.normpath(os.path.join(os.path.dirname(from_file), path))
    if path.endswith('/') or os.path.isdir(full):
        full = os.path.join(full, 'index.html')
    return full


def docs_problems(base, scans):
    """The docs allowlist (scripts/site_docs.py): every page under docs/ is a
    generated one, and every page's recorded source is allowlisted, never excluded."""
    problems = []
    known = {url for url, _, _ in site_docs.DOCS}
    known |= {site_docs.ADR_URL, site_docs.PLUGIN_URL, site_docs.INDEX_URL}
    for f, s in scans.items():
        rel = os.path.relpath(f, base).replace(os.sep, '/')
        if rel.startswith('docs/') and rel not in known:
            problems.append(f'{rel}: docs page is not on the allowlist (scripts/site_docs.py)')
        for src in s.sources:
            if site_docs.is_excluded(src):
                problems.append(f'{rel}: publishes excluded doc {src}')
            elif not site_docs.allowed_source(src):
                problems.append(f'{rel}: publishes {src}, which is not on the docs allowlist')
    return problems


def nav_order_problems(site):
    """Nav orders must be unique: ties make the nav order depend on sort stability."""
    spec = importlib.util.spec_from_file_location('build_site', os.path.join(ROOT, 'scripts', 'build-site.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    seen, problems = {}, []
    for p in mod.load_pages(site):
        if p.nav:
            seen.setdefault(p.order, []).append(p.nav)
    for order, labels in sorted(seen.items()):
        if len(labels) > 1:
            problems.append(f'duplicate nav order {order}: {", ".join(sorted(labels))}')
    return problems


def reachability_problems(base, scans):
    """Every built page must be reachable from index.html through internal links."""
    home = os.path.join(base, 'index.html')
    seen, todo = {home}, [home]
    while todo:
        f = todo.pop()
        for ref in scans[f].links:
            if EXTERNAL.match(ref):
                continue
            t = target_file(base, f, ref)
            if t in scans and t not in seen:
                seen.add(t)
                todo.append(t)
    return [f'{os.path.relpath(f, base)}: not reachable from the home page'
            for f in sorted(scans) if f not in seen]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--site', default=os.path.join(ROOT, 'site'))
    ap.add_argument('--dir', default=os.path.join(ROOT, 'dist', 'site'))
    args = ap.parse_args()
    base = os.path.abspath(args.dir)
    problems = []
    want = board_version()
    if not want:
        problems.append('cannot read RETROBB_VERSION from core/helpers.php')
    if not os.path.isfile(os.path.join(base, 'index.html')):
        problems.append(f'{base}/index.html missing (run scripts/build-site.py first)')
    scans, files = {}, []
    for dirpath, _, names in os.walk(base):
        files += [os.path.join(dirpath, n) for n in names]
    for f in files:
        if f.endswith('.html'):
            s = Scan()
            s.feed(read_text(f))
            scans[f] = s
    ids_cache = {f: s.ids for f, s in scans.items()}

    def rel(f):
        return os.path.relpath(f, base)

    def resolve(f, ref, kind):
        if EXTERNAL.match(ref):
            return
        t = target_file(base, f, ref)
        if not t.startswith(base + os.sep) or not os.path.isfile(t):
            problems.append(f'{rel(f)}: broken internal {kind} "{ref}"')
            return
        frag = urlsplit(ref).fragment
        if frag and t in ids_cache and unquote(frag) not in ids_cache[t]:
            problems.append(f'{rel(f)}: "{ref}" points at a missing #{frag}')

    for f, s in scans.items():
        if s.version != want:
            problems.append(f'{rel(f)}: version {s.version!r} != RETROBB_VERSION {want!r}')
        if s.inline_script:
            problems.append(f'{rel(f)}: inline <script> (use a local assets/*.js file)')
        classes = (s.body_class or '').split()
        if 'skin-classic' not in classes or 'theme-auto' not in classes \
                or any(c in classes for c in ('theme-dark', 'theme-light', 'skin-midnight', 'skin-silver')):
            problems.append(f'{rel(f)}: <body> must be Classic + Auto in markup (JS-off fallback), got "{s.body_class}"')
        for why in forbidden_in(read_text(f)):
            problems.append(f'{rel(f)}: {why}')
        for ref in s.links:
            if ACTIVE_SCHEME.match(ref):
                problems.append(f'{rel(f)}: script or data link "{ref}"')
                continue
            resolve(f, ref, 'link')
        for ref in s.loads:
            if EXTERNAL.match(ref):
                problems.append(f'{rel(f)}: external resource load "{ref}"')
            else:
                resolve(f, ref, 'resource')
        for css in s.styles:
            for ref in css_refs(css):
                if EXTERNAL.match(ref) and not ref.startswith('data:'):
                    problems.append(f'{rel(f)}: external resource load "{ref}" in inline style')
    for f in files:
        if f.endswith('.js'):
            for why in forbidden_in(read_text(f)):
                problems.append(f'{rel(f)}: {why}')
        if f.endswith('.css'):
            for ref in css_refs(read_text(f)):
                if ref.startswith('data:'):
                    continue
                if EXTERNAL.match(ref):
                    problems.append(f'{rel(f)}: external resource load "{ref}"')
                else:
                    t = target_file(base, f, ref)
                    if not t.startswith(base + os.sep) or not os.path.isfile(t):
                        problems.append(f'{rel(f)}: broken url() "{ref}"')

    problems += docs_problems(base, scans)
    problems += nav_order_problems(args.site)
    if os.path.join(base, 'index.html') in scans:
        problems += reachability_problems(base, scans)
    if problems:
        print('sitecheck: FAIL')
        for p in problems:
            print('  ' + p)
        return 1
    print(f'sitecheck: ok ({len(scans)} page(s), version {want})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
