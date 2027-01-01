<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Controllers\MfaController;
use RetroBB\Core\Auth;
use RetroBB\Core\Db;
use RetroBB\Core\Guard;
use RetroBB\Core\View;

/** Plugin management: enable/disable/uninstall drop-in plugins. Code runs as
 *  the site owner, so every action here is super-only (issue #47). */
class PluginsAdminController
{
    public function pluginsPage(): void
    {
        Guard::requireSuper();
        View::render('admin/plugins', [
            'plugins' => $this->pluginList(),
            'catalogs' => \RetroBB\Core\PluginCatalog::overview(),
            'zipAvailable' => \RetroBB\Core\PluginInstaller::zipAvailable(),
            'zipLimitMb' => (int) floor(\RetroBB\Core\PluginInstaller::uploadLimit() / 1048576),
            'pageTitle' => 'Plugins — AdminCP',
        ]);
    }

    /** @return array{name:string,version:string,description:string,author:string,valid:bool,legacy:bool,reason:string,enabled:int}[] */
    private function pluginList(): array
    {
        $states = \RetroBB\Core\Plugins::states();
        $backfilled = \RetroBB\Core\Plugins::backfilled();
        $out = [];
        foreach (\RetroBB\Core\Plugins::inventory() as $p) {
            $out[] = [
                'name' => $p['name'],
                'version' => $p['version'],
                'description' => $p['description'],
                'author' => $p['author'],
                'valid' => $p['valid'],
                'legacy' => $p['legacy'],
                'reason' => $p['reason'],
                'enabled' => $p['valid'] && \RetroBB\Core\Plugins::isEnabled($p['name'], $states, $backfilled) ? 1 : 0,
            ];
        }
        return $out;
    }

    /** Install a plugin from an uploaded zip (issue #213). Super-only. The
     *  plugin lands staged and disabled; nothing is loaded or enabled. */
    public function pluginUpload(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/plugins');
        MfaController::requireRecent('/admin/plugins');
        $actor = (int) Auth::user()['id'];
        $refuse = static function (string $reason) use ($actor): never {
            \RetroBB\Core\Modlog::log($actor, 'plugin_install_refused', 'plugin', 0, 'upload: ' . $reason);
            $_SESSION['flash_error'] = 'Plugin not installed. ' . $reason;
            redirect('/admin/plugins');
        };
        $f = $_FILES['plugin_zip'] ?? null;
        if (!is_array($f) || ($f['error'] ?? UPLOAD_ERR_NO_FILE) === UPLOAD_ERR_NO_FILE) {
            $refuse('Choose a zip file to upload.');
        }
        if ($f['error'] === UPLOAD_ERR_INI_SIZE || $f['error'] === UPLOAD_ERR_FORM_SIZE) {
            $refuse('The zip is larger than the upload limit.');
        }
        if ($f['error'] !== UPLOAD_ERR_OK || !is_uploaded_file((string) $f['tmp_name'])) {
            $refuse('The upload did not complete; try again.');
        }
        if ((int) $f['size'] > \RetroBB\Core\PluginInstaller::uploadLimit()) {
            $refuse('The zip is larger than the upload limit.');
        }
        $r = \RetroBB\Core\PluginInstaller::install((string) $f['tmp_name']);
        if (!$r['ok']) {
            $refuse($r['error']);
        }
        \RetroBB\Core\Modlog::log($actor, 'plugin_install', 'plugin', 0, $r['name'] . ' (source: upload)');
        $_SESSION['flash_ok'] = 'Plugin "' . $r['name'] . '" installed. It is disabled until you enable it.';
        redirect('/admin/plugins');
    }

