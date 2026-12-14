import os, re, struct, subprocess, sys, urllib.request, urllib.parse, urllib.error, zlib, http.cookiejar
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish

base = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8080')
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

# theme switch is POST + CSRF (issue #2): pull the sessionless nav token.
home = op.open(base + '/').read().decode()
tok = re.search(r'name="anon_csrf" value="([^"]+)"', home).group(1)
op.open(urllib.request.Request(base + '/theme/dark', data=urllib.parse.urlencode({'anon_csrf': tok}).encode()))

html = op.open(base + '/').read().decode()
check('dark class applied', 'theme-dark' in html)
check('css has dark vars', 'body.theme-dark' in op.open(base + '/assets/style-retro.css').read().decode())

# --- AdminCP theme customization (issue #15) ------------------------------
HEAD_RE = re.compile(r'<head>.*?</head>', re.S)

def head_of(html):
    m = HEAD_RE.search(html)
    return m.group(0) if m else ''

def session():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def csrf_of(html):
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)

def login(opener, u, p):
    html = opener.open(base + '/login').read().decode()
    opener.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
        {'csrf': csrf_of(html), 'login': u, 'password': p, 'next': '/'}).encode()))

def flatten(prefix, d, out):
    for k, v in d.items():
        key = prefix + '[' + k + ']'
        if isinstance(v, dict):
            flatten(key, v, out)
        else:
            out.append((key, v))

def post_theme(adm, fields):
    """POST the theme save form (raw hex fields — the no-JS fallback path)."""
    pairs = [(k, v) for k, v in fields.items() if not isinstance(v, dict)]
    flatten('tok', fields.get('tok', {}), pairs)
    flatten('label', fields.get('label', {}), pairs)
    page = adm.open(base + '/admin/theme').read().decode()
    pairs.append(('csrf', csrf_of(page)))
    try:
        return adm.open(urllib.request.Request(base + '/admin/theme/save',
            data=urllib.parse.urlencode(pairs).encode())).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code

def post_form(adm, formpage, path, fields):
    page = adm.open(base + formpage).read().decode()
    fields = dict(fields, csrf=csrf_of(page))
    try:
        return adm.open(urllib.request.Request(base + path,
            data=urllib.parse.urlencode(fields).encode())).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code

def multipart_post(adm, path, fields, files):
    B = '----retrobb15form'
    page = adm.open(base + '/admin/theme').read().decode()
    fields = dict(fields, csrf=csrf_of(page))
    body = bytearray()
    for k, v in fields.items():
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (B, k, v)).encode()
    for k, (fn, data, ctype) in files.items():
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\nContent-Type: %s\r\n\r\n' % (B, k, fn, ctype)).encode()
        body += data + b'\r\n'
    body += ('--%s--\r\n' % B).encode()
    req = urllib.request.Request(base + path, data=bytes(body),
        headers={'Content-Type': 'multipart/form-data; boundary=' + B})
    return adm.open(req).read().decode()

def make_png(w, h, alpha=False):
    def chunk(t, d):
        c = struct.pack('>I', len(d)) + t + d
        return c + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 6 if alpha else 2, 0, 0, 0)
    px = b'\x66\x77\x88\x00' if alpha else b'\x66\x77\x88'
    idat = zlib.compress((b'\x00' + px * w) * h)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', idat) + chunk(b'IEND', b'')

home0 = op.open(base + '/').read().decode()
head0 = head_of(home0)
check('nothing set: no override block on the guest page',
      '--bg:' not in home0 and '--link:' not in home0 and 'theme-overrides' not in home0)
check('nothing set: shipped mark in the masthead', 'class="floppy"' in home0)

adm = session()
login(adm, 'admin', 'admin123')
theme_page = adm.open(base + '/admin/theme').read().decode()
check('theme page renders for super admin',
      'AdminCP — Theme' in theme_page and 'name="tok[' in theme_page)

# prior tagline so the suite leaves the board as it found it
prior_tagline = re.search(r'name="board_tagline"[^>]*value="([^"]*)"', theme_page).group(1)

