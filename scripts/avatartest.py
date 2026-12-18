"""Avatar upload/link/remove flows as harness assertions (issue #93).

Drives the real board over HTTP: valid upload, oversize dimensions
(resized when GD exists, rejected with the max-dimensions wording when
not), oversize bytes, fake type, link, bad link, remove, and both
disabled-feature refusals. The oversize-dimensions branch follows
avatar_resize_available(), probed the same way the product checks it.
The board is left as found: avatar set to none (the product deletes the
stored file) and the feature toggles restored to their scraped state.

"valid upload ok: False" is normal in the dev container: the fixture is 100x100
while the test DB caps at 90x90, and the image has no GD, so the code rejects
instead of resizing. Treat it as a failure only if the caps exceed the fixture.
"""
import os, re, struct, sys, urllib.request, urllib.parse, urllib.error, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _webtest import session, get, post, csrf, login, sql, BASE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AVATAR_DIR = os.path.join(ROOT, 'public', 'avatars')


def png(w, h, target_size=0):
    raw = (b'\x00' + b'\x89\x9e\xda' * w) * h
    def chunk(t, d):
        c = t + d
        return struct.pack('>I', len(d)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)
    image = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
             + chunk(b'IDAT', zlib.compress(raw)))
    end = chunk(b'IEND', b'')
    # Pad with a valid text chunk so the encoded length is predictable.
    keyword = b'Comment\x00'
    padding = target_size - len(image) - len(end) - 12 - len(keyword)
    if padding >= 0:
        image += chunk(b'tEXt', keyword + b'x' * padding)
    return image + end


def png_dims(path):
    """The stored image's real dimensions, read from its IHDR."""
    with open(path, 'rb') as f:
        head = f.read(24)
    return struct.unpack('>II', head[16:24])


def multipart(op, fields, files=None, post_limit=None):
    page = op.open(BASE + '/settings/profile').read().decode()
    fields = dict(fields, csrf=csrf(page))
    bound = 'BOUNDARY42'
    body = b''
    for k, v in fields.items():
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (bound, k, v)).encode()
    for k, (fn, data, ct) in (files or {}).items():
        body += ('--%s\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n'
                 'Content-Type: %s\r\n\r\n' % (bound, k, fn, ct)).encode() + data + b'\r\n'
    body += ('--%s--\r\n' % bound).encode()
    if post_limit is not None and len(body) > post_limit:
        return None
    try:
        r = op.open(urllib.request.Request(BASE + '/settings/profile', data=body,
                     headers={'Content-Type': 'multipart/form-data; boundary=' + bound}))
        return r.read().decode(), 200
    except urllib.error.HTTPError as e:
        return e.read().decode(), e.code


def avatar_row():
    row = sql("SELECT avatar_kind, avatar_file, avatar_url FROM users WHERE id=%d" % mid)
    kind, file_, url = (row.split('\t') + ['', ''])[:3]
    return kind, file_, url


def setting(key, default):
    v = sql("SELECT value FROM settings WHERE `key`='%s'" % key)
    return int(v) if v else default


def php_bytes(s):
    """PHP shorthand ('2M', '100K') → bytes, for clamping like avatar_limits()."""
    n = float(re.sub(r'[^\d.]', '', s) or 0)
    return int(n * {'K': 1024, 'M': 1024 ** 2, 'G': 1024 ** 3}.get((s + ' ')[-2].upper()
               if s[-1:].isalpha() else '', 1))


# GD availability, probed by the same functions avatar_resize_available()
# requires (extension_loaded + the create/save functions) — no assumption.
probe = os.popen('docker run --rm retrobb-php php -r \'echo (int) (extension_loaded("gd")'
                 ' && function_exists("imagecreatetruecolor") && function_exists("imagecopyresampled")'
                 ' && function_exists("imagecreatefromjpeg") && function_exists("imagecreatefrompng")'
                 ' && function_exists("imagecreatefromgif") && function_exists("imagejpeg")'
                 ' && function_exists("imagepng") && function_exists("imagegif")), " ",'
                 ' ini_get("upload_max_filesize"), " ", ini_get("post_max_size");\'').read().split()
