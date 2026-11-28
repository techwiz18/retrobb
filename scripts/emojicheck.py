"""Emoji picker contract (issue #29).

Static markup/asset checks over HTTP plus a server-side round-trip:
the toggle, panel, categories and emoji buttons render on all five
composers; the stylesheet and client script honour the interaction
contract; posted emoji round-trip byte-for-byte through posts and PMs.
"""
import html as htmlmod
import os
import re
import subprocess
import sys
import urllib.request
import urllib.parse
import http.cookiejar
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
DB = os.environ.get('RETROBB_TEST_DB', 'retrobb_test')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, 'storage', 'test-config.php')


def session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def sql(q):
    # utf8mb4 client: the shared mysql-sql.sh helper reads latin1, which turns
    # 4-byte glyphs into '?'. Storage is utf8mb4 (the page round-trip proves
    # it), so this suite queries as utf8mb4 to assert on stored truth.
    r = subprocess.run(['docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot',
                        '-N', '-B', '--default-character-set=utf8mb4', DB, '-e', q],
                       capture_output=True, text=True,
                       cwd=ROOT, env=dict(os.environ, RETROBB_TEST_DB=DB))
    return r.stdout.strip()


def csrf(html):
    m = re.search(r'name="csrf" value="([^"]+)"', html)
    return m.group(1) if m else None


op = session()
html = op.open(base + '/login').read().decode()
op.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
    {'csrf': csrf(html), 'login': 'admin', 'password': 'admin123'}).encode()))

home = op.open(base + '/').read().decode()
fm = re.search(r'/forum/([a-z0-9\-]+)\.f(\d+)', home)
check('fixture forum found', bool(fm), 'no forum link on index')
fid = fm.group(2) if fm else '1'
fhtml = op.open(base + '/forum/%s.f%s' % (fm.group(1), fm.group(2))).read().decode() if fm else ''
tm = re.search(r'/topic/([a-z0-9\-]+)\.t(\d+)', fhtml)
check('fixture topic found', bool(tm), 'no topic link in forum')
tslug, tid = (tm.group(1), tm.group(2)) if tm else ('x', '1')
tpath = '/topic/%s.t%s' % (tslug, tid)

# an editable post by admin (ids drift; discover one we may edit)
thtml = op.open(base + tpath).read().decode()
editm = re.search(r'/post/(\d+)/edit', thtml)
edit_path = '/post/%s/edit' % editm.group(1) if editm else '/post/1/edit'

pages = {}
for label, path in [('reply', tpath), ('new-topic', '/new-topic/%s' % fid),
                    ('post-edit', edit_path), ('pm-compose', '/pm/new'),
                    ('pm-draft', '/pm/draft/new')]:
    try:
        pages[label] = op.open(base + path).read().decode()
    except urllib.error.HTTPError as e:
        pages[label] = ''
        check('%s page loads' % label, False, 'HTTP %s' % e.code)

