#!/usr/bin/env python3
"""Build the RetroBB project website (spec #218) into a git-ignored directory.

    python3 scripts/build-site.py [--site site] [--out dist/site]

Dependency-free (python3 stdlib). The site is a list of page source files, not
one template, so tickets add pages without touching each other:

  site/layout.html      the shared chrome (masthead, nav, footer)
  site/pages/*.html     one file per page: `key: value` header lines, a line
                        holding only `---`, then the body HTML. Keys: title
                        (required), nav (label; omit to keep it out of the
                        nav), order (nav position, default 100). Nested
                        folders become nested URLs; index.html is the home.
  site/assets/          copied as is (favicon.svg, ...)
  site/assets/site.css  the one stylesheet; the Classic skin tokens are
                        taken from public/assets/style-retro.css at build time
                        so the site cannot drift from the board.

Placeholders in layout and pages: {{version}} (RETROBB_VERSION, core/helpers.php),
{{channel}} ("release candidate" while the version has an -rc suffix, else "stable release"),
{{root}} (relative path back to the site root, so a project subpath on GitHub
Pages works), {{title}}, {{nav}}, {{content}}. A ticket that renders pages from
other sources (docs, changelog) appends a function to GENERATORS that returns
extra Page objects.
"""
import argparse
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import site_docs  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Page:
    def __init__(self, url, title, body, nav=None, order=100):
        self.url, self.title, self.body, self.nav, self.order = url, title, body, nav, order


# Each generator takes the repo root and returns a list of Page.
GENERATORS = [
    lambda root: site_docs.generate(root, Page),   # docs section (scripts/site_docs.py)
]


def read_version(root=ROOT):
    text = open(os.path.join(root, 'core', 'helpers.php'), encoding='utf-8').read()
    m = re.search(r"const RETROBB_VERSION = '([^']+)'", text)
    if not m:
        sys.exit('build-site: RETROBB_VERSION not found in core/helpers.php')
    return m.group(1)


def classic_tokens(root=ROOT):
    """Every skin and mode token rule of the board stylesheet: the :root and
    body.skin-* / body.theme-* lines, plus the prefers-color-scheme block that
    drives theme-auto."""
    css = open(os.path.join(root, 'public', 'assets', 'style-retro.css'), encoding='utf-8').read()
    out, in_media = [], False
    for ln in css.splitlines():
        if ln.startswith('@media (prefers-color-scheme: dark)'):
            in_media = True
        if in_media:
            out.append(ln)
            if ln.startswith('}'):
                in_media = False
        elif ln.startswith((':root ', 'body.skin-', 'body.theme-')):
            out.append(ln)
    if not any(ln.startswith(':root ') for ln in out):
        sys.exit('build-site: no :root token line in public/assets/style-retro.css')
    return '\n'.join(out)


def parse_page(path, rel):
    text = open(path, encoding='utf-8').read()
    head, sep, body = text.partition('\n---\n')
    if not sep:
        sys.exit(f'build-site: {rel} has no "---" line after its header')
    meta = {}
    for ln in head.splitlines():
        if ln.strip():
            k, _, v = ln.partition(':')
            meta[k.strip()] = v.strip()
    if not meta.get('title'):
        sys.exit(f'build-site: {rel} has no title')
    url = rel[:-5] + '.html'
    return Page(url, meta['title'], body, meta.get('nav'), int(meta.get('order', 100)))


def load_pages(site):
    pages = []
    base = os.path.join(site, 'pages')
    for dirpath, _, files in os.walk(base):
        for name in sorted(files):
            if name.endswith('.html'):
                full = os.path.join(dirpath, name)
                pages.append(parse_page(full, os.path.relpath(full, base).replace(os.sep, '/')))
    for gen in GENERATORS:
        pages.extend(gen(ROOT))
    urls = [p.url for p in pages]
    dupes = {u for u in urls if urls.count(u) > 1}
    if dupes:
        sys.exit('build-site: duplicate page url: ' + ', '.join(sorted(dupes)))
    if 'index.html' not in urls:
        sys.exit('build-site: no home page (site/pages/index.html)')
    return pages


def fill(text, values):
    return re.sub(r'\{\{(\w+)\}\}', lambda m: values.get(m.group(1), m.group(0)), text)


def render(page, pages, layout, version):
    root = '../' * page.url.count('/')
    items = []
    for p in sorted((p for p in pages if p.nav), key=lambda p: (p.order, p.nav)):
        cur = ' aria-current="page"' if p.url == page.url else ''
        items.append(f'<a href="{root}{p.url}"{cur}>{p.nav}</a>')
    values = {'version': version, 'root': root, 'title': page.title,
              'channel': 'release candidate' if '-rc' in version else 'stable release'}
    content = fill(page.body, values)
    return fill(layout, dict(values, nav=' '.join(items), content=content))


def build(site, out):
    version = read_version()
    layout = open(os.path.join(site, 'layout.html'), encoding='utf-8').read()
    pages = load_pages(site)
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(os.path.join(site, 'assets'), os.path.join(out, 'assets'))
    css_path = os.path.join(out, 'assets', 'site.css')
    css = open(css_path, encoding='utf-8').read()
    open(css_path, 'w', encoding='utf-8').write(
        '/* Skin and mode tokens, copied from public/assets/style-retro.css at build time. */\n'
        + classic_tokens() + '\n' + css)
    for p in pages:
        dest = os.path.join(out, p.url)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, 'w', encoding='utf-8').write(render(p, pages, layout, version))
    return len(pages)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--site', default=os.path.join(ROOT, 'site'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'dist', 'site'))
    a = ap.parse_args()
    n = build(a.site, a.out)
    print(f'build-site: {n} page(s) -> {os.path.relpath(a.out, os.getcwd())}')


if __name__ == '__main__':
    main()