# Round-trip: one token per skin/mode, a renamed label, a new tagline.
# The real form prefills every label field, so each save carries the full
# label set — mirror that here.
labels = {'classic': 'Y2K Blue'}
for sk, light, dark in [('classic', '#112233', '#0a0b0c'),
                        ('midnight', '#334455', '#0d0e0f'),
                        ('silver', '#556677', '#161718')]:
    out, _ = post_theme(adm, {'skin': sk, 'mode': 'light',
                              'tok': {sk: {'light': {'bg': light}, 'dark': {'bg': dark}}},
                              'label': labels,
                              'board_tagline': 'Custom Tag 15'})
    if out:
        check('save accepted for %s' % sk, 'saved' in out.lower() or 'Theme' in out)

home = op.open(base + '/').read().decode()
check('inline block appears after the stylesheet link',
      home.index('assets/style-retro.css') < home.index('--bg:#112233'))
check('classic light override emitted in :root', ':root { --bg:#112233;' in home)
check('classic dark override emitted', 'body.theme-dark { --bg:#0a0b0c;' in home)
check('classic auto override emitted in the media query',
      re.search(r'@media \(prefers-color-scheme: dark\) \{\s*body\.theme-auto \{ --bg:#0a0b0c;', home) is not None)
check('midnight light override emitted', 'body.skin-midnight { --bg:#334455;' in home)
check('silver dark override emitted', 'body.skin-silver.theme-dark { --bg:#161718;' in home)
check('switcher shows the renamed label', 'Y2K Blue' in home and '<b class="on">Classic</b>' not in home)
check('tagline renders beside the logo', 'Custom Tag 15' in home)
check('unedited tokens inherit shipped values', '--panel:' not in home)

# No-JS raw-hex fallback: uppercase hex posts are accepted and stored lowercase.
post_theme(adm, {'skin': 'classic', 'mode': 'light',
                 'tok': {'classic': {'light': {'bg': '#112233', 'panel': '#ABCDEF'}}}})
home = op.open(base + '/').read().decode()
check('raw hex fallback stored lowercase', '--panel:#abcdef' in home, home[home.index('--panel:') if '--panel:' in home else 0:][:40])
check('section save keeps re-posted tokens', '--bg:#112233' in home)

# Malicious token values are rejected with nothing written.
for bad in ['url(#fff)', '#fff}', 'expression(#fff)', 'red', '#0bad0d;']:
    post_theme(adm, {'skin': 'classic', 'mode': 'light', 'tok': {'classic': {'light': {'bg': bad}}}})
    home = op.open(base + '/').read().decode()
    check('malicious value rejected: %s' % bad,
          '--bg:%s' % bad.rstrip(';') not in home and '--bg:#112233' in home)
# Unknown token names never persist.
post_theme(adm, {'skin': 'classic', 'mode': 'light',
                 'tok': {'classic': {'light': {'evil': '#fff', 'bg': '#112233'}}}})
home = op.open(base + '/').read().decode()
check('unknown token names never persist', '--evil' not in home and '--bg:#112233' in home)

# The theme page writes only its own keys.
post_theme(adm, {'skin': 'classic', 'mode': 'light', 'tok': {'classic': {'light': {'bg': '#112233'}}},
                 'board_name': 'HIJACKED_15'})
home = op.open(base + '/').read().decode()
check('theme save cannot alter the board name', 'HIJACKED_15' not in home)

# SVG and wrong-type uploads are rejected (nothing stored).
svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
svg_r = multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light'},
                       {'logo_file': ('evil.svg', svg, 'image/svg+xml')})
check('SVG logo rejected', 'Only PNG, JPEG or WebP logos are accepted' in svg_r)
fake_r = multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light'},
                        {'logo_file': ('fake.png', b'definitely not a png', 'image/png')})
check('fake PNG rejected', 'Only PNG, JPEG or WebP logos are accepted' in fake_r)
zero_r = multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light'},
                       {'logo_file': ('zero.png', make_png(0, 0), 'image/png')})
check('zero-dimension PNG rejected', 'Could not read that image.' in zero_r)
home = op.open(base + '/').read().decode()
check('no logo stored from rejected uploads', '/logos/' not in home)

# Oversized images exercise the resize path when the image has GD, and are
# rejected when it does not (ticket #93 keeps this suite green on GD-less
# hosts — GD absence stays a note, never a failure).
# Match avatar_resize_available(); WebP has its own format check below.
GD_FUNCS = ('imagecreatetruecolor', 'imagecopyresampled',
            'imagecreatefromjpeg', 'imagecreatefrompng', 'imagecreatefromgif',
            'imagejpeg', 'imagepng', 'imagegif')
