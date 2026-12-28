import html, os, re, subprocess, sys, urllib.request, urllib.parse, urllib.error, http.cookiejar
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import BASE as base, session, login, csrf, get, sql as db_sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
op = session()
login(op, 'admin', 'admin123')

check('dashboard renders', 'Dashboard' in op.open(base + '/admin').read().decode())
struct = op.open(base + '/admin/structure').read().decode()
check('structure lists categories', struct.count('struct-cat') > 0)
check('structure has no stray topic rows', 'topic-row' not in struct)
check('users page lists members', 'dialup_dan' in op.open(base + '/admin/users').read().decode())
check('modlog page renders', 'Mod log' in op.open(base + '/admin/modlog').read().decode())
check('bans page renders', 'Bans' in op.open(base + '/admin/bans').read().decode())

# --- MFA enrollment overview (issue #80) --------------------------------
sec = op.open(base + '/admin/security').read().decode()
check('security tab renders the enrollment overview', 'mfa-overview' in sec)
check('security overview offers every enrollment filter',
      all(('data-filter="%s"' % f) in sec
          for f in ('all', 'enrolled', 'not-enrolled', 'required-missing')))
member_id = db_sql("SELECT id FROM users WHERE username='dialup_dan'")
check('security overview resets through the existing user route',
      '/admin/user/%s/mfa-reset' % member_id in sec, member_id)

# --- settings registry contract (issue #45) ------------------------------
def field(html, name):
    m = re.search(r'name="%s"[^>]*value="([^"]*)"' % re.escape(name), html)
    return m.group(1) if m else None

def settings_field(name):
    return field(op.open(base + '/admin/settings').read().decode(), name)

def submit(form_page, path, fields):
    page = op.open(base + form_page).read().decode()
    data = dict(fields, csrf=csrf(page))
    return op.open(urllib.request.Request(base + path, data=urllib.parse.urlencode(data).encode())).read().decode()

def save_settings(fields):
    return submit('/admin/settings', '/admin/settings', fields)

# Capture the board's current values before probing: the suite must restore the
# exact prior values, not a fresh fixture, to be safe on any board.
def selected(html, name):
    block = re.search(r'<select name="%s"[^>]*>(.*?)</select>' % re.escape(name), html, re.S).group(1)
    return re.search(r'<option value="([^"]+)" selected>', block).group(1)

prior_src = op.open(base + '/admin/settings').read().decode()
PRIOR = {k: field(prior_src, k) for k in
         ('board_name', 'board_tagline', 'posts_per_page',
          'flood_seconds', 'edit_window_mins', 'delete_window_mins')}
PRIOR_HOME = db_sql("SELECT `value` FROM settings WHERE `key`='homepage_url'")
PRIOR_PROVIDER = selected(op.open(base + '/admin/spam').read().decode(), 'captcha_provider')
PRIOR_FEATURES = op.open(base + '/admin/features').read().decode()
FEATURE_KEYS = ['feature_alerts', 'feature_mentions', 'feature_reactions', 'feature_pms',
                'feature_avatars_upload', 'feature_avatars_link', 'skin_selector',
                'theme_light', 'theme_dark', 'theme_auto']

def feature_form(html):
    fields = {k: '1' for k in FEATURE_KEYS if re.search(r'name="%s"[^>]*checked' % k, html)}
    fields['default_skin'] = selected(html, 'default_skin')
    fields['default_theme'] = selected(html, 'default_theme')
    return fields

# Each page writes only the keys it owns: a POST aimed at spam/features
# must not be able to carry another page's key along.
save_settings({'return': 'settings', 'board_name': 'Registry Probe', 'board_tagline': 'probe'})
save_settings({'return': 'spam', 'board_name': 'Hijacked', 'captcha_provider': 'honeypot'})
check('spam save cannot alter the board name', settings_field('board_name') == 'Registry Probe', settings_field('board_name'))
submit('/admin/features', '/admin/features', {'board_name': 'Hijacked'})
check('features save cannot alter the board name', settings_field('board_name') == 'Registry Probe', settings_field('board_name'))
check('settings save writes the tagline it owns',
      db_sql("SELECT `value` FROM settings WHERE `key`='board_tagline'") == 'probe',
      db_sql("SELECT `value` FROM settings WHERE `key`='board_tagline'"))
# A settings POST cannot write keys owned by spam, features or theme.
OWNED_BEFORE = {k: db_sql("SELECT `value` FROM settings WHERE `key`='%s'" % k) for k in
                ('captcha_provider', 'default_skin', 'skin_label_classic', 'theme_overrides')}
save_settings({'return': 'settings', 'captcha_provider': 'turnstile',
               'default_skin': 'midnight', 'skin_label_classic': 'Settings Hijack',
               'theme_overrides': '{"classic":{"light":{"bg":"#0bad0d"}}}'})
OWNED_AFTER = {k: db_sql("SELECT `value` FROM settings WHERE `key`='%s'" % k) for k in OWNED_BEFORE}
check('settings save cannot alter keys owned by other pages', OWNED_AFTER == OWNED_BEFORE,
      (OWNED_BEFORE, OWNED_AFTER))
# A features POST with no checkboxes turns them all off (existing behaviour);
# the captured values go back at the end of the suite.

# Validation comes from the definition: clamps, truncation, allowlists.
save_settings({'return': 'settings', 'posts_per_page': '9999'})
check('settings save clamps through the registry', settings_field('posts_per_page') == '50', settings_field('posts_per_page'))
# Existing boards keep a value above an hour (the old code had no upper bound).
save_settings({'return': 'settings', 'flood_seconds': '7200', 'edit_window_mins': '7200', 'delete_window_mins': '7200'})
windows = [settings_field(k) for k in ('flood_seconds', 'edit_window_mins', 'delete_window_mins')]
check('settings save keeps windows above an hour', windows == ['7200', '7200', '7200'], windows)

