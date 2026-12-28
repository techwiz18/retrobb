<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Operator-pinned plugin catalogs (issue #214, spec #68).
 *
 * A catalog is a JSON document: {"format":1,"plugins":[{id,name,version,
 * description,author,zip_url,sha256}, ...]}. Unknown fields are ignored; an
 * entry missing a required field is skipped and reported. Catalogs are
 * contacted only when a super administrator opens or refreshes the plugins
 * page. No catalog is configured by default.
 */
final class PluginCatalog
{
    public const FORMAT = 1;
    public const MAX_BODY = 524288;
    public const MAX_ENTRIES = 500;
    public const MAX_CATALOGS = 10;
    public const CACHE_SECONDS = 300;
    private const REQUIRED = ['id', 'name', 'version', 'description', 'author', 'zip_url', 'sha256'];

    public static function allowedUrl(string $url): bool
    {
        return Http::allowedUrl($url);
    }

    /** Whether catalog version $a is strictly greater than $b (a leading "v" is ignored). */
    public static function isNewer(string $a, string $b): bool
    {
        return version_compare(ltrim($a, 'v'), ltrim($b, 'v'), '>');
    }

    /** @return list<string> the configured catalog URLs, in stored order */
    public static function urls(): array
    {
        return self::split(setting('plugin_catalogs', ''));
    }

    /** @return list<string> */
    private static function split(string $raw): array
    {
        $out = [];
        foreach (preg_split('/\R/', $raw) ?: [] as $line) {
            $line = trim($line);
            if ($line !== '' && !in_array($line, $out, true)) {
                $out[] = $line;
            }
        }
        return $out;
    }

    /** Settings rule for plugin_catalogs: every line allowed, at most MAX_CATALOGS; null = reject. */
    public static function normalize(string $raw): ?string
    {
        $urls = self::split($raw);
        if (count($urls) > self::MAX_CATALOGS) {
            return null;
        }
        foreach ($urls as $u) {
            if (!self::allowedUrl($u)) {
                return null;
            }
        }
        return implode("\n", $urls);
    }

    /**
     * Parse one catalog document.
     * @return array{error:string,entries:list<array<string,string>>,skipped:list<string>}
     */
    public static function parse(string $body): array
    {
        $bad = static fn(string $e): array => ['error' => $e, 'entries' => [], 'skipped' => []];
        if (strlen($body) > self::MAX_BODY) {
            return $bad('The catalog is too large.');
        }
        $doc = json_decode($body, true);
        if (!is_array($doc) || array_is_list($doc)) {
            return $bad('The catalog is not valid JSON.');
        }
        if (($doc['format'] ?? null) !== self::FORMAT) {
            return $bad('Unsupported catalog format version (this board reads format ' . self::FORMAT . ').');
        }
        $list = $doc['plugins'] ?? null;
        if (!is_array($list) || !array_is_list($list)) {
            return $bad('The catalog has no "plugins" list.');
        }
        if (count($list) > self::MAX_ENTRIES) {
            return $bad('The catalog lists too many plugins (limit ' . self::MAX_ENTRIES . ').');
        }
        $entries = [];
        $skipped = [];
        foreach ($list as $i => $raw) {
            $label = is_array($raw) && isset($raw['id']) && is_scalar($raw['id']) ? mb_substr((string) $raw['id'], 0, 60) : '#' . ($i + 1);
            $entry = [];
            foreach (self::REQUIRED as $f) {
                $v = is_array($raw) ? ($raw[$f] ?? null) : null;
                if (!is_string($v) || trim($v) === '') {
                    $skipped[] = $label . ': missing "' . $f . '"';
                    continue 2;
                }
                $entry[$f] = trim($v);
            }
            if (!preg_match('/^[A-Za-z0-9_-]+$/', $entry['id'])) {
                $skipped[] = $label . ': id must use letters, digits, - and _';
            } elseif (!preg_match('/^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$/', $entry['version'])) {
                $skipped[] = $label . ': version must use letters, digits, . + _ - (max 64 characters)';
            } elseif (!preg_match('/^[0-9a-f]{64}$/i', $entry['sha256'])) {
                $skipped[] = $label . ': sha256 must be 64 hex characters';
            } elseif (!self::allowedUrl($entry['zip_url'])) {
                $skipped[] = $label . ': zip_url must be an https:// URL';
            } else {
                $entry['sha256'] = strtolower($entry['sha256']);
                $entries[] = $entry;
            }
        }
        return ['error' => '', 'entries' => $entries, 'skipped' => $skipped];
    }

    private static function cacheDir(): string
    {
        return dirname(__DIR__) . '/storage/cache';
    }

    private static function cacheFile(string $url): string
    {
        return self::cacheDir() . '/catalog-' . sha1($url) . '.json';
    }

    /** Drop every cached catalog (manual refresh, catalog removal). */
    public static function clearCache(): void
    {
        foreach (glob(self::cacheDir() . '/catalog-*.json') ?: [] as $f) {
            @unlink($f);
        }
    }

    /**
     * Fetch and parse one catalog. A good result is cached briefly; a failure
     * never is, and is returned as that catalog's own error.
     * @return array{error:string,entries:list<array<string,string>>,skipped:list<string>}
     */
    public static function fetchCatalog(string $url): array
    {
        $file = self::cacheFile($url);
        if (is_file($file) && filemtime($file) > time() - self::CACHE_SECONDS) {
            $cached = @file_get_contents($file);
            if (is_string($cached)) {
                $parsed = self::parse($cached);
                if ($parsed['error'] === '') {
                    return $parsed;
                }
            }
        }
        $r = Http::get($url, self::MAX_BODY);
        if (!$r['ok']) {
            return ['error' => $r['error'], 'entries' => [], 'skipped' => []];
        }
        $parsed = self::parse($r['body']);
        if ($parsed['error'] === '') {
            if (!is_dir(self::cacheDir()) && !@mkdir(self::cacheDir(), 0775, true) && !is_dir(self::cacheDir())) {
                error_log('RetroBB catalog cache: cannot create ' . self::cacheDir());
            } elseif (@file_put_contents($file, $r['body']) === false) {
                error_log('RetroBB catalog cache: cannot write ' . $file);
            }
        }
        return $parsed;
    }

    /**
     * Everything the plugins page shows about catalogs.
     * @return array{unavailable:string,catalogs:list<array{url:string,error:string,skipped:list<string>,entries:list<array<string,string>>}>}
     */
    public static function overview(): array
    {
        $urls = self::urls();
        $reason = Http::unavailableReason();
        $installed = [];
        foreach (Plugins::inventory() as $p) {
            $installed[$p['name']] = $p['version'];
        }
        $catalogs = [];
        foreach ($urls as $url) {
            $res = $reason === '' ? self::fetchCatalog($url) : ['error' => '', 'entries' => [], 'skipped' => []];
            foreach ($res['entries'] as &$e) {
                $have = $installed[$e['id']] ?? null;
                $e['installed_version'] = $have ?? '';
                $e['state'] = $have === null ? 'available'
                    : (self::isNewer($e['version'], $have) ? 'update' : 'installed');
            }
            unset($e);
            $catalogs[] = ['url' => $url] + $res;
        }
        return ['unavailable' => $reason, 'catalogs' => $catalogs];
    }

    /**
     * Download an entry's zip and verify its SHA-256 against the entry. The
     * verified bytes are written to a temp file the caller must unlink.
     * Nothing is left on disk on any failure.
     * @param array<string,string> $entry a parsed catalog entry (zip_url, sha256)
     * @return array{ok:bool,error:string,path:string}
     */
    public static function downloadVerified(array $entry): array
    {
        $fail = static fn(string $m): array => ['ok' => false, 'error' => $m, 'path' => ''];
        $r = Http::get($entry['zip_url'], PluginInstaller::MAX_ZIP_BYTES, 20);
        if (!$r['ok']) {
            return $fail('The plugin zip could not be downloaded. ' . $r['error']);
        }
        if (!hash_equals(strtolower($entry['sha256']), hash('sha256', $r['body']))) {
            return $fail('The downloaded zip\'s SHA-256 does not match the catalog entry, so it was discarded.');
        }
        $path = tempnam(sys_get_temp_dir(), 'rbbplug');
        if ($path === false || @file_put_contents($path, $r['body']) === false) {
            if ($path !== false) {
                @unlink($path);
            }
            return $fail('Could not write the downloaded zip to a temporary file.');
        }
        return ['ok' => true, 'error' => '', 'path' => $path];
    }

    /**
     * Resolve one entry of a configured catalog.
     * @return array{error:string,entry:array<string,string>}
     */
    public static function findEntry(string $catalogUrl, string $id): array
    {
        if (!in_array($catalogUrl, self::urls(), true)) {
            return ['error' => 'That is not a configured catalog.', 'entry' => []];
        }
        $res = self::fetchCatalog($catalogUrl);
        if ($res['error'] !== '') {
            return ['error' => 'The catalog could not be read. ' . $res['error'], 'entry' => []];
        }
        foreach ($res['entries'] as $e) {
            if ($e['id'] === $id) {
                return ['error' => '', 'entry' => $e];
            }
        }
        return ['error' => 'Plugin "' . mb_substr($id, 0, 60) . '" is not listed in that catalog.', 'entry' => []];
    }

    /**
     * Install a catalog entry: download, verify digest, stage, check identity,
     * move into plugins/ disabled. Never enables or loads anything (#28).
     * @return array{ok:bool,error:string,name:string}
     */
    public static function install(string $catalogUrl, string $id): array
    {
        $found = self::findEntry($catalogUrl, $id);
        if ($found['error'] !== '') {
            return ['ok' => false, 'error' => $found['error'], 'name' => ''];
        }
        if (!PluginInstaller::zipAvailable()) {
            return ['ok' => false, 'error' => 'This host has no zip extension, so zip install is unavailable.', 'name' => ''];
        }
        if (PluginInstaller::exists($id)) {
            return ['ok' => false, 'error' => 'A plugin folder named "' . $id . '" already exists, so nothing was installed.', 'name' => $id];
        }
        $dl = self::downloadVerified($found['entry']);
        if (!$dl['ok']) {
            return ['ok' => false, 'error' => $dl['error'], 'name' => ''];
        }
        try {
            return PluginInstaller::install($dl['path'], $id);
        } finally {
            @unlink($dl['path']);
        }
    }

    /**
     * Update an installed plugin from a catalog entry: only when the entry's
     * version is greater, then download, verify, stage, validate and swap.
     * Never enables, loads or migrates anything (#28).
     * @return array{ok:bool,error:string,name:string,old:string,new:string}
     */
    public static function update(string $catalogUrl, string $id): array
    {
        $fail = static fn(string $m, string $old = '', string $new = ''): array
            => ['ok' => false, 'error' => $m, 'name' => $id, 'old' => $old, 'new' => $new];
        $found = self::findEntry($catalogUrl, $id);
        if ($found['error'] !== '') {
            return $fail($found['error']);
        }
        $entry = $found['entry'];
        if (!PluginInstaller::zipAvailable()) {
            return $fail('This host has no zip extension, so zip update is unavailable.');
        }
        $dir = dirname(__DIR__) . '/plugins/' . $id;
        if (!PluginInstaller::exists($id) || !is_dir($dir) || is_link($dir)) {
            return $fail('Plugin "' . $id . '" is not installed, so there is nothing to update.');
        }
        $have = Plugins::inspect($dir)['version'];
        if (!self::isNewer($entry['version'], $have)) {
            return $fail('The catalog version ' . $entry['version'] . ' is not newer than the installed version ' . $have . '.', $have, $entry['version']);
        }
        $dl = self::downloadVerified($entry);
        if (!$dl['ok']) {
            return $fail($dl['error'], $have, $entry['version']);
        }
        try {
            $r = PluginInstaller::replace($dl['path'], $id, $have);
        } finally {
            @unlink($dl['path']);
        }
        return ['ok' => $r['ok'], 'error' => $r['error'], 'name' => $id, 'old' => $have, 'new' => $entry['version']];
    }
}
