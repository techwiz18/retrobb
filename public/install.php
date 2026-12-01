<?php
declare(strict_types=1);
// RetroBB web installer wizard: requirements -> database -> board ->
// features -> owner -> done. One concern per screen; values travel in the
// session until the final step writes config.php and migrates.
$root = dirname(__DIR__);
require_once $root . '/core/Db.php';
require_once $root . '/core/helpers.php';
require_once $root . '/core/Auth.php';
require_once $root . '/core/Csrf.php';
require_once $root . '/core/Slug.php';
require_once $root . '/core/Hooks.php';
require_once $root . '/core/Auth.php';
require_once $root . '/core/BBCode.php';
require_once $root . '/core/PostBody.php';
require_once $root . '/core/Mentions.php';
require_once $root . '/models/Board.php';
require_once $root . '/models/Topic.php';
require_once $root . '/models/Post.php';
require_once $root . '/models/Notification.php';

use RetroBB\Core\Db;
use RetroBB\Core\Slug;

/**
 * Append one structured line about an installer failure to
 * storage/install-error.log, so a host with no reachable PHP error log still
 * has a trail. Returns "file:line" (basename only) for the error page.
 * Best-effort: a log that cannot be written must never become a second fatal.
 */
function installer_record_failure(string $root, Throwable $e): string
{
    $where = basename($e->getFile()) . ':' . $e->getLine();
    try {
        if (!is_dir($root . '/storage')) {
            @mkdir($root . '/storage', 0775, true);
        }
        $line = date('c') . ' ' . $e::class . ': '
            . str_replace(["\r", "\n"], ' ', $e->getMessage())
            . ' at ' . $e->getFile() . ':' . $e->getLine() . "\n";
        @file_put_contents($root . '/storage/install-error.log', $line, FILE_APPEND | LOCK_EX);
    } catch (Throwable) {
    }
    return $where;
}

// Same hardening as the front controller: never print fatals or paths, and
// send baseline security headers (this file does not go through index.php).
@ini_set('display_errors', '0');
set_exception_handler(function (Throwable $e) use ($root): void {
    error_log('RetroBB installer fatal: ' . $e->getMessage() . ' in ' . $e->getFile() . ':' . $e->getLine());
    $where = installer_record_failure($root, $e);
    if (!headers_sent()) {
        http_response_code(500);
    }
    echo '<!doctype html><meta charset="utf-8"><h1>Installation error</h1>'
        . '<p>The installer stopped at <code>' . e($where) . '</code>.'
        . ' The full line (class, message, path) is in <code>storage/install-error.log</code>.</p>';
    exit;
});
header('X-Frame-Options: SAMEORIGIN');
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: same-origin');
header_remove('X-Powered-By');

\RetroBB\Core\Auth::startSession();

$lock = $root . '/storage/installed.lock';
$force = !empty($_GET['force']);

/**
 * A board is installed if the install lock exists, or config.php is present
 * AND the database already has users. A config.php with no users table/rows is
 * an interrupted first install, which may resume. Any other DB failure (down,
 * bad credentials) counts as installed — fail closed rather than re-run.
 */
function installer_installed(string $root): bool
{
    if (is_file($root . '/storage/installed.lock')) {
        return true;
    }
    if (!is_file($root . '/config.php')) {
        return false;
    }
    try {
        $pdo = Db::pdo();
    } catch (\Throwable) {
        return true; // config present but DB unreachable: fail closed
    }
    // Any content means this is (or was) a real board: never re-open the
    // wizard just because the users table is empty or was dropped.
    foreach (['users', 'categories', 'forums', 'topics', 'posts'] as $table) {
        try {
            if ((int) $pdo->query("SELECT COUNT(*) FROM `$table`")->fetchColumn() > 0) {
                return true;
            }
        } catch (\Throwable $t) {
            $m = $t->getMessage();
            if (!str_contains($m, "doesn't exist") && !str_contains($m, 'Base table or view not found')) {
                return true; // permission/timeout/connection error: fail closed
            }
            // table missing — keep checking the rest
        }
    }
    return false; // config + empty schema: resume an interrupted install
}

$installedNow = installer_installed($root);
$installed = $installedNow && !$force;
// Re-installing over a live board (?force=1) requires a super-admin session.
// Anything else bounces to the index with no explanation: the existence of
// a privileged path is itself need-to-know. Locked out? Delete install.php
// + storage/installed.lock via your hosting panel instead.
if ($installedNow && $force) {
    $forceUser = \RetroBB\Core\Auth::user();
    // Re-read the row: a stale session (demoted/banned since login) must
    // not pass on cached credentials. Pre-tier schemas keep legacy behavior.
    $freshForce = null;
    if ($forceUser !== null) {
        try {
            require_once $root . '/models/User.php';
            $freshForce = \RetroBB\Models\User::find((int) $forceUser['id']);
        } catch (\Throwable) {
            $freshForce = null;
        }
    }
    $forceOk = $freshForce !== null && ($freshForce['user_group'] ?? '') === 'admin'
        && (!array_key_exists('is_super', $freshForce) || (int) $freshForce['is_super'] === 1);
    if (!$forceOk) {
        redirect('/');
    }
}