# Optional homepage link (issue #61): a full absolute http(s) URL, or empty.
# Anything else is refused with a message and the stored value stays put.
HOME = 'https://example.org/portal'
save_settings({'return': 'settings', 'homepage_url': HOME})
check('homepage setting stores a valid absolute URL',
      db_sql("SELECT `value` FROM settings WHERE `key`='homepage_url'") == HOME,
      db_sql("SELECT `value` FROM settings WHERE `key`='homepage_url'"))
for bad in ('/portal', 'javascript:alert(1)', 'example.org', 'https://exa mple.org', 'https://'):
    page = save_settings({'return': 'settings', 'homepage_url': bad})
    check('homepage setting rejects ' + repr(bad),
          db_sql("SELECT `value` FROM settings WHERE `key`='homepage_url'") == HOME
          and 'flash-error' in page and 'Homepage link was not saved' in page)
submit('/admin/spam', '/admin/settings', {'return': 'spam', 'captcha_provider': 'builtin'})
submit('/admin/spam', '/admin/settings', {'return': 'spam', 'captcha_provider': 'bogus'})
spam_html = op.open(base + '/admin/spam').read().decode()
check('spam save rejects a provider outside the registry allowlist',
      re.search(r'<option value="builtin" selected>', spam_html) is not None)

# Tagline (issue #280) is a Settings field; masthead and page title read it.
tagline_input = re.search(r'<input\b[^>]*\bname="board_tagline"[^>]*>', prior_src)
check('settings tagline input caps length at 200',
      tagline_input is not None and re.search(r'\bmaxlength="200"', tagline_input.group(0)) is not None,
      tagline_input.group(0) if tagline_input else None)
TAGLINE = 'Settings Tagline Probe 280'
save_settings({'return': 'settings', 'board_tagline': TAGLINE})
check('settings tagline field prefills from the stored value',
      settings_field('board_tagline') == TAGLINE, settings_field('board_tagline'))
tagged = op.open(base + '/').read().decode()
masthead = re.search(r'<div class="logo">(.*?)</div>', tagged, re.S)
check('saved tagline renders in the masthead',
      masthead is not None and TAGLINE in masthead.group(1),
      masthead.group(1)[:200] if masthead else None)
check('saved tagline renders in the page title',
      re.search(r'<title>[^<]*' + re.escape(TAGLINE) + r'[^<]*</title>', tagged) is not None)
save_settings({'return': 'settings', 'board_tagline': 'T' * 250})
check('settings tagline truncates through the registry rule',
      settings_field('board_tagline') == 'T' * 200
      and db_sql("SELECT `value` FROM settings WHERE `key`='board_tagline'") == 'T' * 200)

# Restore the captured values so later suites and the operator's board see the
# same settings they had before this suite ran.
save_settings(dict(PRIOR, **{'return': 'settings', 'homepage_url': PRIOR_HOME}))
submit('/admin/spam', '/admin/settings', {'return': 'spam', 'captcha_provider': PRIOR_PROVIDER})
submit('/admin/features', '/admin/features', feature_form(PRIOR_FEATURES))
# --- theme customization contract (issue #15) ----------------------------
# Tagline is edited on the settings page now (issue #280).
theme_src = op.open(base + '/admin/theme').read().decode()
check('theme page no longer renders the tagline input',
      re.search(r'<input\b[^>]*\bname="board_tagline"[^>]*>', theme_src) is None)
prior_tagline = PRIOR['board_tagline']

def post_theme(fields):
    page = op.open(base + '/admin/theme').read().decode()
    data = dict(fields, csrf=csrf(page))
    try:
        return op.open(urllib.request.Request(base + '/admin/theme/save',
            data=urllib.parse.urlencode(data).encode())).read().decode(), 200
    except urllib.error.HTTPError as e:
        return '', e.code

def reset_theme(path):
    page = op.open(base + '/admin/theme').read().decode()
    op.open(urllib.request.Request(base + path, data=urllib.parse.urlencode({'csrf': csrf(page)}).encode()))

post_theme({'skin': 'classic', 'mode': 'light', 'board_name': 'HIJACKED_15',
            'board_tagline': 'HIJACKED_TAGLINE_280',
            'tok[classic][light][bg]': '#112233', 'label[classic]': 'X' * 40})
home_now = op.open(base + '/').read().decode()
check('theme save writes only its own keys',
      'HIJACKED_15' not in home_now and 'HIJACKED_TAGLINE_280' not in home_now)
check('theme save leaves the tagline untouched',
      db_sql("SELECT `value` FROM settings WHERE `key`='board_tagline'") == prior_tagline)
check('unknown token names never persist through the page form',
      '--bg:#112233' in home_now and '--evil' not in home_now)
lab = field(op.open(base + '/admin/theme').read().decode(), 'label[classic]')
check('skin labels truncate to the registry maximum', lab is not None and len(lab) <= 24, lab)

