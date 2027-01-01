"""Installer re-run guard (issue #13 / H2).

Two scenarios:
1. An installed board with config.php + users and NO storage/installed.lock
   must refuse the wizard, send the security headers, and ignore a direct
   owner-step POST. (The repo's real lock is moved aside for this and restored.)
2. An isolated fresh board on :8098: an empty schema resumes the wizard, a
   direct owner POST is rejected out of order, and a schema with content but
   zero users still counts as installed.
3. A full wizard run on another clean database must reach the success page and
   seed the welcome category/forum/topic, owned by the new admin (a clean
   install used to die there on a class install.php never required).
"""
import http.cookiejar
import json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _webtest import input_attrs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = os.path.join(ROOT, 'storage', 'installed.lock')
CFG = os.path.join(ROOT, 'storage', 'test-install-config.php')
INSTALL = os.path.join(ROOT, 'public', 'install.php')
INSTALL_BAK = os.path.join(ROOT, 'storage', 'install.check-bak.php')
DB = os.environ.get('RETROBB_INSTALL_DB', 'retrobb_install_check')
WDB = DB + '_wizard'
NAME = os.environ.get('RETROBB_INSTALL_NAME', 'retrobb-install-check')
PORT = int(os.environ.get('RETROBB_INSTALL_PORT', '8098'))
BASE = os.environ.get('RETROBB_TEST_BASE', 'http://localhost:8081')
FRESH = 'http://localhost:%d' % PORT

def sh(*args):
    return subprocess.run(args, capture_output=True, text=True)

def server_sql(q):
    sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-e', q)

def new_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

def req(op, base, path, fields=None, method=None):
    data = urllib.parse.urlencode(fields).encode() if fields is not None else None
    r = urllib.request.Request(base + path, data=data, method=method)
    try:
        resp = op.open(r)
        return resp.status, resp.read().decode(), resp.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers

class NoRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        return None

def status(op, base, path):
    try:
        r = op.open(base + path)
        return r.code, r.headers.get('Location')
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Location')

def write_cfg(db):
    with open(CFG, 'w', encoding='utf-8') as fh:
        fh.write("<?php\ndeclare(strict_types=1);\nreturn [\n"
                 "    'mysql_host' => 'retrobb-mysql',\n    'mysql_port' => 3306,\n"
                 "    'mysql_db' => '%s',\n    'mysql_user' => 'retrobb',\n"
                 "    'mysql_pass' => 'retrobb',\n];\n" % db)

def start_fresh():
    """Start the throwaway board on :$PORT against the config written now."""
    sh('docker', 'rm', '-f', NAME)
    sh('docker', 'run', '-d', '--rm', '--name', NAME, '-p', '%d:8000' % PORT,
       '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php', '-w', '/app',
       '--network', 'retrobb-net', 'retrobb-php',
       'php', '-S', '0.0.0.0:8000', '-t', 'public', 'public/router.php')
    for _ in range(30):
        try:
            urllib.request.urlopen(FRESH + '/install.php', timeout=2).read()
            break
        except Exception:
            time.sleep(0.3)