probe = os.popen('docker run --rm retrobb-php php -r \''
                 '$b = array_merge([extension_loaded("gd")], array_map("function_exists", array("%s"))); '
                 'echo implode(" ", array_map("intval", $b)), " ", (int) (bool) array_product($b);\''
                 % '", "'.join(GD_FUNCS)).read().split()
reported = len(probe) == len(GD_FUNCS) + 2 and all(b in ('0', '1') for b in probe)
check('gd probe ran and reported the extension and every function', reported,
      ' '.join(probe)[:120])
gd = reported and all(b == '1' for b in probe[:-1])
check('gd probe agrees with itself', reported and (probe[-1] == '1') == gd,
      ' '.join(probe)[:120])
big_r = multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light'},
                       {'logo_file': ('big.png', make_png(601, 151), 'image/png')})
home = op.open(base + '/').read().decode()
if gd:
    check('oversized logo resized down and stored (GD available)', '/logos/logo_' in home)
else:
    check('oversized logo rejected when resize unavailable',
          'max is 600×150' in big_r and '/logos/' not in home)

# A resized transparent PNG keeps every pixel fully transparent (issue #95).
# Read back the stored file with GD (127 = fully transparent).
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def stored_logo(pattern):
    home = op.open(base + '/').read().decode()
    m = re.search(pattern, home)
    return m.group(1) if m else None

if gd:
    multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light'},
                   {'logo_file': ('big-alpha.png', make_png(700, 300, alpha=True), 'image/png')})
    name = stored_logo(r'/logos/(logo_[A-Za-z0-9_-]+\.png)')
    check('transparent logo uploaded and rendered', name is not None)
    if name:
        alpha = subprocess.run(
            ['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', 'retrobb-php', 'php', '-r',
             '$im = imagecreatefrompng($argv[1]); '
             'if ($im === false) { fwrite(STDERR, "Could not decode stored PNG"); exit(1); } '
             '$w = imagesx($im); $h = imagesy($im); '
             'for ($y = 0; $y < $h; $y++) { for ($x = 0; $x < $w; $x++) { '
             '$c = imagecolorsforindex($im, imagecolorat($im, $x, $y)); '
             'if ($c["alpha"] !== 127) { '
             'fwrite(STDERR, "Pixel ($x, $y) has alpha " . $c["alpha"]); exit(1); } } }',
             '/app/public/logos/' + name],
            capture_output=True)
        check('every pixel in the resized PNG is fully transparent',
              alpha.returncode == 0, alpha.stderr.decode(errors='replace')[:120])
        gi = subprocess.run(['git', '-C', ROOT, 'check-ignore', '-q', 'public/logos/' + name])
        check('stored logos are git-ignored', gi.returncode == 0)

# For WebP, when this GD can resize webp: the fixture is built
# with the image's own GD (a lossless VP8L-by-hand is not worth it), the
# upload goes through the real theme form, and the stored pixel's alpha is
# read back with GD (127 = fully transparent).
webp = gd and os.popen('docker run --rm retrobb-php php -r \''
                       'echo (int) (function_exists("imagecreatefromwebp") && function_exists("imagewebp"));\''
                       ).read().strip() == '1'
if webp:
    wp = subprocess.run(
        ['docker', 'run', '--rm', 'retrobb-php', 'php', '-r',
         '$im = imagecreatetruecolor(700, 300); imagealphablending($im, false); '
         'imagesavealpha($im, true); '
         'imagefill($im, 0, 0, (int) imagecolorallocatealpha($im, 255, 0, 0, 127)); '
         'imagewebp($im, null, 85);'],
        capture_output=True)
    check('webp fixture built with alpha', wp.returncode == 0 and len(wp.stdout) > 32,
          wp.stderr.decode()[:80])
    if wp.returncode == 0 and len(wp.stdout) > 32:
        multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light'},
                       {'logo_file': ('big-alpha.webp', wp.stdout, 'image/webp')})
        wname = stored_logo(r'/logos/(logo_[A-Za-z0-9_-]+\.webp)')
        check('transparent webp logo uploaded and rendered', wname is not None)
        if wname:
            alpha = subprocess.run(
                ['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', 'retrobb-php', 'php', '-r',
                 '$im = imagecreatefromwebp("/app/public/logos/' + wname + '"); '
                 'imagealphablending($im, false); '
                 '$c = imagecolorat($im, 0, 0); '
                 'echo $c === false ? "err" : (string) (($c >> 24) & 0x7f);'],
                capture_output=True)
            check('resized transparent webp keeps its alpha',
                  alpha.returncode == 0 and alpha.stdout.strip() == b'127',
                  alpha.stdout.decode()[:40] + alpha.stderr.decode()[:80])

