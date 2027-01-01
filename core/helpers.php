<?php
declare(strict_types=1);

require_once __DIR__ . '/Settings.php';
require_once __DIR__ . '/ProxyTrust.php';

// Global helpers (no namespace for brevity in views).

/** Current package version. Bump on release; -dev/-beta suffixes sort below releases. */
const RETROBB_VERSION = '1.0.4';

/**
 * Inline SVG icon from the layout sprite. Decorative by default; pass $label
 * for a state icon so assistive tech still gets the meaning as text.
 */
function icon(string $name, string $label = ''): string
{
    $cls = in_array($name, ['folder', 'folder-new'], true) ? 'icon icon-folder' : 'icon';
    return '<svg class="' . $cls . '" aria-hidden="true" focusable="false"><use href="#i-' . e($name) . '"/></svg>'
        . ($label !== '' ? '<span class="icon-label">' . e($label) . '</span>' : '');
}

function e(?string $s): string
{
    return htmlspecialchars((string) $s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function redirect(string $url, int $code = 302): never
{
    // Choke point: never emit an off-site redirect, no matter what a caller
    // passes. Absolute URLs survive only when they point back at this host
    // (canonical-host 301s) or the configured board host; everything else
    // (protocol-relative, backslashes, schemes) collapses to '/'.
    if (preg_match('#^[a-z][a-z0-9+.-]*://#i', $url)) {
        $h = strtolower((string) parse_url($url, PHP_URL_HOST));
        $mine = strtolower(explode(':', (string) ($_SERVER['HTTP_HOST'] ?? ''))[0]);
        $boardHost = '';
        $boardUrl = setting('board_url', '');
        if ($boardUrl !== '' && preg_match('#^https?://#i', $boardUrl)) {
            $boardHost = strtolower((string) parse_url($boardUrl, PHP_URL_HOST));
        }
        if ($h === '' || ($h !== $mine && $h !== $boardHost)) {
            $url = '/';
        }
    } elseif (str_starts_with($url, '//') || str_contains($url, '\\') || preg_match('#^[a-z][a-z0-9+.-]*:#i', $url)) {
        $url = '/';
    }
    header('Location: ' . url($url), true, $code);
    exit;
}

/** Argon2id where available, bcrypt fallback for minimal shared hosts. */
function password_hash_safe(string $password): string
{
    // Test boards set password_hash_test_fast so logins do not spend ~150ms per hash.
    if (config_value('password_hash_test_fast', false) === true) {
        return (string) password_hash($password, PASSWORD_BCRYPT, ['cost' => 4]);
    }
    $algo = defined('PASSWORD_ARGON2ID') ? PASSWORD_ARGON2ID : PASSWORD_DEFAULT;
    $hash = password_hash($password, $algo);
    if ($hash === false) {
        // Last resort: bcrypt is always available.
        $hash = (string) password_hash($password, PASSWORD_DEFAULT);
    }
    return $hash;
}

/**
 * Send the page to the visitor now, so slow work that follows does not hold it
 * back. PHP-FPM and LiteSpeed close the connection; elsewhere the output is
 * flushed. The session is written and unlocked first. Nothing may be printed
 * or put in the session afterwards.
 */
function finish_response(): void
{
    ignore_user_abort(true);
    if (session_status() === PHP_SESSION_ACTIVE) {
        session_write_close();
    }
    foreach (['fastcgi_finish_request', 'litespeed_finish_request'] as $finish) {
        if (function_exists($finish)) {
            $finish();
            return;
        }
    }
    while (ob_get_level() > 0 && @ob_end_flush()) {
    }
    flush();
}

function setting(string $key, string $default = ''): string
{
    static $cache = null;
    if ($cache === null) {
        try {
            $pdo = \RetroBB\Core\Db::pdo();
            $rows = $pdo->query('SELECT `key`, `value` FROM settings')->fetchAll();
            $cache = [];
            foreach ($rows as $r) {
                $cache[$r['key']] = $r['value'];
            }
        } catch (Throwable $t) {
            $cache = [];
        }
    }
    return $cache[$key] ?? $default;
}

/** Plugin-namespaced settings read (issue #20): setting('<plugin>.<key>'). */
function plugin_setting(string $plugin, string $key, string $default = ''): string
{
    return setting($plugin . '.' . $key, $default);
}

function board_name(): string
{
    return setting('board_name', 'RetroBB');
}

/**
 * The single source of displayed skin names (issue #15): shipped defaults
 * merged with the per-skin label settings, truncated to the registry's short
 * maximum. setting() degrades to the shipped names when no database exists
 * yet (the installer's early steps), so this never needs a live board.
 */
function skin_labels(): array
{
    $labels = \RetroBB\Core\Theme::SHIPPED_LABELS;
    foreach ($labels as $id => $shipped) {
        $custom = trim(setting('skin_label_' . $id, ''));
        if ($custom !== '') {
            $labels[$id] = mb_substr($custom, 0, 24);
        }
    }
    return $labels;
}

/** Uploaded masthead logo URL (issue #15); '' means the shipped mark. Only
 *  names the app generated ever resolve, so the path cannot be steered. */
function board_logo_url(): string
{
    $f = setting('board_logo', '');
    return preg_match('/^logo_[A-Za-z0-9_-]+\.(png|jpe?g|webp)$/', $f) === 1
        ? url('/logos/' . $f) : '';
}

/**
 * True when a base-path prefix (no leading or trailing slash) is made of
 * URL-safe segments only: [A-Za-z0-9._~-]+, never empty, '.' or '..'. The
 * empty prefix is the root.
 */
function base_path_prefix_valid(string $prefix): bool
{
    if ($prefix === '') {
        return true;
    }
    foreach (explode('/', $prefix) as $segment) {
        if ($segment === '' || $segment === '.' || $segment === '..'
            || preg_match('/^[A-Za-z0-9._~-]+\z/', $segment) !== 1) {
            return false;
        }
    }
    return true;
}

/**
 * Base path: leading /, no trailing slash, '' when the board serves from the
 * domain root. Env wins over config.php's explicit base_path; otherwise derive
 * it from a recognized entry script URL so a package-root upload inside a site
 * folder works without configuration. CLI and unrecognized scripts detect ''.
 */
function base_path(): string
{
    static $cache = null;
    static $key = null;
    $env = getenv('RETROBB_BASE_PATH');
    $script = (string) ($_SERVER['SCRIPT_NAME'] ?? '');
    if ($env !== false) {
        $cacheKey = 'env:' . $env;
        $cfgFile = '';
        $cfgText = null;
    } else {
        $cfgFile = dirname(__DIR__) . '/config.php';
        // Key on config contents so in-process rewrites (and same-second,
        // same-size edits) are observed, without re-requiring it every call.
        $cfgText = is_file($cfgFile) ? (string) @file_get_contents($cfgFile) : null;
        $cacheKey = PHP_SAPI . ':' . $script . ':' . ($cfgText ?? '<none>');
    }
    if ($cache !== null && $key === $cacheKey) {
        return $cache;
    }
    $key = $cacheKey;
    if ($env !== false) {
        $raw = $env;
    } else {
        $raw = null;
        if ($cfgText !== null) {
            try {
                $cfg = require $cfgFile;
                if (is_array($cfg) && array_key_exists('base_path', $cfg)) {
                    $raw = (string) $cfg['base_path'];
                }
            } catch (\Throwable $e) {
                error_log('RetroBB base_path: could not read config.php: ' . $e->getMessage());
            }
        }
        if ($raw === null) {
            $raw = '';
            if (PHP_SAPI !== 'cli'
                && (preg_match('#^/(?:(.*)/)?public/(?:index|install)\.php\z#', $script, $m)
                    || preg_match('#^/(?:(.*)/)?(?:index|install)\.php\z#', $script, $m))) {
                $prefix = isset($m[1]) ? $m[1] : '';
                if (base_path_prefix_valid($prefix)) {
                    $raw = $prefix;
                }
            }
        }
    }
    $normal = '/' . trim((string) $raw, '/');
    $cache = $normal === '/' ? '' : $normal;
    return $cache;
}

/**
 * Read one scalar from config.php. Cached per request; a missing or
 * unreadable config yields the default instead of throwing (pre-install
 * requests boot before there is a database).
 */
function config_value(string $key, mixed $default = null): mixed
{
    static $cfg = null;
    if ($cfg === null) {
        try {
            $loaded = require dirname(__DIR__) . '/config.php';
            $cfg = is_array($loaded) ? $loaded : [];
        } catch (\Throwable) {
            $cfg = [];
        }
    }
    return $cfg[$key] ?? $default;
}

/**
 * The one place proxy configuration, the request and the Board URL meet
 * (spec #108). Resolved values go into core/ProxyTrust.php; nothing outside
 * this accessor reads them for a trust decision. One instance per request, so
 * the redirect check, the cookie flag and the dashboard cannot disagree. The
 * CLI suites mutate $_SERVER between calls in one process, so a changed array
 * rebuilds it — within a real request that cannot happen.
 */
function proxy_trust(): \RetroBB\Core\ProxyTrust
{
    static $config = null;
    static $trust = null;
    static $server = null;
    if ($config === null) {
        $env = static fn (string $name, string $key, mixed $default = '') =>
            ($value = getenv($name)) === false ? config_value($key, $default) : $value;
        $config = [
            'header' => trim((string) $env('RETROBB_PROXY_HEADER', 'trusted_proxy_header')),
            'secret' => trim((string) $env('RETROBB_PROXY_SECRET', 'trusted_proxy_secret')),
            'secret_header' => trim((string) $env('RETROBB_PROXY_SECRET_HEADER', 'trusted_proxy_secret_header')),
            'allowlist' => trim((string) $env('RETROBB_TRUSTED_PROXY_IPS', 'trusted_proxy_ips')),
            'legacy_header' => filter_var(
                $env('RETROBB_TRUST_LEGACY_PROXY_HEADER', 'trust_legacy_proxy_header', false),
                FILTER_VALIDATE_BOOLEAN
            ),
        ];
    }
    if ($trust === null || $server !== $_SERVER) {
        $server = $_SERVER;
        $trust = new \RetroBB\Core\ProxyTrust($config, $server, setting('board_url', ''));
    }
    return $trust;
}

/**
 * Whether this request is exempt from the canonical-host 301 (issue #8): the
 * configured forwarded header's first value must be the board's canonical host
 * (or host:port when the Board URL names a port), and the request must come
 * from a trusted proxy. Client IPs are deliberately not rewritten: throttles,
 * CAPTCHA and audit logs keep using REMOTE_ADDR. Policy lives in
 * core/ProxyTrust.php (ADR 0002).
 */
function canonical_host_exempt(): bool
{
    return proxy_trust()->hostExempt();
}

/**
 * Whether this request arrived over HTTPS. Delegates to the ProxyTrust module,
 * whose rules keep this behaviour: direct HTTPS wins; a proxy may only speak
 * for the protocol when the request is genuinely from a trusted proxy — a
 * valid credential, or a direct peer in a non-empty trusted_proxy_ips list.
 * The forwarded protocol must be single-valued: a proxy that appends instead
 * of overwriting gives the visitor the first word, and trusting `https, http`
 * would let them force the Secure flag. The temporary legacy header flag
 * deliberately does not apply here.
 */
function request_is_https(): bool
{
    return proxy_trust()->https();
}

/**
 * True when the request already addresses the canonical URL. Compares
 * base-relative paths (subpath deploys) and ignores pagination suffixes,
 * so both /topic/x and /forum/topic/x match without redirect loops. The
 * prefix itself is decided only by Router::stripBase().
 */
function is_canonical(string $canonical): bool
{
    $path = (string) strtok(\RetroBB\Core\Router::currentPath(), '?');
    $path = (string) preg_replace('#/page-\d+$#', '', $path);
    return (\RetroBB\Core\Router::stripBase($path) ?? $path)
        === (\RetroBB\Core\Router::stripBase($canonical) ?? $canonical);
}

/**
 * Single choke point for every URL the app emits. Absolute URLs pass
 * through; anything already carrying the prefix is left alone (idempotent),
 * so Referer-derived paths stay valid.
 */
function url(string $path): string
{
    if (preg_match('#^https?://#i', $path)) {
        return $path;
    }
    $base = base_path();
    // Compare the path portion only: '?picked=…' style queries must not
    // defeat the already-prefixed check (that doubled /forum once).
    $onlyPath = explode('?', $path, 2)[0];
    if ($base !== '' && ($onlyPath === $base || str_starts_with($onlyPath, $base . '/'))) {
        return $path;
    }
    return $base . '/' . ltrim($path, '/');
}

/**
 * Release check against GitHub (Releases::scan decides what counts). Cached
 * 24h in settings; never fatal (offline hosts, disabled URL wrappers, and API
 * hiccups all degrade to 'unknown'). Returns [latest|null, upToDate|null,
 * newer|null]: the newest release on this board's own line, whether the board
 * has it, and the newest of any later line.
 */
function update_check(): array
{
    // A cached answer belongs to the version that asked for it.
    $mine = setting('update_checked_for', '') === RETROBB_VERSION;
    $cached = $mine ? setting('update_latest', '') : '';
    $cachedNewer = $mine ? setting('update_newer', '') : '';
    $answer = static function (string $latest, string $newer): array {
        return [
            $latest !== '' ? $latest : null,
            $latest !== '' ? version_compare(ltrim(RETROBB_VERSION, 'v'), ltrim($latest, 'v'), '>=') : null,
            $newer !== '' ? $newer : null,
        ];
    };
    if ($mine && (int) setting('update_checked_at', '0') > time() - 86400) {
        return $answer($cached, $cachedNewer);
    }
    $found = \RetroBB\Core\Releases::scan(static function (int $n): ?array {
        $body = fetch_release_page($n);
        $data = $body !== null ? json_decode($body, true) : null;
        return is_array($data) ? $data : null;
    }, RETROBB_VERSION);
    try {
        $pdo = \RetroBB\Core\Db::pdo();
        $up = $pdo->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
        if ($found !== null) {
            $up->execute(['update_latest', (string) $found['latest']]);
            $up->execute(['update_newer', (string) $found['newer']]);
            $up->execute(['update_checked_at', (string) time()]);
        } else {
            // Remember the failure for an hour so an offline host does not
            // stall every dashboard load on two 5s timeouts.
            if (!$mine) {
                $up->execute(['update_latest', '']);
                $up->execute(['update_newer', '']);
            }
            $up->execute(['update_checked_at', (string) (time() - 86400 + 3600)]);
        }
        $up->execute(['update_checked_for', RETROBB_VERSION]);
    } catch (\Throwable $t) {
        error_log('RetroBB update check: could not cache the answer: ' . $t->getMessage());
    }
    return $found !== null
        ? $answer((string) $found['latest'], (string) $found['newer'])
        : $answer($cached, $cachedNewer);
}

/** One page of the project's releases list, or null if it could not be read. */
function fetch_release_page(int $page): ?string
{
    $url = 'https://api.github.com/repos/techwiz18/retrobb/releases?per_page=100&page=' . $page;
    // Only a 200 counts: a 403 rate-limit or 404 body is valid JSON too.
    $code = 0;
    if (ini_get('allow_url_fopen')) {
        $ctx = stream_context_create(['http' => ['timeout' => 5, 'ignore_errors' => true, 'header' => "User-Agent: RetroBB\r\nAccept: application/json\r\n"]]);
        $body = @file_get_contents($url, false, $ctx);
        if (isset($http_response_header[0]) && preg_match('~\s(\d{3})\b~', $http_response_header[0], $m)) {
            $code = (int) $m[1];
        }
        if ($body !== false && $code === 200) {
            return $body;
        }
    }
    if (function_exists('curl_init')) {
        $ch = curl_init($url);
        curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 5, CURLOPT_FOLLOWLOCATION => true, CURLOPT_USERAGENT => 'RetroBB', CURLOPT_HTTPHEADER => ['Accept: application/json']]);
        $body = curl_exec($ch);
        $code = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
        curl_close($ch);
        if (is_string($body) && $code === 200) {
            return $body;
        }
    }
    error_log('RetroBB update check: could not read ' . $url
        . ($code > 0 ? ' (HTTP ' . $code . ')' : ' (no reply)'));
    return null;
}

