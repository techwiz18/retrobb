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

from site_common import append_text, board_version, read_text, write_text  # noqa: E402


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, script), *args],
                          capture_output=True, text=True, cwd=ROOT)


def readme():
    return read_text(os.path.join(ROOT, 'README.md'))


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
        text = read_text(path)
        write_text(path, fn(text))

    def check(self):
        return run('sitecheck.py', '--dir', self.out)

    def test_home_shows_the_running_version_and_passes_the_check(self):
        html = read_text(self.page())
        self.assertIn(board_version(), html)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_home_has_wordmark_tagline_and_favicon(self):
        html = read_text(self.page())
        self.assertIn('RetroBB', html)
        self.assertIn('the old-school forum, reborn', html)
        self.assertIn('favicon.svg', html)
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'assets', 'favicon.svg')))

    def test_page_has_no_inline_script_and_sets_no_cookie(self):
        html = read_text(self.page()).lower()
        self.assertEqual(re.findall(r'<script(?![^>]*\ssrc=)', html), [])
        self.assertNotIn('document.cookie', html)

    def test_without_js_every_page_is_classic_auto(self):
        # The markup itself carries the fallback; the script only changes it.
        html = read_text(self.page())
        body = re.search(r'<body[^>]*class="([^"]*)"', html).group(1).split()
        self.assertIn('skin-classic', body)
        self.assertIn('theme-auto', body)
        self.assertNotIn('theme-dark', body)

    def test_all_skins_and_modes_have_tokens_in_the_built_css(self):
        css = read_text(os.path.join(self.out, 'assets', 'site.css'))
        for sel in ('body.skin-midnight', 'body.skin-silver', 'body.theme-dark',
                    'body.skin-midnight.theme-dark', 'body.skin-silver.theme-dark',
                    'body.theme-auto', 'body.skin-midnight.theme-auto',
                    'body.skin-silver.theme-auto', 'prefers-color-scheme: dark'):
            self.assertIn(sel, css)

    def test_every_page_loads_the_switcher_script(self):
        html = read_text(self.page())
        self.assertIn('assets/skin.js', html)
        self.assertTrue(os.path.isfile(os.path.join(self.out, 'assets', 'skin.js')))

    def test_script_remembers_the_choice_only_in_local_storage(self):
        js = read_text(os.path.join(self.out, 'assets', 'skin.js'))
        self.assertIn('localStorage', js)

    def test_switcher_is_the_boards_strip_of_buttons_not_dropdowns(self):
        js = read_text(os.path.join(self.out, 'assets', 'skin.js'))
        self.assertNotIn("createElement('select')", js)
        self.assertNotIn('Mode', js)
        for needle in ("'skinswitch'", "group('Skin'", "group('Theme'", "'button'", "'on'", 'aria-pressed'):
            with self.subTest(needle=needle):
                self.assertIn(needle, js)

    def test_built_css_carries_the_boards_skinswitch_rules(self):
        board = read_text(os.path.join(ROOT, 'public', 'assets', 'style-retro.css'))
        css = read_text(os.path.join(self.out, 'assets', 'site.css'))
        rules = [ln.strip() for ln in board.splitlines() if '.skinswitch' in ln]
        self.assertGreaterEqual(len(rules), 6)
        for rule in rules:
            with self.subTest(rule=rule):
                self.assertIn(rule, css)
        self.assertNotIn('.skinbar', css)

    def test_skinswitch_mobile_rules_sit_inside_the_760px_query(self):
        css = read_text(os.path.join(self.out, 'assets', 'site.css'))
        m = re.search(r'@media \(max-width:760px\) \{\n(  \.skinswitch[^\n]*\n)+\}', css)
        self.assertIsNotNone(m)
        self.assertIn('min-height:44px', m.group(0))

    def test_cookie_write_in_script_fails(self):
        append_text(os.path.join(self.out, 'assets', 'skin.js'), '\ndocument.cookie = "a=b";\n')
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('cookie', result.stdout.lower())

    def test_other_storage_in_script_fails(self):
        for api in ('sessionStorage.setItem("a","b")', 'indexedDB.open("x")', 'cookieStore.set("a","b")'):
            with self.subTest(api=api):
                append_text(os.path.join(self.out, 'assets', 'skin.js'), '\n' + api + ';\n')
                self.assertNotEqual(self.check().returncode, 0)
                self.setUp()

    def test_inline_script_or_cookie_in_page_fails(self):
        for frag in ('<script>document.cookie="a=b"</script>', '<script>var x=1</script>'):
            with self.subTest(frag=frag):
                self.edit('index.html', lambda t, frag=frag: t.replace('</main>', frag + '</main>', 1))
                self.assertNotEqual(self.check().returncode, 0)
                self.setUp()

    def test_page_that_is_not_classic_auto_without_js_fails(self):
        self.edit('index.html', lambda t: t.replace('skin-classic theme-auto', 'skin-silver theme-dark'))
        self.assertNotEqual(self.check().returncode, 0)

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
        append_text(css, '\nbody{background:url(https://x.example/a.png)}\n')
        self.assertNotEqual(self.check().returncode, 0)

    def test_script_and_data_anchors_fail(self):
        for href in ('javascript:alert(1)', 'JaVaScRiPt:alert(1)', 'data:text/html,<b>x</b>'):
            with self.subTest(href=href):
                self.edit('index.html', lambda t, href=href: t.replace('</main>', '<a href="%s">x</a></main>' % href, 1))
                result = self.check()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('script or data link', result.stdout)
                self.setUp()

    def test_css_url_outside_the_site_fails(self):
        css = os.path.join(self.out, 'assets', 'site.css')
        # A file that exists, but beyond the output directory.
        append_text(css, '\nbody{background:url(../../../../../../../../etc/passwd)}\n')
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('broken url()', result.stdout)

    def test_outbound_anchor_links_are_allowed(self):
        self.edit('index.html', lambda t: t.replace('</main>', '<a href="https://github.com/techwiz18/retrobb">gh</a></main>'))
        self.assertEqual(self.check().returncode, 0)

    def test_site_is_outside_the_runtime_set(self):
        import branchcheck
        self.assertFalse(branchcheck.in_runtime_set('site/pages/index.html'))
        self.assertFalse(branchcheck.in_runtime_set('scripts/build-site.py'))


    def html(self, name):
        return read_text(self.page(name))

    def test_download_page_shows_version_and_release_candidate_label(self):
        html = self.html('download.html')
        self.assertIn(board_version(), html)
        # The label goes away with the final tag: a "-rc" version carries it, a final one must not.
        self.assertEqual('-rc' in board_version(), 'release candidate' in html.lower())

    def test_download_page_links_plainly_to_github_releases(self):
        html = self.html('download.html')
        version = board_version()
        zip_url = 'https://github.com/techwiz18/retrobb/releases/download/v%s/retrobb-v%s.zip' % (version, version)
        self.assertIn('<a href="%s">' % zip_url, html)
        self.assertIn('<a href="%s">' % zip_url, self.html('install.html'))
        self.assertIn('<a href="https://github.com/techwiz18/retrobb/releases">', html)
        self.assertIn('https://github.com/techwiz18/retrobb/releases/latest', readme())
        # The only script on the page is the same-origin skin switcher; nothing inline or third-party.
        self.assertEqual(re.findall(r'<script[^>]*>', html.lower()), ['<script src="assets/skin.js">'])

    def test_requirements_match_readme(self):
        m = re.search(r'\*\*PHP (\d+\.\d+)\+\*\* and \*\*MySQL (\d+)\+\*\*\s+\(or MariaDB (\d+\.\d+)\+\)', readme())
        self.assertIsNotNone(m, 'README requirements sentence changed')
        php, mysql, maria = m.groups()
        for name in ('download.html', 'install.html'):
            html = self.html(name)
            self.assertIn(f'PHP {php}+', html, name)
            self.assertIn(f'MySQL {mysql}+', html, name)
            self.assertIn(f'MariaDB {maria}+', html, name)
            self.assertIn('InnoDB', html, name)

    def test_install_guide_covers_zip_and_git_clone_paths(self):
        html = self.html('install.html')
        self.assertIn('cPanel', html)
        self.assertIn('git clone https://github.com/techwiz18/retrobb.git', html)
        self.assertIn('php bin/migrate.php --seed', html)
        self.assertIn('public/router.php', html)

    def test_both_pages_are_in_the_main_nav_and_check_passes(self):
        home = self.html('index.html')
        self.assertIn('href="download.html">Download<', home)
        self.assertIn('href="install.html">Install<', home)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    # --- home page, nav order, reachability, mobile (ticket #230) ---

    HOME_SECTIONS = ('features.html', 'gallery.html', 'download.html', 'install.html',
                     'docs/index.html', 'help.html', 'status.html', 'roadmap.html',
                     'docs/changelog.html', 'docs/developer-changelog.html',
                     'docs/design-decisions.html')

    def test_home_links_every_section_and_the_live_board(self):
        home = self.html('index.html')
        for target in self.HOME_SECTIONS:
            self.assertIn('href="' + target + '"', home, target)
        self.assertIn('https://techwiz.dad/forum/', home)
        self.assertIn('class="cat-row"', home)
        self.assertIn('class="statstrip"', home)

    def test_home_channel_label_is_not_hardcoded(self):
        src = read_text(os.path.join(ROOT, 'site', 'pages', 'index.html'))
        self.assertNotIn('release candidate', src.lower())
        self.assertIn('{{channel}}', src)

    def test_nav_orders_are_unique_in_the_real_site(self):
        result = run('sitecheck.py', '--dir', self.out)
        self.assertNotIn('nav order', result.stdout)

    def test_duplicate_nav_order_fails(self):
        site = os.path.join(self.tmp, 'site')
        shutil.copytree(os.path.join(ROOT, 'site'), site)
        path = os.path.join(site, 'pages', 'download.html')
        text = read_text(path)
        write_text(path, re.sub(r'(?m)^order:.*$', 'order: 20', text, count=1))
        result = run('sitecheck.py', '--dir', self.out, '--site', site)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('duplicate nav order 20', result.stdout)

    def test_page_not_reachable_from_home_fails(self):
        write_text(self.page('orphan.html'), self.html('help.html'))
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('orphan.html: not reachable from the home page', result.stdout)

    def test_page_linked_from_nowhere_else_fails(self):
        # Strip every anchor to help.html from every page: it must be reported unreachable.
        for dirpath, _, names in os.walk(self.out):
            for n in names:
                if n.endswith('.html'):
                    path = os.path.join(dirpath, n)
                    t = read_text(path)
                    write_text(path, 
                        re.sub(r'<a [^>]*href="(?:\.\./)*help\.html"[^>]*>.*?</a>', '', t, flags=re.S))
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('help.html: not reachable from the home page', result.stdout)

    def test_stylesheet_has_a_760px_mobile_pass(self):
        css = read_text(os.path.join(self.out, 'assets', 'site.css'))
        self.assertRegex(css, r'@media \(max-width:\s*760px\)')


if __name__ == '__main__':
    unittest.main()
