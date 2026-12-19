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


class BuiltSite(unittest.TestCase):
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


class SiteTest(BuiltSite):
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


class DocsSectionTest(BuiltSite):
    """The docs allowlist, enforced on the built output (ticket #227)."""

    def html_files(self):
        for d, _, names in os.walk(self.out):
            for n in names:
                if n.endswith('.html'):
                    yield os.path.join(d, n)

    def test_docs_section_is_built_linked_from_the_nav_and_passes(self):
        home = open(self.page(), encoding='utf-8').read()
        self.assertIn('docs/index.html', home)
        for name in ('index', 'upgrade', 'mfa', 'migrations', 'reverse-proxy', 'privacy',
                     'install', 'security', 'design-decisions', 'changelog', 'plugin-hooks'):
            self.assertTrue(os.path.isfile(self.page('docs/%s.html' % name)), name)
        self.assertEqual(self.check().returncode, 0)

    def test_excluded_docs_are_absent_from_the_output(self):
        for rel in ('agents/ticket-worker', 'ops/branch-recovery', 'ops/shallow-clone',
                    'ops/proxy-cutover', 'ops/ui-pass'):
            source = os.path.join(ROOT, 'docs', rel + '.md')
            self.assertTrue(os.path.isfile(source), source)
            title = open(source, encoding='utf-8').readline().lstrip('# ').strip()
            for f in self.html_files():
                self.assertNotIn('>' + title + '<', open(f, encoding='utf-8').read(), (rel, f))
            self.assertFalse(os.path.exists(self.page('docs/' + os.path.basename(rel) + '.html')))

    def test_check_fails_when_an_excluded_doc_is_published(self):
        with open(self.page('docs/ui-pass.html'), 'w', encoding='utf-8') as f:
            f.write('<meta name="retrobb-version" content="%s"><div data-source="docs/ops/ui-pass.md">x</div>'
                    % board_version())
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ui-pass', result.stdout)

    def test_check_fails_for_a_docs_page_that_is_not_on_the_allowlist(self):
        with open(self.page('docs/new-doc.html'), 'w', encoding='utf-8') as f:
            f.write('<meta name="retrobb-version" content="%s"><p>hello</p>' % board_version())
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('new-doc.html', result.stdout)

    def test_check_fails_for_a_page_sourced_from_an_unlisted_doc(self):
        self.edit('docs/upgrade.html', lambda t: t.replace('data-source="docs/ops/upgrade.md"',
                                                           'data-source="docs/ops/brand-new.md"'))
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('brand-new.md', result.stdout)

    def test_a_new_unlisted_doc_in_the_repo_never_reaches_the_output(self):
        new = os.path.join(ROOT, 'docs', 'zz-unlisted-sitetest.md')
        self.addCleanup(lambda: os.path.exists(new) and os.remove(new))
        with open(new, 'w', encoding='utf-8') as f:
            f.write('# Unlisted\n\nUNLISTEDMARKER\n')
        out2 = os.path.join(self.tmp, 'out2')
        self.assertEqual(run('build-site.py', '--out', out2).returncode, 0)
        for d, _, names in os.walk(out2):
            for n in names:
                if n.endswith('.html'):
                    self.assertNotIn('UNLISTEDMARKER', open(os.path.join(d, n), encoding='utf-8').read())
        self.assertFalse(os.path.exists(os.path.join(out2, 'docs', 'zz-unlisted-sitetest.html')))

    def test_internal_doc_links_resolve_and_a_broken_one_fails(self):
        self.assertEqual(self.check().returncode, 0)
        self.edit('docs/privacy.html', lambda t: t.replace('design-decisions.html#adr-0008',
                                                           'design-decisions.html#adr-9999'))
        self.assertNotEqual(self.check().returncode, 0)


if __name__ == '__main__':
    unittest.main()