# Valid raster upload renders in the masthead.
multipart_post(adm, '/admin/theme/save',
               {'skin': 'classic', 'mode': 'light', 'logo': '1'},
               {'logo_file': ('mark.png', make_png(1, 1), 'image/png')})
home = op.open(base + '/').read().decode()
check('valid raster logo renders in the masthead',
      '/logos/logo_' in home and re.search(r'<img[^>]+src="[^"]*/logos/logo_[A-Za-z0-9_-]+\.png"', home) is not None)
check('logo alt text is the board name',
      re.search(r'<img[^>]+alt="RetroBB"', home) is not None)

# Remove checkbox restores the shipped mark.
multipart_post(adm, '/admin/theme/save', {'skin': 'classic', 'mode': 'light', 'remove_logo': '1'}, {})
home = op.open(base + '/').read().decode()
check('logo removal restores the shipped mark',
      '/logos/' not in home and 'class="floppy"' in home)

# Per-skin reset clears that skin only.
post_form(adm, '/admin/theme', '/admin/theme/reset/midnight', {})
home = op.open(base + '/').read().decode()
check('per-skin reset clears that skin', '--link:#334455' not in home)
check('per-skin reset leaves the others', '--bg:#112233' in home)

# Reset-everything: shipped output, byte-identical head, shipped labels.
post_form(adm, '/admin/theme', '/admin/theme/reset-all', {})
post_theme(adm, {'skin': 'classic', 'mode': 'light', 'board_tagline': prior_tagline})
home = op.open(base + '/').read().decode()
check('reset-all clears every override',
      '--bg:' not in home and '--link:' not in home)
check('reset-all restores shipped labels',
      '<b class="on">Classic</b>' in home and 'Y2K Blue' not in home)
check('after reset the head is byte-identical to shipped', head_of(home) == head0,
      'head diff: %s' % (head_of(home)[:120] if head_of(home) != head0 else ''))
check('reset-all removed the logo', '/logos/' not in home and 'class="floppy"' in home)

# A hostile skin label must not become code (security audit, Low 2): the reset
# confirmation is static text, and no label ever lands in a JS context. `e()`
# is HTML escaping, which a browser decodes before the JS parser sees it.
EVIL_LABEL = "');alert(1)//"
post_theme(adm, {'skin': 'classic', 'mode': 'light', 'label': {'classic': EVIL_LABEL}})
tpage = adm.open(base + '/admin/theme').read().decode()
js_ctx = re.findall(r'<script\b.*?</script>|on[a-z]+\s*=\s*"[^"]*"', tpage, re.S | re.I)
check('hostile skin label never enters a JS context',
      not any('alert(1)' in chunk for chunk in js_ctx),
      [c[:80] for c in js_ctx if 'alert(1)' in c])
check('reset confirmation is static text, not the skin label',
      "onclick=\"return confirm('Reset this skin to shipped colours and label?')\"" in tpage)
check('hostile skin label is still shown HTML-escaped',
      EVIL_LABEL not in tpage and '&#039;);alert(1)//' in tpage)
post_theme(adm, {'skin': 'classic', 'mode': 'light', 'label': {'classic': ''}})

# --- Mobile responsiveness (issue #1) -------------------------------------
# No layout engine in the suite: assert structure only — the served CSS rules
# and row markup classes, one representative page per layout pattern.
def sql(q):
    r = os.popen('docker exec retrobb-mysql mysql -uroot -proot -N -B %s -e "%s"'
                 % (os.environ.get('RETROBB_TEST_DB', 'retrobb_test'), q.replace('"', '\\"'))).read()
    return r.strip()

def media_block(css_text, width):
    m = re.search(r'@media \(max-width:%dpx\) \{(.*?)\n\}' % width, css_text, re.S)
    return m.group(1) if m else ''

css = op.open(base + '/assets/style-retro.css').read().decode()
m760, m480 = media_block(css, 760), media_block(css, 480)