# The override setting is never stored as unvalidated text: coerce accepts
# only the strict colour-grammar document (canonical, lowercased) or null.
php = r'''
require "/app/core/Settings.php";
$cases = [
  ["", ""],
  ['{"classic":{"light":{"bg":"#DFE6F0"}}}', '{"classic":{"light":{"bg":"#dfe6f0"}}}'],
  ['{"classic":{"light":{"bg":"#abc"}}}', '{"classic":{"light":{"bg":"#abc"}}}'],
  ['{"classic":{"light":{"bg":"url(#fff)"}}}', null],
  ['{"classic":{"light":{"bg":"#fff}"}}}', null],
  ['{"classic":{"light":{"bg":"expression(#fff)"}}}', null],
  ['{"classic":{"light":{"bg":"red"}}}', null],
  ['{"classic":{"light":{"bg":"' . str_repeat('#a', 40) . '"}}}', null],
  ['{"classic":{"light":{"evil":"#fff"}}}', null],
  ['{"nope":{"light":{"bg":"#fff"}}}', null],
  ['{"classic":{"nope":{"bg":"#fff"}}}', null],
  ["garbage", null],
  ['{"classic":{"light":{"bg":"#fff"}},"midnightX":{}}', null],
];
$bad = 0;
foreach ($cases as [$in, $want]) {
  $got = \RetroBB\Core\Settings::coerce('theme_overrides', $in);
  if ($got !== $want) {
    $bad++;
    fwrite(STDERR, "coerce(" . $in . ") = " . var_export($got, true) . " want " . var_export($want, true) . "\n");
  }
}
exit($bad ? 1 : 0);
'''
r = subprocess.run(['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', '-w', '/app',
                    'retrobb-php', 'php', '-r', php],
                   capture_output=True, text=True)
check('theme_overrides registry validation is strict', r.returncode == 0,
      (r.stdout + r.stderr).strip()[:200])

# The homepage link is a registry rule too (issue #61): absolute http(s) or
# empty, never a relative path, script URL or malformed address.
php = r'''
require "/app/core/Settings.php";
$cases = [
  ["", ""],
  ["https://example.org/portal", "https://example.org/portal"],
  ["http://example.org", "http://example.org"],
  ["/portal", null],
  ["example.org", null],
  ["javascript:alert(1)", null],
  ["ftp://example.org", null],
  ["https://", null],
  ["https://exa mple.org", null],
];
$bad = 0;
foreach ($cases as [$in, $want]) {
  $got = \RetroBB\Core\Settings::coerce("homepage_url", $in);
  if ($got !== $want) {
    $bad++;
    fwrite(STDERR, "coerce(" . $in . ") = " . var_export($got, true) . " want " . var_export($want, true) . "\n");
  }
}
exit($bad ? 1 : 0);
'''
r = subprocess.run(['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', '-w', '/app',
                    'retrobb-php', 'php', '-r', php],
                   capture_output=True, text=True)
check('homepage_url registry validation is strict', r.returncode == 0,
      (r.stdout + r.stderr).strip()[:200])

# A non-super admin POST gets 403 (the promoted member, per the fixture note).
submit('/admin/users', '/admin/user/3/group', {'group': 'admin'})
member = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
lp = member.open(base + '/login').read().decode()
member.open(urllib.request.Request(base + '/login', data=urllib.parse.urlencode(
    {'csrf': csrf(lp), 'login': 'dialup_dan', 'password': 'password123'}).encode()))
def try_post(opener, path, fields):
    try:
        opener.open(urllib.request.Request(base + path,
            data=urllib.parse.urlencode(fields).encode())).read()
        return 200
    except urllib.error.HTTPError as e:
        return e.code

c = try_post(member, '/admin/theme/save',
             {'skin': 'classic', 'mode': 'light', 'tok[classic][light][bg]': '#101010'})
check('non-super admin POST to theme save gets 403', c == 403, c)
c = try_post(member, '/admin/theme/reset-all', {})
check('non-super admin POST to theme reset gets 403', c == 403, c)
c = try_post(member, '/admin/theme/reset/classic', {})
check('non-super admin POST to per-skin reset gets 403', c == 403, c)
check('theme page is hidden from the non-super nav',
      '/admin/theme' not in member.open(base + '/admin').read().decode())

# Maintenance is super-only: page, both POST actions, and the nav/card entry.
def try_get(opener, path):
    try:
        opener.open(base + path).read()
        return 200
    except urllib.error.HTTPError as e:
        return e.code

check('non-super admin blocked from the maintenance page',
      try_get(member, '/admin/maintenance') == 403)
check('non-super admin cannot run database updates',
      try_post(member, '/admin/migrate', {}) == 403)
check('non-super admin cannot rebuild content',
      try_post(member, '/admin/repair-html', {'op': 'run'}) == 403)
check('maintenance entry is hidden from the non-super dashboard and nav',
      '/admin/maintenance' not in member.open(base + '/admin').read().decode())
check('non-super admin blocked from the security tab',
      try_get(member, '/admin/security') == 403)
submit('/admin/users', '/admin/user/3/group', {'group': 'member'})

# --- AdminCP Maintenance area (issue #16) --------------------------------
# The dashboard keeps one link; the ops forms and their result flags live on
# the super-only Maintenance page.
maint = op.open(base + '/admin/maintenance').read().decode()
check('maintenance page renders', 'AdminCP — Maintenance' in maint)
check('maintenance page has the database-updates card', 'Run database updates' in maint)
check('maintenance page has the rebuild card', 'Rebuild post/PM HTML' in maint)
check('rebuild copy says it is on demand only',
      'after a renderer or formatter change' in maint and 'not a routine action' in maint)
check('rebuild offers preview and run submits',
      'name="op" value="preview"' in maint and 'name="op" value="run"' in maint)
check('maintenance nav entry is active',
      re.search(r'<a href="[^"]*/admin/maintenance" class="on">Maintenance</a>', maint) is not None)
check('maintenance page posts to the existing ops actions',
      '/admin/migrate' in maint and '/admin/repair-html' in maint)
