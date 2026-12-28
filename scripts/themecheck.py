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

def post_settings(adm, fields):
    page = adm.open(base + '/admin/settings').read().decode()
    data = dict({'return': 'settings'}, **fields)
    data['csrf'] = csrf_of(page)
    return adm.open(urllib.request.Request(base + '/admin/settings',
        data=urllib.parse.urlencode(data).encode())).read().decode()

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
check('theme page no longer renders the tagline input',
      'name="board_tagline"' not in theme_page)

# prior tagline so the suite leaves the board as it found it
settings_page = adm.open(base + '/admin/settings').read().decode()
prior_tagline = re.search(r'name="board_tagline"[^>]*value="([^"]*)"', settings_page).group(1)

# Round-trip: one token per skin/mode, a renamed label, a new tagline.
# The tagline is a settings field (issue #280); theme saves still carry the
# full label set because the real form prefills every label field.
post_settings(adm, {'board_tagline': 'Custom Tag 15'})
labels = {'classic': 'Y2K Blue'}
for sk, light, dark in [('classic', '#112233', '#0a0b0c'),
                        ('midnight', '#334455', '#0d0e0f'),
                        ('silver', '#556677', '#161718')]:
    out, _ = post_theme(adm, {'skin': sk, 'mode': 'light',
                              'tok': {sk: {'light': {'bg': light}, 'dark': {'bg': dark}}},
                              'label': labels})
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
post_theme(adm, {'skin': 'classic', 'mode': 'light', 'board_tagline': 'Theme Hijack 280'})
home = op.open(base + '/').read().decode()
check('theme save cannot alter the tagline',
      'Theme Hijack 280' not in home and 'Custom Tag 15' in home)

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
post_settings(adm, {'board_tagline': prior_tagline})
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
check('pinned/locked/new flags are never hidden (#127)',
      re.search(r'\.topic-flag \{[^}]*display:none', css) is None)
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
      '.topic-row { grid-template-columns:36px 1fr 70px 70px 160px' in css)
check('post prose is capped at 34em (~75 characters at 15px); panel width alone measured ~89 in a browser (#127)',
      re.search(r'\.postright p, \.postright li \{ max-width:34em', css) is not None)
check('board panel is 880px so posts measure under 80 characters (#127)',
      re.search(r'\.page-wrap \{[^}]*max-width:880px', css) is not None)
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

# --- Token contract (issue #126, spec #125) --------------------------------
# The theme module's token list is the contract; the stylesheet must define
# exactly that list for every skin in both modes. The module is probed in the
# image with the repo mounted read-only (no DB): tokens, shipped palettes,
# the effective palette and the cache counter come back as one JSON document.
PROBE = r"""<?php
require_once '/app/core/Settings.php'; require_once '/app/core/Theme.php';
use RetroBB\Core\Theme;
$out = ['tokens' => Theme::TOKENS, 'skins' => Theme::skins()];
$all = [];
foreach (Theme::skins() as $sk) { foreach (Theme::MODES as $m) { $all[$sk][$m] = Theme::shippedPalette($sk, $m); } }
Theme::shippedPalette('classic', 'light'); Theme::shippedPalette('silver', 'dark');
$out['shipped'] = $all;
$out['parses'] = Theme::shippedParseCount();
$old = '{"classic":{"light":{"bg":"#112233"},"dark":{"link":"#abcdef"}}}';
$out['old_doc_parses'] = Theme::parse($old) !== null;
$doc = Theme::parse('{"classic":{"light":{"success-bg":"#123456"}}}');
$out['new_token_parses'] = $doc !== null;
$out['eff_light'] = Theme::effectivePalette('classic', 'light', $doc);
$out['eff_dark'] = Theme::effectivePalette('classic', 'dark', $doc);
$out['eff_none'] = Theme::effectivePalette('silver', 'light', []);
$out['encoded'] = Theme::encode($doc);
try { Theme::shippedPalette('nope', 'light'); $out['bad_skin'] = false; } catch (InvalidArgumentException $e) { $out['bad_skin'] = true; }
try { Theme::effectivePalette('classic', 'sepia', []); $out['bad_mode'] = false; } catch (InvalidArgumentException $e) { $out['bad_mode'] = true; }
echo json_encode($out);
"""
import json as _json
pr = subprocess.run(['docker', 'run', '--rm', '-i', '-v', ROOT + ':/app:ro', 'retrobb-php', 'php', '-d', 'display_errors=1'],
                    input=PROBE.encode(), capture_output=True)