check('phone breakpoint exists', '@media (max-width:760px)' in css)
check('column header row hidden on phones', '.topic-head { display:none' in m760)
check('forum icon hidden on phones', '.forum-icon { display:none' in m760)
check('topic icon hidden on phones', '.topic-row .topic-icon { display:none' in m760)
check('topic and forum rows stack on phones', '.forum-row, .topic-row { display:block' in m760)
check('postbit collapses to one column', '.postbody { grid-template-columns:1fr' in m760)
check('title cell joins the row flow on phones', 'display:contents' in m760)
check('stat cells share one meta line', '.topic-row > .c, .topic-row > .r { display:inline' in m760)
check('meta line order replies/views/last',
      m760.index('Replies: ') < m760.index('Views: ') < m760.index('Last: '))
check('pinned/locked badges survive the hidden icon cell', '.topic-flag { display:inline' in m760)
check('recent rows wrap and drop the date below', '.recent-row { flex-wrap:wrap' in m760)
check('post header/footer action rows wrap on phones',
      '.posthead, .postfoot { flex-wrap:wrap' in m760 and '.postactions { flex-wrap:wrap' in m760)
check('phone block never clamps or truncates titles',
      'nowrap' not in m760 and 'line-clamp' not in css)
check('desktop lastpost ellipsis kept', 'text-overflow:ellipsis' in css)
check('small phones enlarge pagination targets',
      '.pagination a, .pagination b { padding:6px 12px' in m480)
check('remember-me is a thumb-sized target on phones',
      re.search(r'\.form label\.remember-label \{[^}]*min-height:44px[^}]*\}', m760) is not None
      and 'min-width:44px' in m760, m760[:80])
check('remember-me keeps its desktop size',
      '.form input.remember { width:20px; height:20px' in css)
check('emoji panel joins the flow on small phones', '.emoji-panel { position:static' in m480)
# regression guards: a mobile edit cannot silently restyle desktop or dark mode
check('desktop topic grid untouched above the breakpoint',
      '.topic-row { grid-template-columns:36px 1fr 60px 60px 140px' in css)
check('880px page cap (issue #125 measure)', 'max-width:880px' in css)
check('dark theme blocks intact', 'body.theme-dark {' in css
      and '@media (prefers-color-scheme: dark)' in css
      and 'body.skin-midnight.theme-dark {' in css)

# markup: one representative page per layout pattern
home = op.open(base + '/').read().decode()
check('board index renders forum rows', 'class="forum-row"' in home)
fm = re.search(r'href="[^"]*/forum/([a-z0-9\-]+)\.f(\d+)"', home)
check('fixture forum found', bool(fm))
if fm:
    fpage = op.open(base + '/forum/%s.f%s' % (fm.group(1), fm.group(2))).read().decode()
    check('topic list renders topic rows', 'class="topic-row"' in fpage)
    check('topic titles carry a topic-title link', 'class="topic-title"' in fpage)
    tm = re.search(r'href="[^"]*/topic/([a-z0-9\-]+)\.t(\d+)"', fpage)
    check('fixture topic found', bool(tm))
    if tm:
        tpath = '/topic/%s.t%s' % (tm.group(1), tm.group(2))
        tpage = adm.open(base + tpath).read().decode()
        check('topic view renders the postbit', 'class="postbit"' in tpage
              and 'class="postbody"' in tpage and 'class="postleft"' in tpage)
        check('post header keeps the action strip', 'class="posthead"' in tpage
              and 'class="postactions"' in tpage)
        check('reply composer renders full-width toolbox', 'class="replybox"' in tpage
              and 'class="bbtoolbar"' in tpage and 'name="body"' in tpage)
        check('composer keeps the emoji picker toggle', 'aria-label="Insert emoji"' in tpage)
        # pinned status must survive the hidden icon cell as a text badge
        adm.open(urllib.request.Request(base + '/topic/%s/pinned' % tm.group(2),
                 data=urllib.parse.urlencode({'csrf': csrf_of(tpage)}).encode()))
        fpage = op.open(base + '/forum/%s.f%s' % (fm.group(1), fm.group(2))).read().decode()
        check('pinned topic shows a Pinned text badge', 'topic-flag">Pinned</span>' in fpage)
        adm.open(urllib.request.Request(base + '/topic/%s/pinned' % tm.group(2),
                 data=urllib.parse.urlencode({'csrf': csrf_of(adm.open(base + tpath).read().decode())}).encode()))
        fpage = op.open(base + '/forum/%s.f%s' % (fm.group(1), fm.group(2))).read().decode()
        check('unpin restores the row', 'topic-flag">Pinned</span>' not in fpage)
        # search results use the shared recent-row pattern
        title_m = re.search(r'<h1 class="maintitle">([^<]+)</h1>', tpage)
        words = [w for w in re.findall(r'[A-Za-z0-9]{3,}', title_m.group(1))] if title_m else []
        sm = None
        for w in words[:3]:
            sm = re.search(r'class="recent-row".*?class="recent-date"',
                           op.open(base + '/search?q=' + urllib.parse.quote(w)).read().decode(), re.S)
            if sm:
                break
        check('search results use the recent-row pattern', bool(sm))