/** The noun for a count: "post" for one, otherwise "posts" (#349). */
function noun(int $count, string $singular): string
{
    return $count === 1 ? $singular : $singular . 's';
}

/** Board-wide feature flag (definitions in core/Settings.php). Unknown features default ON (opt-out model). */
function feature(string $name): bool
{
    $key = \RetroBB\Core\Settings::featureKey($name);
    $default = \RetroBB\Core\Settings::defaults()[$key] ?? '1';
    return setting($key, $default) === '1';
}

/** Which theme modes (light/dark/auto) the owner lets users pick. Never empty. */
function allowed_themes(): array
{
    $out = [];
    foreach (['light', 'dark', 'auto'] as $t) {
        if (setting('theme_' . $t, '1') === '1') {
            $out[] = $t;
        }
    }
    return $out ?: ['auto'];
}

/** Cookie preference validated against an allowlist, else the default. */
function cookie_choice(string $cookie, array $allowed, string $default): string
{
    $v = $_COOKIE[$cookie] ?? $default;
    return in_array($v, $allowed, true) ? $v : $default;
}

function skin(): string
{
    $skins = \RetroBB\Core\Settings::DEFS['default_skin']['enum'];
    $d = setting('default_skin', $skins[0]);
    $d = in_array($d, $skins, true) ? $d : $skins[0];
    if (!feature('skin_selector')) {
        return $d;
    }
    return cookie_choice('retrobb_skin', $skins, $d);
}

