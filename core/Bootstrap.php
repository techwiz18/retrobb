<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Startup module: the one boot sequence every entry point shares (issue #102).
 *
 * Owns only the require graph, display_errors hardening, the baseline
 * security headers, and the fallback handler. Everything policy-shaped
 * (sessions, config, plugins, routes) stays in the entry point. The graph is
 * one explicit ordered list so the installer and CLI modes can reuse it
 * without tracking a second copy.
 */
final class Bootstrap
{
    /**
     * The single ordered require graph, relative to the repo root. Loading
     * definitions has no side effects, so modes may load classes they never
     * use. A new file under core, models or controllers goes here, and the
     * hygiene suite fails naming it when it does not.
     *
     * @var list<string>
     */
    public const FILES = [
        'core/php-version.php',
        'core/Theme.php',
        'core/ThemePreview.php',
        'core/Settings.php',
        'core/helpers.php',
        'core/Db.php',
        'core/DeletedUser.php',
        'core/Slug.php',
        'core/Hooks.php',
        'core/Erasure.php',
        'core/ErasureResult.php',
        'core/DataExport.php',
        'core/Releases.php',
        'core/Auth.php',
        'core/Csrf.php',
        'core/B64.php',
        'core/Crypto.php',
        'core/AppKey.php',
        'core/Guard.php',
        'core/Passwords.php',
        'core/Mail.php',
        'core/BBCode.php',
        'core/PostBody.php',
        'core/HtmlRepair.php',
        'core/Mentions.php',
        'core/Import/Base.php',
        'core/Import/Guard.php',
        'core/Import/Phpbb.php',
        'core/Import/Smf.php',
        'core/Import/Mybb.php',
        'core/Import/Sources.php',
        'core/View.php',
        'core/Router.php',
        'core/Http.php',
        'core/Plugins.php',
        'core/PluginCatalog.php',
        'core/PluginInstaller.php',
        'core/Migrator.php',
        'core/Modlog.php',
        'core/ForumAccess.php',
        'core/Captcha.php',
        'core/Totp.php',
        'core/Qr.php',
        'core/ImagePolicy.php',
        'core/ImageResult.php',
        'core/ImageStore.php',
        'core/Cbor.php',
        'core/WebAuthn.php',
        'core/Page.php',
        'core/ProxyTrust.php',
        'models/User.php',
        'models/Board.php',
        'models/Topic.php',
        'models/Post.php',
        'models/Report.php',
        'models/Moderation.php',
        'models/PasswordReset.php',
        'models/EmailVerification.php',
        'models/RememberToken.php',
        'models/Search.php',
        'models/TopicRead.php',
        'models/Notification.php',
        'models/Reaction.php',
        'models/Pm.php',
        'models/Mfa.php',
        'models/PendingErasure.php',
        'controllers/HomeController.php',
        'controllers/ForumController.php',
        'controllers/TopicController.php',
        'controllers/ReportController.php',
        'controllers/ModController.php',
        'controllers/AuthController.php',
        'controllers/ProfileController.php',
        'controllers/MfaController.php',
        'controllers/ErasureController.php',
        'controllers/ExportController.php',
        'controllers/Admin/StructureAdminController.php',
        'controllers/Admin/UsersAdminController.php',
        'controllers/Admin/PluginsAdminController.php',
        'controllers/Admin/PluginCatalogsAdminController.php',
        'controllers/Admin/ThemeAdminController.php',
        'controllers/Admin/SettingsAdminController.php',
        'controllers/Admin/MaintenanceAdminController.php',
        'controllers/ImportController.php',
        'controllers/SitemapController.php',
        'controllers/SearchController.php',
        'controllers/AlertController.php',
        'controllers/ReactionController.php',
        'controllers/PmController.php',
    ];

    /** Load the graph. require_once makes a repeated boot a no-op. */
    private static function load(string $root): void
    {
        foreach (self::FILES as $file) {
            require_once $root . '/' . $file;
        }
    }

    /** CLI mode: refuse a web request, then load the graph. Idempotent, so the
     *  seeder may call it again after Migrator::run() includes it. Refuse
     *  before loading anything: a web hit must not even reach the classes. */
    public static function cli(string $root): void
    {
        if (PHP_SAPI !== 'cli') {
            http_response_code(404);
            exit;
        }
        self::load($root);
        // No exception handler: a failed CLI command keeps PHP's own trace.
    }

    /** Web mode: harden errors, install the fallback, load the graph, send headers. */
    public static function web(string $root): void
    {
        // Never print fatals to visitors (paths, SQL, versions); the handler
        // below logs them server-side instead. error_log is untouched, so
        // docker logs and the PHP error log keep working.
        @ini_set('display_errors', '0');

        // Last-resort error page: never leak a stack trace to visitors.
        set_exception_handler(function (\Throwable $e) {
            error_log('RetroBB fatal: ' . $e->getMessage() . ' in ' . $e->getFile() . ':' . $e->getLine());
            if (!headers_sent()) {
                http_response_code(500);
            }
            try {
                \RetroBB\Core\View::render('errors/500', ['pageTitle' => 'Error — ' . board_name()]);
            } catch (\Throwable) {
                echo '<h1>Something broke.</h1>';
            }
            exit;
        });

        self::load($root);

        // Baseline security headers (CSP deliberately left to site owners:
        // external CAPTCHA providers need their own script allowlists).
        header_remove('X-Powered-By');
        header('X-Frame-Options: SAMEORIGIN');
        header('X-Content-Type-Options: nosniff');
        header('Referrer-Policy: same-origin');
    }

    /** Installer mode: harden errors, send headers, install the fallback, load the graph. */
    public static function installer(string $root): void
    {
        // The installer uses its own plain error page and log, so failures
        // during graph loading can be diagnosed without the view classes.
        @ini_set('display_errors', '0');

        set_exception_handler(function (\Throwable $e) use ($root): void {
            error_log('RetroBB installer fatal: ' . $e->getMessage() . ' in ' . $e->getFile() . ':' . $e->getLine());
            $where = self::recordInstallerFailure($root, $e);
            if (!headers_sent()) {
                http_response_code(500);
            }
            echo '<!doctype html><meta charset="utf-8"><h1>Installation error</h1>'
                . '<p>The installer stopped at <code>' . htmlspecialchars($where, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . '</code>.'
                . ' The full line (class, message, path) is in <code>storage/install-error.log</code>.</p>';
            exit;
        });

        header_remove('X-Powered-By');
        header('X-Frame-Options: SAMEORIGIN');
        header('X-Content-Type-Options: nosniff');
        header('Referrer-Policy: same-origin');

        // The installer must run what is on disk. `php -S` (cli-server) is not
        // the true CLI, so opcache.enable_cli does not apply to it; it caches
        // compiled files, and a wizard served by one warm process would replay
        // a file uploaded or rewritten mid-install. It runs rarely, so
        // revalidating its own graph is cheaper than a stale class.
        if (function_exists('opcache_invalidate')) {
            foreach (self::FILES as $file) {
                @opcache_invalidate($root . '/' . $file, true);
            }
        }

        foreach (self::FILES as $file) {
            require_once $root . '/' . $file;
        }
    }

    /**
     * Append one structured line about an installer failure to
     * storage/install-error.log, so a host with no reachable PHP error log
     * still has a trail. Returns "file:line" (basename only) for the error
     * page. Best-effort: a log that cannot be written must never become a
     * second fatal.
     */
    public static function recordInstallerFailure(string $root, \Throwable $e): string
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
        } catch (\Throwable) {
        }
        return $where;
    }
}