dash = op.open(base + '/admin').read().decode()
cards = [c for c in re.findall(r'<a class="dash-card" href="([^"]*)"', dash)
         if c.endswith('/admin/maintenance')]
check('dashboard keeps exactly one Maintenance card', len(cards) == 1, cards)
check('dashboard has no inline ops forms or targets',
      '/admin/migrate' not in dash and '/admin/repair-html' not in dash)
check('database-updates result renders on the maintenance page',
      'Database updates ran clean'
      in op.open(base + '/admin/maintenance?migrated=1').read().decode())

def sql(q):
    r = subprocess.run(['sh', 'scripts/mysql-sql.sh', q], capture_output=True, text=True,
                       cwd=ROOT,
                       env=dict(os.environ,
                                RETROBB_TEST_DB=os.environ.get('RETROBB_TEST_DB', 'retrobb_test')))
    return r.stdout.strip()

# --- per-forum permission matrix (issue #64) ----------------------------
forum_id = int(sql("SELECT id FROM forums ORDER BY id LIMIT 1"))
forum_seg = sql("SELECT CONCAT(slug, '.f', id) FROM forums WHERE id=%d" % forum_id)
edit = op.open(base + '/admin/forum/%d/edit' % forum_id).read().decode()
check('forum edit links to its permission matrix',
      '/admin/forum/%d/permissions' % forum_id in edit)
matrix = op.open(base + '/admin/forum/%d/permissions' % forum_id).read().decode()
check('matrix page renders every built-in group',
      all(('name="perm_%s_view"' % g) in matrix for g in ('guest', 'member', 'mod', 'admin')))
# Narrow widths lose the column headings, so each dropdown carries its own.
labelled = [(g, ' '.join(re.sub(r'<[^>]+>', ' ', text).split()), name)
            for g, text, name in re.findall(
                r'<label class="perm-cell">\s*<span class="perm-label">'
                r'<span class="visually-hidden">(\w+) </span>(.*?)</span>\s*'
                r'<select name="(perm_\w+)"', matrix, re.S)]
want = [(g, t, 'perm_%s_%s' % (g, a))
        for g in ('guest', 'member', 'mod', 'admin')
        for a, t in (('view', 'View'), ('reply', 'Reply'), ('start', 'Start topics'))]
check('every matrix dropdown is labelled with its group and action',
      labelled == want, labelled)
# Issue #259: the page itself says how to set up staff-only posting.
prose = ' '.join(html.unescape(re.sub(r'<[^>]+>', '', matrix)).split())
check('matrix page explains how to make posting staff-only',
      'set Member “Start topics” to Block' in prose
      and 'leave Mod and Admin on Inherit or Allow' in prose)
check('matrix page sets that apart from hiding the forum',
      'different from a hidden forum' in prose)
submit('/admin/forum/%d/permissions' % forum_id,
       '/admin/forum/%d/permissions' % forum_id, {'perm_guest_view': '0'})
check('matrix save stores the override',
      sql("SELECT can_view FROM forum_permissions WHERE forum_id=%d AND group_name='guest'"
          % forum_id) == '0')
check('matrix save modlogs the change',
      sql("SELECT COUNT(*) FROM modlog WHERE action='permissions' AND target_type='forum' "
          "AND target_id=%d" % forum_id) != '0')
submit('/admin/forum/%d/permissions' % forum_id, '/admin/forum/%d/permissions' % forum_id, {})
check('saving all-inherit removes the overrides',
      sql('SELECT COUNT(*) FROM forum_permissions WHERE forum_id=%d' % forum_id) == '0')
guestop = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
check('default matrix leaves the forum public again',
      try_get(guestop, '/forum/' + forum_seg) == 200)

mmark = 'maintcheck-%d' % os.getpid()
sql("INSERT INTO posts (topic_id,user_id,body_bbcode,body_html,created_at) VALUES "
    "(1,1,'NEW-RENDER %s','<p>OLD-RENDER %s</p>',NOW())" % (mmark, mmark))