emoji_sets = {}
for label, html in pages.items():
    if not html:
        continue
    toggles = re.findall(r'<button[^>]*aria-label="Insert emoji"[^>]*>', html)
    check('%s has exactly one emoji toggle' % label, len(toggles) == 1, '%d' % len(toggles))
    if not toggles:
        continue
    tag = toggles[0]
    check('%s toggle is a non-submit button' % label, 'type="button"' in tag, tag[:120])
    m = re.search(r'aria-expanded="([^"]*)"', tag)
    check('%s toggle starts collapsed' % label, bool(m) and m.group(1) == 'false',
          m.group(1) if m else 'missing')
    m = re.search(r'aria-controls="([^"]+)"', tag)
    pid = m.group(1) if m else None
    check('%s toggle controls a panel' % label, bool(pid) and ('id="%s"' % pid) in html,
          pid or 'missing')
    if not pid:
        continue
    pm = re.search(r'<div[^>]*id="%s"[^>]*>' % re.escape(pid), html)
    check('%s panel is hidden by default' % label, bool(pm) and 'hidden' in pm.group(0),
          pm.group(0)[:120] if pm else 'missing')
    check('%s panel has a category group' % label, 'role="group"' in html)
    grids = re.findall(r'data-emoji-category="([^"]+)"', html)
    check('%s panel has per-category grids' % label, len(set(grids)) >= 3,
          '%d categories' % len(set(grids)))
    btns = re.findall(r'<button[^>]*data-emoji="([^"]*)"[^>]*aria-label="([^"]*)"[^>]*>|'
                      r'<button[^>]*aria-label="([^"]*)"[^>]*data-emoji="([^"]*)"[^>]*>', html)
    check('%s emoji buttons carry name + glyph' % label, len(btns) > 0, '%d' % len(btns))
    glyphs = []
    bad = []
    for b in btns:
        glyph = htmlmod.unescape(b[0] or b[3])
        name = b[1] or b[2]
        if not glyph or not name:
            bad.append(repr((glyph, name)))
        elif any(c in glyph for c in '[]<>'):
            bad.append(repr(glyph))
        elif ':' in glyph and len(glyph) > 2:
            bad.append(repr(glyph))
        else:
            glyphs.append((glyph, name))
    check('%s emoji values are bare glyphs' % label, not bad, '; '.join(bad[:3]))
    check('%s emoji count in 100-200 band' % label, 100 <= len(glyphs) <= 200, '%d' % len(glyphs))
    ids = re.findall(r'id="(emoji-panel-[^"]+)"', html)
    check('%s panel ids unique' % label, len(ids) == len(set(ids)) and len(ids) >= 1,
          ','.join(ids[:4]))
    # every data-emoji button must also be inside this page's panel
    emoji_sets[label] = glyphs

# formatting buttons survive on the three toolbar views
for label, path in [('reply', tpath), ('new-topic', None), ('post-edit', None)]:
    html = pages[label]
    if not html:
        continue
    missing = [s for s in ['[b][/b]', '[i][/i]', '[url][/url]', '[quote][/quote]', '[code][/code]']
               if s not in html]
    check('%s keeps all formatting buttons' % label, not missing, '; '.join(missing))

# asset contract
css = op.open(base + '/assets/style-retro.css').read().decode()
check('css defines 44px grid cells', '44px' in css and 'emoji' in css.lower())
check('css caps panel with inner scroll',
      bool(re.search(r'\.emoji-panel[^{]*\{[^}]*max-height', css, re.S)) and 'overflow' in css)
check('css keeps panel in normal flow on narrow screens',
      bool(re.search(r'@media[^{]*\(max-width:[^)]*\)[^{]*\{[^}]*\.emoji', css, re.S)))
js = op.open(base + '/assets/forum.js').read().decode()
check('client script handles the emoji attribute', 'data-emoji' in js)
check('client script keeps selectionStart-missing append fallback',
      'selectionStart' in js and 'append' in js.lower())
check('client script closes on Escape', 'Escape' in js)
check('client script closes on outside press', 'closest' in js and 'aria-expanded' in js)
check('emoji never goes through the formatting attribute',
      'data-emoji' in js and not bool(re.search(r'getAttribute\(.data-emoji.\).*data-bb|data-bb.*data-emoji', js)))

# server-side round-trip through a real reply + PM
glyphs = emoji_sets.get('reply', [])
four_byte = next((g for g, _ in glyphs if len(g) == 1 and ord(g) > 0xFFFF), None)
zwj = next((g for g, _ in glyphs if '\u200d' in g), None)
check('shipped set has a 4-byte glyph', bool(four_byte), repr(four_byte))
check('shipped set has a ZWJ sequence', bool(zwj), repr(zwj))