function theme(): string
{
    $allowed = allowed_themes();
    $fallback = setting('default_theme', 'auto');
    if (!in_array($fallback, $allowed, true)) {
        $fallback = in_array('auto', $allowed, true) ? 'auto' : $allowed[0];
    }
    $t = cookie_choice('retrobb_theme', ['light', 'dark', 'auto'], $fallback);
    return in_array($t, $allowed, true) ? $t : $fallback;
}

function canonical_url(string $path): string
{
    // Prefer the configured board URL when the owner set one at install.
    $base = rtrim(setting('board_url', ''), '/');
    if ($base !== '' && preg_match('#^https?://#i', $base)) {
        // board_url may itself carry the subpath (https://hub/forum after
        // cutover) while app paths already include the base prefix — never
        // double it, but still add it for paths that lack it (e.g. mail
        // links built from bare paths).
        $parts = parse_url($base);
        $origin = ($parts['scheme'] ?? 'http') . '://' . ($parts['host'] ?? '');
        if (isset($parts['port'])) {
            $origin .= ':' . $parts['port'];
        }
        // A host-only board_url on a subfolder deploy still needs the base
        // path, exactly as the relative branch below adds it.
        $prefix = rtrim($parts['path'] ?? '', '/');
        if ($prefix === '') {
            $prefix = base_path();
        }
        $pathOnly = explode('?', $path, 2)[0];
        if ($prefix !== '' && $pathOnly !== $prefix && !str_starts_with($pathOnly, $prefix . '/')) {
            $path = $prefix . '/' . ltrim($path, '/');
        }
        return $origin . $path;
    }
    // No board_url: return a base-prefixed RELATIVE URL. Never build absolute
    // links from the request Host (issue #13 / H1): a spoofed Host would
    // otherwise poison canonical tags and password-reset links. Callers that
    // need a real origin must use canonical_absolute_url() and cope with ''
    // (not configured).
    $bp = base_path();
    if ($bp !== '' && $path !== $bp && !str_starts_with(explode('?', $path, 2)[0], $bp . '/')) {
        $path = $bp . '/' . ltrim($path, '/');
    }
    return $path;
}