gd = bool(probe) and probe[0] == '1'
note('GD %savailable on this board — oversize-dimensions takes the %s branch'
     % ('' if gd else 'not ', 'resize' if gd else 'reject'))

kb = setting('avatar_max_kb', 100)
limw, limh = setting('avatar_max_width', 200), setting('avatar_max_height', 200)
# Effective byte cap, clamped by the host like avatar_limits() does.
up = php_bytes(probe[1]) if len(probe) > 1 else 2 ** 21
postcap = php_bytes(probe[2]) if len(probe) > 2 else 2 ** 23
bytes_cap = min(kb * 1024, up, postcap)

# A seeded non-admin member, discovered — never a hardcoded fixture id.
found = sql("SELECT id FROM users WHERE username='dialup_dan' AND user_group='member'")
if not found:
    found = sql("SELECT id FROM users WHERE user_group='member' ORDER BY id LIMIT 1")
check('seeded member discovered via SQL', bool(found), found)
mid = int(found)
check('discovered member is not an admin',
      sql("SELECT user_group FROM users WHERE id=%d" % mid) == 'member')

mem, admin = session(), session()
login(mem, sql("SELECT username FROM users WHERE id=%d" % mid), 'password123')
login(admin, 'admin', 'admin123')

# Harmless baseline POST (kind=none): its redirect is the member's profile URL.
_, _, page = get(mem, '/settings/profile')
member_url, _ = post(mem, '/settings/profile',
                     {'csrf': csrf(page), 'form': 'avatar', 'avatar_kind': 'none', 'avatar_url': ''})
check('avatar save redirects to the member profile', '/members/' in member_url, member_url)

# A logged-out POST is refused, not silently accepted.
class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None
g = urllib.request.build_opener(NoRedir)
try:
    g.open(urllib.request.Request(BASE + '/settings/profile', data=b'form=avatar'))
    check('guest avatar POST refused', False, 'no redirect, no error')
except urllib.error.HTTPError as e:
    loc = e.headers.get('Location') or ''
    check('guest avatar POST refused', e.code in (301, 302, 303) and '/login' in loc,
          '%s %s' % (e.code, loc))

# --- valid upload ----------------------------------------------------------
b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'upload', 'avatar_url': ''},
                    {'avatar': ('a.png', png(limw, limh), 'image/png')})
kind, file_, url = avatar_row()
check('valid upload accepted', code == 200 and kind == 'upload' and file_ != '', b[:120])
check('valid upload shows on the profile',
      '/avatars/' + file_ in urllib.request.urlopen(member_url).read().decode())
check('valid upload file stored', os.path.isfile(os.path.join(AVATAR_DIR, file_)), file_)

# --- oversize dimensions: resize with GD, reject without -------------------
prior_file = file_
b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'upload', 'avatar_url': ''},
                    {'avatar': ('big.png', png(limw + 40, limh + 40), 'image/png')})
kind, file_, url = avatar_row()
if gd:
    path = os.path.join(AVATAR_DIR, file_)
    replaced = kind == 'upload' and file_ != prior_file and os.path.isfile(path)
    check('oversize dims resized and stored (GD)', code == 200 and replaced, b[:120])
    if replaced:
        w, h = png_dims(path)
        check('resized avatar fits the configured caps', 0 < w <= limw and 0 < h <= limh, '%dx%d' % (w, h))
else:
    check('oversize dims rejected with the max-dimensions wording (no GD)',
          'max is' in b and '%d×%d' % (limw, limh) in b and 'Please shrink it and try again.' in b,
          b[:120])
    check('oversize dims rejected leaves the old avatar in place',
          kind == 'upload' and file_ == prior_file)

# --- oversize bytes (checked before dimensions, GD or not) -----------------
prior_file = file_
fixture = png(1, 1, target_size=bytes_cap + 1)
result = None
if bytes_cap < len(fixture) < up:
    result = multipart(mem, {'form': 'avatar', 'avatar_kind': 'upload', 'avatar_url': ''},
                       {'avatar': ('huge.png', fixture, 'image/png')}, post_limit=postcap)
if result is None:
    note('oversize bytes: skipped — PHP upload or POST cap leaves no headroom')
