<?php
declare(strict_types=1);

namespace RetroBB\Core;

/** Safe plugin zip intake (issue #213). One reusable seam: stageZip() unpacks
 *  an archive into a private staging folder and validates it like a
 *  hand-copied plugin; install() then moves it into plugins/. Nothing here
 *  loads a bootstrap, enables a plugin or fires a lifecycle hook (#28). The
 *  catalog install and update paths (#215) call stageZip() with a downloaded
 *  file instead of an upload. */
class PluginInstaller
{
    public const MAX_ENTRIES = 500;
    public const MAX_FILE_BYTES = 5 * 1024 * 1024;
    public const MAX_TOTAL_BYTES = 20 * 1024 * 1024;
    /** Upload ceiling before the host's own limits are applied. */
    public const MAX_ZIP_BYTES = 8 * 1024 * 1024;

    /** Whether this host can unpack zips at all. `plugin_zip_unavailable` in
     *  config.php simulates a host without ZipArchive (used by plugincheck). */
    public static function zipAvailable(): bool
    {
        return !config_value('plugin_zip_unavailable', false)
            && extension_loaded('zip') && class_exists(\ZipArchive::class);
    }

    /** Largest upload accepted: the board cap, clamped by what PHP allows. */
    public static function uploadLimit(): int
    {
        return php_upload_clamp(self::MAX_ZIP_BYTES);
    }

    /** Whether a plugin folder (or dangling link) of this name is already in plugins/. */
    public static function exists(string $name): bool
    {
        $target = self::pluginsDir() . '/' . $name;
        return file_exists($target) || is_link($target);
    }

    private static function pluginsDir(): string
    {
        return dirname(__DIR__) . '/plugins';
    }

    private static function stagingRoot(): string
    {
        return dirname(__DIR__) . '/storage/plugin-staging';
    }

    /** Unpack and validate a zip. On success `dir` is the staged plugin
     *  folder (caller must move or discard it via discard()).
     *  @return array{ok:bool,error:string,name:string,dir:string,work:string} */
    public static function stageZip(string $zipPath): array
    {
        $fail = static fn(string $m): array => ['ok' => false, 'error' => $m, 'name' => '', 'dir' => '', 'work' => ''];
        if (!self::zipAvailable()) {
            return $fail('This host has no zip extension, so zip install is unavailable. Copy the plugin folder into plugins/ by hand instead.');
        }
        $size = @filesize($zipPath);
        $head = (string) @file_get_contents($zipPath, false, null, 0, 4);
        if ($size === false || $size < 22 || $head !== "PK\x03\x04") {
            return $fail('That file is not a valid zip archive.');
        }
        $zip = new \ZipArchive();
        if ($zip->open($zipPath, \ZipArchive::RDONLY) !== true) {
            return $fail('That file is not a valid zip archive.');
        }
        try {
            [$top, $err] = self::inspectEntries($zip);
            if ($err !== '') {
                return $fail($err);
            }
            $work = self::stagingRoot() . '/' . bin2hex(random_bytes(8));
            if (!@mkdir($work, 0755, true) && !is_dir($work)) {
                return $fail('Could not create a staging folder under storage/.');
            }
            $err = self::extract($zip, $work);
            if ($err !== '') {
                self::removeTree($work);
                return $fail($err);
            }
        } finally {
            $zip->close();
        }
        $dir = $work . '/' . $top;
        $info = Plugins::inspect($dir);
        if (!$info['valid']) {
            self::removeTree($work);
            return $fail(preg_replace('#^plugins/#', 'Zip folder ', $info['reason']) ?? $info['reason']);
        }
        return ['ok' => true, 'error' => '', 'name' => $top, 'dir' => $dir, 'work' => $work];
    }

    /** Remove a staged tree (the `work` value from stageZip()). */
    public static function discard(string $work): void
    {
        self::removeTree($work);
        @rmdir(self::stagingRoot());
    }