/**
 * Absolute URL for mail/feeds, or '' when board_url is not configured. Never
 * falls back to the request Host (H1) — a blank result means the caller must
 * refuse to emit the link rather than trusting whatever Host the client sent.
 */
function canonical_absolute_url(string $path): string
{
    $base = rtrim(setting('board_url', ''), '/');
    if ($base === '' || !preg_match('#^https?://#i', $base)) {
        return '';
    }
    return canonical_url($path);
}

/**
 * One display rule for stored timestamps: past stamps under 30 days read
 * relative, while older and future/deadline stamps render as exact local time.
 */
function time_html(string $datetime): string
{
    $datetime = trim($datetime);
    if ($datetime === '') {
        return '';
    }
    try {
        $t = new DateTime($datetime);
    } catch (Throwable) {
        // Unparseable input (e.g. legacy garbage in the column): show
        // nothing rather than echoing the raw value back into the page.
        return '';
    }
    $diff = time() - $t->getTimestamp();
    if ($diff >= 0 && $diff < 86400 * 30) {
        if ($diff < 60) {
            return 'just now';
        }
        if ($diff < 3600) {
            return (int) floor($diff / 60) . ' min ago';
        }
        if ($diff < 86400) {
            return (int) floor($diff / 3600) . ' hr ago';
        }
        $d = (int) floor($diff / 86400);
        return $d . ' day' . ($d > 1 ? 's' : '') . ' ago';
    }
    return local_time_html($datetime);
}

