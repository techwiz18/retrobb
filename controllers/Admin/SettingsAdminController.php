<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Core\Auth;
use RetroBB\Core\Db;
use RetroBB\Core\Guard;
use RetroBB\Core\Settings;
use RetroBB\Core\View;

/** Board settings, features, spam protection and the security policy (issue #110). */
class SettingsAdminController
{
    /** @return array */
    private function settingsRows(): array
    {
        return Db::pdo()->query('SELECT * FROM settings')->fetchAll();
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

    public function saveSettings(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        // The page targeted by the form owns its keys (Settings::DEFS): a
        // settings POST can never write captcha rows, nor spam a board name.
        $return = (string) ($_POST['return'] ?? '');
        $page = in_array($return, ['spam', 'security'], true) ? $return : 'settings';
        // Same recent-factor rule for every settings page: a hijacked session
        // must not change the board without it (#343).
        \RetroBB\Controllers\MfaController::requireRecent('/admin/' . $page);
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
        \RetroBB\Controllers\MfaController::requireRecent('/admin/features');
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
}
