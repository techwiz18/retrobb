#!/usr/bin/env python3
"""Docs allowlist enforced on the built site (spec #218, ticket #227).

Drives build-site.py and sitecheck.py through their command lines, like
sitecheck_test.py. Plain unittest, run by sitecheck.sh.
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

from site_common import board_version, read_text, write_text  # noqa: E402


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                          capture_output=True, text=True, cwd=ROOT)


class DocsSectionTest(unittest.TestCase):
    """The docs allowlist, enforced on the built output (ticket #227)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sitedocs-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.out = os.path.join(self.tmp, 'out')
        built = run('build-site.py', '--out', self.out)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)

    def tree_copy(self):
        """A copy of everything the build reads, so a test can add files without touching the repo."""
        root = os.path.join(self.tmp, 'tree')
        for rel in ('README.md', 'CHANGELOG.md', 'DEVELOPER_CHANGELOG.md', 'core/helpers.php',
                    'public/assets/style-retro.css', 'docs', 'site'):
            src, dst = os.path.join(ROOT, rel), os.path.join(root, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy(src, dst)
        return root

    def page(self, name='index.html'):
        return os.path.join(self.out, name)

    def edit(self, name, fn):
        write_text(self.page(name), fn(read_text(self.page(name))))

    def check(self):
        return run('sitecheck.py', '--dir', self.out)

    def html_files(self):
        for d, _, names in os.walk(self.out):
            for n in names:
                if n.endswith('.html'):
                    yield os.path.join(d, n)

    def test_docs_section_is_built_linked_from_the_nav_and_passes(self):
        home = read_text(self.page())
        self.assertIn('docs/index.html', home)
        for name in ('index', 'upgrade', 'mfa', 'migrations', 'reverse-proxy', 'privacy',
                     'install', 'security', 'design-decisions', 'changelog',
                     'developer-changelog', 'plugin-hooks'):
            self.assertTrue(os.path.isfile(self.page('docs/%s.html' % name)), name)
        self.assertEqual(self.check().returncode, 0)

    def test_excluded_docs_are_absent_from_the_output(self):
        for rel in ('agents/ticket-worker', 'ops/branch-recovery', 'ops/shallow-clone',
                    'ops/proxy-cutover', 'ops/ui-pass'):
            source = os.path.join(ROOT, 'docs', rel + '.md')
            self.assertTrue(os.path.isfile(source), source)
            title = read_text(source).splitlines()[0].lstrip('# ').strip()
            for f in self.html_files():
                self.assertNotIn('>' + title + '<', read_text(f), (rel, f))
            self.assertFalse(os.path.exists(self.page('docs/' + os.path.basename(rel) + '.html')))

    def test_check_fails_when_an_excluded_doc_is_published(self):
        write_text(self.page('docs/ui-pass.html'),
                   '<meta name="retrobb-version" content="%s"><div data-source="docs/ops/ui-pass.md">x</div>'
                   % board_version())
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ui-pass', result.stdout)

    def test_check_fails_for_a_docs_page_that_is_not_on_the_allowlist(self):
        write_text(self.page('docs/new-doc.html'),
                   '<meta name="retrobb-version" content="%s"><p>hello</p>' % board_version())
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
        tree = self.tree_copy()
        write_text(os.path.join(tree, 'docs', 'zz-unlisted-sitetest.md'), '# Unlisted\n\nUNLISTEDMARKER\n')
        out2 = os.path.join(self.tmp, 'out2')
        built = run('build-site.py', '--root', tree, '--site', os.path.join(tree, 'site'), '--out', out2)
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        for d, _, names in os.walk(out2):
            for n in names:
                if n.endswith('.html'):
                    self.assertNotIn('UNLISTEDMARKER', read_text(os.path.join(d, n)))
        self.assertFalse(os.path.exists(os.path.join(out2, 'docs', 'zz-unlisted-sitetest.html')))

    def test_internal_doc_links_resolve_and_a_broken_one_fails(self):
        self.assertEqual(self.check().returncode, 0)
        # Point whichever doc link carries an ADR fragment at an id that does not exist.
        target = next(n for n in ('privacy', 'upgrade', 'migrations', 'reverse-proxy', 'mfa')
                      if 'design-decisions.html#adr-' in read_text(self.page('docs/%s.html' % n)))
        self.edit('docs/%s.html' % target,
                  lambda t: re.sub(r'design-decisions\.html#adr-\d{4}', 'design-decisions.html#adr-9999', t))
        self.assertNotEqual(self.check().returncode, 0)


if __name__ == '__main__':
    unittest.main()
