#!/usr/bin/env python3
"""Mobile overflow check for the built project website (spec #218, ticket #230).

    python3 scripts/sitemobile.py [--dir dist/site] [--width 760] [--shots DIR]

Opens every built page at 760px wide in each skin (Classic, Midnight, Silver,
light and dark) in headless chromium and fails if the page scrolls sideways
(document.documentElement.scrollWidth > innerWidth). Needs python3 `playwright`
with chromium; without it the check prints a skip note and exits 0. Run it by
hand after changing site CSS: deliberately not in gate.sh or sitecheck.sh.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKINS = ('classic', 'midnight', 'silver')
MODES = ('light', 'dark')


def pages(base):
    for dirpath, _, names in os.walk(base):
        for n in sorted(names):
            if n.endswith('.html'):
                yield os.path.join(dirpath, n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=os.path.join(ROOT, 'dist', 'site'))
    ap.add_argument('--width', type=int, default=760)
    ap.add_argument('--shots', help='also write a PNG per page and skin into this directory')
    a = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('sitemobile: skipped (python3 playwright is not installed)')
        return 0
    base = os.path.abspath(a.dir)
    bad, count = [], 0
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # chromium not downloaded
            print('sitemobile: skipped (chromium unavailable: %s)' % str(e).splitlines()[0])
            return 0
        page = browser.new_page(viewport={'width': a.width, 'height': 900})
        for f in pages(base):
            rel = os.path.relpath(f, base)
            page.goto('file://' + f)
            for skin in SKINS:
                for mode in MODES:
                    page.evaluate(
                        "([s, m]) => { document.body.className = 'skin-' + s + ' theme-' + m; }", [skin, mode])
                    w = page.evaluate('[document.documentElement.scrollWidth, window.innerWidth]')
                    count += 1
                    if w[0] > w[1]:
                        bad.append(f'{rel} [{skin} {mode}]: scrollWidth {w[0]} > {w[1]}')
                if a.shots:
                    os.makedirs(a.shots, exist_ok=True)
                    page.evaluate("s => { document.body.className = 'skin-' + s + ' theme-auto'; }", skin)
                    page.screenshot(path=os.path.join(a.shots, rel.replace('/', '_')[:-5] + '-' + skin + '.png'))
        browser.close()
    if bad:
        print('sitemobile: FAIL')
        for b in bad:
            print('  ' + b)
        return 1
    print(f'sitemobile: ok ({count} page/skin checks at {a.width}px)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