    /** Stage, then move into plugins/. Refuses an existing folder. The new
     *  plugin gets an explicit disabled state row before its folder is moved
     *  into place, so staging never depends on the one-time backfill marker
     *  and no request can load the folder in between. A non-empty $expectName
     *  (the catalog entry id) must equal the zip's folder name.
     *  @return array{ok:bool,error:string,name:string} */
    public static function install(string $zipPath, string $expectName = ''): array
    {
        $st = self::stageZip($zipPath);
        if (!$st['ok']) {
            return ['ok' => false, 'error' => $st['error'], 'name' => ''];
        }
        if ($expectName !== '' && $st['name'] !== $expectName) {
            self::discard($st['work']);
            return ['ok' => false, 'name' => $st['name'], 'error' => 'The downloaded plugin\'s identity "' . $st['name'] . '" does not match the catalog entry id "' . $expectName . '", so nothing was installed.'];
        }
        $target = self::pluginsDir() . '/' . $st['name'];
        if (file_exists($target) || is_link($target)) {
            self::discard($st['work']);
            return ['ok' => false, 'error' => 'A plugin folder named "' . $st['name'] . '" already exists, so nothing was installed.', 'name' => $st['name']];
        }
        $state = Db::pdo();
        $prior = null;
        try {
            // Record the disabled state before the folder becomes visible: a
            // row-less directory reads as enabled before the one-time backfill
            // marker exists, so the two writes must happen in this order.
            $had = $state->prepare('SELECT enabled FROM plugins WHERE name=?');
            $had->execute([$st['name']]);
            $old = $had->fetchColumn();
            $prior = $old === false ? null : (int) $old;
            $state->prepare('INSERT INTO plugins (name, enabled) VALUES (?, 0) ON DUPLICATE KEY UPDATE enabled=0')
                ->execute([$st['name']]);
        } catch (\Throwable $t) {
            error_log('RetroBB plugin installer: could not record ' . $st['name'] . ' as disabled: ' . $t->getMessage());
            self::discard($st['work']);
            return ['ok' => false, 'error' => 'Could not record the plugin as disabled, so nothing was installed.', 'name' => $st['name']];
        }
        if (!@rename($st['dir'], $target)) {
            // Put the state row back the way it was before this attempt.
            try {
                if ($prior === null) {
                    $state->prepare('DELETE FROM plugins WHERE name=?')->execute([$st['name']]);
                } else {
                    $state->prepare('UPDATE plugins SET enabled=? WHERE name=?')->execute([$prior, $st['name']]);
                }
            } catch (\Throwable $t) {
                error_log('RetroBB plugin installer: could not restore the state row for ' . $st['name'] . ': ' . $t->getMessage());
            }
            self::logLast('install move into ' . $target);
            self::discard($st['work']);
            return ['ok' => false, 'error' => 'Could not move the plugin into plugins/ (is it writable?).', 'name' => $st['name']];
        }
        self::discard($st['work']);
        return ['ok' => true, 'error' => '', 'name' => $st['name']];
    }

    /** Replace an installed plugin's folder with a staged zip (issue #216).
     *  The zip is staged and validated first; then the old folder is renamed
     *  aside, the new one moved in and the old deleted only after that
     *  succeeds. On any failure the old folder is put back. Only files move:
     *  the state row, settings and migration records are never touched, and
     *  nothing is enabled, loaded or migrated (#28). `plugin_update_fail_swap`
     *  in config.php forces the swap to fail (used by plugincheck).
     *  A non-empty $installedVersion also refuses a zip whose own manifest
     *  version is not greater (a catalog can claim more than the zip ships).
     *  @return array{ok:bool,error:string,name:string} */
    public static function replace(string $zipPath, string $expectName, string $installedVersion = ''): array
    {
        $st = self::stageZip($zipPath);
        if (!$st['ok']) {
            return ['ok' => false, 'error' => $st['error'], 'name' => ''];
        }
        $fail = static function (string $m) use ($st): array {
            self::discard($st['work']);
            return ['ok' => false, 'error' => $m, 'name' => $st['name']];
        };
        if ($st['name'] !== $expectName) {
            return $fail('The downloaded plugin\'s identity "' . $st['name'] . '" does not match the catalog entry id "' . $expectName . '", so nothing was changed.');
        }
        $target = self::pluginsDir() . '/' . $expectName;
        if (!is_dir($target) || is_link($target)) {
            return $fail('Plugin "' . $expectName . '" is not installed as a folder, so nothing was changed.');
        }
        if ($installedVersion !== '') {
            $shipped = Plugins::inspect($st['dir'])['version'];
            if (!PluginCatalog::isNewer($shipped, $installedVersion)) {
                return $fail('The downloaded zip ships version ' . $shipped . ', which is not newer than the installed version ' . $installedVersion . ', so nothing was changed.');
            }
        }
        // Dot-prefixed, so the plugin scan (glob '/*') never lists the aside copy.
        $aside = self::pluginsDir() . '/.old-' . $expectName . '-' . bin2hex(random_bytes(4));
        if (!@rename($target, $aside)) {
            self::logLast('update: move aside ' . $target);
            return $fail('Could not move the old version aside (is plugins/ writable?). The old version was left in place.');
        }
        $moved = !config_value('plugin_update_fail_swap', false) && @rename($st['dir'], $target);
        if (!$moved) {
            self::logLast('update: move new version into ' . $target);
            if (!@rename($aside, $target)) {
                error_log('RetroBB plugin update: could not restore ' . $aside . ' to ' . $target);
                return $fail('Could not move the new version into place, and restoring the old one failed: it is saved at ' . basename($aside) . ' in plugins/.');
            }
            return $fail('Could not move the new version into place. The old version was restored.');
        }
        self::removeTree($aside);
        self::discard($st['work']);
        return ['ok' => true, 'error' => '', 'name' => $expectName];
    }