// Step-up auth for reinstalls: even a super-admin session must re-prove
// itself with password + an emailed code before the wizard runs. (A future
// TOTP step slots in beside the emailed code here.)
$needVerify = $installedNow && $force;
$verifiedAt = (int) ($_SESSION['rb_reinstall_ok'] ?? 0);
if ($needVerify && $verifiedAt <= time() - 900) {
    require_once $root . '/models/User.php';
    require_once $root . '/core/Passwords.php';
    require_once $root . '/core/Mail.php';
    $me = \RetroBB\Core\Auth::user();
    $vErrors = [];
    $vSent = false;
    if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST') {
        if (!\RetroBB\Core\Csrf::verify($_POST['csrf'] ?? null)) {
            $vErrors[] = 'Session expired — try again.';
        } else {
            $fresh = \RetroBB\Models\User::find((int) $me['id']);
            $vForm = (string) ($_POST['vform'] ?? '');
            if ($vForm === 'send') {
                $last = (int) ($_SESSION['rb_reinstall_sent'] ?? 0);
                if (time() - $last < 60) {
                    $vErrors[] = 'A code was just sent — wait a minute before asking again.';
                } elseif (empty($fresh['email'])) {
                    $vErrors[] = 'Your account has no email address on file.';
                } else {
                    $code = (string) random_int(100000, 999999);
                    $_SESSION['rb_reinstall_code'] = ['hash' => hash('sha256', $code), 'exp' => time() + 600, 'tries' => 0];
                    $_SESSION['rb_reinstall_sent'] = time();
                    try {
                        \RetroBB\Core\Mail::send(
                            $fresh['email'],
                            'Reinstall confirmation for ' . board_name(),
                            "Someone asked to re-run the installer on '" . board_name() . "'.\n\n"
                            . 'Your confirmation code is: ' . $code . "\n\n"
                            . "It expires in 10 minutes. If it wasn't you, change your password at once."
                        );
                    } catch (\Throwable) {
                        $vErrors[] = 'Could not send mail — check the board mail settings.';
                    }
                    if (!$vErrors) {
                        $vSent = true;
                    }
                }
            } elseif ($vForm === 'confirm') {
                $st = $_SESSION['rb_reinstall_code'] ?? null;
                $pwOk = $fresh && \RetroBB\Core\Passwords::verify((string) ($_POST['password'] ?? ''), $fresh);
                $codeOk = is_array($st) && (int) ($st['exp'] ?? 0) >= time() && (int) ($st['tries'] ?? 99) < 5
                    && hash_equals((string) ($st['hash'] ?? ''), hash('sha256', (string) ($_POST['code'] ?? '')));
                if (!$pwOk) {
                    $vErrors[] = 'Password does not match.';
                } elseif (!$codeOk) {
                    if (is_array($st)) {
                        $st['tries'] = (int) ($st['tries'] ?? 99) + 1;
                        $_SESSION['rb_reinstall_code'] = $st;
                    }
                    $vErrors[] = 'That code is wrong or expired — send a fresh one.';
                } else {
                    unset($_SESSION['rb_reinstall_code']);
                    $_SESSION['rb_reinstall_ok'] = time();
                    redirect('install.php?step=database&force=1');
                }
            }
        }
    }
    $csrf = \RetroBB\Core\Csrf::field();
    echo '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        . '<title>Confirm reinstall — RetroBB</title></head><body style="font:14px Verdana,sans-serif;max-width:560px;margin:40px auto;padding:0 16px">'
        . '<h1>Confirm reinstall</h1>'
        . '<p>Re-running the installer can overwrite this board. Prove it is you: get an emailed code, then enter it with your password.</p>';
    foreach ($vErrors as $ve) {
        echo '<p style="color:#a00">' . e($ve) . '</p>';
    }
    if ($vSent) {
        echo '<p style="color:#060">Code sent — check your inbox.</p>';
    }
    echo '<form method="post" action="install.php?force=1">' . $csrf
        . '<input type="hidden" name="vform" value="send">'
        . '<button type="submit">Email me a code</button></form><br>'
        . '<form method="post" action="install.php?force=1">' . $csrf
        . '<input type="hidden" name="vform" value="confirm">'
        . '<label>Password<br><input type="password" name="password" autocomplete="current-password"></label><br><br>'
        . '<label>Email code (6 digits)<br><input name="code" inputmode="numeric" maxlength="6" style="width:120px"></label><br><br>'
        . '<button type="submit">Confirm and continue</button></form>'
        . '</body></html>';
    exit;
}

$steps = ['database', 'board', 'features', 'owner'];
$step = isset($_GET['step']) ? (string) $_GET['step'] : 'welcome';
if (!in_array($step, ['welcome', 'database', 'board', 'features', 'owner', 'done'], true)) {
    $step = 'welcome';
}
$errors = [];
$installDisabled = false;
$lockWarn = false;
$justInstalled = false;
$showConfirm = false;

$defaults = array_merge([
    'mysql_host' => '127.0.0.1', 'mysql_port' => '3306', 'mysql_db' => 'retrobb',
    'mysql_user' => 'retrobb', 'mysql_pass' => '',
    'admin_user' => '', 'admin_email' => '',
], \RetroBB\Core\Settings::defaults()); // board/feature defaults live in the registry
$values = $defaults;
foreach (($GLOBALS['_SESSION']['rb_install'] ?? []) as $k => $v) {
    if (array_key_exists($k, $values)) {
        $values[$k] = $v;
    }
}

