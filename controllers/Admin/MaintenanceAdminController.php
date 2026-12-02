<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Core\Auth;
use RetroBB\Core\Db;
use RetroBB\Core\Guard;
use RetroBB\Core\Settings;
use RetroBB\Core\View;

/** Dashboard, settings pages, mod log and the repair/upgrade tools
 *  (issue #47; #16 extends this area). */
class MaintenanceAdminController
{
    /** @return array */
    private function settingsRows(): array
    {
        return Db::pdo()->query('SELECT * FROM settings')->fetchAll();
    }

    public function index(): void
    {
        Guard::requireAdmin();
        $active = \RetroBB\Models\Moderation::activeBanCount();
        View::render('admin/dashboard', [
            'stats' => \RetroBB\Models\Board::stats(),
            'openReports' => \RetroBB\Models\Report::openCount(),
            'activeBans' => $active,
            'installPresent' => is_file(dirname(__DIR__, 2) . '/public/install.php'),
            // Older installs renamed rather than deleted the wizard; that copy
            // is still executable, so keep nagging until it is gone.
            'installDisabledPresent' => is_file(dirname(__DIR__, 2) . '/public/install.disabled.php'),
            'update' => update_check(),
            // Board URL is required for safe absolute links: without it
            // canonicals fall back to relative URLs, the sitemap omits locs,
            // and password-reset mail refuses to send. Always warn.
            'canonicalUnset' => setting('board_url', '') === '',
            // Two-step verification cannot work until the board has an app
            // key; only a super admin can provision one (#78).
            'appKeyMissing' => \RetroBB\Core\Auth::isSuper()
                && !\RetroBB\Core\AppKey::configured(),
            // A configured header needs a usable trust method: a secret +
            // its header, or a non-empty proxy list. The legacy flag is an
            // explicit one-release opt-in, so it suppresses the warning.
            'proxyHeaderIgnored' => proxy_header_name() !== ''
                && (proxy_secret() !== ''
                    ? proxy_secret_header_name() === ''
                    : (proxy_ranges() === null
                        || (proxy_ranges() === [] && !proxy_legacy_header_allowed()))),
            'pageTitle' => 'AdminCP — ' . board_name(),
        ]);
    }

    /**
     * Super-only Maintenance area (issue #16): database updates and content
     * rebuilds live here, so the dashboard stays a dashboard. Each item is one
     * card in the view; new items need no dashboard or router-shape change.
     */
    public function maintenancePage(): void
    {
        Guard::requireSuper();
        View::render('admin/maintenance', [
            'resume' => !empty($_SESSION['html_repair_cursor']),
            'pageTitle' => 'Maintenance — AdminCP',
        ]);
    }

    public function settingsPage(): void
    {
        Guard::requireSuper();
        View::render('admin/settings', ['settings' => $this->settingsRows(), 'pageTitle' => 'Settings — AdminCP']);
    }

    public function featuresPage(): void
    {
        Guard::requireSuper();
        View::render('admin/features', ['settings' => $this->settingsRows(), 'pageTitle' => 'Features — AdminCP']);
    }

    public function spamPage(): void
    {
        Guard::requireSuper();
        View::render('admin/spam', ['settings' => $this->settingsRows(), 'pageTitle' => 'Spam protection — AdminCP']);
    }

    public function securityPage(): void
    {
        Guard::requireSuper();
        // Entering the MFA policy area needs a recent factor proof, like the
        // other credential changes (spec #49, step-up).
        \RetroBB\Controllers\MfaController::requireRecent('/admin/security');
        View::render('admin/security', $this->securityVars());
    }