    /** Log why the last @-suppressed filesystem call failed. */
    private static function logLast(string $what): void
    {
        $e = error_get_last();
        error_log('RetroBB plugin installer: ' . $what . ' failed: ' . ($e['message'] ?? 'unknown cause'));
    }

    /** Layout and per-entry checks before anything touches the disk.
     *  @return array{0:string,1:string} [top folder, error] */
    private static function inspectEntries(\ZipArchive $zip): array
    {
        $n = $zip->numFiles;
        if ($n < 1) {
            return ['', 'The zip is empty.'];
        }
        if ($n > self::MAX_ENTRIES) {
            return ['', 'The zip has too many files (limit ' . self::MAX_ENTRIES . ').'];
        }
        $tops = [];
        $total = 0;
        for ($i = 0; $i < $n; $i++) {
            $st = $zip->statIndex($i);
            if ($st === false) {
                return ['', 'That file is not a valid zip archive.'];
            }
            $name = (string) $st['name'];
            if (!self::safeName($name)) {
                return ['', 'The zip contains an unsafe path ("' . self::printable($name) . '"), so it was refused.'];
            }
            $zip->getExternalAttributesIndex($i, $opsys, $attr);
            if ($opsys === \ZipArchive::OPSYS_UNIX && (($attr >> 16) & 0170000) === 0120000) {
                return ['', 'The zip contains a symbolic link ("' . self::printable($name) . '"), so it was refused.'];
            }
            $tops[explode('/', $name)[0]] = true;
            if (!str_contains(rtrim($name, '/'), '/') && !str_ends_with($name, '/')) {
                return ['', 'The zip must hold exactly one top-level folder named for the plugin, with no loose files beside it.'];
            }
            if ($st['size'] > self::MAX_FILE_BYTES) {
                return ['', 'A file in the zip is too large (limit ' . intdiv(self::MAX_FILE_BYTES, 1048576) . ' MB per file).'];
            }
            $total += (int) $st['size'];
            if ($total > self::MAX_TOTAL_BYTES) {
                return ['', 'The zip unpacks to too much data (limit ' . intdiv(self::MAX_TOTAL_BYTES, 1048576) . ' MB in total).'];
            }
        }
        if (count($tops) !== 1) {
            return ['', 'The zip must hold exactly one top-level folder named for the plugin.'];
        }
        $top = (string) array_key_first($tops);
        if (!preg_match('/^[A-Za-z0-9_-]+$/', $top)) {
            return ['', 'The top-level folder name "' . self::printable($top) . '" may only use letters, digits, "-" and "_".'];
        }
        return [$top, ''];
    }

    private static function safeName(string $name): bool
    {
        if ($name === '' || str_contains($name, "\0") || str_contains($name, '\\')
            || str_starts_with($name, '/') || preg_match('/^[A-Za-z]:/', $name)) {
            return false;
        }
        foreach (explode('/', $name) as $seg) {
            if ($seg === '..' || $seg === '.') {
                return false;
            }
        }
        return true;
    }

    private static function printable(string $s): string
    {
        return mb_substr(preg_replace('/[^\x20-\x7E]/', '?', $s) ?? '', 0, 80);
    }

    /** Stream each entry, counting real bytes: the declared size is not trusted. */
    private static function extract(\ZipArchive $zip, string $work): string
    {
        $total = 0;
        for ($i = 0; $i < $zip->numFiles; $i++) {
            $name = (string) $zip->getNameIndex($i);
            $dest = $work . '/' . rtrim($name, '/');
            if (str_ends_with($name, '/')) {
                @mkdir($dest, 0755, true);
                continue;
            }
            $parent = dirname($dest);
            if (!is_dir($parent) && !@mkdir($parent, 0755, true)) {
                return 'Could not write the staging folder.';
            }
            $in = $zip->getStream($name);
            $out = @fopen($dest, 'wb');
            if ($in === false || $out === false) {
                return 'Could not unpack "' . self::printable($name) . '".';
            }
            $file = 0;
            while (!feof($in)) {
                $chunk = fread($in, 65536);
                if ($chunk === false) {
                    break;
                }
                $file += strlen($chunk);
                $total += strlen($chunk);
                if ($file > self::MAX_FILE_BYTES || $total > self::MAX_TOTAL_BYTES) {
                    fclose($in);
                    fclose($out);
                    return 'The zip unpacks to more data than it declared, so it was refused.';
                }
                fwrite($out, $chunk);
            }
            fclose($in);
            fclose($out);
        }
        return '';
    }

    private static function removeTree(string $dir): void
    {
        if ($dir === '' || !is_dir($dir) || is_link($dir)) {
            return;
        }
        $items = new \RecursiveIteratorIterator(
            new \RecursiveDirectoryIterator($dir, \FilesystemIterator::SKIP_DOTS),
            \RecursiveIteratorIterator::CHILD_FIRST
        );
        foreach ($items as $item) {
            $item->isDir() && !$item->isLink() ? @rmdir($item->getPathname()) : @unlink($item->getPathname());
        }
        @rmdir($dir);
    }
}
