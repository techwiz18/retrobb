<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Core\Auth;
use RetroBB\Core\Guard;
use RetroBB\Core\View;

/** Dashboard, mod log and the repair/upgrade tools: dashboard and mod log are
 *  administrator-tier, repairs and migrations super-only (issues #16, #47, #110). */
class MaintenanceAdminController
{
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

    public function modlogPage(): void
    {
        Guard::requireAdmin();
        $modpage = max(1, (int) ($_GET['modpage'] ?? 1));
        $modlog = \RetroBB\Core\Modlog::latest($modpage, 50);
        View::render('admin/modlog', [
            'modlog' => $modlog['entries'], 'modtotal' => $modlog['total'],
            'modpage' => $modpage, 'modpages' => max(1, (int) ceil($modlog['total'] / 50)),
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