else:
    b, code = result
    kind, file_, url = avatar_row()
    check('oversize bytes rejected with the KB-limit wording', 'KB limit' in b, b[:120])
    check('oversize bytes rejected leaves the old avatar in place',
          kind == 'upload' and file_ == prior_file)

# --- fake type -------------------------------------------------------------
prior_file = file_
b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'upload', 'avatar_url': ''},
                    {'avatar': ('x.txt', b'not an image', 'image/png')})
check('fake type rejected with the allowlist wording',
      'Only JPG, PNG and GIF uploads are accepted.' in b, b[:120])
check('fake type rejected leaves the old avatar in place', avatar_row()[:2] == ('upload', prior_file))

# --- remove (while a stored upload exists, so the deletion is observable) --
kind, stored, _ = avatar_row()
check('avatar to remove is the stored upload',
      kind == 'upload' and stored != '' and os.path.isfile(os.path.join(AVATAR_DIR, stored)), stored)
b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'none', 'avatar_url': ''})
kind, file_, url = avatar_row()
check('remove clears the avatar', kind == 'none' and file_ == '' and url == '', b[:120])
check('remove deleted the stored file', not os.path.exists(os.path.join(AVATAR_DIR, stored)), stored)

# --- link ------------------------------------------------------------------
link_url = 'https://example.com/pic.png'
b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'link', 'avatar_url': link_url})
kind, file_, url = avatar_row()
check('link accepted and stored', kind == 'link' and url == link_url, b[:120])
check('linked avatar shows on the profile', link_url in urllib.request.urlopen(member_url).read().decode())

b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'link', 'avatar_url': 'ftp://example.com/pic.png'})
check('bad link rejected with the https wording',
      'Give a direct https link ending in .jpg, .png, .gif, .webp or .avif.' in b, b[:120])
check('bad link rejected leaves the old link in place', avatar_row()[2] == link_url)

# Back to none so the disabled-feature refusals start from a clean state.
multipart(mem, {'form': 'avatar', 'avatar_kind': 'none', 'avatar_url': ''})
check('link cleared after the link tests', avatar_row() == ('none', '', ''))

# --- disabled-feature refusals (both toggles) ------------------------------
feat_page = admin.open(BASE + '/admin/features').read().decode()

def features_fields(html):
    """Every field the features form would post, in its current state."""
    fields = {}
    for tag in re.findall(r'<input type="checkbox" name="\w+" value="1"[^>]*>', html):
        name = re.search(r'name="(\w+)"', tag).group(1)
        if 'checked' in tag:
            fields[name] = '1'
    for name, body in re.findall(r'<select name="(\w+)">(.*?)</select>', html, re.S):
        sel = re.search(r'<option value="([\w-]+)" selected', body)
        if sel:
            fields[name] = sel.group(1)
    return fields

orig = features_fields(feat_page)
check('features form scraped', 'feature_avatars_upload' in orig and 'default_skin' in orig,
      sorted(orig))
disabled = dict(orig)
disabled.pop('feature_avatars_upload', None)
disabled.pop('feature_avatars_link', None)
post(admin, '/admin/features', dict(disabled, csrf=csrf(feat_page)))

b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'upload', 'avatar_url': ''},
                    {'avatar': ('a.png', png(50, 50), 'image/png')})
check('uploads disabled refuses the upload', 'Avatar uploads are disabled.' in b, b[:120])
b, code = multipart(mem, {'form': 'avatar', 'avatar_kind': 'link', 'avatar_url': link_url})
check('linking disabled refuses the link', 'Linked avatars are disabled.' in b, b[:120])
check('refusals leave the avatar as it was', avatar_row() == ('none', '', ''))

# Restore the toggles to their scraped state and prove it.
post(admin, '/admin/features', dict(orig, csrf=csrf(admin.open(BASE + '/admin/features').read().decode())))
check('feature toggles restored', features_fields(admin.open(BASE + '/admin/features').read().decode()) == orig)

# No uploaded files left behind for the member.
leftovers = [f for f in os.listdir(AVATAR_DIR) if f.startswith('u%d_' % mid)]
check('no avatar files left for the member', not leftovers, leftovers)

finish()