/** A calendar date without a time, for facts such as Joined ("Oct 11, 2026"). */
function date_only_html(string $datetime): string
{
    $datetime = trim($datetime);
    if ($datetime === '') {
        return '';
    }
    try {
        $t = new DateTime($datetime);
    } catch (Throwable) {
        return '';
    }
    return e($t->format('M j, Y'));
}

/**
 * An exact date and time as HTML: a <time> that forum.js rewrites in the
 * reader's own timezone, with text naming the board's timezone for a reader
 * without JavaScript. Stored stamps are in PHP's default timezone.
 */
function local_time_html(string $datetime): string
{
    $t = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s', $datetime);
    if ($t === false) {
        // Not a stamp (a hand edit or an import): there is no instant to convert.
        return e($datetime);
    }
    $zone = $t->format('T');
    if (preg_match('/^[+-]/', $zone) === 1) {
        // Zones without an abbreviation format as a bare offset.
        $zone = 'UTC' . $zone;
    }
    $utc = $t->setTimezone(new DateTimeZone('UTC'))->format('Y-m-d\TH:i:s\Z');
    return '<time datetime="' . $utc . '" data-local-time>' . e($t->format('M j, Y, g:i A') . ' ' . $zone) . '</time>';
}

/** How long a ban lasts, as HTML: "until <time>", or $permanent (plain text). */
function ban_term_html(array $ban, string $permanent = 'permanently'): string
{
    return !empty($ban['expires_at']) ? 'until ' . local_time_html((string) $ban['expires_at']) : e($permanent);
}