mid = int(sql("SELECT id FROM posts WHERE body_bbcode='NEW-RENDER %s' ORDER BY id DESC LIMIT 1" % mmark))
check('maintenance fixture inserted', mid > 0)
try:
    original = sql('SELECT body_html FROM posts WHERE id=%d' % mid)
    preview = submit('/admin/maintenance', '/admin/repair-html', {'op': 'preview'})
    low = preview.lower()
    check('preview reports scanned/would-rebuild/skipped/conflicted/failed counts',
          all(k in low for k in ('scanned', 'would rebuild', 'skipped', 'conflicted', 'failed')))
    check('preview says nothing was written', 'nothing was written' in low)
    check('preview writes nothing',
          sql('SELECT body_html FROM posts WHERE id=%d' % mid) == original)
    check('preview leaves the resume state alone',
          'Continue rebuild' not in op.open(base + '/admin/maintenance').read().decode())

    first = submit('/admin/maintenance', '/admin/repair-html', {'op': 'run', 'scan': '1'})
    check('bounded run stops with the resume prompt',
          'run again to continue' in first.lower(), first[-200:])
    page = op.open(base + '/admin/maintenance').read().decode()
    check('bounded run stores the resume cursor',
          'Continue rebuild' in page and 'rebuild is in progress' in page.lower())
    second = submit('/admin/maintenance', '/admin/repair-html', {'op': 'run', 'scan': '2'})
    check('second run resumes after the stored cursor',
          'scanned 2' in second.lower(), second[-200:])
    final = submit('/admin/maintenance', '/admin/repair-html', {'op': 'run', 'scan': '50000'})
    check('final run reports completion without a resume prompt',
          'run again to continue' not in final.lower())
    check('final run clears the resume cursor',
          'Continue rebuild' not in op.open(base + '/admin/maintenance').read().decode())
    check('rebuild re-renders rows the suspicious-only scan skipped',
          sql('SELECT body_html FROM posts WHERE id=%d' % mid) == '<p>NEW-RENDER ' + mmark + '</p>',
          sql('SELECT body_html FROM posts WHERE id=%d' % mid)[:100])

    # A stale token refuses through the shared page, keeps the chosen action,
    # and writes nothing (DB truth).
    def post_stale(path, fields):
        return op.open(urllib.request.Request(base + path,
            data=urllib.parse.urlencode(dict(fields, csrf='stale')).encode())).read().decode()

    sql("UPDATE posts SET body_html='<p>OLD-RENDER %s</p>' WHERE id=%d" % (mmark, mid))
    stale_before = sql('SELECT body_html FROM posts WHERE id=%d' % mid)
    refused = post_stale('/admin/repair-html', {'op': 'run', 'scan': '1'})
    check('stale CSRF on rebuild refuses with a message', 'session expired' in refused.lower())
    check('stale CSRF on rebuild preserves the chosen action and bound',
          'name="op"' in refused and 'value="run"' in refused and 'name="scan"' in refused)
    check('stale CSRF on rebuild writes nothing',
          sql('SELECT body_html FROM posts WHERE id=%d' % mid) == stale_before)
    check('stale CSRF on rebuild sets no resume cursor',
          'Continue rebuild' not in op.open(base + '/admin/maintenance').read().decode())
    before_log = sql("SELECT COUNT(*) FROM modlog WHERE action='migrate'")
    refused = post_stale('/admin/migrate', {})
    check('stale CSRF on database updates refuses with a message',
          'session expired' in refused.lower())
    check('stale CSRF on database updates writes nothing',
          sql("SELECT COUNT(*) FROM modlog WHERE action='migrate'") == before_log)

    guest = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    check('guest gets the shared 403 page for maintenance',
          try_get(guest, '/admin/maintenance') == 403)
    check('guest cannot post maintenance actions',
          try_post(guest, '/admin/migrate', {}) == 403
          and try_post(guest, '/admin/repair-html', {'op': 'run'}) == 403)
finally:
    sql('DELETE FROM posts WHERE id=%d' % mid)

# A stale CSRF token saves nothing.
def theme_post_raw(fields):
    try:
        return op.open(urllib.request.Request(base + '/admin/theme/save',
            data=urllib.parse.urlencode(fields).encode())).read().decode()
    except urllib.error.HTTPError as e:
        return e.read().decode()

refused = theme_post_raw({'csrf': 'stale', 'skin': 'classic', 'mode': 'light',
                          'tok[classic][light][bg]': '#0bad0d'})
check('stale CSRF on theme save refuses with a message', 'session expired' in refused.lower())
check('stale CSRF on theme save saves nothing',
      '--bg:#0bad0d' not in op.open(base + '/').read().decode())

# Leave the board shipped: clear theme state, put the tagline back.
reset_theme('/admin/theme/reset-all')
save_settings({'return': 'settings', 'board_tagline': prior_tagline})
check('theme state cleared for the next suite',
      '--bg:' not in op.open(base + '/').read().decode())

# --- shared refusal seam (issue #36) -------------------------------------
# A stale token must render the board's own page with a message, not bounce
# to the dashboard and lose what was typed.
def post_raw(path, fields):
    return op.open(urllib.request.Request(base + path,
        data=urllib.parse.urlencode(fields).encode())).read().decode()

refused = post_raw('/admin/settings',
                   {'csrf': 'stale', 'board_name': 'CSRF_KEPT_36', 'return': 'settings'})
check('csrf refusal shows a message', 'session expired' in refused.lower())
check('csrf refusal keeps board chrome',
      '<nav' in refused and 'class="footer"' in refused)
check('csrf refusal preserves submitted input',
      'name="board_name"' in refused and 'CSRF_KEPT_36' in refused)
after = op.open(base + '/admin/settings').read().decode()
check('csrf refusal saves nothing', 'CSRF_KEPT_36' not in after)
# A secret must never be echoed back: the import DB password and the CAPTCHA
# secret both pass through the same retry form.
leak = post_raw('/admin/settings', {'csrf': 'stale', 'captcha_secret': 'CSRF_SECRET_45', 'return': 'spam'})
check('csrf refusal never echoes a captcha secret', 'CSRF_SECRET_45' not in leak)
leak = post_raw('/admin/import/test', {'csrf': 'stale', 'source': 'phpbb', 'pass': 'CSRF_PASS_45'})
check('csrf refusal never echoes an import password', 'CSRF_PASS_45' not in leak)
cat = post_raw('/admin/add-category', {'csrf': 'stale', 'title': 'CSRF_CAT_36'})
check('csrf refusal is shared by other admin forms',
      'CSRF_CAT_36' in cat and 'session expired' in cat.lower())

# The return path is local-only: no scheme, scheme-relative, backslash or
# header-injection value may become a destination.
php = r'''
require "/app/core/Guard.php";
$bad = 0;
$cases = [
  ["/admin/settings", "/admin/settings"],
  ["//evil.example/x", "/admin"],
  ["https://evil.example/", "/admin"],
  ['/\\evil.example', "/admin"],
  ["/admin\nX-Bad: 1", "/admin"],
  ["", "/admin"],
];
foreach ($cases as [$in, $want]) {
  $got = \RetroBB\Core\Guard::localPath($in, "/admin");
  if ($got !== $want) {
    fwrite(STDERR, "localPath(" . json_encode($in) . ") = " . json_encode($got) . "\n");
    $bad++;
  }
}
exit($bad ? 1 : 0);
'''
r = subprocess.run(['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', '-w', '/app',
                    'retrobb-php', 'php', '-r', php],
                   capture_output=True, text=True)