moved_lock = None
lock_at_start = False
try:
    # The wizard deletes install.php on success. Back it up before anything
    # can run a wizard, so a crash part-way through still restores the file
    # instead of poisoning the next suite (upgradetest expects it present).
    if os.path.isfile(INSTALL):
        shutil.copy2(INSTALL, INSTALL_BAK)
    # Recover a lock left behind by a killed previous run before moving it.
    bak = LOCK + '.installcheck-bak'
    if not os.path.isfile(LOCK) and os.path.isfile(bak):
        os.replace(bak, LOCK)
    lock_at_start = os.path.isfile(LOCK)

    # --- 1. installed board, no lock --------------------------------------
    if os.path.isfile(LOCK):
        moved_lock = LOCK + '.installcheck-bak'
        os.replace(LOCK, moved_lock)
    check('test board has no install lock', not os.path.isfile(LOCK))

    op = new_opener()
    code, body, hdrs = req(op, BASE, '/install.php')
    check('installed board refuses the wizard (config + users)',
          'Already installed' in body and 'Before we begin' not in body, body[:100])
    check('installer sends X-Frame-Options', hdrs.get('X-Frame-Options') == 'SAMEORIGIN')
    check('installer sends nosniff', hdrs.get('X-Content-Type-Options') == 'nosniff')
    check('installer hides X-Powered-By', hdrs.get('X-Powered-By') is None)
    code, body, _ = req(op, BASE, '/install.php', {
        'form_step': 'owner', 'admin_user': 'evil', 'admin_email': 'evil@example.test',
        'password': 'password123', 'password2': 'password123',
    }, method='POST')
    check('direct owner POST is refused on an installed board',
          'Already installed' in body and 'Welcome aboard' not in body, body[:100])
    op_nr = urllib.request.build_opener(NoRedir, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    code, loc = status(op_nr, BASE, '/install.php?force=1')
    check('force requires a super session (redirects home)',
          code == 302 and (loc or '') == '/', '%s -> %s' % (code, loc))

    # --- 2. isolated fresh board ------------------------------------------
    server_sql("DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
               "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
               % (DB, DB, DB))
    write_cfg(DB)
    start_fresh()

    op2 = new_opener()
    code, body, _ = req(op2, FRESH, '/install.php')
    check('empty schema resumes the wizard', 'Before we begin' in body, body[:100])
    code, body, _ = req(op2, FRESH, '/install.php?step=done')
    check('bare ?step=done does not show success',
          'Welcome aboard' not in body and 'Before we begin' in body, body[:100])
    code, body, _ = req(op2, FRESH, '/install.php?step=database')
    m = re.search(r'name="csrf" value="([^"]+)"', body)
    check('database step renders a csrf token', bool(m))
    if m:
        secret = 'WrongDbPass-' + str(os.getpid())
        code, body, _ = req(op2, FRESH, '/install.php', {
            'form_step': 'database', 'csrf': m.group(1),
            'mysql_host': 'retrobb-mysql', 'mysql_port': '3306', 'mysql_db': DB,
            'mysql_user': 'retrobb', 'mysql_pass': secret,
        }, method='POST')
        check('failed database step stays on the database step',
              'Could not connect to MySQL' in body and 'Host' in body, body[:160])
        check('failed database step does not echo the password',
              secret not in body
              and (input_attrs(body, 'mysql_pass') or {}).get('value', '') in (None, ''),
              'field value: %r' % ((input_attrs(body, 'mysql_pass') or {}).get('value'),))
    if m:
        code, body, _ = req(op2, FRESH, '/install.php', {
            'form_step': 'owner', 'csrf': m.group(1), 'admin_user': 'evil',
            'admin_email': 'evil@example.test', 'password': 'password123', 'password2': 'password123',
        }, method='POST')
        check('owner step rejected out of order',
              'Complete the earlier installation steps first' in body, body[:160])

    # migrate but leave users empty, then add content: still installed
    sh('docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php',
       '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php', 'bin/migrate.php')

    # --- settings registry parity (issue #44) ------------------------------
    # Golden snapshot of the rows a fresh board has always produced; the
    # registry is only correct if it seeds exactly this.
    EXPECTED = {
        'avatar_max_height': '200', 'avatar_max_kb': '100', 'avatar_max_width': '200',
        'board_name': 'RetroBB', 'board_tagline': 'the old-school forum, reborn',
        'board_url': '', 'board_closed': '0',
        'board_closed_message': 'The board is closed for maintenance. Please check back soon.',
        'captcha_provider': 'honeypot', 'captcha_secret': '',
        'captcha_sitekey': '', 'default_skin': 'classic', 'default_theme': 'auto',
        'delete_window_mins': '30', 'edit_window_mins': '30',
        'feature_alerts': '1', 'feature_avatars_link': '1', 'feature_avatars_upload': '1',
        'feature_mentions': '1', 'feature_pms': '1', 'feature_reactions': '1',
        'flood_seconds': '30', 'mail_from': '', 'mfa_policy': 'off', 'posts_per_page': '15',
        'plugins_backfill_done': '1', 'plugin_catalogs': '', 'homepage_url': '',
        'skin_label_classic': '', 'skin_label_midnight': '', 'skin_label_silver': '',
        'skin_selector': '1', 'theme_auto': '1', 'theme_dark': '1', 'theme_light': '1',
        'theme_overrides': '', 'board_logo': '',
        'topics_per_page': '25',
    }
    raw = sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-N', '-B', DB,
             '-e', "SELECT `key`, `value` FROM settings").stdout
    rows = dict(line.split('\t', 1) for line in raw.splitlines() if '\t' in line)
    # schema_level is the migrator's own marker (newest migration applied), not
    # a seeded setting; its value moves with every release, so check it apart.
    newest = sorted(f for f in os.listdir(os.path.join(ROOT, 'migrations')) if f.endswith('.sql'))[-1]
    check('migrator records the newest migration as schema_level', rows.pop('schema_level', None) == newest)
    check('fresh migrate seeds exactly the golden settings', rows == EXPECTED,
          str(sorted(set(rows.items()) ^ set(EXPECTED.items()))))

    def php(code):
        r = sh('docker', 'run', '--rm', '-v', ROOT + ':/app', '-v', CFG + ':/app/config.php',
               '-w', '/app', '--network', 'retrobb-net', 'retrobb-php', 'php', '-r', code)
        return r.stdout.strip()

    # --- table engine (hosts that default to MyISAM) ---------------------
    # MyISAM silently ignores FOREIGN KEY and has no transactions, so every
    # table the installer builds must be InnoDB. core/Db.php pins the session
    # engine because some hosts default to MyISAM, which is how a fresh
    # install used to die on the first migration with a foreign key.
    raw = sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-N', '-B', DB,
             '-e', 'SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES'
                   ' WHERE TABLE_SCHEMA = DATABASE()').stdout
    engines = dict(ln.split('\t') for ln in raw.splitlines() if '\t' in ln)
    bad = sorted(t for t, e in engines.items() if (e or '').lower() != 'innodb')
    check('installer creates only InnoDB tables', bool(engines) and not bad,
          'not InnoDB: %s' % bad)
    check('app connection defaults new tables to InnoDB',
          php('require "core/Db.php"; echo \\RetroBB\\Core\\Db::pdo()'
              '->query("SELECT @@SESSION.default_storage_engine")->fetchColumn();') == 'InnoDB')
    probe = php('require "core/Db.php"; $p = \\RetroBB\\Core\\Db::pdo();'
                ' $p->exec("DROP TABLE IF EXISTS engine_probe");'
                ' $p->exec("CREATE TABLE engine_probe (id INT PRIMARY KEY)");'
                " echo $p->query(\"SELECT ENGINE FROM information_schema.TABLES"
                " WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='engine_probe'\")->fetchColumn();"
                ' $p->exec("DROP TABLE engine_probe");')
    check('a table created through the app factory is InnoDB', probe == 'InnoDB', probe)

    reg = php('require "core/Settings.php"; echo json_encode(\RetroBB\Core\Settings::defaults());')
    check('registry defaults are the fresh-board rows', reg and json.loads(reg) == EXPECTED, reg[:200])
    check('registry coerce clamps a per-page limit',
          php('require "core/Settings.php"; echo \RetroBB\Core\Settings::coerce("posts_per_page", "999");') == '50')
    check('registry coerce falls back for a non-numeric limit',
          php('require "core/Settings.php"; echo \RetroBB\Core\Settings::coerce("posts_per_page", "abc");') == '15')
    check('registry coerce rejects an unknown captcha provider',
          php('require "core/Settings.php"; var_export(\RetroBB\Core\Settings::coerce("captcha_provider", "bogus"));') == 'NULL')
    check('registry coerce truncates a long tagline',
          php('require "core/Settings.php"; echo strlen(\RetroBB\Core\Settings::coerce("board_tagline", str_repeat("x", 250)));') == '200')
    check('registry maps feature aliases to keys',
          php('require "core/Settings.php"; echo implode(",", [\RetroBB\Core\Settings::featureKey("alerts"), \RetroBB\Core\Settings::featureKey("skin_selector"), \RetroBB\Core\Settings::featureKey("brand_new")]);')
          == 'feature_alerts,skin_selector,feature_brand_new')

    # --- 2b. a wizard failure is readable where it happens ----------------
    # Break a file the owner step loads late; the page must name file:line,
    # the log must gain exactly one matching line, and neither may leak the
    # exception's SQL text or an absolute path.
    USER = os.path.join(ROOT, 'models', 'User.php')
    FAIL_LOG = os.path.join(ROOT, 'storage', 'install-error.log')
    log_before = None
    if os.path.isfile(FAIL_LOG):
        with open(FAIL_LOG, encoding='utf-8') as fh:
            log_before = fh.read()
    with open(USER, 'rb') as fh:
        user_src = fh.read()
    fail_re = re.compile(r'User\.php:(\d+)')
    tok_re = re.compile(r'name="csrf" value="([^"]+)"')
    op4 = new_opener()
    try:
        def wizard_post(fields):
            return req(op4, FRESH, '/install.php', fields, method='POST')[1]

        code, page, _ = req(op4, FRESH, '/install.php?step=database')
        page = wizard_post({'form_step': 'database', 'csrf': tok_re.search(page).group(1),
                            'mysql_host': 'retrobb-mysql', 'mysql_port': '3306',
                            'mysql_db': DB, 'mysql_user': 'retrobb',
                            'mysql_pass': 'retrobb'})
        page = wizard_post({'form_step': 'board', 'csrf': tok_re.search(page).group(1),
                            'board_name': 'Error Board', 'board_tagline': 't',
                            'board_url': '', 'default_skin': 'classic',
                            'default_theme': 'auto', 'theme_auto': '1'})
        page = wizard_post({'form_step': 'features', 'csrf': tok_re.search(page).group(1),
                            'feature_alerts': '1', 'feature_mentions': '1',
                            'feature_reactions': '1', 'feature_pms': '1'})
        owner_tok = tok_re.search(page).group(1)
        with open(USER, 'w', encoding='utf-8') as fh:
            fh.write("<?php\ndeclare(strict_types=1);\n"
                     "throw new RuntimeException('SELECT password FROM users -- induced failure');\n")
        code, body, _ = req(op4, FRESH, '/install.php', {
            'form_step': 'owner', 'csrf': owner_tok, 'admin_user': 'error_owner',
            'admin_email': 'error_owner@example.test',
            'admin_pass': 'password123', 'admin_pass2': 'password123',
        }, method='POST')
        page_where = fail_re.search(body)
        check('a wizard failure shows the failing file:line',
              page_where is not None, body[:300])
        check('the failure page does not leak the exception SQL text',
              'SELECT password FROM users' not in body)
        check('the failure page does not leak an absolute path', ROOT not in body)
        with open(FAIL_LOG, encoding='utf-8') as fh:
            log_lines = fh.read().splitlines()
        before_lines = log_before.splitlines() if log_before else []
        check('the failure log gained exactly one line',
              len(log_lines) == len(before_lines) + 1, log_lines[-3:])
        last = log_lines[-1] if log_lines else ''
        log_where = fail_re.search(last)
        check('the log line names the same file and line as the page',
              page_where is not None and log_where is not None
              and page_where.group(1) == log_where.group(1), last)
        check('the log line carries the exception class', 'RuntimeException' in last, last)
    finally:
        with open(USER, 'wb') as fh:
            fh.write(user_src)
        if log_before is None:
            if os.path.isfile(FAIL_LOG):
                os.remove(FAIL_LOG)
        else:
            with open(FAIL_LOG, 'w', encoding='utf-8') as fh:
                fh.write(log_before)

    sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-N', '-B', DB,
       '-e', "INSERT INTO categories (title, sort) VALUES ('Existing',0)")
    code, body, _ = req(new_opener(), FRESH, '/install.php')
    check('content with zero users still counts as installed',
          'Already installed' in body and 'Before we begin' not in body, body[:100])

    # --- 3. full wizard install on a clean database -----------------------
    # A clean board used to install every table and the owner, then die with
    # the generic "Installation error" page while seeding the welcome thread:
    # install.php never required core/PostBody.php, which Topic::create needs.
    # The success path deletes install.php; the early backup restores it.
    server_sql("DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s` CHARACTER SET utf8mb4 "
               "COLLATE utf8mb4_unicode_ci; GRANT ALL ON `%s`.* TO 'retrobb'@'%%'; FLUSH PRIVILEGES;"
               % (WDB, WDB, WDB))
    write_cfg(WDB)
    start_fresh()
    op3 = new_opener()
    csrf_re = re.compile(r'name="csrf" value="([^"]+)"')
    code, body, _ = req(op3, FRESH, '/install.php?step=database')
    m = csrf_re.search(body)
    check('wizard: database step renders a csrf token', bool(m), body[:100])
    if m:
        code, body, _ = req(op3, FRESH, '/install.php', {
            'form_step': 'database', 'csrf': m.group(1),
            'mysql_host': 'retrobb-mysql', 'mysql_port': '3306', 'mysql_db': WDB,
            'mysql_user': 'retrobb', 'mysql_pass': 'retrobb',
        }, method='POST')
        check('wizard: database step accepted', 'Board &amp; appearance' in body, body[:160])
    # Board URL is prefilled from a plain hostname only, as form state: a
    # submitted value (including empty) wins and nothing is stored yet.
    try:
        r = op3.open(urllib.request.Request(FRESH + '/install.php?step=board',
                                           headers={'Host': 'wizard.example.test'}))
        page = r.read().decode()
    except urllib.error.HTTPError as e:
        page = e.read().decode()
    check('wizard: board step prefills the detected origin over https',
          'value="https://wizard.example.test/"' in page, page[:160])
    code, page, _ = req(op3, FRESH, '/install.php?step=board')
    # --- skin previews (issue #130): three cards, light + dark halves, shipped values
    cards = re.findall(r'<div class="theme-preview"', page)
    check('wizard: board step shows six previews (three skins, light and dark)', len(cards) == 6, str(len(cards)))
    for hexv in ('#dfe6f0', '#141b2c', '#dbe8d6', '#000000', '#c4c8cf', '#101216'):
        check('wizard: board step carries the shipped %s' % hexv, '--bg:' + hexv in page)
    check('wizard: skin copy is honest (blue bars/light body, navy bars/white body, grey bars/light body)',
          'blue bars' in page and 'light body' in page and 'navy bars' in page and 'white body' in page
          and 'grey bars' in page)
    check('wizard: the old hand-drawn swatches and midnight copy are gone',
          'dark chrome' not in page and 'swatches' not in page and 'linear-gradient(180deg,#3a3f4d' not in page
          and 'blue title bars' not in page and 'grey chrome' not in page)
    prev_html = ''.join(re.findall(r'<div class="theme-preview".*?</div>\s*</div>\s*</div>', page, re.S))
    check('wizard: previews contain no emoji',
          prev_html != '' and not re.search('[\u2600-\u27bf\U0001f000-\U0001faff\ufe0f]', prev_html))
    m = re.search(r'name="board_url" value="([^"]*)"', page)
    check('wizard: board step leaves Board URL empty for an IP/localhost host',
          m is not None and m.group(1) == '', m.group(1) if m else page[:160])
    m = csrf_re.search(body)
    if m:
        code, body, _ = req(op3, FRESH, '/install.php', {
            'form_step': 'board', 'csrf': m.group(1), 'board_name': 'Wizard Board',
            'board_tagline': 't', 'board_url': '', 'default_skin': 'classic',
            'default_theme': 'auto', 'theme_auto': '1',
        }, method='POST')
        check('wizard: board step accepted', 'value="features"' in body, body[:160])
    m = csrf_re.search(body)
    if m:
        code, body, _ = req(op3, FRESH, '/install.php', {
            'form_step': 'features', 'csrf': m.group(1), 'feature_alerts': '1',
            'feature_mentions': '1', 'feature_reactions': '1', 'feature_pms': '1',
        }, method='POST')
        check('wizard: features step accepted', 'value="owner"' in body, body[:160])
    m = csrf_re.search(body)
    if m:
        code, body, _ = req(op3, FRESH, '/install.php', {
            'form_step': 'owner', 'csrf': m.group(1), 'admin_user': 'wizard_owner',
            'admin_email': 'wizard_owner@example.test',
            'admin_pass': 'password123', 'admin_pass2': 'password123',
        }, method='POST')
    check('wizard: a clean install completes without the error page',
          'Welcome aboard' in body and 'Installation error' not in body, body[:160])
    check('wizard: the success page flags an empty Board URL',
          'Board URL is empty' in body, body[:160])

    def wizard_sql(q):
        return sh('docker', 'exec', 'retrobb-mysql', 'mysql', '-uroot', '-proot', '-N', '-B',
                  WDB, '-e', q).stdout.strip()

    check('wizard: a clean install seeds one welcome topic',
          wizard_sql('SELECT COUNT(*) FROM topics') == '1',
          wizard_sql('SELECT COUNT(*) FROM topics'))
    check('wizard: the welcome forum counts that topic',
          wizard_sql("SELECT topics_count FROM forums WHERE name='General'") == '1',
          wizard_sql("SELECT topics_count FROM forums WHERE name='General'"))
    check('wizard: the welcome topic belongs to the new owner',
          wizard_sql("SELECT COUNT(*) FROM topics t JOIN users u ON u.id=t.user_id"
                     " WHERE u.username='wizard_owner' AND u.user_group='admin'") == '1',
          wizard_sql('SELECT user_id FROM topics'))
    check('wizard: an empty Board URL is stored as empty',
          wizard_sql("SELECT `value` FROM settings WHERE `key`='board_url'") == '',
          wizard_sql("SELECT `value` FROM settings WHERE `key`='board_url'"))
finally:
    sh('docker', 'rm', '-f', NAME)
    server_sql("DROP DATABASE IF EXISTS `%s`;" % DB)
    server_sql("DROP DATABASE IF EXISTS `%s`;" % WDB)
    if os.path.isfile(CFG):
        os.remove(CFG)
    # The wizard deletes install.php and writes the lock it expects; undo both
    # so the suite leaves the checkout exactly as it found it.
    if not os.path.isfile(INSTALL):
        for leftover in (INSTALL_BAK, os.path.join(ROOT, 'storage', 'install.disabled.php.bak')):
            if os.path.isfile(leftover):
                os.replace(leftover, INSTALL)
                break
    if os.path.isfile(INSTALL_BAK):
        os.remove(INSTALL_BAK)
    if not lock_at_start and not moved_lock and os.path.isfile(LOCK):
        os.remove(LOCK)
    if moved_lock and os.path.isfile(moved_lock):
        os.replace(moved_lock, LOCK)

finish()