/** Parse a php.ini shorthand byte value (128M, 8M, 512K). 0 = unlimited. */
function php_shorthand_bytes(string $v): int
{
    $v = trim($v);
    if ($v === '' || $v === '-1') {
        return 0;
    }
    $unit = strtolower(substr($v, -1));
    $num = (float) $v;
    if (ctype_digit($unit)) {
        return (int) $num;
    }
    return (int) ($num * match ($unit) {
        'g' => 1024 * 1024 * 1024,
        'm' => 1024 * 1024,
        'k' => 1024,
        default => 1,
    });
}

/** A board upload cap clamped by what PHP allows (upload_max_filesize, post_max_size). */
function php_upload_clamp(int $bytes): int
{
    foreach ([ini_get('upload_max_filesize'), ini_get('post_max_size')] as $h) {
        $cap = is_string($h) ? php_shorthand_bytes($h) : 0;
        if ($cap > 0) {
            $bytes = min($bytes, $cap);
        }
    }
    return $bytes;
}

/**
 * Effective avatar limits: admin caps clamped by what the host allows
 * (upload_max_filesize / post_max_size win — the admin UI says so).
 * @return array{bytes:int, width:int, height:int}
 */
function avatar_limits(): array
{
    return [
        'bytes' => php_upload_clamp(\RetroBB\Core\Settings::int('avatar_max_kb') * 1024),
        'width' => \RetroBB\Core\Settings::int('avatar_max_width'),
        'height' => \RetroBB\Core\Settings::int('avatar_max_height'),
    ];
}

/**
 * Whether uploaded avatars can be resized server-side (PHP GD). Shared
 * hosts without GD fall back to rejecting over-dimension uploads.
 */
function avatar_resize_available(): bool
{
    return extension_loaded('gd') && function_exists('imagecreatetruecolor')
        && function_exists('imagecopyresampled') && function_exists('imagecreatefromjpeg')
        && function_exists('imagecreatefrompng') && function_exists('imagecreatefromgif')
        && function_exists('imagejpeg') && function_exists('imagepng') && function_exists('imagegif');
}

/**
 * Is this a direct image link? The extension must terminate the PATH —
 * query-string tricks (?x=.jpg) and fragments (#x.jpg) don't count, so a
 * "linked avatar" can't hide a tracking/beacon URL behind an extension.
 */
function avatar_link_ok(string $url): bool
{
    if (!preg_match('#^https?://[^/]+/.+#i', $url)) {
        return false;
    }
    $path = parse_url($url, PHP_URL_PATH) ?? '';
    return (bool) preg_match('#\.(jpe?g|png|gif|webp|avif)$#i', $path);
}