check('return path follows only local paths', r.returncode == 0,
      (r.stdout + r.stderr).strip()[:200])

# --- one allowlist per concept (issue #45) -------------------------------
# The CAPTCHA provider and skin lists live in Settings::DEFS; the readers must
# not keep their own copy that can drift.
def source(rel):
    return open(os.path.join(ROOT, rel)).read()

check('captcha provider allowlist comes from Settings',
      "Settings::DEFS['captcha_provider']" in source('core/Captcha.php')
      and "'honeypot', 'builtin'" not in source('core/Captcha.php'))
check('skin allowlist comes from Settings',
      "Settings::DEFS['default_skin']" in source('core/helpers.php')
      and "Settings::DEFS['default_skin']" in source('public/index.php')
      and "'classic', 'midnight', 'silver'" not in source('core/helpers.php')
      and "'classic', 'midnight', 'silver'" not in source('public/index.php'))

# --- AdminCP splits by area (issues #47, #110) ---------------------------
# Each area owns one module, every route keeps its exact action, and no module
# grows back into a god class. Behaviour is covered by the page checks above.
index_src = open(os.path.join(ROOT, 'public', 'index.php')).read()
routes = {}
targets = {}
duplicates = []
for line in index_src.splitlines():
    m = re.search(r"\$r->(get|post)\('#\^([^#]+)\$#', \[\\RetroBB\\Controllers\\([\w\\]+)::class, '(\w+)'\]", line)
    if not m or '/admin' not in m.group(2):
        continue
    method, pattern, cls, action = m.groups()
    key = (method, pattern)
    target = (cls, action)
    prior = targets.setdefault(key, target)
    if prior != target:
        duplicates.append(f'{method} {pattern}: {prior[0]}::{prior[1]} / {cls}::{action}')
    by_route = routes.setdefault(cls, {})
    by_route[key] = action

check('no AdminCP method and pattern maps to two targets', not duplicates, duplicates)

EXPECTED = {
    'Admin\\StructureAdminController': {
        ('get', '/admin/structure'): 'structurePage',
        ('post', '/admin/add-forum'): 'addForum',
        ('post', '/admin/add-category'): 'addCategory',
        ('post', r'/admin/category/(\d+)/move/(up|down)'): 'moveCategory',
        ('get', r'/admin/category/(\d+)/edit'): 'editCategoryForm',
        ('post', r'/admin/category/(\d+)/rename'): 'renameCategory',
        ('post', r'/admin/category/(\d+)/delete'): 'deleteCategory',
        ('post', r'/admin/forum/(\d+)/move/(up|down)'): 'moveForum',
        ('get', r'/admin/forum/(\d+)/edit'): 'editForumForm',
        ('get', r'/admin/forum/(\d+)/permissions'): 'permissionsForm',
        ('post', r'/admin/forum/(\d+)/permissions'): 'savePermissions',
        ('post', r'/admin/forum/(\d+)/permissions/staff-only'): 'staffOnlyPosting',
        ('post', r'/admin/forum/(\d+)/rename'): 'renameForum',
        ('post', r'/admin/forum/(\d+)/delete'): 'deleteForum',
    },
    'Admin\\UsersAdminController': {
        ('get', '/admin/users'): 'usersPage',
        ('post', r'/admin/user/(\d+)/group'): 'setGroup',
        ('post', r'/admin/user/(\d+)/super'): 'superToggle',
        ('get', '/admin/bans'): 'bansPage',
        ('post', r'/admin/unban/(\d+)'): 'unban',
        ('post', r'/admin/user/(\d+)/mfa-reset'): 'mfaReset',
        ('post', r'/admin/user/(\d+)/verify'): 'verifyUser',
        ('get', r'/admin/user/(\d+)/erase'): 'eraseForm',
        ('post', r'/admin/user/(\d+)/erase'): 'erase',
        ('get', '/admin/erasures'): 'erasuresPage',
        ('post', r'/admin/erasures/(\d+)/run'): 'runErasure',
    },
    'Admin\\PluginsAdminController': {
        ('get', '/admin/plugins'): 'pluginsPage',
        ('post', r'/admin/plugin/([A-Za-z0-9_-]+)'): 'pluginToggle',
        ('post', r'/admin/plugin/([A-Za-z0-9_-]+)/uninstall'): 'pluginUninstall',
        ('post', '/admin/plugins/upload'): 'pluginUpload',
    },
    'Admin\\PluginCatalogsAdminController': {
        ('post', '/admin/plugins/catalog'): 'add',
        ('post', '/admin/plugins/catalog/remove'): 'remove',
        ('post', '/admin/plugins/catalog/refresh'): 'refresh',
        ('post', '/admin/plugins/catalog/install'): 'install',
        ('post', '/admin/plugins/catalog/update'): 'update',
    },
    'Admin\\ThemeAdminController': {
        ('get', '/admin/theme'): 'themePage',
        ('post', '/admin/theme/save'): 'saveTheme',
        ('post', r'/admin/theme/reset/(classic|midnight|silver)'): 'resetSkin',
        ('post', '/admin/theme/reset-all'): 'resetAll',
    },
    'Admin\\SettingsAdminController': {
        ('get', '/admin/settings'): 'settingsPage',
        ('get', '/admin/features'): 'featuresPage',
        ('post', '/admin/features'): 'saveFeatures',
        ('get', '/admin/spam'): 'spamPage',
        ('get', '/admin/security'): 'securityPage',
        ('post', '/admin/security/app-key'): 'generateAppKey',
        ('post', '/admin/settings'): 'saveSettings',
    },
    'Admin\\MaintenanceAdminController': {
        ('get', '/admin'): 'index',
        ('get', '/admin/maintenance'): 'maintenancePage',
        ('get', '/admin/modlog'): 'modlogPage',
        ('post', '/admin/migrate'): 'runMigrate',
        ('post', '/admin/repair-html'): 'repairHtml',
    },
}

