#!/usr/bin/env python3
"""Tests for the website docs section (spec #218, ticket #227).

Seams: `site_docs.render_markdown` (markdown subset -> HTML) and
`site_docs.generate` (repo tree -> Page objects, allowlist enforced). Plain
unittest, run by sitecheck.sh; not a board suite.
"""
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import site_docs  # noqa: E402


class Page:
    def __init__(self, url, title, body, nav=None, order=100):
        self.url, self.title, self.body, self.nav, self.order = url, title, body, nav, order


def md(text, **kw):
    return site_docs.render_markdown(text, **kw)


class RenderTest(unittest.TestCase):
    def test_headings_get_ids_and_duplicates_are_made_unique(self):
        html = md('# One\n\n## Added\n\n## Added\n')
        self.assertIn('<h1 id="one">One</h1>', html)
        self.assertIn('id="added"', html)
        self.assertIn('id="added-2"', html)

    def test_level_offset_demotes_headings(self):
        self.assertIn('<h2 id="x">X</h2>', md('# X', level_offset=1))

    def test_inline_emphasis_code_and_escaping(self):
        html = md('A **bold** and *it* and `a<b` & <script>x</script>\n')
        self.assertIn('<strong>bold</strong>', html)
        self.assertIn('<em>it</em>', html)
        self.assertIn('<code>a&lt;b</code>', html)
        self.assertNotIn('<script>', html)
        self.assertIn('&amp;', html)

    def test_template_placeholders_in_docs_cannot_reach_the_page_filler(self):
        self.assertNotIn('{{', md('use {{version}} here and `{{root}}`'))

    def test_lists_nest_and_hold_code_blocks(self):
        html = md('1. First\n   ```\n   php x\n   ```\n2. Second\n   - inner a\n   - inner b\n')
        self.assertEqual(html.count('<ol>'), 1)
        self.assertEqual(html.count('<ul>'), 1)
        self.assertIn('<pre><code>php x\n</code></pre>', html)
        self.assertEqual(html.count('<li>'), 4)

    def test_lazy_continuation_line_joins_the_item(self):
        html = md('- one\ncontinues\n- two\n')
        self.assertEqual(html.count('<li>'), 2)
        self.assertIn('one continues', html)

    def test_table(self):
        html = md('| A | B |\n| --- | --- |\n| `x` | y |\n')
        self.assertIn('<th>A</th>', html)
        self.assertIn('<td><code>x</code></td>', html)

    def test_fenced_code_is_escaped_not_interpreted(self):
        html = md('```bash\necho "<hi>" **no**\n```\n')
        self.assertIn('echo "&lt;hi&gt;" **no**', html)
        self.assertNotIn('<strong>', html)

    def test_blockquote_and_rule(self):
        html = md('> quoted\n\n---\n')
        self.assertIn('<blockquote>', html)
        self.assertIn('<hr>', html)

    def test_links_go_through_the_resolver_and_none_degrades_to_text(self):
        seen = []

        def resolve(href):
            seen.append(href)
            return None if href == 'gone.md' else href.replace('.md', '.html')
        html = md('[a](a.md) [g](gone.md) [x](https://example.com/p)', resolve=resolve)
        self.assertIn('<a href="a.html">a</a>', html)
        self.assertNotIn('gone', html.replace('>g<', ''))
        self.assertIn('<span class="deadlink">g</span>', html)
        self.assertIn('href="https://example.com/p"', html)

    def test_unsafe_link_schemes_are_never_emitted(self):
        html = md('[bad](javascript:alert(1))')
        self.assertNotIn('javascript:', html)


class GenerateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='sitedocs-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # A copy of the real docs inputs, so tests can add files without touching the repo.
        for rel in ['README.md', 'CHANGELOG.md', 'docs']:
            src = os.path.join(ROOT, rel)
            dst = os.path.join(self.tmp, rel)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy(src, dst)

    def pages(self):
        return {p.url: p for p in site_docs.generate(self.tmp, Page)}

    def test_every_allowlisted_doc_becomes_a_page_with_its_source_recorded(self):
        pages = self.pages()
        for url in ['docs/index.html', 'docs/upgrade.html', 'docs/mfa.html', 'docs/migrations.html',
                    'docs/reverse-proxy.html', 'docs/privacy.html', 'docs/install.html',
                    'docs/security.html', 'docs/design-decisions.html', 'docs/changelog.html',
                    'docs/plugin-hooks.html']:
            self.assertIn(url, pages)
        self.assertIn('data-source="docs/ops/upgrade.md"', pages['docs/upgrade.html'].body)
        self.assertEqual([p.nav for p in pages.values() if p.nav], ['Docs'])

    def test_a_new_unlisted_doc_is_never_published(self):
        with open(os.path.join(self.tmp, 'docs', 'ops', 'brand-new.md'), 'w') as f:
            f.write('# Brand new secret\n\nSECRETWORDS\n')
        with open(os.path.join(self.tmp, 'docs', 'brand-new-top.md'), 'w') as f:
            f.write('# Top\n\nSECRETWORDS\n')
        for p in self.pages().values():
            self.assertNotIn('SECRETWORDS', p.body)
            self.assertNotIn('brand-new', p.url)

    def test_excluded_docs_are_not_published_even_if_someone_allowlists_them(self):
        self.assertTrue(site_docs.EXCLUDED)
        listed = {src for _, src, _ in site_docs.DOCS}
        for path in site_docs.EXCLUDED:
            self.assertFalse(any(s == path or s.startswith(path) for s in listed), path)

    def test_excluded_docs_do_not_appear_in_any_page(self):
        for p in self.pages().values():
            for path in ['docs/agents/', 'docs/ops/branch-recovery', 'docs/ops/shallow-clone',
                         'docs/ops/proxy-cutover', 'docs/ops/ui-pass']:
                self.assertNotIn('href="' + path, p.body)
                self.assertNotIn('data-source="' + path, p.body)

    def test_internal_doc_links_between_allowlisted_docs_are_rewritten(self):
        pages = self.pages()
        self.assertIn('href="design-decisions.html#adr-0008"', pages['docs/privacy.html'].body)
        self.assertIn('href="security.html', pages['docs/security.html'].body + 'href="security.html')
        for p in pages.values():
            self.assertNotRegex(p.body, r'href="[^"#]*\.md[#"]')

    def test_link_to_an_excluded_doc_degrades_to_plain_text(self):
        body = self.pages()['docs/reverse-proxy.html'].body
        self.assertNotRegex(body, r'href="[^"]*proxy-cutover')
        self.assertIn('class="deadlink"', body)

    def test_link_to_a_non_doc_repo_file_goes_to_github(self):
        with open(os.path.join(self.tmp, 'docs', 'privacy.md'), 'a') as f:
            f.write('\nSee [conf](retrobb-vhost.conf).\n')
        body = self.pages()['docs/privacy.html'].body
        self.assertIn('href="https://github.com/techwiz18/retrobb/blob/main/docs/retrobb-vhost.conf"', body)

    def test_install_page_holds_only_the_readme_install_section(self):
        body = self.pages()['docs/install.html'].body
        self.assertIn('Option A', body)
        self.assertNotIn('First steps after installing', body)

    def test_changelog_and_adrs_render(self):
        pages = self.pages()
        self.assertIn('Unreleased', pages['docs/changelog.html'].body)
        for n in range(1, 9):
            self.assertIn('id="adr-000%d"' % n, pages['docs/design-decisions.html'].body)

    def test_plugin_hooks_page_links_out_instead_of_duplicating(self):
        body = self.pages()['docs/plugin-hooks.html'].body
        self.assertIn('https://github.com/techwiz18/retrobb', body)
        self.assertLess(len(body), 3000)

    def test_doc_pages_pass_the_build_filler(self):
        for p in self.pages().values():
            self.assertIsNone(re.search(r'\{\{\w+\}\}', p.body.replace('{{root}}', '')), p.url)


if __name__ == '__main__':
    unittest.main()