try:
    probe_doc = _json.loads(pr.stdout.decode())
except ValueError:
    probe_doc = None
check('theme module probe ran', probe_doc is not None, pr.stderr.decode()[:200] + pr.stdout.decode()[:200])
if probe_doc is not None:
    TOK = probe_doc['tokens']
    NEW = ['header-bg', 'header-text', 'accent', 'accent-text', 'strong-text', 'code-bg', 'code-text',
           'success-bg', 'success-text', 'danger-bg', 'danger-text', 'warn-bg', 'warn-text']
    check('contract is the 22 existing tokens plus the 13 new ones',
          len(TOK) == 35 and len(set(TOK)) == 35 and all(t in TOK for t in NEW))

    css = op.open(base + '/assets/style-retro.css').read().decode()
    # Independent parse (this suite's own, not the module's): token blocks by
    # selector. The auto set is the same selectors inside the media query.
    def decl_map(body):
        return dict(re.findall(r'--([a-z0-9-]+):\s*([^;}]+?)\s*(?=;|\})', body))
    media_m = re.search(r'@media \(prefers-color-scheme: dark\) \{(.*?)\n\}', css, re.S)
    auto_css = media_m.group(1) if media_m else ''
    plain_css = css.replace(media_m.group(0), '') if media_m else css
    def block(src, sel):
        m = re.search(r'(?m)^\s*' + re.escape(sel) + r' \{([^}]*)\}', src)
        return decl_map(m.group(1)) if m else None
    def sel_for(sk, mode, auto=False):
        if mode == 'light':
            return ':root' if sk == 'classic' else 'body.skin-' + sk
        cls = '.theme-auto' if auto else '.theme-dark'
        return 'body' + cls if sk == 'classic' else 'body.skin-' + sk + cls
    for sk in probe_doc['skins']:
        for mode in ('light', 'dark'):
            b = block(plain_css, sel_for(sk, mode))
            check('%s %s defines exactly the contract tokens' % (sk, mode),
                  b is not None and sorted(b) == sorted(TOK),
                  'missing %s extra %s' % (sorted(set(TOK) - set(b or {})), sorted(set(b or {}) - set(TOK))))
        dark = block(plain_css, sel_for(sk, 'dark'))
        auto = block(auto_css, sel_for(sk, 'dark', True))
        check('%s auto block matches its dark block' % sk, dark is not None and dark == auto)
        check('%s dark map defines its own category value' % sk,
              dark is not None and 'cat' in dark and
              dark['cat'] != (block(plain_css, sel_for(sk, 'light')) or {}).get('cat'))
        # The module's shipped palette is the stylesheet's resolved values.
        for mode in ('light', 'dark'):
            want = block(plain_css, sel_for(sk, mode)) or {}
            got = probe_doc['shipped'][sk][mode]
            check('shipped palette %s %s matches the stylesheet' % (sk, mode),
                  got == {t: want[t].lower() for t in TOK if t in want} and list(got) == TOK,
                  [t for t in TOK if got.get(t) != (want.get(t) or '').lower()][:4])
    shipped = probe_doc['shipped']
    check('shipped palette values are known literals (classic light link, midnight dark cat)',
          shipped['classic']['light']['link'] == '#1a3f7a' and shipped['midnight']['dark']['cat'] == '#0f5a28')
    check('shipped palette is parsed once and cached', probe_doc['parses'] == 1, probe_doc['parses'])
    check('unknown skin or mode is refused', probe_doc['bad_skin'] and probe_doc['bad_mode'])
    check('effective palette applies the override to its own skin and mode only',
          probe_doc['eff_light']['success-bg'] == '#123456'
          and probe_doc['eff_dark']['success-bg'] == shipped['classic']['dark']['success-bg']
          and probe_doc['eff_light']['bg'] == shipped['classic']['light']['bg'])
    check('effective palette with no overrides is the shipped palette',
          probe_doc['eff_none'] == shipped['silver']['light'])
    check('an override document saved before the change still parses', probe_doc['old_doc_parses'])
    check('an override of a newly added token parses and encodes',
          probe_doc['new_token_parses'] and probe_doc['encoded'] == '{"classic":{"light":{"success-bg":"#123456"}}}')

    # Static seam guard (the scan is the subject): no colour literal in a
    # colour-bearing declaration outside the token blocks. Decorative shadows
    # and translucent borders are exempt.
    non_token = re.sub(r'(?m)^\s*(?::root|body[^{]*\.theme-(?:dark|auto)|body\.skin-\w+) \{ --bg:[^}]*\}', '', css)
    COLOUR_PROPS = re.compile(r'(?:^|[;{\s])(color|background|background-color|background-image|fill|stroke|outline|outline-color|border-color)\s*:\s*([^;}]*)')
    LITERAL = re.compile(r'#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(|\b(?:white|black|red|green|blue|yellow|gray|grey|silver|navy|orange)\b')
    leaks = [(m.group(1), m.group(2)) for m in COLOUR_PROPS.finditer(non_token) if LITERAL.search(m.group(2))]
    check('no colour literal outside the token blocks', not leaks, leaks[:3])
    for sel, tok in [('.bbtoolbar button', 'btn-a'), ('.locked', 'warn-bg'), ('.flash-ok', 'success-bg'),
                     ('.flash-error', 'danger-bg'), ('.bbcode-code', 'code-bg'), ('.pill', 'accent'),
                     ('.group-admin', 'danger-text'), ('.group-mod', 'success-text')]:
        m = re.search(re.escape(sel) + r' \{([^}]*)\}', css)
        check('%s follows the skin through --%s' % (sel, tok), m is not None and 'var(--%s)' % tok in m.group(1))

