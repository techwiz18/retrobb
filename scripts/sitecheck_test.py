#!/usr/bin/env python3
"""Tests for the project website build and sitecheck (spec #218, ticket #224).

Drives both scripts through their command lines, the way CI does, against
temporary output directories. Plain unittest on purpose: this is not a board
suite, so it stays out of runtests.py and the gate (sitecheck.sh runs it).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                          capture_output=True, text=True, cwd=ROOT)


def board_version():
    text = open(os.path.join(ROOT, 'core', 'helpers.php'), encoding='utf-8').read()
    return re.search(r"const RETROBB_VERSION = '([^']+)'", text).group(1)


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sitetest-')
        self.out = os.path.join(self.tmp, 'out')
        built = run('build-site.py', '--out', self.out)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def page(self, name='index.html'):
        return os.path.join(self.out, name)

    def edit(self, name, fn):
        path = self.page(name)
        text = open(path, encoding='utf-8').read()
        open(path, 'w', encoding='utf-8').write(fn(text))

    def check(self):
        return run('sitecheck.py', '--dir', self.out)

    def test_home_shows_the_running_version_and_passes_the_check(self):
        html = open(self.page(), encoding='utf-8').read()
        self.assertIn(board_version(), html)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_home_has_wordmark_tagline_and_favicon(self):
        html = open(self.page(), encoding='utf-8').read()
        self.assertIn('RetroBB', html)
        self.assertIn('the old-school forum, reborn', html)
        self.assertIn('favicon.svg', html)
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'assets', 'favicon.svg')))

    def test_page_needs_no_javascript_and_sets_no_cookie(self):
        html = open(self.page(), encoding='utf-8').read().lower()
        self.assertNotIn('<script', html)
        self.assertNotIn('document.cookie', html)

    def test_broken_internal_link_fails(self):
        self.edit('index.html', lambda t: t.replace('</main>', '<a href="no-such-page.html">x</a></main>'))
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('no-such-page.html', result.stdout)

    def test_missing_fragment_fails(self):
        self.edit('index.html', lambda t: t.replace('</main>', '<a href="#nope-not-here">x</a></main>'))
        self.assertNotEqual(self.check().returncode, 0)

    def test_version_differing_from_core_fails(self):
        self.edit('index.html', lambda t: t.replace(board_version(), '0.0.1-wrong'))
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('version', result.stdout.lower())

    def test_external_resource_load_fails(self):
        for tag in ('<img src="https://cdn.example.com/a.png" alt="">',
                    '<link rel="stylesheet" href="//fonts.example.com/x.css">',
                    '<script src="https://cdn.example.com/x.js"></script>'):
            with self.subTest(tag=tag):
                self.edit('index.html', lambda t, tag=tag: t.replace('</main>', tag + '</main>', 1))
                self.assertNotEqual(self.check().returncode, 0)
                self.setUp()

    def test_external_css_url_fails(self):
        css = os.path.join(self.out, 'assets', 'site.css')
        open(css, 'a', encoding='utf-8').write('\nbody{background:url(https://x.example/a.png)}\n')
        self.assertNotEqual(self.check().returncode, 0)

    def test_outbound_anchor_links_are_allowed(self):
        self.edit('index.html', lambda t: t.replace('</main>', '<a href="https://github.com/techwiz18/retrobb">gh</a></main>'))
        self.assertEqual(self.check().returncode, 0)

    def test_site_is_outside_the_runtime_set(self):
        import branchcheck
        self.assertFalse(branchcheck.in_runtime_set('site/pages/index.html'))
        self.assertFalse(branchcheck.in_runtime_set('scripts/build-site.py'))


if __name__ == '__main__':
    unittest.main()