    public function pluginToggle(string $name): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        MfaController::requireRecent('/admin/plugins');
        $name = preg_replace('/[^A-Za-z0-9_-]/', '', $name);
        $dir = dirname(__DIR__, 2) . '/plugins/' . $name;
        if ($name === '' || !is_dir($dir)) {
            redirect('/admin/plugins');
        }
        $info = \RetroBB\Core\Plugins::inspect($dir);
        if (!$info['valid']) {
            // An invalid identity can never be switched on; refuse and log it
            // like any other state failure (issue #28).
            $_SESSION['flash_error'] = 'Could not save plugin state. ' . $info['reason'];
            error_log('RetroBB plugin toggle refused: ' . $info['reason']);
            redirect('/admin/plugins');
        }
        try {
            $next = \RetroBB\Core\Plugins::toggle($name);
            \RetroBB\Core\Modlog::log((int) Auth::user()['id'], $next ? 'plugin_enable' : 'plugin_disable', 'plugin', 0, $name);
            // Lifecycle hook (issue #20): seeding on enable, cleanup on
            // disable — replaces every-request CREATE TABLE IF NOT EXISTS.
            \RetroBB\Core\Hooks::do_action($next ? 'plugin_enabled' : 'plugin_disabled', $name);
        } catch (\Throwable) {
            $_SESSION['flash_error'] = 'Could not save plugin state.';
        }
        redirect('/admin/plugins');
    }

    /** Explicit uninstall (issue #22): super-only, confirmed in the form.
        Fires plugin_uninstalled so the plugin drops its tables, then core
        forgets the row plus its "<name>.*" settings. Files stay put. */
    public function pluginUninstall(string $name): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        MfaController::requireRecent('/admin/plugins');
        $name = preg_replace('/[^A-Za-z0-9_-]/', '', $name);
        $dir = dirname(__DIR__, 2) . '/plugins/' . $name;
        if ($name === '' || !is_dir($dir)) {
            redirect('/admin/plugins');
        }
        $info = \RetroBB\Core\Plugins::inspect($dir);
        try {
            // An invalid copy was never loaded, so loading it here to fire a
            // hook would execute the very code validation refused (audit
            // Low 1). Remove its row, settings, records and files directly.
            if ($info['valid']) {
                // Disabled plugins never load their bootstrap, so fetch it
                // through the shared accessor (require_once = no-op when
                // already loaded) — otherwise the hook below would fire with
                // no listener.
                \RetroBB\Core\Plugins::loadOne($name);
                \RetroBB\Core\Hooks::do_action('plugin_uninstalled', $name);
            }
            $pdo = Db::pdo();
            $pdo->prepare('DELETE FROM plugins WHERE name=?')->execute([$name]);
            $like = str_replace(['\\', '%', '_'], ['\\\\', '\\%', '\\_'], $name) . '.%';
            $pdo->prepare("DELETE FROM settings WHERE `key` LIKE ? ESCAPE '\\\\'")->execute([$like]);
            // Forget its migrations too (issue #22): otherwise a reinstall
            // skips them as already-applied while the tables are gone.
            $pdo->prepare('DELETE FROM plugin_migrations WHERE `plugin`=?')->execute([$name]);
            self::removeDir($dir);
            \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'plugin_uninstall', 'plugin', 0, $name);
            $_SESSION['flash_ok'] = 'Plugin uninstalled: tables, settings, and files removed.';
        } catch (\Throwable) {
            $_SESSION['flash_error'] = 'Could not uninstall plugin.';
        }
        redirect('/admin/plugins');
    }

    /** Recursive plugin removal, jailed to plugins/ (realpath containment). */
    private static function removeDir(string $dir): void
    {
        $base = realpath(dirname(__DIR__, 2) . '/plugins');
        $real = realpath($dir);
        if ($base === false || $real === false || $real === $base || !str_starts_with($real, $base . DIRECTORY_SEPARATOR)) {
            throw new \RuntimeException('Refusing to delete outside plugins/.');
        }
        $items = new \RecursiveIteratorIterator(
            new \RecursiveDirectoryIterator($real, \FilesystemIterator::SKIP_DOTS),
            \RecursiveIteratorIterator::CHILD_FIRST
        );
        foreach ($items as $item) {
            $item->isDir() ? rmdir($item->getPathname()) : unlink($item->getPathname());
        }
        rmdir($real);
    }
}