# A newly added token survives the HTTP save path, in light, dark and auto.
post_theme(adm, {'skin': 'classic', 'mode': 'dark',
                 'tok': {'classic': {'dark': {'warn-bg': '#123456', 'success-text': '#abcdef'}}}})
home = op.open(base + '/').read().decode()
check('new token override emitted for dark', 'body.theme-dark { --success-text:#abcdef;--warn-bg:#123456;' in home)
check('new token override emitted for auto',
      re.search(r'body\.theme-auto \{ --success-text:#abcdef;--warn-bg:#123456;', home) is not None)
bad = post_theme(adm, {'skin': 'classic', 'mode': 'dark', 'tok': {'classic': {'dark': {'warn-bg': 'url(#x)'}}}})
home = op.open(base + '/').read().decode()
check('new token still rejects non-hex', '--warn-bg:url' not in home and '--warn-bg:#123456' in home)
post_form(adm, '/admin/theme', '/admin/theme/reset-all', {})
check('new token override cleared by reset-all',
      '--warn-bg:' not in op.open(base + '/').read().decode())


# ---- Board chrome hierarchy (#127) ----------------------------------------
def tags(html, name):
    return re.findall(r'<%s\b[^>]*>(.*?)</%s>' % (name, name), html, re.S)

def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)

def decls(block):
    return dict(re.findall(r'(--[a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\b', block))

def rule_body(sel_re):
    m = re.search(r'(?:^|\n|\})\s*' + sel_re + r'\s*\{([^}]*)\}', css)
    return m.group(1) if m else ''

forum_href = re.search(r'href="[^"]*/forum/([a-z0-9\-]+)\.f(\d+)"', home)
pages = {'/': None, '/members': None, '/search': None, '/admin': None}
if forum_href:
    pages['/forum/%s.f%s' % forum_href.groups()] = None
for path in list(pages):
    pages[path] = adm.open(base + path).read().decode()
    h = pages[path]
    check('%s renders exactly one h1' % path, len(tags(h, 'h1')) == 1, len(tags(h, 'h1')))
    check('%s has no div-based page title or category bar' % path,
          '<div class="maintitle"' not in h and '<div class="cat-row"' not in h)
ahome = pages['/']
check('home has h2 category bands and no empty Board Index bar',
      len(tags(ahome, 'h2')) >= 2 and 'Board Index</h1>' not in ahome and 'Board Index</div>' not in ahome)
check('admin dashboard names its page in the h1', 'Dashboard' in ''.join(tags(pages['/admin'], 'h1')))
if forum_href:
    fp = pages['/forum/%s.f%s' % forum_href.groups()]
    tm2 = re.search(r'href="([^"]*/topic/[a-z0-9\-]+\.t\d+)"', fp)
    if tm2:
        tp = adm.open(tm2.group(1) if tm2.group(1).startswith('http') else base + tm2.group(1)).read().decode()
        check('topic renders one h1 (the title) and h2 for the reply form',
              len(tags(tp, 'h1')) == 1 and any('Post a reply' in t for t in tags(tp, 'h2')))

