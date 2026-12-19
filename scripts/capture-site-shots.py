#!/usr/bin/env python3
"""Capture the project-website screenshots (spec #218, ticket #228).

    sh scripts/testenv.sh && . storage/test.env
    python3 scripts/capture-site-shots.py [--out site/assets/shots]

Needs python3 with `playwright` (and its chromium) and `Pillow`. Drives the
throwaway test board named by RETROBB_TEST_BASE only: it refuses any base that
is not localhost, and never touches the dev board (:8080) or retrobb_live.
Writes <skin>-<mode>-<page>.png (palette-quantised for size).
"""
import argparse
import io
import os
import sys
from urllib.parse import urlparse

from PIL import Image
from playwright.sync_api import sync_playwright

PAGES = {
    'index': '/',
    'topic': '/topic/what-was-your-first-forum.t2',
    'members': '/members',
    'admin': '/admin/features',
}
SKINS = ['classic', 'midnight', 'silver']
MODES = ['light', 'dark']


def shrink(png, colors=128):
    img = Image.open(io.BytesIO(png)).convert('RGB')
    out = io.BytesIO()
    img.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(out, 'PNG', optimize=True)
    return out.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='site/assets/shots')
    args = ap.parse_args()
    base = os.environ.get('RETROBB_TEST_BASE', '')
    host = urlparse(base).hostname
    if host not in ('localhost', '127.0.0.1') or urlparse(base).port in (None, 8080):
        sys.exit('capture: set RETROBB_TEST_BASE to a throwaway test board (. storage/test.env); never :8080')
    os.makedirs(args.out, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for skin in SKINS:
            for mode in MODES:
                for view, (w, h) in (('d', (1100, 760)), ('m', (760, 900))):
                    ctx = browser.new_context(viewport={'width': w, 'height': h})
                    ctx.add_cookies([{'name': 'retrobb_skin', 'value': skin, 'url': base},
                                     {'name': 'retrobb_theme', 'value': mode, 'url': base}])
                    page = ctx.new_page()
                    page.goto(base + '/login')
                    page.fill('input[name=login]', 'admin')
                    page.fill('input[name=password]', 'admin123')
                    page.click('form.narrow button[type=submit]')
                    page.wait_for_load_state()
                    shots = {k: v for k, v in PAGES.items()} if view == 'd' else {'mobile': PAGES['topic']}
                    for name, path in shots.items():
                        page.goto(base + path)
                        page.wait_for_load_state('networkidle')
                        cls = page.evaluate('document.body.className')
                        assert 'skin-' + skin in cls or skin == 'classic', cls
                        assert 'theme-' + mode in cls, cls
                        data = shrink(page.screenshot(full_page=False))
                        fn = os.path.join(args.out, f'{skin}-{mode}-{name}.png')
                        open(fn, 'wb').write(data)
                        print(fn, len(data) // 1024, 'KB')
                    ctx.close()
        browser.close()


if __name__ == '__main__':
    main()
