<?php
declare(strict_types=1);

namespace RetroBB\Core;

/** One owner for plugin lifecycle (issue #46): which plugins are enabled,
 *  loading them, and flipping the flag. Issue #28 adds the manifest identity
 *  rule, default-off staging, and the one-time upgrade backfill. */
class Plugins
{
    /** Internal regime marker: set once the backfill has run. Before it
     *  exists a missing state row still means enabled (old boards). */
    private const BACKFILL_KEY = 'plugins_backfill_done';

    private static function root(): string
    {
        return dirname(__DIR__) . '/plugins';
    }

    /** One directory's verdict, shared by the loader and AdminCP. Validation
     *  reads plugin.json only; it never includes code to decide validity.
     *  @return array{name:string,dir:string,valid:bool,legacy:bool,reason:string,version:string,description:string,author:string} */
    public static function inspect(string $dir): array
    {
        $name = basename($dir);
        $out = [
            'name' => $name,
            'dir' => $dir,
            'valid' => false,
            'legacy' => false,
            'reason' => '',
            'version' => '',
            'description' => '',
            'author' => '',
        ];
        $manifest = $dir . '/plugin.json';
        if (!is_file($manifest)) {
            $out['reason'] = 'plugins/' . $name . ': plugin.json is missing.';
            return $out;
        }
        $json = @file_get_contents($manifest);
        if (!is_string($json)) {
            $out['reason'] = 'plugins/' . $name . ': plugin.json is unreadable.';
            return $out;
        }
        $data = json_decode($json);
        if (!$data instanceof \stdClass) {
            $out['reason'] = 'plugins/' . $name . ': plugin.json is not a JSON object.';
            return $out;
        }
        foreach (['version', 'description', 'author'] as $field) {
            $value = $data->$field ?? null;
            $out[$field] = is_scalar($value) ? (string) $value : '';
        }
        // shortcut: a missing id is accepted as the folder name for one
        // release so beta plugins keep loading; require the id next release.
        $declared = isset($data->id);
        $id = $declared ? $data->id : $name;
        if (!is_string($id) || trim($id) === '') {
            $out['reason'] = 'plugins/' . $name . ': plugin.json needs a non-empty string "id".';
            return $out;
        }
        $out['legacy'] = !$declared;
        if ($id !== $name) {
            $out['reason'] = 'plugins/' . $name . ': manifest id "' . $id
                . '" does not match folder name "' . $name
                . '"; rename the folder to "' . $id . '" or change the id to "' . $name . '".';
            return $out;
        }
        if (!is_file($dir . '/bootstrap.php')) {
            $out['reason'] = 'plugins/' . $name . ': bootstrap.php is missing.';
            return $out;
        }
        $out['valid'] = true;
        return $out;
    }

    /** Every plugin directory on disk, exactly once, sorted by folder name. */
    public static function inventory(): array
    {
        $out = [];
        foreach (glob(self::root() . '/*', GLOB_ONLYDIR) ?: [] as $dir) {
            $out[] = self::inspect($dir);
        }
        usort($out, fn(array $a, array $b): int => strcmp($a['name'], $b['name']));
        return $out;
    }

    /** @return array<string,int> name => enabled; [] when the table is not
     *  there yet (installer), which reads as every plugin at its default. */
    public static function states(): array
    {
        try {
            $states = [];
            foreach (Db::pdo()->query('SELECT name, enabled FROM plugins')->fetchAll() as $r) {
                $states[$r['name']] = (int) $r['enabled'];
            }
            return $states;
        } catch (\Throwable) {
            return []; // db not migrated yet (installer)
        }
    }

    /** Whether the one-time upgrade backfill has recorded itself. Before it
     *  exists a missing row means enabled, so old boards keep working. */
    public static function backfilled(): bool
    {
        try {
            $q = Db::pdo()->prepare('SELECT `value` FROM settings WHERE `key`=?');
            $q->execute([self::BACKFILL_KEY]);
            return (string) $q->fetchColumn() === '1';
        } catch (\Throwable) {
            return false; // db not migrated yet (installer)
        }
    }

    /** Missing row = the regime default: enabled before the backfill marker,
     *  disabled after it (new directories stage off). */
    public static function isEnabled(string $name, ?array $states = null, ?bool $backfilled = null): bool
    {
        $default = ($backfilled ?? self::backfilled()) ? 0 : 1;
        return (($states ?? self::states())[$name] ?? $default) !== 0;
    }

    /** Load one plugin's bootstrap regardless of its enabled state. Throws on
     *  failure, so the caller decides how loud that is. */
    public static function loadOne(string $name): void
    {
        $boot = self::root() . '/' . $name . '/bootstrap.php';
        if (is_file($boot)) {
            require_once $boot;
        }
    }

    /** Flip the flag in one atomic write, returning the state afterwards. The
     *  insert stores the flip of the effective default, so a first toggle under
     *  either regime lands on the opposite state; concurrent toggles each flip
     *  the row instead of read-write-back a stale value. */
    public static function toggle(string $name): bool
    {
        $pdo = Db::pdo();
        $first = self::backfilled() ? 1 : 0;
        $pdo->prepare('INSERT INTO plugins (name, enabled) VALUES (?, ?) ON DUPLICATE KEY UPDATE enabled = 1 - enabled')
            ->execute([$name, $first]);
        $cur = $pdo->prepare('SELECT enabled FROM plugins WHERE name=?');
        $cur->execute([$name]);
        return (int) $cur->fetchColumn() !== 0;
    }

    /** One-time upgrade shim (issue #28): every valid directory present while
     *  the marker is absent counts as already installed, so it gets an enabled
     *  row. Existing rows — including an admin's explicit off — are never
     *  touched, and once the marker exists later directories stage off. */
    public static function backfill(): void
    {
        if (self::backfilled()) {
            return;
        }
        $pdo = Db::pdo();
        $states = self::states();
        $insert = $pdo->prepare('INSERT IGNORE INTO plugins (name, enabled) VALUES (?, 1)');
        foreach (self::inventory() as $plugin) {
            if ($plugin['valid'] && !isset($states[$plugin['name']])) {
                $insert->execute([$plugin['name']]);
            }
        }
        $pdo->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)')
            ->execute([self::BACKFILL_KEY, '1']);
    }

    public static function load(): void
    {
        if (!is_dir(self::root())) {
            return;
        }
        $states = self::states();
        $backfilled = self::backfilled();
        foreach (self::inventory() as $plugin) {
            // Validate before the enabled check: a broken copy never loads,
            // even when its stored flag says on.
            if (!$plugin['valid'] || !self::isEnabled($plugin['name'], $states, $backfilled)) {
                continue;
            }
            try {
                self::loadOne($plugin['name']);
            } catch (\Throwable $t) {
                // never let a plugin whitescreen the board
                error_log('RetroBB plugin ' . $plugin['name'] . ' failed: ' . $t->getMessage());
            }
        }
    }
}