topbar = rule_body(r'\.topbar')
check('masthead is a solid header-bg surface',
      'linear-gradient' not in topbar and re.search(r'background(-color)?:var\(--header-bg\)', topbar) is not None, topbar[:120])
check('tagline uses header text at meta size, no hardcoded blue or fade',
      '#' not in rule_body(r'\.tagline') and 'opacity' not in rule_body(r'\.tagline'))
sels = ' '.join(s.strip() for s in re.findall(r'([^{}]+)\{[^}]*linear-gradient[^}]*\}', css))
check('page titles, masthead, heads and admin tabs are no longer gradients',
      not any(k in sels for k in ('.maintitle', '.topbar', '.topic-head', '.posthead', '.adminnav')), sels)
cat = rule_body(r'\.cat-row')
check('category band is a flat --cat fill with a bevel highlight',
      'background:var(--cat)' in cat and 'linear-gradient' not in cat and 'inset 0 1px 0' in cat, cat[:80])
check('page title is plain with a bottom rule',
      'border-bottom' in rule_body(r'\.maintitle') and 'linear-gradient' not in rule_body(r'\.maintitle'))

# contrast of the chrome pairs, every skin and mode, from the stylesheet itself
blocks = {}
for m in re.finditer(r'^(:root|body\.[a-z.\-]+) \{([^}]*)\}', css, re.M):
    blocks[m.group(1)] = decls(m.group(2))
for skin in ('classic', 'midnight', 'silver'):
    for mode in ('light', 'dark'):
        pal = dict(blocks[':root'])
        pal.update(blocks.get('body.skin-' + skin, {}))
        if mode == 'dark':
            pal.update(blocks['body.theme-dark'])
            pal.update(blocks.get('body.skin-%s.theme-dark' % skin, {}))
        for name, fg, bg in (('masthead', '--header-text', '--header-bg'),
                             ('category top', '--strong-text', '--title-a'),
                             ('category bottom', '--strong-text', '--cat')):
            r = ratio(pal[fg], pal[bg])
            check('%s/%s %s meets 4.5:1' % (skin, mode, name), r >= 4.5, '%.2f' % r)

# type scale
sizes = set(re.findall(r'font-size:\s*(\d+(?:\.\d+)?)px', css))
check('type scale has no size below 11px', all(float(x) >= 11 for x in sizes), sorted(sizes))
check('chrome sizes come from 11/12/13/15/16/18 (plus avatar and stat display sizes)',
      sizes <= {'11', '12', '13', '15', '16', '18', '20', '24', '28', '38'}, sorted(sizes))
check('body is 15px on a 1.55 line height', re.search(r'body \{[^}]*font:15px/1\.55', css) is not None)
check('AdminCP link in the userbox is a neutral small button, not an accent pill',
      re.search(r'class="smallbtn"[^>]*>AdminCP', ahome) is not None
      and re.search(r'class="pill"[^>]*>AdminCP', ahome) is None)
# --- Theme previews and contrast guard (issue #130, spec #125) --------------
EMOJI_RE = re.compile('[☀-➿\U0001f000-\U0001faff️]')

def wcag(fg, bg):
    """Independent WCAG 2 contrast (this suite's own, not the module's)."""
    def lum(h):
        h = h.lstrip('#')
        if len(h) == 3:
            h = ''.join(c * 2 for c in h)
        out = []
        for i in (0, 2, 4):
            c = int(h[i:i + 2], 16) / 255
            out.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)

def preview_of(html):
    m = re.search(r'<div class="theme-preview"[^>]*>.*?</div>\s*</div>\s*</div>', html, re.S)
    return m.group(0) if m else ''

def theme_get(skin, mode, extra=''):
    return adm.open(base + '/admin/theme?skin=%s&mode=%s%s' % (skin, mode, extra)).read().decode()