check('members list uses the recent-row pattern',
      'class="recent-row"' in op.open(base + '/members').read().decode())
pm_m = re.search(r'href="([^"]*/members/[^"]+)"', op.open(base + '/members').read().decode())
check('member profile card renders', bool(pm_m) and 'class="profile-card"' in
      op.open(base + pm_m.group(1)).read().decode() and 'class="profile-stats"' in
      op.open(base + pm_m.group(1)).read().decode())
# PM inbox + message view share the recent-row/postbit patterns
post_form(adm, '/pm/new', '/pm/new', {'to': 'PixelMod', 'subject': 'mobile61 pm', 'body': 'mobile61 body'})
pmid = sql("SELECT id FROM pms WHERE subject='mobile61 pm' ORDER BY id DESC LIMIT 1")
if check('test PM stored', bool(pmid), pmid[:40]):
    pmhtml = adm.open(base + '/pm/sent').read().decode()
    check('pm list uses the recent-row pattern', 'class="recent-row"' in pmhtml)
    check('pm message view reuses the postbit column',
          'class="postbody"' in adm.open(base + '/pm/%s' % pmid.split()[0]).read().decode())
    sql("DELETE FROM pms WHERE id=%s" % pmid.split()[0])

# --- Design integrity (spec #125) ------------------------------------------
# Observable behaviour at the HTTP seam: headings, skip link, label, icons,
# the editor's preview and contrast warning. Line measure, gradient restraint
# and balance are not assertable here; see the manual checklist below.
CHROME_EMOJI = ['📁', '🆕', '💬', '🔥', '📌', '🔒', '📊', '⚙', '✨', '🛡', '🗂', '⛔', '👥', '📜', '📥', '🧩', '🛠']

def switched(skin, theme):
    o = session()
    page = o.open(base + '/').read().decode()
    t = re.search(r'name="anon_csrf" value="([^"]+)"', page).group(1)
    for path in ('/skin/' + skin, '/theme/' + theme):
        o.open(urllib.request.Request(base + path, data=urllib.parse.urlencode({'anon_csrf': t}).encode()))
    return o

css_all = op.open(base + '/assets/style-retro.css').read().decode()
for sk in ('classic', 'midnight', 'silver'):
    for th in ('light', 'dark', 'auto'):
        page = switched(sk, th).open(base + '/').read().decode()
        check('render %s/%s: body carries the skin and theme class' % (sk, th),
              re.search(r'<body class="skin-%s theme-%s">' % (sk, th), page) is not None)
check('stylesheet defines the masthead token block for every skin',
      all(('--header-bg:' in css_all) and sel in css_all
          for sel in (':root {', 'body.skin-midnight {', 'body.skin-silver {', 'body.theme-dark {')))

gp = session()
home_g = gp.open(base + '/').read().decode()
fm2 = re.search(r'href="([^"]*/forum/[^"]+)"', home_g)
forum_html = gp.open(base + fm2.group(1)).read().decode() if fm2 else ''
tm2 = re.search(r'class="topic-title" href="([^"]+)"', forum_html)
topic_html = adm.open(base + tm2.group(1)).read().decode() if tm2 else ''
pages = {'board index': home_g, 'forum': forum_html, 'topic': topic_html,
         'members': gp.open(base + '/members').read().decode(),
         'search': gp.open(base + '/search').read().decode(),
         'AdminCP dashboard': adm.open(base + '/admin').read().decode()}
for name, html_ in pages.items():
    check('%s renders exactly one h1' % name, len(re.findall(r'<h1[ >]', html_)) == 1, str(len(re.findall(r'<h1[ >]', html_))))
    check('%s: skip link comes before the header and targets main' % name,
          'class="skip-link" href="#main"' in html_ and '<main id="main">' in html_
          and html_.index('class="skip-link"') < html_.index('class="page-wrap"'))
    check('%s carries the icon sprite exactly once' % name, html_.count('id="i-folder"') == 1 and html_.count('<symbol') == 6)