    /**
     * Provision an app_key on an existing board (issue #78). Refused when one
     * is configured; an unwritable config.php gets the exact snippet instead
     * of a partial write, and the key never reaches the settings table.
     */
    public function generateAppKey(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/security');
        \RetroBB\Controllers\MfaController::requireRecent('/admin/security');
        if (\RetroBB\Core\AppKey::configured()) {
            Guard::flashThenReturn('/admin/security',
                'An app key is already configured, so nothing was changed.');
        }
        $hex = \RetroBB\Core\AppKey::generate();
        if (!\RetroBB\Core\AppKey::write($hex)) {
            View::render('admin/security', $this->securityVars($hex));
            return;
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'mfa_app_key_generate', 'board');
        Guard::flashThenReturn('/admin/security',
            'App key generated. Members can enroll two-step verification now.', true);
    }

    /** @return array Security-page variables, plus a generated key when a write failed. */
    private function securityVars(?string $pendingKey = null): array
    {
        $overview = \RetroBB\Models\Mfa::enrollmentOverview(
            (string) ($_GET['filter'] ?? 'all'),
            \RetroBB\Core\Page::requestedPage()
        );
        // Page links carry the filter the model normalised to, so a bogus
        // filter value cannot ride along into every pager anchor.
        $_GET['filter'] = $overview['filter'];
        $mfaPage = \RetroBB\Core\Page::fromRequest($overview['total'], 100);
        $mfaPage->redirectIfOutOfRange();
        return [
            'settings' => $this->settingsRows(),
            'appKeyReady' => \RetroBB\Core\AppKey::configured(),
            'appKeyFingerprint' => \RetroBB\Core\AppKey::fingerprint(),
            'pendingKey' => $pendingKey,
            'mfaOverview' => $overview,
            'mfaPage' => $mfaPage,
            'pageTitle' => 'Security — AdminCP',
        ];
    }

    /** Theme customization (issue #15): tokens, labels, logo, tagline. */
    public function themePage(): void
    {
        Guard::requireSuper();
        $doc = \RetroBB\Core\Theme::parse(setting('theme_overrides', ''));
        View::render('admin/theme', [
            'doc' => is_array($doc) ? $doc : [],
            'labels' => skin_labels(),
            'tagline' => setting('board_tagline', ''),
            'logo' => setting('board_logo', ''),
            'pageTitle' => 'Theme — AdminCP',
        ]);
    }

    public function saveTheme(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/theme');
        $skins = \RetroBB\Core\Theme::skins();
        $skin = in_array((string) ($_POST['skin'] ?? ''), $skins, true) ? (string) $_POST['skin'] : 'classic';
        $mode = in_array((string) ($_POST['mode'] ?? ''), \RetroBB\Core\Theme::MODES, true) ? (string) $_POST['mode'] : 'light';
        $back = '/admin/theme?skin=' . $skin . '&mode=' . $mode;
        // Everything validates before anything writes: one bad value saves
        // nothing (issue #15 atomic saves). Unknown skin/mode/token names are
        // never read, so they can never persist. Each POSTED skin+mode section
        // is replaced by what it posts (blank = cleared); sections absent from
        // the POST keep their stored values.
        $patches = [];
        foreach ((array) ($_POST['tok'] ?? []) as $sk => $modes) {
            if (!in_array($sk, $skins, true) || !is_array($modes)) {
                continue;
            }
            foreach ($modes as $m => $toks) {
                if (!in_array($m, \RetroBB\Core\Theme::MODES, true) || !is_array($toks)) {
                    continue;
                }
                $map = [];
                foreach ($toks as $tok => $val) {
                    if (!in_array($tok, \RetroBB\Core\Theme::TOKENS, true)) {
                        continue;
                    }
                    $v = strtolower(trim((string) $val));
                    if ($v === '') {
                        continue;
                    }
                    if (!\RetroBB\Core\Theme::isColour($v)) {
                        Guard::flashThenReturn($back, '“' . $tok . '” was not saved — use hex colours like #1a3f7a.');
                    }
                    $map[$tok] = $v;
                }
                $patches[$sk][$m] = $map;
            }
        }
        $doc = \RetroBB\Core\Theme::parse(setting('theme_overrides', ''));
        $doc = is_array($doc) ? $doc : [];
        foreach ($patches as $sk => $modes) {
            foreach ($modes as $m => $map) {
                $doc[$sk][$m] = $map;
            }
        }
        $overrides = \RetroBB\Core\Settings::coerce('theme_overrides', \RetroBB\Core\Theme::encode($doc));
        if ($overrides === null) {
            Guard::flashThenReturn($back, 'The colours were not saved — a value was not a valid hex colour.');
        }
        $labels = [];
        foreach ($skins as $sk) {
            $labels['skin_label_' . $sk] = \RetroBB\Core\Settings::coerce('skin_label_' . $sk, trim((string) ($_POST['label'][$sk] ?? ''))) ?? '';
        }
        $tagline = \RetroBB\Core\Settings::coerce('board_tagline', trim((string) ($_POST['board_tagline'] ?? '')));
        // Logo validates (and stages) first too, so a bad upload aborts the
        // whole save. [null, null] = no change, [null, ''] = remove.
        [$logoErr, $logoSet] = $this->stageLogo();
        if ($logoErr !== null) {
            Guard::flashThenReturn($back, $logoErr);
        }
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $upsert->execute(['theme_overrides', $overrides]);
        foreach ($labels as $k => $v) {
            $upsert->execute([$k, $v]);
        }
        if ($tagline !== null) {
            $upsert->execute(['board_tagline', $tagline]);
        }
        if ($logoSet !== null) {
            $upsert->execute(['board_logo', $logoSet]);
        }
        redirect($back . '&saved=1');
    }

