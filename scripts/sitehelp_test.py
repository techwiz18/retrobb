#!/usr/bin/env python3
"""Tests for the Get help, Honest status and Roadmap pages (spec #218, ticket #229).

Builds the site and asserts the wording the README makes claims about, so the
site cannot drift from it. Run by sitecheck.sh.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from site_common import board_version  # noqa: E402


class HelpPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='sitehelp-')
        built = subprocess.run([sys.executable, os.path.join(HERE, 'build-site.py'),
                                '--out', cls.tmp], capture_output=True, text=True)
        assert built.returncode == 0, built.stdout + built.stderr

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def html(self, name):
        with open(os.path.join(self.tmp, name), encoding='utf-8') as f:
            return f.read()

    def text(self, name):
        return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', self.html(name)))

    def test_get_help_points_at_issues_and_the_live_board(self):
        html = self.html('help.html')
        self.assertIn('href="https://github.com/techwiz18/retrobb/issues"', html)
        self.assertIn('href="https://techwiz.dad/forum/"', html)
        self.assertNotIn('Discussions', html)  # not enabled on the repo

    def test_honest_status_uses_the_readme_wording(self):
        text = self.text('status.html')
        for claim in ('young project', 'pair-programmed with AI',
                      'human-directed and human-reviewed', 'Back up first'):
            self.assertIn(claim, text)
        self.assertIn(board_version(), text)
        self.assertEqual('-rc' in board_version(), 'release candidate' in text)
        self.assertNotIn('real board', text)       # an unverifiable claim, not README-backed
        self.assertNotRegex(text, r'R-\d')         # no audit finding identifiers

    def test_roadmap_lists_the_readme_milestones(self):
        text = self.text('roadmap.html')
        for item in ('v0.4', 'v0.5', 'v0.6', board_version(), '1.0.0', 'After 1.0'):
            self.assertIn(item, text)

    def test_nav_links_to_the_three_pages(self):
        home = self.html('index.html')
        for page in ('help.html', 'status.html', 'roadmap.html'):
            self.assertIn('href="' + page + '"', home)


if __name__ == '__main__':
    unittest.main()