post_form(adm, '/admin/theme', '/admin/theme/reset-all', {})
page = theme_get('classic', 'light')
GROUPS = ['Header', 'Surfaces', 'Text and links', 'Accent and chips', 'Bars and buttons', 'Inputs', 'Notices', 'Code']
heads = re.findall(r'<legend[^>]*>([^<]+)</legend>', page)
check('editor groups tokens under the eight human labels in order', heads == GROUPS, str(heads))
if probe_doc is not None:
    names = re.findall(r'name="tok\[classic\]\[light\]\[([a-z0-9-]+)\]"', page)
    check('every token keeps its raw input name, once', sorted(names) == sorted(probe_doc['tokens']), str(names))
    fieldsets = re.findall(r'<fieldset.*?</fieldset>', page, re.S)
    check('each token input sits inside a group', len(fieldsets) == 8 and
          sum(len(re.findall(r'name="tok\[', f)) for f in fieldsets) == len(probe_doc['tokens']))
check('preview shows above the save button',
      0 <= page.find('class="theme-preview"') < page.find('Save theme'))
prev = preview_of(page)
check('preview renders the shipped classic light palette', '--bg:#dfe6f0' in prev and '--header-bg:#243a5e' in prev, prev[:200])
check('preview has no emoji, script or handler',
      EMOJI_RE.search(prev) is None and '<script' not in prev and re.search(r'\son[a-z]+=', prev) is None)
check('preview stays within its own custom properties',
      'style="--' in prev and 'prefers-color-scheme' not in prev)
check('dark preview carries the dark palette, not the light one',
      '--bg:#141b2c' in preview_of(theme_get('classic', 'dark')) and '--bg:#dfe6f0' not in preview_of(theme_get('classic', 'dark')))
check('no warning on a plain page load', 'theme-warning' not in page)

# A saved colour appears in the preview; a valid save shows no warning.
out, _ = post_theme(adm, {'skin': 'classic', 'mode': 'light', 'tok': {'classic': {'light': {'bg': '#e6edf6'}}}})
check('valid save shows the saved colour in the preview', '--bg:#e6edf6' in preview_of(out), preview_of(out)[:120])
check('valid save shows no contrast warning', 'theme-warning' not in out)

# A failing pair still saves, and the warning names it.
out, code = post_theme(adm, {'skin': 'classic', 'mode': 'light',
                             'tok': {'classic': {'light': {'text': '#f8f8f8', 'panel': '#ffffff'}}}})
check('failing pair still saves', code == 200 and '--text:#f8f8f8' in preview_of(out))
check('failing pair shows a warning naming the pair',
      'theme-warning' in out and 'Text on panel' in out)
check('warning does not name a passing pair', 'Link on panel' not in out)
home = op.open(base + '/').read().decode()
check('failing palette is live on the board', '--text:#f8f8f8' in home)

# Reset restores the shipped palette in the preview.
post_form(adm, '/admin/theme', '/admin/theme/reset/classic', {})
page = theme_get('classic', 'light', '&reset=classic')
check('reset returns the preview to shipped colours',
      '--bg:#dfe6f0' in preview_of(page) and '--text:#f8f8f8' not in preview_of(page))
check('reset page shows no contrast warning', 'theme-warning' not in page)

# Contrast helper and pair list, against the independent calculation.
CPROBE = r"""<?php
require_once '/app/core/helpers.php'; require_once '/app/core/Settings.php'; require_once '/app/core/Theme.php'; require_once '/app/core/ThemePreview.php';
use RetroBB\Core\Theme; use RetroBB\Core\ThemePreview;
$o = ['bw' => Theme::contrast('#000', '#ffffff'), 'ww' => Theme::contrast('#fff', '#FFFFFF'), 'grey' => Theme::contrast('#777777', '#fff'), 'rev' => Theme::contrast('#fff', '#777')];
$o['shipped_fail'] = [];
foreach (Theme::skins() as $sk) { foreach (Theme::MODES as $m) { $f = Theme::failingPairs(Theme::shippedPalette($sk, $m)); if ($f) { $o['shipped_fail'][$sk . '/' . $m] = $f; } } }
$p = Theme::shippedPalette('classic', 'light'); $p['text'] = '#f8f8f8'; $p['panel'] = '#ffffff';
$o['bad'] = Theme::failingPairs($p);
$h = ThemePreview::render('classic', 'light', array_merge($p, ['bg' => 'url(javascript:1)', 'link' => '#12']));
$o['hostile_has_url'] = strpos($h, 'url(') !== false || strpos($h, '#12;') !== false;
$o['hostile_keeps_rest'] = strpos($h, '--text:#f8f8f8') !== false;
$card = ThemePreview::skinCard('midnight', 'Midnight', 'navy bars · white body');
$o['card'] = [substr_count($card, 'class="theme-preview"'), strpos($card, 'navy bars') !== false];
echo json_encode($o);
"""
cp = subprocess.run(['docker', 'run', '--rm', '-i', '-v', ROOT + ':/app:ro', 'retrobb-php', 'php', '-d', 'display_errors=1'],
                    input=CPROBE.encode(), capture_output=True)