sources = {}
for cls, expected in EXPECTED.items():
    path = os.path.join(ROOT, 'controllers', 'Admin', cls.split('\\')[-1] + '.php')
    src = open(path).read() if os.path.isfile(path) else ''
    sources[cls] = src
    public = set(re.findall(r'public function (\w+)\(', src))
    check('%s exists with its routes' % cls,
          src != '' and routes.get(cls) == expected,
          'routes: %s' % sorted(routes.get(cls, {}).items()))
    check('%s declares every routed action' % cls, set(expected.values()) <= public,
          sorted(set(expected.values()) - public))
    check('%s exposes fewer than 20 actions' % cls, 0 < len(public) < 20, len(public))

check('no catch-all AdminController remains',
      'AdminController' not in routes
      and not os.path.isfile(os.path.join(ROOT, 'controllers', 'AdminController.php')),
      sorted(routes.get('AdminController', {}).items()))

# Other /admin routes keep their shared controllers (import + mod queue).
check('shared admin routes stay on their own controllers',
      set(routes) - set(EXPECTED) <= {'ImportController', 'ReportController'},
      sorted(set(routes) - set(EXPECTED)))

# Check the source conventions that keep each area's work in its own module.
struct = sources['Admin\\StructureAdminController']
users = sources['Admin\\UsersAdminController']
plugins = sources['Admin\\PluginsAdminController']
settings = sources['Admin\\SettingsAdminController']

def only_in(needle, owner):
    return needle in sources[owner] and all(needle not in s for c, s in sources.items() if c != owner)

# Forum/category rows are written by the structure module, with forum inserts
# owned by models/Board.php so #67's re-parenting shares one path.
board_src = open(os.path.join(ROOT, 'models', 'Board.php')).read()
check('structure writes live only in the structure module',
      only_in('INSERT INTO categories', 'Admin\\StructureAdminController')
      and 'INSERT INTO forums' in board_src
      and not any('INSERT INTO forums' in s for c, s in sources.items()))
check('user tier writes live only in the users module',
      only_in('User::setGroup', 'Admin\\UsersAdminController')
      and only_in('User::setSuper', 'Admin\\UsersAdminController'))
check('plugin lifecycle calls go through core Plugins',
      only_in('Plugins::', 'Admin\\PluginsAdminController') and 'Plugins::toggle' in plugins
      and 'Plugins::loadOne' in plugins)
# --- admin lists adopt the page value (issue #116, ADR 0004) --------------
# Page truth comes from the DB at test time (issue #9); fixtures are removed
# in finally blocks so the suite stays order-independent. A no-redirect
# opener shares the admin session's cookie jar so redirect targets are visible.
class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None

red_jar = http.cookiejar.CookieJar()
redop = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(red_jar))
login(redop, 'admin', 'admin123')
noredir = urllib.request.build_opener(NoRedir(),
                                      urllib.request.HTTPCookieProcessor(red_jar))

def redirect_target(op, path):
    try:
        op.open(base + path).read()
        return None, ''
    except urllib.error.HTTPError as e:
        e.read()
        return e.code, e.headers.get('Location', '')

def on_last_page(loc, pages, tail):
    target = urllib.parse.urlsplit(loc)
    query = urllib.parse.parse_qs(target.query, keep_blank_values=True)
    if not target.path.endswith(tail):
        return False
    if pages > 1:
        return query.get('page') == [str(pages)]
    return 'page' not in query

MARK = 'zz116 admin paging probe'
db_sql("DELETE FROM modlog WHERE action='%s'" % MARK)
actor_id = db_sql("SELECT id FROM users WHERE username='admin' LIMIT 1")
db_sql("INSERT INTO modlog (actor_id, action, target_type, target_id, detail, created_at) VALUES "
       + ','.join("(%s,'%s','board',0,'probe %d',NOW())" % (actor_id, MARK, i) for i in range(120)))
try:
    total = int(db_sql("SELECT COUNT(*) FROM modlog") or 0)
    pages = (total + 49) // 50
    code, loc = redirect_target(noredir, '/admin/modlog?page=999')
    check('modlog out-of-range page redirects 302 to the last page',
          code == 302 and on_last_page(loc, pages, '/admin/modlog'), (code, loc, pages))
    _, _, last_html = get(op, loc)
    check('modlog last page renders rows', 'recent-row' in last_html)
    check('modlog uses the shared pager markup', '<div class="pagination">Pages:' in last_html)
    check('modlog pager links ?page=N', '?page=' in last_html)
    check('modlog pager no longer links modpage', 'modpage=' not in last_html)
    code, _, old_html = get(op, '/admin/modlog?modpage=3')
    check('old ?modpage=3 renders page one with 200, no error',
          code == 200 and '<b>1</b>' in old_html and 'modpage=' not in old_html,
          (code, '<b>1</b>' in old_html, 'modpage=' in old_html))