posted = None
last_id = None
if four_byte and zwj:
    body = 'emojicheck hello %s [b]bold[/b] %s [quote]quoted %s[/quote]' % (four_byte, zwj, four_byte)
    thtml = op.open(base + tpath).read().decode()
    tok = csrf(thtml)
    check('reply form csrf present', bool(tok))
    op.open(urllib.request.Request(base + tpath + '/reply',
                                  data=urllib.parse.urlencode({'csrf': tok, 'body': body}).encode()))
    after = op.open(base + tpath).read().decode()
    check('topic page returns identical emoji bytes', body in after or
          (four_byte in after and zwj in after), body[:60])
    row = sql("SELECT id, body_bbcode, body_html FROM posts WHERE body_bbcode LIKE 'emojicheck hello%'"
              " ORDER BY id DESC LIMIT 1")
    check('reply row stored', bool(row), row[:80] if row else 'none')
    if row:
        last_id = row.split('\t')[0] if '\t' in row else row.split()[0]
        stored = sql("SELECT body_bbcode FROM posts WHERE id=%s" % last_id)
        check('stored bbcode equals what was posted', stored == body, stored[:80])
        if os.path.isfile(CFG):
            php = (r'''<?php
require '/app/core/helpers.php';
require '/app/core/Db.php';
require '/app/core/Slug.php';
require '/app/core/Hooks.php';
require '/app/core/BBCode.php';
require '/app/core/Mentions.php';
require '/app/core/PostBody.php';
$id = %d;
$row = RetroBB\Core\Db::pdo()->query('SELECT body_bbcode, body_html FROM posts WHERE id=' . $id)->fetch();
if (!$row) { echo "NOROW"; exit(2); }
echo ($row['body_html'] === RetroBB\Core\PostBody::render($row['body_bbcode'])) ? "MATCH" : "MISMATCH";
''' % int(last_id))
            proc = subprocess.run(
                ['docker', 'run', '--rm', '-i', '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php',
                 '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php'],
                input=php, capture_output=True, text=True)
            check('stored html equals renderer output', proc.stdout.strip() == 'MATCH',
                  (proc.stdout + proc.stderr).strip()[-200:])
        check('quoted emoji survives rendering', ('quoted %s' % four_byte) in after)
        sql("DELETE FROM posts WHERE id=%s" % last_id)

    # emoji-heavy body still passes the minimum-length validation
    tiny = '%s%s' % (four_byte, zwj)
    thtml = op.open(base + tpath).read().decode()
    tok = csrf(thtml)
    op.open(urllib.request.Request(base + tpath + '/reply',
                                  data=urllib.parse.urlencode({'csrf': tok, 'body': tiny}).encode()))
    row2 = sql("SELECT id FROM posts WHERE body_bbcode=%s ORDER BY id DESC LIMIT 1"
               % ("'" + tiny.replace("'", "''") + "'"))
    check('emoji-only body passes min-length validation', bool(row2))
    if row2:
        sql("DELETE FROM posts WHERE id=%s" % (row2.split()[0]))

    # PM path
    pmhtml = op.open(base + '/pm/new').read().decode()
    tok = csrf(pmhtml)
    check('pm form csrf present', bool(tok))
    pmbody = 'emojicheck pm %s %s' % (four_byte, zwj)
    try:
        op.open(urllib.request.Request(base + '/pm/new', data=urllib.parse.urlencode(
            {'csrf': tok, 'to': 'PixelMod', 'subject': 'emojicheck', 'body': pmbody}).encode()))
    except urllib.error.HTTPError as e:
        note('pm send status: %s' % e.code)
    pmrow = sql("SELECT id FROM pms WHERE body_bbcode LIKE 'emojicheck pm%' ORDER BY id DESC LIMIT 1")
    check('pm row stored', bool(pmrow), pmrow[:60] if pmrow else 'none')
    if pmrow:
        pmid = pmrow.split()[0]
        pmshow = op.open(base + '/pm/%s' % pmid).read().decode()
        check('pm page returns identical emoji bytes', four_byte in pmshow and zwj in pmshow)
        pmb = sql("SELECT body_bbcode FROM pms WHERE id=%s" % pmid)
        check('pm stored bbcode equals what was posted', pmb == pmbody, pmb[:80])
        sql("DELETE FROM pms WHERE id=%s" % pmid)
    posted = True

finish()