try:
    cdoc = _json.loads(cp.stdout.decode())
except ValueError:
    cdoc = None
check('contrast probe ran', cdoc is not None, cp.stderr.decode()[:200] + cp.stdout.decode()[:300])
if cdoc is not None:
    check('contrast: black on white is 21:1', abs(cdoc['bw'] - 21) < 0.01)
    check('contrast: white on white is 1:1 and case-insensitive', abs(cdoc['ww'] - 1) < 0.001)
    check('contrast: #777 on white matches the independent calculation', abs(cdoc['grey'] - wcag('#777777', '#ffffff')) < 0.01)
    check('contrast is symmetric', abs(cdoc['grey'] - cdoc['rev']) < 0.01)
    check('every shipped palette passes the pair list', not cdoc['shipped_fail'], str(cdoc['shipped_fail']))
    names = [b['label'] for b in cdoc['bad']]
    check('failing pairs name text on panel and carry a ratio below 4.5',
          'Text on panel' in names and all(b['ratio'] < 4.5 for b in cdoc['bad']), str(cdoc['bad']))
    check('failing pair ratio matches the independent calculation',
          any(abs(b['ratio'] - wcag('#f8f8f8', '#ffffff')) < 0.05 for b in cdoc['bad'] if b['label'] == 'Text on panel'))
    check('preview drops non-hex values and keeps the rest', not cdoc['hostile_has_url'] and cdoc['hostile_keeps_rest'])
    check('skin card has a light and a dark half and its description', cdoc['card'] == [2, True], str(cdoc['card']))
    if probe_doc is not None:
        # Every pair the module reports as passing must really pass.
        for sk in probe_doc['skins']:
            for m in ('light', 'dark'):
                pal = probe_doc['shipped'][sk][m]
                low = [(a, b) for a, b in [('text', 'panel'), ('text', 'row'), ('text', 'bg'), ('link', 'panel'),
                       ('link', 'row'), ('muted', 'row'), ('muted', 'bar-bg'), ('sub-text', 'sub-bg'),
                       ('input-text', 'input-bg'), ('btn-text', 'btn-b'), ('header-text', 'header-bg'),
                       ('accent-text', 'accent'), ('code-text', 'code-bg'), ('strong-text', 'title-a'),
                       ('strong-text', 'cat')] if wcag(pal[a], pal[b]) < 4.5]
                check('independent check: %s %s pairs >= 4.5:1' % (sk, m), low == [], str(low))

post_form(adm, '/admin/theme', '/admin/theme/reset-all', {})
post_settings(adm, {'board_tagline': prior_tagline})

# --- Board accessibility semantics (issue #128, spec #125) -------------------
def first_focusable(html):
    body = html[html.index('<body'):]
    m = re.search(r'<(a|button|input|select|textarea)\b[^>]*>', body)
    return m.group(0) if m else ''

