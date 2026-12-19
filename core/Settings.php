<?php
declare(strict_types=1);

namespace RetroBB\Core;

require_once __DIR__ . '/Theme.php';

/**
 * One definition per setting (issue #44): the default a fresh board seeds
 * plus the coercion/validation every reader and writer shares. Adding a
 * setting means adding one entry here — the migrator, feature flags and
 * per-page limits all read this list.
 *
 * Rule keys: page (AdminCP page that owns the key), default (seeded value),
 * int [min,max], bool, enum [allowed], text (max chars), url, http_url
 * (strict absolute http(s), empty allowed), catalog_urls (newline list of
 * allowed catalog URLs, see PluginCatalog), feature (alias feature() accepts).
 */
final class Settings
{
    public const DEFS = [
        'board_name' => ['page' => 'settings', 'default' => 'RetroBB', 'text' => 80],
        'board_tagline' => ['page' => 'theme', 'default' => 'An old-school forum for the modern web', 'text' => 200],
        'board_url' => ['page' => 'settings', 'default' => '', 'url' => true],
        'board_closed' => ['page' => 'settings', 'default' => '0', 'bool' => true],
        'board_closed_message' => ['page' => 'settings', 'default' => 'The board is closed for maintenance. Please check back soon.', 'text' => 500],
        'homepage_url' => ['page' => 'settings', 'default' => '', 'http_url' => true],
        'default_skin' => ['page' => 'features', 'default' => 'classic', 'enum' => ['classic', 'midnight', 'silver']],
        'default_theme' => ['page' => 'features', 'default' => 'auto', 'enum' => ['light', 'dark', 'auto']],
        'posts_per_page' => ['page' => 'settings', 'default' => '15', 'int' => [5, 50]],
        'topics_per_page' => ['page' => 'settings', 'default' => '25', 'int' => [5, 50]],
        'flood_seconds' => ['page' => 'settings', 'default' => '30', 'int' => [0, 2147483647]],
        'edit_window_mins' => ['page' => 'settings', 'default' => '30', 'int' => [0, 2147483647]],
        'delete_window_mins' => ['page' => 'settings', 'default' => '30', 'int' => [0, 2147483647]],
        'captcha_provider' => ['page' => 'spam', 'default' => 'honeypot', 'enum' => ['honeypot', 'builtin', 'turnstile', 'hcaptcha', 'recaptcha']],
        'captcha_sitekey' => ['page' => 'spam', 'default' => '', 'text' => 500],
        'captcha_secret' => ['page' => 'spam', 'default' => '', 'text' => 500],
        'mail_from' => ['page' => 'settings', 'default' => '', 'text' => 500],
        'feature_avatars_upload' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'avatars_upload'],
        'feature_avatars_link' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'avatars_link'],
        'avatar_max_kb' => ['page' => 'settings', 'default' => '100', 'int' => [10, 2048]],
        'avatar_max_width' => ['page' => 'settings', 'default' => '200', 'int' => [16, 2000]],
        'avatar_max_height' => ['page' => 'settings', 'default' => '200', 'int' => [16, 2000]],
        'feature_alerts' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'alerts'],
        'feature_pms' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'pms'],
        'feature_reactions' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'reactions'],
        'feature_mentions' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'mentions'],
        'skin_selector' => ['page' => 'features', 'default' => '1', 'bool' => true, 'feature' => 'skin_selector'],
        'theme_light' => ['page' => 'features', 'default' => '1', 'bool' => true],
        'theme_dark' => ['page' => 'features', 'default' => '1', 'bool' => true],
        'theme_auto' => ['page' => 'features', 'default' => '1', 'bool' => true],
        'mfa_policy' => ['page' => 'security', 'default' => 'off', 'enum' => ['off', 'admins', 'staff', 'everyone']],
        'theme_overrides' => ['page' => 'theme', 'default' => '', 'theme_doc' => true],
        'skin_label_classic' => ['page' => 'theme', 'default' => '', 'text' => 24],
        'skin_label_midnight' => ['page' => 'theme', 'default' => '', 'text' => 24],
        'skin_label_silver' => ['page' => 'theme', 'default' => '', 'text' => 24],
        'board_logo' => ['page' => 'theme', 'default' => '', 'text' => 100],
        // Operator-pinned plugin catalog URLs, one per line (issue #214). Empty
        // by default: a fresh board contacts nobody.
        'plugin_catalogs' => ['page' => 'plugins', 'default' => '', 'catalog_urls' => true],
        // Internal regime marker (issue #28): the plugin backfill in
        // bin/migrate.php sets it, so every migrated board has "1". No AdminCP
        // page owns it, so the settings forms can never write it.
        'plugins_backfill_done' => ['default' => '1'],
    ];

    /** Keys one AdminCP page owns: the only rows its form may write. */
    public static function forPage(string $page): array
    {
        return array_filter(self::DEFS, fn(array $def) => ($def['page'] ?? '') === $page);
    }

    /** key => seeded default, i.e. the rows a fresh board has. */
    public static function defaults(): array
    {
        static $out = null;
        if ($out === null) {
            $out = [];
            foreach (self::DEFS as $key => $def) {
                $out[$key] = (string) $def['default'];
            }
        }
        return $out;
    }

    /**
     * Validate/coerce a stored or submitted value. Unknown keys (plugins,
     * runtime caches such as update_latest) pass through untouched; a rule
     * that cannot be satisfied yields null so the caller can reject or fall
     * back to the default.
     */
    public static function coerce(string $key, string $raw): ?string
    {
        $def = self::DEFS[$key] ?? null;
        if ($def === null) {
            return $raw;
        }
        $raw = trim($raw);
        if (isset($def['int'])) {
            if (!preg_match('/^-?\d+$/', $raw)) {
                return (string) $def['default'];
            }
            return (string) max($def['int'][0], min($def['int'][1], (int) $raw));
        }
        if (!empty($def['bool'])) {
            return $raw === '1' ? '1' : '0';
        }
        if (isset($def['enum'])) {
            return in_array($raw, $def['enum'], true) ? $raw : null;
        }
        if (!empty($def['theme_doc'])) {
            // Only a validated override document may be stored — never raw text.
            if ($raw === '') {
                return '';
            }
            $doc = Theme::parse($raw);
            return $doc === null ? null : Theme::encode($doc);
        }
        if (!empty($def['catalog_urls'])) {
            return PluginCatalog::normalize($raw);
        }
        if (isset($def['text'])) {
            return mb_substr($raw, 0, $def['text']);
        }
        if (!empty($def['http_url'])) {
            // Absolute http(s) only: rejects relative paths, javascript: and
            // malformed addresses; empty means "no link".
            if ($raw === '') {
                return '';
            }
            return preg_match('#^https?://#i', $raw) && filter_var($raw, FILTER_VALIDATE_URL) !== false
                ? $raw
                : null;
        }
        if (!empty($def['url'])) {
            return $raw === '' || preg_match('#^https?://[^/]+#i', $raw) ? $raw : null;
        }
        return $raw;
    }

    /** Coerced integer read (per-page limits, windows, avatar caps). */
    public static function int(string $key): int
    {
        $fallback = (string) (self::DEFS[$key]['default'] ?? '0');
        return (int) (self::coerce($key, setting($key, $fallback)) ?? $fallback);
    }

    /** Setting key behind a feature name; unknown names keep the old prefix rule. */
    public static function featureKey(string $name): string
    {
        foreach (self::DEFS as $key => $def) {
            if (($def['feature'] ?? null) === $name) {
                return $key;
            }
        }
        return 'feature_' . $name;
    }
}