check('board index has h2 section headings', home_g.count('<h2 class="cat-row">') >= 1 and '<h2 class="maintitle">Info Center</h2>' in home_g)
check('topic page has an h2 reply section', '<h2 class="maintitle">Post a reply</h2>' in topic_html)
check('no old standalone Board Index title bar', '<div class="maintitle">' not in home_g and '>Board Index</h' not in home_g)
check('search field has an associated label',
      re.search(r'<label class="sr-only" for="search-q">[^<]+</label>\s*<input id="search-q" name="q"', pages['search']) is not None
      and 'placeholder="Two or more characters' in pages['search'])
check('forum rows use sprite icons for state', '<use href="#i-folder' in home_g)
check('topic rows use sprite icons and keep their state text', '<use href="#i-' in forum_html and 'class="topic-icon"' in forum_html)
for name in ('board index', 'forum', 'topic', 'AdminCP dashboard'):
    bad_ = [e_ for e_ in CHROME_EMOJI if e_ in pages[name]]
    check('%s has no chrome emoji' % name, not bad_, ' '.join(bad_))
check('dashboard cards draw sprite icons', pages['AdminCP dashboard'].count('<use href="#i-') >= 6)
check('reactions keep their emoji', '👍' in topic_html or 'reaction' not in topic_html.lower())

# Editor: grouped, human labels, existing raw input names, preview, warning.
def theme_view(skin='classic', mode='light'):
    return adm.open(base + '/admin/theme?skin=%s&mode=%s' % (skin, mode)).read().decode()

tv = theme_view()
for legend in ('Header', 'Surfaces', 'Text and links', 'Accent and chips', 'Bars and buttons', 'Inputs', 'Notices', 'Code'):
    check('editor groups tokens under "%s"' % legend, '<legend>%s</legend>' % legend in tv)
check('editor keeps every raw input name', all('name="tok[classic][light][%s]"' % t_ in tv for t_ in
      ('bg', 'panel', 'sub-bg', 'btn-text', 'header-bg', 'accent', 'warn-text')))
check('editor shows human labels', 'Header background' in tv and 'Text on accent' in tv)
check('editor preview shows the shipped palette and no warning',
      'class="tp"' in tv and '--header-bg:#1c2c4a' in tv and 'Low contrast' not in tv)

post_theme(adm, {'skin': 'classic', 'mode': 'light', 'tok': {'classic': {'light': {'link': '#123456', 'header-bg': '#010203'}}}})
tv = theme_view()
check('a saved colour appears in the preview', '--link:#123456' in tv and '--header-bg:#010203' in tv and 'Low contrast' not in tv)
check('an override of a newly added token is emitted',
      re.search(r':root \{[^}]*--header-bg:#010203;', op.open(base + '/').read().decode()) is not None)

out_, code_ = post_theme(adm, {'skin': 'classic', 'mode': 'light', 'tok': {'classic': {'light': {'text': '#f0f0f0'}}}})
tv = theme_view()
check('failing pair still saves', '--text:#f0f0f0' in op.open(base + '/').read().decode())
check('failing pair shows a non-blocking warning naming it',
      'Low contrast' in tv and 'Text on panel' in tv and 'saving is not blocked' in tv)

adm.open(urllib.request.Request(base + '/admin/theme/reset/classic', data=urllib.parse.urlencode({'csrf': csrf_of(tv)}).encode()))
tv = theme_view()
check('reset restores the shipped palette and clears the warning',
      'Low contrast' not in tv and '--text:#1e2430' in tv and '--link:#123456' not in tv and '--header-bg:#1c2c4a' in tv)
check('after reset no override block remains', '--link:#123456' not in op.open(base + '/').read().decode())

# Manual viewport checklist (no layout engine here — a human confirms pixels):
note('manual viewport checklist (360/480/760 CSS px, light + dark):')
note('  1. no horizontal scrollbar on index, forum, topic, profile, search, pm')
note('  2. topic title wraps on its own full-width line, no truncation')
note('  3. one meta line under each title: author, replies, views, last post')
note('  4. Pinned/Locked read as text badges; postbit is one column')
note('  7. post text <= ~80 chars/line at 880px; category band is the only body gradient; icons align at 360px')
note('  5. reply + PM composers fit; emoji panel in flow; submit reachable')
note('  6. pagination targets thumb-sized at 480; desktop 880px layout')

finish()