/**
 * Avatar <img> for uploads/links, initial-letter fallback otherwise.
 * Missing keys (pre-avatar schema) safely fall back to the initial.
 * $size: 'post' (caps), 'profile' (caps), 'mini' (half caps, 24–64px list
 * thumb). Bool kept for back-compat (true = profile).
 */
function avatar_html(array $user, bool|string $size = 'post'): string
{
    $kind = $user['avatar_kind'] ?? 'none';
    $src = '';
    if ($kind === 'upload' && isset($user['avatar_file']) && preg_match('#^[A-Za-z0-9_-]+\.(jpg|jpeg|png|gif)$#', (string) $user['avatar_file'])) {
        $src = url('/avatars/' . $user['avatar_file']);
    } elseif ($kind === 'link' && isset($user['avatar_url']) && avatar_link_ok((string) $user['avatar_url'])) {
        $src = $user['avatar_url'];
    }
    if ($size === true) {
        $size = 'profile';
    } elseif ($size === false) {
        $size = 'post';
    }
    $cls = $size === 'profile' ? 'avatarimg avatar-lg' : 'avatarimg';
    // Display size follows the admin's max dimensions (uploads are shrunk
    // to fit on the way in) — identical in posts and on profiles; minis
    // render at half caps for dense lists like the members index.
    // Width + aspect-ratio (never fixed height) so narrow columns and the
    // max-width guard can shrink without distortion.
    $lim = avatar_limits();
    $w = (int) $lim['width'];
    $h = (int) $lim['height'];
    if ($size === 'mini') {
        $w = max(24, min(64, (int) floor($w / 2)));
        $h = max(24, min(64, (int) floor($h / 2)));
    }
    // Images render at the configured size with aspect preserved (the
    // postbit column scales from the same caps, so nothing spills); the
    // max-width guard only bites on viewports narrower than the layout.
    if ($src !== '') {
        return '<img class="' . $cls . '" style="width:' . $w . 'px;aspect-ratio:' . $w . '/' . $h . '" src="' . e($src) . '" alt="" loading="lazy">';
    }
    $name = (string) ($user['username'] ?? '?');
    $hue = abs(crc32($name)) % 360;
    $initial = mb_strtoupper(mb_substr($name, 0, 1));
    $lg = $size === 'profile' ? ' avatar-lg' : '';
    // design-exempt(avatar-hue): the one computed colour; the hygiene guard proves its worst hue (3:1).
    // The glyph size lives in CSS (.avatar-ch, 46% of the box's short side) so it follows the
    // rendered box; an inline px size survived the phone breakpoint and overflowed it (#142).
    $box = 'width:' . $w . 'px;aspect-ratio:' . $w . '/' . $h;
    return '<span class="avatar' . $lg . '" style="' . $box . ';color:#fff;background:hsl(' . $hue . ',45%,38%)"><span class="avatar-ch">' . e($initial) . '</span></span>';
}

/**
 * Page-level hook (issue #23): announce, once per page render, the user ids
 * that page is about to display. Fires after the page's collections load and
 * before the view, so listeners can batch-load before the first row renders.
 * Contexts are a closed set: home, forum, topic, members, search, messages.
 * Ids arrive as distinct positive integers (guest id 0 dropped, order
 * unspecified); listeners are observers and must not change the response.
 */
function page_users(string $context, array $ids): void
{
    $clean = [];
    foreach ($ids as $id) {
        if ((int) $id > 0) {
            $clean[(int) $id] = true;
        }
    }
    \RetroBB\Core\Hooks::do_action('page_users', $context, array_keys($clean));
}

/**
 * Username output with the post_username_html filter applied everywhere
 * (issue #21 — was topic-only). $user needs user_id (or id) + username at
 * minimum; extra keys ride along as filter context. $link=false for plain
 * spots (breadcrumbs, titles) where a profile link doesn't belong.
 */
function username_html(array $user, bool $link = true): string
{
    $id = (int) ($user['user_id'] ?? $user['id'] ?? 0);
    $name = (string) ($user['username'] ?? '?');
    $html = ($link && $id > 0)
        ? '<a href="' . e(\RetroBB\Core\Slug::memberUrl(['id' => $id, 'username' => $name])) . '">' . e($name) . '</a>'
        : e($name);
    return \RetroBB\Core\Hooks::apply_filters('post_username_html', $html, $user);
}