    /** Per-skin reset (issue #15): one skin's tokens go, its label ships again. */
    public function resetSkin(string $skin): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/theme');
        if (!in_array($skin, \RetroBB\Core\Theme::skins(), true)) {
            Guard::notFound('/admin/theme');
        }
        $doc = \RetroBB\Core\Theme::parse(setting('theme_overrides', ''));
        if (!is_array($doc)) {
            $doc = [];
        }
        unset($doc[$skin]);
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $upsert->execute(['theme_overrides', \RetroBB\Core\Settings::coerce('theme_overrides', \RetroBB\Core\Theme::encode($doc)) ?? '']);
        $upsert->execute(['skin_label_' . $skin, '']);
        redirect('/admin/theme?reset=' . $skin);
    }

    /** Reset-everything (issue #15): shipped tokens + labels, logo deleted. */
    public function resetAll(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/theme');
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $upsert->execute(['theme_overrides', '']);
        foreach (\RetroBB\Core\Theme::skins() as $sk) {
            $upsert->execute(['skin_label_' . $sk, '']);
        }
        $this->dropLogoFile(setting('board_logo', ''));
        $upsert->execute(['board_logo', '']);
        redirect('/admin/theme?reset=all');
    }

    /**
     * Validate + stage a masthead logo upload (issue #15), following the
     * avatar pattern: byte cap first, getimagesize allowlist of PNG/JPEG/
     * WebP (never SVG), generated name, script-free directory. Oversized
     * images shrink when GD exists and are rejected otherwise.
     * Returns [error, stored name] — [null, null] means no upload touched,
     * [null, ''] means remove the current one.
     */
    private function stageLogo(): array
    {
        if (!empty($_POST['remove_logo'])) {
            $this->dropLogoFile(setting('board_logo', ''));
            return [null, ''];
        }
        $f = $_FILES['logo_file'] ?? null;
        if (!is_array($f) || ($f['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
            return [null, null];
        }
        $cap = avatar_limits()['bytes'];
        if ((int) ($f['size'] ?? 0) > $cap) {
            return ['That logo is over the ' . (int) round($cap / 1024) . ' KB limit — shrink it and try again.', null];
        }
        $info = @getimagesize((string) ($f['tmp_name'] ?? ''));
        $exts = [IMAGETYPE_JPEG => 'jpg', IMAGETYPE_PNG => 'png', IMAGETYPE_WEBP => 'webp'];
        if ($info === false || !isset($exts[$info[2]])) {
            return ['Only PNG, JPEG or WebP logos are accepted — SVG and animated formats are not.', null];
        }
        $ext = $exts[$info[2]];
        $dir = dirname(__DIR__, 2) . '/public/logos';
        if (!is_dir($dir) && !@mkdir($dir, 0755, true)) {
            return ['Logo storage is unavailable — tell the site owner.', null];
        }
        try {
            $name = 'logo_' . bin2hex(random_bytes(8)) . '.' . $ext;
        } catch (\Throwable) {
            return ['Could not store that logo — try again.', null];
        }
        $err = $this->storeLogoFile((string) ($f['tmp_name'] ?? ''), $ext,
            (int) $info[0], (int) $info[1], $cap, $dir . '/' . $name);
        if ($err !== null) {
            return [$err, null];
        }
        $this->dropLogoFile(setting('board_logo', ''));
        return [null, $name];
    }

    /** Move (or downscale) a staged logo into place. Returns an error or null. */
    private function storeLogoFile(string $tmp, string $ext, int $w, int $h, int $cap, string $dest): ?string
    {
        if ($w <= 0 || $h <= 0) {
            return 'Could not read that image.';
        }
        if ($w <= \RetroBB\Core\Theme::LOGO_MAX_W && $h <= \RetroBB\Core\Theme::LOGO_MAX_H) {
            return @move_uploaded_file($tmp, $dest) ? null : 'Could not store that logo — try again.';
        }
        if (!avatar_resize_available()) {
            return 'That image is ' . $w . '×' . $h . ' — max is ' . \RetroBB\Core\Theme::LOGO_MAX_W . '×' . \RetroBB\Core\Theme::LOGO_MAX_H
                . 'px. Please shrink it and try again.';
        }
        if ($w * $h > 25000000) {
            return 'That image is too large to process.';
        }
        $scale = min(\RetroBB\Core\Theme::LOGO_MAX_W / $w, \RetroBB\Core\Theme::LOGO_MAX_H / $h);
        $nw = max(1, (int) floor($w * $scale));
        $nh = max(1, (int) floor($h * $scale));
        $src = match ($ext) {
            'jpg' => @imagecreatefromjpeg($tmp),
            'png' => @imagecreatefrompng($tmp),
            default => function_exists('imagecreatefromwebp') ? @imagecreatefromwebp($tmp) : false,
        };
        if ($src === false) {
            return 'Could not read that image.';
        }
        $dst = @imagecreatetruecolor($nw, $nh);
        if ($dst === false) {
            imagedestroy($src);
            return 'Could not process that image.';
        }
        imagecopyresampled($dst, $src, 0, 0, 0, 0, $nw, $nh, $w, $h);
        $ok = match ($ext) {
            'jpg' => @imagejpeg($dst, $dest, 85),
            'png' => @imagepng($dst, $dest, 6),
            default => @imagewebp($dst, $dest, 85),
        };
        imagedestroy($src);
        imagedestroy($dst);
        if (!$ok) {
            return 'Could not store that logo — try again.';
        }
        if (@filesize($dest) > $cap) {
            @unlink($dest);
            return 'That logo is over the ' . (int) round($cap / 1024) . ' KB limit after resizing — shrink it and try again.';
        }
        return null;
    }

    /** Delete a stored logo file. Basename-guarded: never touches anything else. */
    private function dropLogoFile(string $name): void
    {
        if (preg_match('/^logo_[A-Za-z0-9_-]+\.(png|jpe?g|webp)$/', $name) !== 1) {
            return;
        }
        $path = dirname(__DIR__, 2) . '/public/logos/' . $name;
        if (is_file($path)) {
            @unlink($path);
        }
    }

    public function saveSettings(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        // The page targeted by the form owns its keys (Settings::DEFS): a
        // settings POST can never write captcha rows, nor spam a board name.
        $return = (string) ($_POST['return'] ?? '');
        $page = in_array($return, ['spam', 'security'], true) ? $return : 'settings';
        if ($page === 'security') {
            // Same recent-factor rule as opening the security area: a direct
            // POST must not sidestep the step-up the page asks for.
            \RetroBB\Controllers\MfaController::requireRecent('/admin/security');
        }
        $pdo = Db::pdo();
        $upsert = $pdo->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        $wasClosed = setting('board_closed', '0') === '1';
        $written = [];
        foreach (Settings::forPage($page) as $k => $def) {
            if (!empty($def['bool'])) {
                // An unticked checkbox is absent from the POST.
                $v = isset($_POST[$k]) ? '1' : '0';
            } elseif (!isset($_POST[$k])) {
                continue;
            } else {
                $v = Settings::coerce($k, (string) $_POST[$k]);
                if ($v === null) {
                    $messages = [
                        'board_url' => 'Board URL was not saved — use a full address like https://example.com (path must match the install subpath, if any).',
                        'homepage_url' => 'Homepage link was not saved — use a full address like https://example.com.',
                    ];
                    if (isset($messages[$k])) {
                        $_SESSION['flash_error'] = $messages[$k];
                    }
                    continue;
                }
            }
            $upsert->execute([$k, $v]);
            $written[$k] = $v;
        }
        if (isset($written['board_closed']) && ($written['board_closed'] === '1') !== $wasClosed) {
            \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'board_closed', 'board', 0,
                $written['board_closed'] === '1' ? 'board closed to non-staff' : 'board reopened to everyone');
        }
        redirect($this->settingsReturn());
    }

    public function saveFeatures(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        $vals = [];
        foreach (Settings::forPage('features') as $k => $def) {
            // Checkboxes are absent when unticked; typed rules coerce the rest.
            $vals[$k] = empty($def['bool'])
                ? (Settings::coerce($k, (string) ($_POST[$k] ?? '')) ?? (string) $def['default'])
                : (isset($_POST[$k]) ? '1' : '0');
        }
        // At least one theme mode must stay on, or members get a broken picker.
        if ($vals['theme_light'] !== '1' && $vals['theme_dark'] !== '1' && $vals['theme_auto'] !== '1') {
            $vals['theme_auto'] = '1';
        }
        $effectiveThemes = array_values(array_filter(
            ['light', 'dark', 'auto'],
            fn($m) => $vals['theme_' . $m] === '1'
        ));
        // A default nobody may pick is a contradiction: coerce it to an
        // allowed mode (prefer auto) and tell the admin it happened.
        $fixedTheme = false;
        if (!in_array($vals['default_theme'], $effectiveThemes, true)) {
            foreach (['auto', 'light', 'dark'] as $m) {
                if (in_array($m, $effectiveThemes, true)) {
                    $vals['default_theme'] = $m;
                    break;
                }
            }
            $fixedTheme = true;
        }
        $upsert = Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        foreach ($vals as $k => $v) {
            $upsert->execute([$k, $v]);
        }
        redirect('/admin/features?saved=1' . ($fixedTheme ? '&fixed-theme=1' : ''));
    }

    /** Where a settings POST should land: /admin/settings, /admin/spam or /admin/security. */
    private function settingsReturn(): string
    {
        $to = (string) ($_POST['return'] ?? 'settings');
        return in_array($to, ['spam', 'security'], true)
            ? '/admin/' . $to . '?saved=1'
            : '/admin/settings?saved=1';
    }

    public function modlogPage(): void
    {
        Guard::requireAdmin();
        // The old modpage parameter is dead (ADR 0004): unread here, and
        // stripped so the pager anchors do not advertise it either.
        unset($_GET['modpage']);
        $perPage = 50;
        $modlog = \RetroBB\Core\Modlog::latest(\RetroBB\Core\Page::requestedPage(), $perPage);
        $page = \RetroBB\Core\Page::fromRequest($modlog['total'], $perPage);
        $page->redirectIfOutOfRange();
        View::render('admin/modlog', [
            'modlog' => $modlog['entries'], 'modtotal' => $modlog['total'],
            'page' => $page,
            'pageTitle' => 'Mod log — AdminCP',
        ]);
    }

    /**
     * Super-only: re-render stored post/PM HTML from BBCode (C1 remediation).
     * The live board deploys through cPanel without guaranteed SSH, so this is
     * the no-CLI path to `php bin/rebuild-html.php`. Full-render mode: after a
     * renderer/formatter change every stored body is reconsidered, not only
     * the rows the old injection heuristic flagged. Resumable: the scan cursor
     * lives in the session, so repeated clicks continue where the last stopped.
     * `op=preview` runs the same scan with writes disabled.
     * Plugins were loaded by the front controller, so `post_body_html` filters
     * apply exactly as on the web.
     */
    public function repairHtml(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/maintenance');
        $preview = ($_POST['op'] ?? '') === 'preview';
        // Advanced ops knob: bound one scan so a large board cannot time out.
        // Blank, zero or junk keeps the default; anything else is clamped.
        $scan = (int) ($_POST['scan'] ?? 0);
        $scan = $scan > 0 ? min(50000, $scan) : 2000;
        try {
            @set_time_limit(120);
            $cursors = $_SESSION['html_repair_cursor'] ?? [];
            $stats = \RetroBB\Core\HtmlRepair::run(
                0,
                $preview,
                true,
                500,
                $scan,
                $preview ? [] : (is_array($cursors) ? $cursors : [])
            );
            if ($preview) {
                $msg = sprintf(
                    'Preview: scanned %d stored post/PM %s — would rebuild %d, skipped %d, conflicted %d, failed %d. Nothing was written.',
                    $stats['scanned'],
                    $stats['scanned'] === 1 ? 'body' : 'bodies',
                    $stats['changed'],
                    $stats['skipped'],
                    $stats['conflicted'],
                    $stats['failed']
                );
            } else {
                if (!empty($stats['next']['done'])) {
                    unset($_SESSION['html_repair_cursor']);
                } else {
                    $_SESSION['html_repair_cursor'] = $stats['next'];
                }
                $msg = sprintf(
                    'Rebuilt %d stored post/PM %s (scanned %d, skipped %d, conflicted %d, failed %d).',
                    $stats['changed'],
                    $stats['changed'] === 1 ? 'body' : 'bodies',
                    $stats['scanned'],
                    $stats['skipped'],
                    $stats['conflicted'],
                    $stats['failed']
                );
                if (!empty($stats['more'])) {
                    $msg .= ' Run again to continue.';
                }
            }
            if ($stats['failed'] > 0) {
                $_SESSION['flash_error'] = $msg . ' See the PHP error log for the failed rows.';
            } else {
                $_SESSION['flash_ok'] = $msg;
            }
        } catch (\Throwable $t) {
            error_log('RetroBB html repair failed: ' . $t->getMessage());
            $_SESSION['flash_error'] = 'Rebuild failed — see the PHP error log.';
        }
        redirect('/admin/maintenance');
    }

    /** One-click database updates after a file upgrade (mirrors bin/migrate.php). */
    public function runMigrate(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/maintenance');
        try {
            @set_time_limit(120);
            if (!defined('RETROBB_INTERNAL_MIGRATE')) {
                define('RETROBB_INTERNAL_MIGRATE', true);
            }
            // Don't let a query string become $argv (register_argc_argv=On):
            // the web path always means a plain migrate, never --seed/--force.
            $argv = ['migrate.php'];
            ob_start();
            require dirname(__DIR__, 2) . '/bin/migrate.php';
            ob_end_clean();
        } catch (\Throwable $t) {
            ob_end_clean();
            error_log('RetroBB web migrate failed: ' . $t->getMessage());
            Guard::flashThenReturn('/admin/maintenance', 'Database updates failed — see the PHP error log, or run php bin/migrate.php by hand.');
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'migrate', 'board', 0, 'database updates via AdminCP');
        redirect('/admin/maintenance?migrated=1');
    }
}