def luminance(r, g, b):
    def f(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

def hsl_rgb(h, s, l):
    import colorsys
    r, g, b = colorsys.hls_to_rgb(h / 360, l, s)
    return round(r * 255), round(g * 255), round(b * 255)

a11y = session()
a11y_home = a11y.open(base + '/').read().decode()
a11y_fm = re.search(r'/forum/[a-z0-9\-]+\.f\d+', a11y_home)
a11y_forum = a11y.open(base + a11y_fm.group(0)).read().decode()
a11y_tm = re.search(r'/topic/[a-z0-9\-]+\.t\d+', a11y_forum)
a11y_pages = {'/': a11y_home, a11y_fm.group(0): a11y_forum,
              a11y_tm.group(0): a11y.open(base + a11y_tm.group(0)).read().decode(),
              '/search': a11y.open(base + '/search').read().decode(),
              '/login': a11y.open(base + '/login').read().decode()}
for path, page in a11y_pages.items():
    ff = first_focusable(page)
    check('skip link is first focusable on %s' % path,
          'class="skip-link"' in ff and 'href="#main"' in ff, ff[:80])
    check('main carries the skip target id on %s' % path, re.search(r'<main\b[^>]*\bid="main"', page) is not None)
sp = a11y_pages['/search']
lm = re.search(r'<label\b[^>]*for="([^"]+)"[^>]*>(.*?)</label>', sp, re.S)
check('search input has a label bound by id',
      bool(lm) and re.search(r'<input\b[^>]*\bid="%s"' % re.escape(lm.group(1)), sp) is not None
      and 'search' in lm.group(2).lower())
check('search placeholder stays', 'placeholder="Two or more characters' in sp)
css = op.open(base + '/assets/style-retro.css').read().decode()
check('visually-hidden utility defined once', len(re.findall(r'^\.visually-hidden\s*\{', css, re.M)) == 1)
check('global focus-visible ring uses link token with 2px offset',
      re.search(r':focus-visible\s*\{[^}]*outline:\s*2px solid var\(--link\)[^}]*outline-offset:\s*2px', css) is not None)
check('appearance controls are 24px tall on desktop',
      re.search(r'\.skinswitch \.switchbtn\s*\{[^}]*min-height:\s*24px', css) is not None)
check('appearance controls are thumb-sized on touch',
      re.search(r'@media \(max-width:760px\)\s*\{.*?\.skinswitch \.switchbtn\s*\{[^}]*min-height:\s*44px', css, re.S) is not None)
check('no script added by the skip link', '<script' not in a11y_home.split('<main')[0].split('<body')[1])

# Avatar initials: read the shipped saturation/lightness from a rendered
# avatar, then check every hue against white (large text, 3:1).
a11y_av = re.findall(r'class="avatar[^"]*"[^>]*background:hsl\((\d+),(\d+)%,(\d+)%\)', ' '.join(a11y_pages.values()))
check('rendered avatar initial present', bool(a11y_av))
if a11y_av:
    sat, lig = int(a11y_av[0][1]), int(a11y_av[0][2])
    check('avatar initial is 45%% saturation / 38%% lightness', (sat, lig) == (45, 38), '%d/%d' % (sat, lig))
    worst = min(1.05 / (luminance(*hsl_rgb(h, sat / 100, lig / 100)) + 0.05) for h in range(360))
    check('worst-case avatar hue meets 3:1 against white', worst >= 3.0, '%.2f:1' % worst)
# --- SVG icon sprite (issue #129) -----------------------------------------
CHROME_EMOJI = '\U0001F4C1\U0001F195\U0001F4AC\U0001F525\U0001F4CC\U0001F512\U0001F4CA\u2699\u2728\U0001F6E1\U0001F5C2\u26D4\U0001F465\U0001F4DC\U0001F4E5\U0001F9E9\U0001F6E0'
def has_emoji(h):
    return [c for c in CHROME_EMOJI if c in h]

def fetch(o, path):
    return o.open(base + path).read().decode()

idx = fetch(adm, '/')
fm = re.search(r'class="forum-name" href="([^"]+)"', idx)
forum_html = fetch(adm, fm.group(1)) if fm else ''
tm = re.search(r'class="topic-title" href="([^"]+)"', forum_html)
topic_html = fetch(adm, tm.group(1)) if tm else ''
dash = fetch(adm, '/admin')
check('icon test found a forum and a topic', bool(fm) and bool(tm))
SPRITE_RE = re.compile(r'<svg[^>]*class="icon-sprite"[^>]*>.*?</svg>', re.S)
for label, page in [('index', idx), ('forum', forum_html), ('topic', topic_html), ('dashboard', dash)]:
    sprites = SPRITE_RE.findall(page)
    check('%s carries exactly one sprite' % label, len(sprites) == 1, len(sprites))
    if sprites:
        sp = sprites[0]
        check('%s sprite is hidden from assistive tech' % label, 'aria-hidden="true"' in sp.split('>')[0])
        check('%s sprite has the six symbols' % label,
              all(('id="i-%s"' % n) in sp for n in ['folder', 'folder-new', 'topic', 'hot', 'lock', 'pin']))
    check('%s has no chrome emoji' % label, not has_emoji(page), has_emoji(page))
check('forum rows draw svg icons', re.search(r'class="forum-icon"[^>]*>\s*<svg', idx) is not None)
check('forum row icon keeps a text equivalent',
      re.search(r'class="forum-icon" title="(New|No new) posts"', idx) is not None)
check('topic rows draw svg icons', re.search(r'class="topic-icon"[^>]*>\s*<svg', forum_html) is not None)
check('topic row icon keeps a text equivalent',
      re.search(r'class="topic-icon" title="(Locked|Pinned|Hot topic|Topic)">.*?class="icon-label">', forum_html, re.S) is not None)
check('info center draws an svg icon', re.search(r'class="infocenter".*?<svg', idx, re.S) is not None)
check('dashboard cards draw svg labels', len(re.findall(r'<b><svg', dash)) >= 4)
m = re.search(r'\.icon-folder \{([^}]*)\}', css)
check('folder icons use the accent token', m is not None and 'var(--accent)' in m.group(1))
m = re.search(r'\.icon \{([^}]*)\}', css)
check('other icons inherit the text colour', m is not None and 'currentColor' in m.group(1))
# Static seam guard (the scan is the subject): the named emoji stay out of the
# chrome sources; reaction emoji and the picker are deliberately not scanned.
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
leaks = []
for rel in ['views/layout.php', 'views/home/index.php', 'views/forum/show.php', 'views/topic/show.php',
            'views/partials/forum-rows.php', 'views/admin/dashboard.php', 'views/mod/index.php',
            'views/alerts/index.php', 'views/profile/show.php', 'public/install.php']:
    src = open(os.path.join(root, rel), encoding='utf-8').read()
    found = has_emoji(src) + [c for c in '\u26A0\U0001F389' if c in src]
    if found:
        leaks.append((rel, found))
check('chrome sources hold no decorative emoji', not leaks, leaks)

# --- Design guard: HTTP matrix (issue #131, spec #125) ----------------------
# The static rules live in hygienecheck.py; this is the rendered side. Cases
# earlier tickets already cover (h1 counts, sprite, search label, preview and
# warning) are not repeated; this adds the skin x theme matrix and the
# landmark order on the members and AdminCP pages.
def switch(skin, theme):
    o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    t = re.search(r'name="anon_csrf" value="([^"]+)"', o.open(base + '/').read().decode()).group(1)
    for kind, val in (('skin', skin), ('theme', theme)):
        o.open(urllib.request.Request(base + '/%s/%s' % (kind, val),
                                      data=urllib.parse.urlencode({'anon_csrf': t}).encode()))
    return o.open(base + '/').read().decode()

matrix_css = op.open(base + '/assets/style-retro.css').read().decode()
for skin in ('classic', 'midnight', 'silver'):
    for theme_name in ('light', 'dark', 'auto'):
        page = switch(skin, theme_name)
        bm = re.search(r'<body[^>]*class="([^"]*)"', page)
        check('%s/%s: body class matches' % (skin, theme_name),
              bool(bm) and ('skin-' + skin) in bm.group(1).split() and ('theme-' + theme_name) in bm.group(1).split(),
              bm.group(1) if bm else 'no body class')
    sel = ':root' if skin == 'classic' else 'body.skin-' + skin
    check('%s: stylesheet carries its light and dark token blocks' % skin,
          re.search(re.escape(sel) + r' \{ --bg:', matrix_css) is not None
          and re.search(r'body(?:\.skin-%s)?\.theme-dark \{ --bg:' % skin, matrix_css) is not None)
for path in ('/', '/members', '/admin'):
    page = adm.open(base + path).read().decode()
    skip, head = page.find('class="skip-link"'), page.find('class="topbar"')
    check('%s: skip link comes before the header' % path, 0 <= skip < head, '%d vs %d' % (skip, head))
    check('%s: heading levels never skip (h2 only under the single h1)' % path,
          len(tags(page, 'h1')) == 1 and (page.find('<h2') == -1 or page.find('<h2') > page.find('<h1')))

# Manual viewport checklist (no layout engine here — a human confirms pixels):
note('manual viewport checklist (360/480/760 CSS px, light + dark):')
note('  1. no horizontal scrollbar on index, forum, topic, profile, search, pm')
note('  2. topic title wraps on its own full-width line, no truncation')
note('  3. one meta line under each title: author, replies, views, last post')
note('  4. Pinned/Locked read as text badges; postbit is one column')
note('  5. reply + PM composers fit; emoji panel in flow; submit reachable')
note('  6. pagination targets thumb-sized at 480; desktop 1000px layout unchanged')

finish()