finally:
    db_sql("DELETE FROM modlog WHERE action='%s'" % MARK)

bans_total = int(db_sql("SELECT COUNT(*) FROM bans") or 0)
bans_pages = max(1, (bans_total + 49) // 50)
code, loc = redirect_target(noredir, '/admin/bans?page=999')
check('admin ban list out-of-range page redirects 302 to the last page',
      code == 302 and on_last_page(loc, bans_pages, '/admin/bans'), (code, loc, bans_pages))
_, _, bans_html = get(op, loc)
check('admin ban list last page still lists bans', 'recent-row' in bans_html or 'No bans on record.' in bans_html)

# --- AdminCP Users list pages past 50 accounts (issue #107) ---------------
users_total = int(db_sql("SELECT COUNT(*) FROM users") or 0)
users_pages = max(1, (users_total + 49) // 50)
code, loc = redirect_target(noredir, '/admin/users?page=999')
check('admin users out-of-range page redirects 302 to the last page',
      code == 302 and on_last_page(loc, users_pages, '/admin/users'), (code, loc, users_pages))
PAGER_PREFIX = 'zz107u'
try:
    db_sql("INSERT INTO users (username, email, password_hash, user_group, created_at) "
           "SELECT CONCAT('%s', n), CONCAT('%s', n, '@example.invalid'), 'x', 'member', NOW() "
           "FROM (SELECT a.N + b.N * 10 AS n FROM "
           "(SELECT 0 N UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) a, "
           "(SELECT 0 N UNION SELECT 1 UNION SELECT 2 UNION SELECT 3 UNION SELECT 4 UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8 UNION SELECT 9) b) t"
           % (PAGER_PREFIX, PAGER_PREFIX))
    total = int(db_sql("SELECT COUNT(*) FROM users") or 0)
    last = (total + 49) // 50
    _, _, p1 = get(op, '/admin/users')
    _, _, plast = get(op, '/admin/users?page=%d' % last)
    check('admin users page 1 shows a pager when over 50 accounts', 'page=2' in p1, total)
    newest = db_sql("SELECT username FROM users ORDER BY id DESC LIMIT 1")
    check('admin users last page reaches the newest account', newest in plast, newest)
    check('admin users page 1 is capped at 50 rows', p1.count('class="recent-row"') == 50,
          p1.count('class="recent-row"'))
finally:
    db_sql("DELETE FROM users WHERE username LIKE '%s%%'" % PAGER_PREFIX)

dan_id = db_sql("SELECT id FROM users WHERE username='dialup_dan' LIMIT 1")
db_sql("INSERT INTO mfa_credentials (user_id, factor_type, secret_ciphertext, created_at)"
       " VALUES (%s, 'totp', 'zz116probe', NOW())" % dan_id)
try:
    enrolled = int(db_sql("SELECT COUNT(DISTINCT user_id) FROM mfa_credentials") or 0)
    mfa_pages = (enrolled + 99) // 100
    code, loc = redirect_target(noredir, '/admin/security?filter=enrolled&page=999')
    check('filtered mfa out-of-range page redirects 302', code == 302, (code, loc))
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
    check('mfa redirect keeps the enrollment filter', query.get('filter') == ['enrolled'], loc)
    check('mfa redirect lands on that filter last page',
          on_last_page(loc, mfa_pages, '/admin/security'), (loc, mfa_pages))
    _, _, land = get(op, loc)
    check('mfa landing keeps the filter tab active',
          re.search(r'data-filter="enrolled"[^>]*class="on"', land) is not None)
    expected_ids = db_sql("SELECT DISTINCT user_id FROM mfa_credentials ORDER BY user_id"
                          " LIMIT 100 OFFSET %d" % ((mfa_pages - 1) * 100)).splitlines()
    rows = re.findall(r'<tr data-user="(\d+)"([^>]*)>', land)
    actual_ids = [user_id for user_id, _ in rows]
    check('mfa filtered landing shows the last page of enrolled users',
          actual_ids == expected_ids, (actual_ids, expected_ids))
    check('mfa filtered landing marks every row enrolled',
          bool(rows) and all(' data-enrolled="yes"' in attrs for _, attrs in rows))
finally:
    db_sql("DELETE FROM mfa_credentials WHERE secret_ciphertext='zz116probe'")
check('settings controller uses the core Settings registry',
      only_in('Settings::forPage', 'Admin\\SettingsAdminController')
      and 'Settings::coerce' in settings)
# Look for a literal theme key bound to a prepared settings insert/upsert.
# Reads and coercion can mention the key without writing it.
def has_theme_upsert(src):
    statements = re.findall(
        r"""(\$\w+)\s*=\s*[^;]*?->\s*prepare\s*\(\s*['"]\s*INSERT\s+INTO\s+(?:settings|`settings`)(?=\s|\()""",
        src, re.IGNORECASE)
    return any(re.search(
        rf"""(?<!\w){re.escape(stmt)}\s*->\s*execute\s*\(\s*\[\s*(['"])theme_overrides\1\s*,""",
        src) for stmt in set(statements))


controller_sources = {}
for dirpath, _, names in os.walk(os.path.join(ROOT, 'controllers')):
    for name in sorted(names):
        if name.endswith('.php'):
            path = os.path.join(dirpath, name)
            controller_sources[os.path.relpath(path, ROOT)] = open(path).read()
theme_owners = sorted(p for p, src in controller_sources.items() if has_theme_upsert(src))
check('theme override upsert pattern appears only in the theme controller',
      theme_owners == [os.path.join('controllers', 'Admin', 'ThemeAdminController.php')],
      theme_owners)
finish()