function req_row(string $label, bool $ok, string $hint = ''): string
{
    return '<div class="recent-row"><span>' . e($label) . '<br><small class="muted">' . e($hint) . '</small></span>'
        . '<b style="color:' . ($ok ? '#080' : '#a00') . '">' . ($ok ? '✓' : '✗') . '</b></div>';
}

function step_bar(string $current): string
{
    $labels = ['database' => '1. Database', 'board' => '2. Board', 'features' => '3. Features', 'owner' => '4. Owner'];
    $order = array_keys($labels);
    $pos = array_search($current, $order, true);
    $html = '<div class="steps">';
    foreach ($labels as $key => $label) {
        $i = array_search($key, $order, true);
        $cls = ($key === $current || $current === 'done') ? 'step on' : ($pos !== false && $i < $pos ? 'step done' : 'step');
        $html .= '<div class="' . $cls . '">' . e($label) . '</div>';
    }
    return $html . '</div>';
}

/** Step order for the progress guard below. */
$step_order = ['database' => 0, 'board' => 1, 'features' => 2, 'owner' => 3];

/**
 * Furthest step the visitor may see: completed steps stay revisitable (Back
 * buttons), but nothing beyond current progress. Returns a step name.
 */
function furthest_step(): string
{
    $sess = $GLOBALS['_SESSION']['rb_install'] ?? [];
    $order = ['database', 'board', 'features', 'owner'];
    $flags = ['database' => 'db_ok', 'board' => 'board_ok', 'features' => 'features_ok'];
    $allow = 'database';
    foreach ($order as $i => $name) {
        if ($i === 0 || !empty($sess[$flags[$order[$i - 1]]])) {
            $allow = $name;
        } else {
            break;
        }
    }
    return $allow;
}

