<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Controllers\MfaController;
use RetroBB\Core\Auth;
use RetroBB\Core\Db;
use RetroBB\Core\Guard;
use RetroBB\Core\Modlog;
use RetroBB\Core\PluginCatalog;
use RetroBB\Core\Settings;

/** Catalog management for the plugins page (issue #214): add, remove and
 *  refresh operator-pinned catalog URLs. Super-only; the fetching itself
 *  happens when the plugins page is opened. */
class PluginCatalogsAdminController
{
    public function add(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/plugins');
        MfaController::requireRecent('/admin/plugins');
        $url = trim((string) ($_POST['url'] ?? ''));
        if (!PluginCatalog::allowedUrl($url)) {
            $_SESSION['flash_error'] = 'Catalog not added: use a full https:// address.';
            Modlog::log((int) Auth::user()['id'], 'plugin_catalog_refused', 'plugin_catalog', 0, 'refused (not an https:// address): ' . mb_substr($url, 0, 200));
            redirect('/admin/plugins');
        }
        $urls = PluginCatalog::urls();
        if (!in_array($url, $urls, true)) {
            $urls[] = $url;
        }
        $stored = Settings::coerce('plugin_catalogs', implode("\n", $urls));
        if ($stored === null) {
            $_SESSION['flash_error'] = 'Catalog not added: at most ' . PluginCatalog::MAX_CATALOGS . ' catalogs are allowed.';
            Modlog::log((int) Auth::user()['id'], 'plugin_catalog_refused', 'plugin_catalog', 0, 'refused (limit of ' . PluginCatalog::MAX_CATALOGS . ' catalogs reached): ' . mb_substr($url, 0, 200));
            redirect('/admin/plugins');
        }
        if (count($urls) !== count(PluginCatalog::urls())) {
            $this->save($stored);
            Modlog::log((int) Auth::user()['id'], 'plugin_catalog_add', 'plugin_catalog', 0, $url);
            $_SESSION['flash_ok'] = 'Catalog added.';
        }
        redirect('/admin/plugins');
    }

    public function remove(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/plugins');
        MfaController::requireRecent('/admin/plugins');
        $url = trim((string) ($_POST['url'] ?? ''));
        $urls = PluginCatalog::urls();
        if (in_array($url, $urls, true)) {
            $this->save(implode("\n", array_values(array_diff($urls, [$url]))));
            PluginCatalog::clearCache();
            Modlog::log((int) Auth::user()['id'], 'plugin_catalog_remove', 'plugin_catalog', 0, $url);
            $_SESSION['flash_ok'] = 'Catalog removed.';
        }
        redirect('/admin/plugins');
    }

    /** Install one catalog entry, disabled (issue #215). The entry is looked up
     *  server-side in the named catalog; the posted form carries only its id. */
    public function install(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/plugins');
        MfaController::requireRecent('/admin/plugins');
        $actor = (int) Auth::user()['id'];
        $url = trim((string) ($_POST['url'] ?? ''));
        $id = trim((string) ($_POST['id'] ?? ''));
        $r = PluginCatalog::install($url, $id);
        if (!$r['ok']) {
            Modlog::log($actor, 'plugin_install_refused', 'plugin', 0, mb_substr('catalog ' . $url . ' / ' . $id . ': ' . $r['error'], 0, 500));
            $_SESSION['flash_error'] = 'Plugin not installed. ' . $r['error'];
            redirect('/admin/plugins');
        }
        Modlog::log($actor, 'plugin_install', 'plugin', 0, $r['name'] . ' (source: catalog ' . $url . ')');
        $_SESSION['flash_ok'] = 'Plugin "' . $r['name'] . '" installed. It is disabled until you enable it.';
        redirect('/admin/plugins');
    }

    /** Update one installed plugin from its catalog entry (issue #216). Files
     *  only: enabled state, settings and migration records are untouched and
     *  nothing is enabled, loaded or migrated here. */
    public function update(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/plugins');
        MfaController::requireRecent('/admin/plugins');
        $actor = (int) Auth::user()['id'];
        $url = trim((string) ($_POST['url'] ?? ''));
        $id = trim((string) ($_POST['id'] ?? ''));
        $r = PluginCatalog::update($url, $id);
        if (!$r['ok']) {
            Modlog::log($actor, 'plugin_update_refused', 'plugin', 0, mb_substr('catalog ' . $url . ' / ' . $id . ': ' . $r['error'], 0, 500));
            $_SESSION['flash_error'] = 'Plugin not updated. ' . $r['error'];
            redirect('/admin/plugins');
        }
        Modlog::log($actor, 'plugin_update', 'plugin', 0, $r['name'] . ' ' . $r['old'] . ' -> ' . $r['new'] . ' (source: catalog ' . $url . ')');
        $_SESSION['flash_ok'] = 'Plugin "' . $r['name'] . '" updated from ' . $r['old'] . ' to ' . $r['new'] . '. Its enabled state and settings are unchanged; run Database updates if the new version has migrations (a disabled plugin\'s run after you enable it).';
        redirect('/admin/plugins');
    }

    /** Drop the short cache so the next page view fetches every catalog again. */
    public function refresh(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/plugins');
        MfaController::requireRecent('/admin/plugins');
        PluginCatalog::clearCache();
        redirect('/admin/plugins');
    }

    private function save(string $value): void
    {
        Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)')
            ->execute(['plugin_catalogs', $value]);
    }
}