/** Try the database credentials; returns [ok, error?, pdo?]. */
function try_db(array $values): array
{
    if (!extension_loaded('pdo_mysql')) {
        return [false, 'The MySQL driver (pdo_mysql) is not installed on this server.', null];
    }
    if (!preg_match('/^[A-Za-z0-9_]+$/', $values['mysql_db'])) {
        return [false, 'Database name may only contain letters, numbers and underscores.', null];
    }
    try {
        $mysql = new PDO(
            'mysql:host=' . $values['mysql_host'] . ';port=' . ((int) $values['mysql_port'] ?: 3306) . ';charset=utf8mb4',
            $values['mysql_user'],
            $values['mysql_pass'],
            [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
        );
    } catch (Throwable $t) {
        // Log the detail; do not show connection internals to an unauthenticated
        // visitor (the installer runs before any login).
        error_log('RetroBB installer DB connect failed: ' . $t->getMessage());
        return [false, 'Could not connect to MySQL with those details — check host, port, username and password.', null];
    }
    // InnoDB is mandatory: MyISAM silently ignores FOREIGN KEY and has no
    // transactions. Shared hosts often default to MyISAM, which would fail
    // much later on the first migration that adds a foreign key.
    try {
        $support = strtoupper((string) $mysql->query(
            "SELECT SUPPORT FROM information_schema.ENGINES WHERE ENGINE='InnoDB'"
        )->fetchColumn());
    } catch (Throwable $t) {
        error_log('RetroBB installer InnoDB check failed: ' . $t->getMessage());
        $support = '';
    }
    if (!in_array($support, ['YES', 'DEFAULT'], true)) {
        return [false, 'This database server does not offer InnoDB, which RetroBB requires for foreign keys and transactions. Ask your host to enable InnoDB and set default_storage_engine=InnoDB (MariaDB/MySQL), then try again.', null];
    }
    // Most shared hosts (cPanel etc.) require the database to exist
    // already with the user assigned to it — only try to create it
    // as a convenience, and fall back to just using it.
    try {
        $mysql->exec('CREATE DATABASE IF NOT EXISTS `' . $values['mysql_db'] . '` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci');
    } catch (Throwable $createError) {
        try {
            new PDO(
                'mysql:host=' . $values['mysql_host'] . ';port=' . ((int) $values['mysql_port'] ?: 3306) . ';dbname=' . $values['mysql_db'] . ';charset=utf8mb4',
                $values['mysql_user'],
                $values['mysql_pass'],
                [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]
            );
        } catch (Throwable $t) {
            return [false, 'Could not use database "' . $values['mysql_db'] . '" — create it in your hosting panel (and add your MySQL user to it with all privileges), then try again.', null];
        }
    }
    // Pre-created databases often default to latin1/utf8mb3: normalize when
    // allowed so 4-byte emoji survive. Best-effort — privilege failure is fine.
    try {
        $mysql->exec('ALTER DATABASE `' . $values['mysql_db'] . '` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci');
    } catch (Throwable) {
    }
    return [true, null, $mysql];
}

/**
 * Board URL suggested on the board step: the address this install is being
 * completed at. Only a bare hostname is used — an IP, localhost, a port or
 * anything else is skipped so the field stays empty rather than wrong. Seeds
 * the form value only; nothing is stored until the operator submits.
 */
function installer_board_url_default(): string
{
    $host = strtolower((string) ($_SERVER['HTTP_HOST'] ?? ''));
    if ($host === '' || preg_match('/[^a-z0-9.-]/', $host)
        || filter_var($host, FILTER_VALIDATE_DOMAIN, FILTER_FLAG_HOSTNAME) === false
        || filter_var($host, FILTER_VALIDATE_IP) !== false
        || $host === 'localhost' || str_ends_with($host, '.localhost')
        || !str_contains($host, '.')) {
        return '';
    }
    // https unless the server explicitly says otherwise: a TLS-terminating
    // proxy can hide the scheme, and a wrong http:// canonical is worse than
    // an editable https:// one.
    $scheme = strtolower((string) ($_SERVER['HTTPS'] ?? '')) === 'off' ? 'http' : 'https';
    return \RetroBB\Core\Settings::coerce('board_url', $scheme . '://' . $host . '/') ?? '';
}

$requirements = [
    ['PHP 8.1 or newer', version_compare(PHP_VERSION, '8.1.0', '>='), false, 'running ' . PHP_VERSION],
    ['PDO MySQL driver', extension_loaded('pdo_mysql'), false, 'MySQL 8+ or MariaDB 10.6+ required'],
    ['mbstring', extension_loaded('mbstring'), false, 'for text handling'],
    ['storage/ writable', is_writable($root . '/storage') || (!is_dir($root . '/storage') && is_writable($root)), false, 'holds the install lock'],
    ['config.php writable', !is_file($root . '/config.php') || is_writable($root . '/config.php'), false, 'the installer saves your choices here'],
];
$reqOk = true;
foreach ($requirements as $r) {
    if (!$r[2] && !$r[1]) {
        $reqOk = false;
    }
}

if (($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST' && !$installed) {
    $form = (string) ($_POST['form_step'] ?? '');
    $csrfOk = \RetroBB\Core\Csrf::verify($_POST['csrf'] ?? null);
    if (!$csrfOk) {
        $errors[] = 'Session expired — please try that step again.';
        if (in_array($form, $steps, true)) {
            $step = $form;
        }
    }
    // Enforce step order for POSTs too (the GET guard below is not enough):
    // a form beyond the visitor's session progress is rejected, so the owner
    // step cannot be posted directly.
    if ($csrfOk && in_array($form, $steps, true)) {
        $allow = furthest_step();
        if ($step_order[$form] > $step_order[$allow]) {
            $errors[] = 'Complete the earlier installation steps first.';
            $step = $allow;
            $csrfOk = false;
        }
    }
    if ($form === 'database' && $csrfOk) {
        foreach (['mysql_host', 'mysql_port', 'mysql_db', 'mysql_user', 'mysql_pass'] as $k) {
            if (isset($_POST[$k])) {
                $values[$k] = is_string($_POST[$k]) ? trim($_POST[$k]) : $values[$k];
            }
        }
        [$ok, $err] = try_db($values);
        if (!$ok) {
            $errors[] = $err;
            $step = 'database';
        } else {
            $_SESSION['rb_install'] = array_merge($_SESSION['rb_install'] ?? [], [
                'mysql_host' => $values['mysql_host'], 'mysql_port' => $values['mysql_port'],
                'mysql_db' => $values['mysql_db'], 'mysql_user' => $values['mysql_user'],
                'mysql_pass' => $values['mysql_pass'], 'db_ok' => '1',
            ]);
            redirect('install.php?step=board' . ($force ? '&force=1' : ''));
        }
    } elseif ($form === 'board' && $csrfOk) {
        foreach (['board_name', 'board_tagline', 'board_url', 'default_skin', 'default_theme'] as $k) {
            if (isset($_POST[$k])) {
                $values[$k] = is_string($_POST[$k]) ? trim($_POST[$k]) : $values[$k];
            }
        }
        foreach (['skin_selector', 'theme_light', 'theme_dark', 'theme_auto'] as $k) {
            $values[$k] = isset($_POST[$k]) ? '1' : '';
        }
        $values['default_skin'] = \RetroBB\Core\Settings::coerce('default_skin', $values['default_skin'])
            ?? (string) \RetroBB\Core\Settings::DEFS['default_skin']['default'];
        $values['default_theme'] = \RetroBB\Core\Settings::coerce('default_theme', $values['default_theme'])
            ?? (string) \RetroBB\Core\Settings::DEFS['default_theme']['default'];
        $nameMax = (int) \RetroBB\Core\Settings::DEFS['board_name']['text'];
        $tagMax = (int) \RetroBB\Core\Settings::DEFS['board_tagline']['text'];
        if (mb_strlen($values['board_name']) < 2 || mb_strlen($values['board_name']) > $nameMax) {
            $errors[] = "Board name must be 2–{$nameMax} characters.";
        }
        if (mb_strlen($values['board_tagline']) > $tagMax) {
            $errors[] = "Tagline must be under {$tagMax} characters.";
        }
        if (\RetroBB\Core\Settings::coerce('board_url', $values['board_url']) === null) {
            $errors[] = 'Board URL must start with http:// or https:// (or leave it blank).';
        }
        // At least one theme mode must stay on, and the default must be one of them.
        if ($values['theme_light'] === '' && $values['theme_dark'] === '' && $values['theme_auto'] === '') {
            $values['theme_auto'] = '1';
        }
        $enabled = [];
        foreach (['light', 'dark', 'auto'] as $t) {
            if ($values['theme_' . $t] === '1') {
                $enabled[] = $t;
            }
        }
        if (!in_array($values['default_theme'], $enabled, true)) {
            foreach (['auto', 'light', 'dark'] as $t) {
                if (in_array($t, $enabled, true)) {
                    $values['default_theme'] = $t;
                    break;
                }
            }
        }
        if (!$errors) {
            $_SESSION['rb_install'] = array_merge($_SESSION['rb_install'] ?? [], [
                'board_name' => $values['board_name'], 'board_tagline' => $values['board_tagline'],
                'board_url' => $values['board_url'], 'default_skin' => $values['default_skin'],
                'default_theme' => $values['default_theme'], 'skin_selector' => $values['skin_selector'],
                'theme_light' => $values['theme_light'], 'theme_dark' => $values['theme_dark'],
                'theme_auto' => $values['theme_auto'], 'board_ok' => '1',
            ]);
            redirect('install.php?step=features' . ($force ? '&force=1' : ''));
        }
        $step = 'board';
    } elseif ($form === 'features' && $csrfOk) {
        foreach (['feature_alerts', 'feature_mentions', 'feature_reactions', 'feature_pms'] as $k) {
            $values[$k] = isset($_POST[$k]) ? '1' : '';
        }
        $_SESSION['rb_install'] = array_merge($_SESSION['rb_install'] ?? [], [
            'feature_alerts' => $values['feature_alerts'], 'feature_mentions' => $values['feature_mentions'],
            'feature_reactions' => $values['feature_reactions'], 'feature_pms' => $values['feature_pms'],
            'features_ok' => '1',
        ]);
        redirect('install.php?step=owner' . ($force ? '&force=1' : ''));
    } elseif ($form === 'owner' && $csrfOk) {
        foreach (['admin_user', 'admin_email'] as $k) {
            if (isset($_POST[$k])) {
                $values[$k] = is_string($_POST[$k]) ? trim($_POST[$k]) : $values[$k];
            }
        }
        if (!preg_match('/^[A-Za-z0-9_\- ]{3,30}$/', $values['admin_user'])) {
            $errors[] = 'Admin username must be 3–30 chars (letters, numbers, space, _ -).';
        }
        if (!filter_var($values['admin_email'], FILTER_VALIDATE_EMAIL)) {
            $errors[] = 'Admin email address looks invalid.';
        }
        $adminPass = (string) ($_POST['admin_pass'] ?? '');
        $adminPass2 = (string) ($_POST['admin_pass2'] ?? '');
        if (strlen($adminPass) < 8) {
            $errors[] = 'Admin password must be at least 8 characters.';
        } elseif ($adminPass !== $adminPass2) {
            $errors[] = 'Admin passwords do not match.';
        }
        // Existing content? Only proceed with explicit consent — installing
        // keeps every post and user and just adds the new owner account.
        // (Checked against the form's database, not the current config.)
        $mysql = null;
        if (!$errors) {
            [$ok, $err, $mysql] = try_db($values);
            if (!$ok) {
                $errors[] = $err;
            }
        }
        if (!$errors) {
            $dbStats = ['users' => 0, 'topics' => 0];
            try {
                $db = '`' . $values['mysql_db'] . '`';
                $dbStats['users'] = (int) $mysql->query("SELECT COUNT(*) c FROM $db.users")->fetch()['c'];
                $dbStats['topics'] = (int) $mysql->query("SELECT COUNT(*) c FROM $db.topics")->fetch()['c'];
            } catch (Throwable) {
            }
            if (($dbStats['users'] > 0 || $dbStats['topics'] > 0) && empty($_POST['confirm_existing'])) {
                $errors[] = 'This database already holds a board (' . $dbStats['users'] . ' users, ' . $dbStats['topics'] . ' topics).'
                    . ' Installing will keep all of it and add your account as an additional admin.'
                    . ' Tick the confirmation box below if that is what you want.';
                $showConfirm = true;
            }
        }
        if (!$errors) {
            // --- write config.php (var_export keeps user input injection-safe) ---
            // base_path is never set here: an existing value carries over so
            // reinstalls can't silently unprefix a subpath board.
            $oldCfg = [];
            if (is_file($root . '/config.php')) {
                try {
                    $oldCfg = require $root . '/config.php';
                    if (!is_array($oldCfg)) {
                        $oldCfg = [];
                    }
                } catch (\Throwable) {
                    $oldCfg = [];
                }
            }
            $cfg = [
                'mysql_host' => $values['mysql_host'],
                'mysql_port' => (int) $values['mysql_port'] ?: 3306,
                'mysql_db' => $values['mysql_db'],
                'mysql_user' => $values['mysql_user'],
                'mysql_pass' => $values['mysql_pass'],
            ];
            if (isset($oldCfg['base_path']) && is_string($oldCfg['base_path']) && trim($oldCfg['base_path']) !== '') {
                $cfg['base_path'] = $oldCfg['base_path'];
            }
            // Same rule for the MFA secret key: a reinstall must not rotate it
            // away from the envelopes already stored in the database.
            $oldKey = $oldCfg['app_key'] ?? null;
            $cfg['app_key'] = is_string($oldKey) && trim($oldKey) !== '' ? $oldKey : bin2hex(random_bytes(32));
            file_put_contents($root . '/config.php', "<?php\ndeclare(strict_types=1);\n\n// Generated by the RetroBB installer — safe to edit by hand.\nreturn " . var_export($cfg, true) . ";\n");
            Db::reset();

            // --- migrate (silenced so our redirect header survives) ---
            $argv = ['migrate.php'];
            if (!defined('RETROBB_INTERNAL_MIGRATE')) {
                define('RETROBB_INTERNAL_MIGRATE', true);
            }
            ob_start();
            require_once $root . '/bin/migrate.php';
            ob_end_clean();

            // --- board + feature settings ---
            $pdo = Db::pdo();
            $upsert = $pdo->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
            // Every key the wizard collected: answers are written, untouched
            // settings keep the value the board already had (migrate seeded
            // the definition's default on a fresh install).
            $picked = $_SESSION['rb_install'] ?? [];
            foreach (\RetroBB\Core\Settings::defaults() as $k => $fallback) {
                if (!array_key_exists($k, $picked)) {
                    continue;
                }
                $v = \RetroBB\Core\Settings::coerce($k, (string) $picked[$k]) ?? $fallback;
                $upsert->execute([$k, $k === 'board_url' ? rtrim($v, '/') : $v]);
            }

            // --- owner account ---
            require_once $root . '/models/User.php';
            $res = \RetroBB\Models\User::create($values['admin_user'], $values['admin_email'], $adminPass, true);
            if (!$res['ok']) {
                $errors[] = $res['errors'][0];
            } else {
                Db::pdo()->prepare("UPDATE users SET user_group='admin', is_super=1 WHERE id=?")->execute([$res['id']]);
                // Every fresh board starts with one placeholder category +
                // forum and a welcome thread (skipped for used databases).
                try {
                    $catCount = (int) Db::pdo()->query('SELECT COUNT(*) c FROM categories')->fetch()['c'];
                } catch (Throwable) {
                    $catCount = 1;
                }
                if ($catCount === 0) {
                    Db::pdo()->prepare('INSERT INTO categories (title, sort) VALUES (?,0)')->execute(['Welcome']);
                    $welcomeCat = (int) Db::pdo()->lastInsertId();
                    Db::pdo()->prepare('INSERT INTO forums (category_id, name, slug, description, sort) VALUES (?,?,?,?,0)')
                        ->execute([$welcomeCat, 'General', Slug::make('General'), 'Say hello and read the ground rules.']);
                    $welcomeForum = (int) Db::pdo()->lastInsertId();
                    \RetroBB\Models\Topic::create(
                        $welcomeForum,
                        (int) $res['id'],
                        'Welcome to ' . mb_substr($values['board_name'], 0, 80) . '!',
                        "Welcome! This is the first thread on your new board.\n\n[b]First steps:[/b]\n[list]\n[*] Make your boards in AdminCP → Structure\n[*] Pick the look in AdminCP → Features\n[*] Turn on spam protection before you go public\n[/list]\n\nReply below to test things out. Have fun!"
                    );
                }
                unset($_SESSION['rb_install']);
                if (!is_dir($root . '/storage')) {
                    @mkdir($root . '/storage', 0775, true);
                }
                $lockOk = @file_put_contents($lock, date('c')) !== false;
                // Remove this setup file: it must never remain executable.
                // Delete it if possible; otherwise move it out of the web root
                // under a non-.php name. Installation detection no longer relies
                // on this file or the lock, so failure is reported, not fatal.
                $removed = @unlink(__FILE__);
                if (!$removed) {
                    $removed = @rename(__FILE__, $root . '/storage/install.disabled.php.bak');
                }
                $step = 'done';
                $justInstalled = true;
                $installDisabled = (bool) $removed;
                $lockWarn = !$lockOk;
            }
        }
        if ($step !== 'done') {
            $step = 'owner';
        }
    }
}

// The success page belongs to the request that actually installed the board;
// a bare ?step=done must not render it on an arbitrary board.
if ($step === 'done' && !$justInstalled) {
    $step = 'welcome';
}

// Progress guard: completed steps stay revisitable (Back buttons), but
// nothing beyond current progress.
if (!$installed && isset($step_order[$step]) && ($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'GET') {
    $allow = furthest_step();
    if ($step_order[$step] > $step_order[$allow]) {
        $step = $allow;
    }
}

// The board step opens with the address this install is being completed on;
// a value the operator submitted (including an empty one) always wins.
if ($step === 'board' && ($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'GET'
    && empty($GLOBALS['_SESSION']['rb_install']['board_ok']) && $values['board_url'] === '') {
    $values['board_url'] = installer_board_url_default();
}
?>
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Install RetroBB</title>
<link rel="stylesheet" href="<?= e(url('/assets/style-retro.css')) ?>">
<style>
.steps{display:flex;gap:6px;margin:12px 0}.step{flex:1;text-align:center;font-size:12px;padding:6px;border:1px solid var(--border);border-radius:3px;background:var(--bar-bg);color:var(--muted)}.step.on{background:linear-gradient(180deg,var(--title-b),var(--title-a));color:#fff;font-weight:bold}.step.done{background:var(--row2);color:var(--muted)}.installbox{max-width:640px;margin:0 auto}.reqok{color:#080}.reqbad{color:#a00}
.swatches{display:flex;gap:8px;margin:8px 0 12px}
</style>
</head><body class="skin-classic theme-auto">
<div class="page-wrap"><div class="topbar"><div class="logo"><a href="<?= e(url('/')) ?>"><svg class="floppy" viewBox="0 0 32 32" aria-hidden="true" style="width:22px;height:22px;vertical-align:-4px"><rect x="3" y="4" width="26" height="25" rx="2" fill="#3A6EA5"/><rect x="9" y="4" width="14" height="9" fill="#c9d2e4"/><rect x="19" y="4" width="4" height="9" fill="#232c40"/><rect x="6" y="17" width="20" height="9" rx="1" fill="#f4f6fb"/><rect x="9" y="20" width="14" height="2" fill="#98a5b3"/></svg> RetroBB</a> <span class="tagline">installation</span></div></div>
<main><div class="installbox">
<?php if ($step === 'done'): ?>
  <?= step_bar('done') ?>
  <div class="maintitle">Welcome aboard! 🎉</div>
  <div class="flash-ok">Your board is installed. Log in with the admin account you just created.</div>
  <?php if (($values['board_url'] ?? '') === ''): ?>
  <p class="muted">Board URL is empty — set it in AdminCP → Settings. Until then password-reset and verification emails cannot be sent, and canonical and sitemap links stay relative.</p>
  <?php endif; ?>
  <p><a class="btn" href="<?= e(url('/')) ?>">Visit your new board</a></p>
  <?php if (!empty($lockWarn)): ?>
  <p class="flash-error"><b>Warning:</b> could not write <code>storage/installed.lock</code>. The board is still protected (the owner account in the database marks it installed), but make <code>storage/</code> writable.</p>
  <?php endif; ?>
  <?php if (!empty($installDisabled)): ?>
  <p class="muted">Housekeeping handled: this setup file removed itself so it can't be re-run.</p>
  <?php else: ?>
  <p class="flash-error">One last thing: delete <code>public/install.php</code> — setup couldn't remove itself (file permissions), so please do it by hand.</p>
  <?php endif; ?>
<?php elseif ($installed): ?>
  <div class="maintitle">Already installed</div>
  <p>This board already has an owner account, so the installer will not run. <a href="<?= e(url('/')) ?>">Visit the board</a>.</p>
  <p class="muted">If you are intentionally starting over, remove <code>config.php</code> and the board's database tables first.</p>
<?php elseif ($step === 'welcome'): ?>
  <div class="maintitle">Before we begin…</div>
  <div class="recent-list">
    <?php foreach ($requirements as $r): ?>
    <div class="recent-row"><span><?= e($r[0]) ?><?php if ($r[2]): ?> <small class="muted">(optional)</small><?php endif; ?><br><small class="muted"><?= e($r[3]) ?></small></span><b class="<?= $r[1] ? 'reqok' : 'reqbad' ?>"><?= $r[1] ? '✓' : '✗' ?></b></div>
    <?php endforeach; ?>
  </div>
  <br>
  <?php if ($reqOk): ?>
    <a class="btn" href="install.php?step=database<?= $force ? '&force=1' : '' ?>">Continue →</a>
  <?php else: ?>
    <div class="flash-error">Something above needs attention before installing. Fix it, then <a href="install.php">re-check</a>.</div>
  <?php endif; ?>
<?php elseif ($step === 'database'): ?>
  <?= step_bar('database') ?>
  <div class="maintitle">Database</div>
  <?php foreach ($errors as $er): ?><div class="flash-error"><?= e($er) ?></div><?php endforeach; ?>
  <form method="post" class="form">
    <?= \RetroBB\Core\Csrf::field() ?>
    <input type="hidden" name="form_step" value="database">
    <div class="admin-grid">
      <label>Host<br><input name="mysql_host" value="<?= e($values['mysql_host']) ?>"></label>
      <label>Port<br><input name="mysql_port" value="<?= e($values['mysql_port']) ?>" size="6"></label>
      <label>Database<br><input name="mysql_db" value="<?= e($values['mysql_db']) ?>"></label>
      <label>Username<br><input name="mysql_user" value="<?= e($values['mysql_user']) ?>"></label>
      <label>Password<br><input type="password" name="mysql_pass" value="<?= e($values['mysql_pass']) ?>"></label>
    </div>
    <br><small class="muted">On shared hosting (cPanel etc.), create the database first under MySQL Databases and add your user to it with all privileges — then enter it here. If your user is allowed to, we'll create it for you instead.</small><br><br>
    <button class="btn" type="submit">Continue →</button>
  </form>
<?php elseif ($step === 'board'): ?>
  <?= step_bar('board') ?>
  <div class="maintitle">Board &amp; appearance</div>
  <?php foreach ($errors as $er): ?><div class="flash-error"><?= e($er) ?></div><?php endforeach; ?>
  <form method="post" class="form">
    <?= \RetroBB\Core\Csrf::field() ?>
    <input type="hidden" name="form_step" value="board">
    <label>Board name<br><input name="board_name" value="<?= e($values['board_name']) ?>" required style="width:100%"></label><br><br>
    <label>Tagline<br><input name="board_tagline" value="<?= e($values['board_tagline']) ?>" style="width:100%"></label><br><br>
    <label>Board URL — used for canonical links, the sitemap and password-reset email. Detected from the address you are installing on; change it if the board will be served elsewhere.<br><input name="board_url" value="<?= e($values['board_url']) ?>" placeholder="https://…" style="width:100%"></label><br><br>
    <label>Default skin<br><select name="default_skin">
      <?php $skinLabels = skin_labels(); foreach (\RetroBB\Core\Theme::skins() as $skId): ?>
      <option value="<?= e($skId) ?>" <?= $values['default_skin'] === $skId ? 'selected' : '' ?>><?= e($skinLabels[$skId]) ?></option>
      <?php endforeach; ?>
    </select></label><br>
    <div class="swatches">
      <div style="flex:1;border:1px solid #888;border-radius:4px;overflow:hidden"><div style="background:linear-gradient(180deg,#5b8fd0,#3A6EA5);color:#fff;font-size:11px;padding:4px 6px"><b><?= e($skinLabels['classic']) ?></b></div><div style="background:#f4f6fb;color:#222;font-size:11px;padding:6px">blue title bars · light body</div></div>
      <div style="flex:1;border:1px solid #888;border-radius:4px;overflow:hidden"><div style="background:linear-gradient(180deg,#3a3f4d,#23262e);color:#fff;font-size:11px;padding:4px 6px"><b><?= e($skinLabels['midnight']) ?></b></div><div style="background:#1c1e24;color:#ddd;font-size:11px;padding:6px">dark chrome · dark body</div></div>
      <div style="flex:1;border:1px solid #888;border-radius:4px;overflow:hidden"><div style="background:linear-gradient(180deg,#e8e8e8,#b9b9b9);color:#222;font-size:11px;padding:4px 6px"><b><?= e($skinLabels['silver']) ?></b></div><div style="background:#f0f0f0;color:#222;font-size:11px;padding:6px">grey chrome · light body</div></div>
    </div>
    <label>Default theme<br><select name="default_theme">
      <option value="auto" <?= $values['default_theme'] === 'auto' ? 'selected' : '' ?>>Auto (follows device)</option>
      <option value="light" <?= $values['default_theme'] === 'light' ? 'selected' : '' ?>>Light</option>
      <option value="dark" <?= $values['default_theme'] === 'dark' ? 'selected' : '' ?>>Dark</option>
    </select></label><br><br>
    <label><input type="checkbox" name="skin_selector" value="1" <?= $values['skin_selector'] === '1' ? 'checked' : '' ?>> Let members switch skins</label><br>
    <label>Theme modes members may pick:</label>
    <label><input type="checkbox" name="theme_light" value="1" <?= $values['theme_light'] === '1' ? 'checked' : '' ?>> Light</label>
    <label><input type="checkbox" name="theme_dark" value="1" <?= $values['theme_dark'] === '1' ? 'checked' : '' ?>> Dark</label>
    <label><input type="checkbox" name="theme_auto" value="1" <?= $values['theme_auto'] === '1' ? 'checked' : '' ?>> Auto</label><br><br>
    <a class="smallbtn" href="install.php?step=database<?= $force ? '&force=1' : '' ?>">← Back</a>
    <button class="btn" type="submit">Continue →</button>
  </form>
<?php elseif ($step === 'features'): ?>
  <?= step_bar('features') ?>
  <div class="maintitle">Features</div>
  <p class="muted">Everything is on — uncheck anything you don't want. Core posting, registration and moderation stay on: they would break the board. Anything here can be re-enabled later in AdminCP → Features. Note: turning off Alerts also stops mention/reply/reaction notifications.</p>
  <form method="post" class="form">
    <?= \RetroBB\Core\Csrf::field() ?>
    <input type="hidden" name="form_step" value="features">
    <label><input type="checkbox" name="feature_alerts" value="1" <?= $values['feature_alerts'] === '1' ? 'checked' : '' ?>> Alerts (mention / reply / reaction notifications)</label><br>
    <label><input type="checkbox" name="feature_mentions" value="1" <?= $values['feature_mentions'] === '1' ? 'checked' : '' ?>> @mentions (link @usernames to profiles)</label><br>
    <label><input type="checkbox" name="feature_reactions" value="1" <?= $values['feature_reactions'] === '1' ? 'checked' : '' ?>> Reactions (👍 🙏 😄 on posts)</label><br>
    <label><input type="checkbox" name="feature_pms" value="1" <?= $values['feature_pms'] === '1' ? 'checked' : '' ?>> Private messages</label><br><br>
    <a class="smallbtn" href="install.php?step=board<?= $force ? '&force=1' : '' ?>">← Back</a>
    <button class="btn" type="submit">Continue →</button>
  </form>
<?php elseif ($step === 'owner'): ?>
  <?= step_bar('owner') ?>
  <div class="maintitle">Owner account</div>
  <?php foreach ($errors as $er): ?><div class="flash-error"><?= e($er) ?></div><?php endforeach; ?>
  <form method="post" class="form">
    <?= \RetroBB\Core\Csrf::field() ?>
    <input type="hidden" name="form_step" value="owner">
    <label>Username<br><input name="admin_user" value="<?= e($values['admin_user']) ?>" required></label><br><br>
    <label>Email<br><input type="email" name="admin_email" value="<?= e($values['admin_email']) ?>" required style="width:100%"></label><br><br>
    <label>Password (8+ chars)<br><input type="password" name="admin_pass" required></label><br><br>
    <label>Repeat password<br><input type="password" name="admin_pass2" required></label><br><br>
    <?php if (!empty($showConfirm)): ?>
    <div class="flash-error" style="margin-bottom:10px"><label><input type="checkbox" name="confirm_existing" value="1"> Yes, install into the existing database and keep its content</label></div>
    <?php endif; ?>
    <br><a class="smallbtn" href="install.php?step=features<?= $force ? '&force=1' : '' ?>">← Back</a>
    <button class="btn" type="submit">Install RetroBB</button>
  </form>
<?php endif; ?>
</div></main>
<footer class="footer"><div>RetroBB installer · <a href="<?= e(url('/')) ?>">back to board</a></div></footer>
</div></body></html>
