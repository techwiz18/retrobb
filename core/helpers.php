<?php
declare(strict_types=1);

require_once __DIR__ . '/Settings.php';
require_once __DIR__ . '/ProxyTrust.php';

// Global helpers (no namespace for brevity in views).

/** Current package version. Bump on release; -dev/-beta suffixes sort below releases. */
const RETROBB_VERSION = '0.7.0-beta.3';

function e(?string $s): string
{
    return htmlspecialchars((string) $s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function redirect(string $url, int $code = 302): void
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
    $algo = defined('PASSWORD_ARGON2ID') ? PASSWORD_ARGON2ID : PASSWORD_DEFAULT;
    $hash = password_hash($password, $algo);
    if ($hash === false) {
        // Last resort: bcrypt is always available.
        $hash = (string) password_hash($password, PASSWORD_DEFAULT);
    }
    return $hash;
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
 * Subpath deployment prefix (reverse-proxy setups): leading /, no trailing
 * slash, '' when the board serves from the domain root. Env wins over
 * config.php; never written by the installer.
 */
function base_path(): string
{
    static $cache = null;
    if ($cache !== null) {
        return $cache;
    }
    $raw = getenv('RETROBB_BASE_PATH');
    if ($raw === false) {
        try {
            $cfg = require dirname(__DIR__) . '/config.php';
            $raw = $cfg['base_path'] ?? '';
        } catch (\Throwable) {
            $raw = '';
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
 * this accessor reads them for a trust decision. The live $_SERVER is read on
 * every call because the CLI suites mutate it between calls in one process,
 * and within a real request it cannot change.
 */
function proxy_trust(): \RetroBB\Core\ProxyTrust
{
    static $config = null;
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
    return new \RetroBB\Core\ProxyTrust($config, $_SERVER, setting('board_url', ''));
}

/** Configured forwarded-header name (env wins over config.php). */
function proxy_header_name(): string
{
    $name = getenv('RETROBB_PROXY_HEADER');
    return trim((string) ($name === false ? config_value('trusted_proxy_header', '') : $name));
}

/** Configured proxy credential; empty disables credential mode. */
function proxy_secret(): string
{
    $secret = getenv('RETROBB_PROXY_SECRET');
    return trim((string) ($secret === false ? config_value('trusted_proxy_secret', '') : $secret));
}

/** Header carrying the proxy credential (must be set with proxy_secret()). */
function proxy_secret_header_name(): string
{
    $name = getenv('RETROBB_PROXY_SECRET_HEADER');
    return trim((string) ($name === false ? config_value('trusted_proxy_secret_header', '') : $name));
}

/** True when the credential header exactly matches the configured secret. A
 *  configured secret with no header name fails closed rather than downgrading
 *  to the IP allowlist. */
function proxy_credential_valid(): bool
{
    $secret = proxy_secret();
    $header = proxy_secret_header_name();
    if ($secret === '' || $header === '') {
        return false;
    }
    $value = trim((string) ($_SERVER['HTTP_' . strtoupper(str_replace('-', '_', $header))] ?? ''));
    return $value !== '' && hash_equals($secret, $value);
}

/** Explicit one-release escape hatch for a pre-#8 allowlist-less proxy. */
function proxy_legacy_header_allowed(): bool
{
    $raw = getenv('RETROBB_TRUST_LEGACY_PROXY_HEADER');
    return filter_var(
        $raw === false ? config_value('trust_legacy_proxy_header', false) : $raw,
        FILTER_VALIDATE_BOOLEAN
    );
}

/** Whether this request is sent by a trusted proxy: a valid credential, or a
 *  direct peer inside a non-empty trusted_proxy_ips list. The legacy flag
 *  never enables forwarded-protocol trust, only the canonical-host exemption. */
function proxy_request_trusted(): bool
{
    if (proxy_secret() !== '') {
        return proxy_credential_valid();
    }
    $ranges = proxy_ranges();
    if ($ranges === null || $ranges === []) {
        return false;
    }
    return peer_is_trusted_proxy();
}

/**
 * Parsed trusted_proxy_ips ranges, once per request. A bare address is its
 * own /32 or /128. Null means the list is malformed: one bad entry must fail
 * the whole list closed, never be skipped — skipping is how a typo ends up
 * trusting everyone instead of nobody.
 *
 * @internal Use canonical_host_exempt() (or the dashboard's malformed check).
 * @return array<int, array{0: string, 1: int}>|null
 */
function proxy_ranges(): ?array
{
    static $done = false;
    static $ranges = [];
    if ($done) {
        return $ranges;
    }
    $done = true;
    $raw = getenv('RETROBB_TRUSTED_PROXY_IPS');
    $raw = trim((string) ($raw === false ? config_value('trusted_proxy_ips', '') : $raw));
    if ($raw === '') {
        return $ranges;
    }
    $ranges = [];
    foreach (explode(',', $raw) as $entry) {
        $entry = trim($entry);
        $bits = null;
        $addr = $entry;
        if (str_contains($entry, '/')) {
            [$addr, $bits] = explode('/', $entry, 2);
        }
        $bin = @inet_pton($addr);
        $max = $bin === false ? -1 : strlen($bin) * 8;
        // Canonical prefix only: no sign, no leading zeros, no oversized value.
        if ($bin === false
            || ($bits !== null && (!preg_match('/^(?:0|[1-9][0-9]*)$/', $bits) || (int) $bits > $max))) {
            error_log('RetroBB: trusted_proxy_ips entry "' . $entry
                . '" is not a valid IP address or CIDR range — no proxy is trusted.');
            $ranges = null;
            return null;
        }
        $ranges[] = [$bin, $bits === null ? $max : (int) $bits];
    }
    return $ranges;
}

/** Whether $ip (binary) falls inside the binary range started at $net. */
function proxy_range_matches(string $net, string $ip, int $bits): bool
{
    if (strlen($net) !== strlen($ip)) {
        return false;
    }
    if ($bits === 0) {
        return true;
    }
    $bytes = intdiv($bits, 8);
    if (substr($net, 0, $bytes) !== substr($ip, 0, $bytes)) {
        return false;
    }
    $remainder = $bits % 8;
    if ($remainder === 0) {
        return true;
    }
    $mask = (0xFF << (8 - $remainder)) & 0xFF;
    return (ord($net[$bytes]) & $mask) === (ord($ip[$bytes]) & $mask);
}

/** Whether the direct peer (REMOTE_ADDR) is inside trusted_proxy_ips. One
 *  walk for every consumer, so the canonical-host and HTTPS checks cannot
 *  disagree about who the proxy is. A malformed list trusts nobody. */
function peer_is_trusted_proxy(): bool
{
    $ranges = proxy_ranges();
    $peer = @inet_pton((string) ($_SERVER['REMOTE_ADDR'] ?? ''));
    if (!$ranges || $peer === false) {
        return false;
    }
    foreach ($ranges as [$net, $bits]) {
        if (proxy_range_matches($net, $peer, $bits)) {
            return true;
        }
    }
    return false;
}

/**
 * One request-level trust decision for the canonical-host 301 (issue #8):
 * the configured forwarded header's first value must be the board's
 * canonical host (or host:port when the Board URL names a port), and the
 * request must come from a trusted proxy — a valid credential, or a direct
 * peer in trusted_proxy_ips. An empty list trusts nobody unless the explicit
 * one-release legacy flag is on. Client IPs are deliberately not rewritten:
 * throttles, CAPTCHA and audit logs keep using REMOTE_ADDR.
 */
function canonical_host_exempt(): bool
{
    static $exempt = null;
    if ($exempt !== null) {
        return $exempt;
    }
    $exempt = false;
    $header = proxy_header_name();
    $key = 'HTTP_' . strtoupper(str_replace('-', '_', $header));
    $value = $header !== '' ? trim((string) ($_SERVER[$key] ?? '')) : '';
    if ($value === '') {
        return false;
    }
    $board = setting('board_url', '');
    $parts = ($board !== '' && preg_match('#^https?://#i', $board)) ? parse_url($board) : null;
    $expected = strtolower((string) ($parts['host'] ?? ''));
    $port = isset($parts['port']) ? (int) $parts['port'] : 0;
    $first = trim(explode(',', $value)[0]);
    $match = $expected !== '' && strcasecmp($first, $expected) === 0;
    // nginx commonly forwards $http_host (host:port); accept that form when
    // the Board URL names the same port. The portless $host stays valid.
    if (!$match && $expected !== '' && $port > 0) {
        $match = strcasecmp($first, $expected . ':' . $port) === 0;
    }
    if (!$match) {
        return false;
    }
    if (proxy_secret() !== '') {
        return $exempt = proxy_credential_valid();
    }
    $ranges = proxy_ranges();
    if ($ranges === null) {
        return false; // malformed list: fail closed
    }
    if ($ranges === []) {
        // Explicit, temporary: the silent default is "trust nobody".
        return $exempt = proxy_legacy_header_allowed();
    }
    return $exempt = peer_is_trusted_proxy();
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
 * Latest-release check against GitHub. Cached 24h in settings; never fatal
 * (offline hosts, disabled URL wrappers, and API hiccups all degrade to
 * 'unknown'). Returns [latest|null, upToDate|null].
 */
function update_check(): array
{
    $cached = setting('update_latest', '');
    $at = (int) setting('update_checked_at', '0');
    if ($cached !== '' && $at > time() - 86400) {
        return [$cached, version_compare(ltrim(RETROBB_VERSION, 'v'), ltrim($cached, 'v'), '>=')];
    }
    $latest = null;
    $ctx = stream_context_create(['http' => ['timeout' => 5, 'header' => "User-Agent: RetroBB\r\nAccept: application/json\r\n"]]);
    foreach (['file_get_contents', 'curl'] as $method) {
        try {
            if ($method === 'file_get_contents' && ini_get('allow_url_fopen')) {
                $json = @file_get_contents('https://api.github.com/techwiz18/retrobb/releases/latest', false, $ctx);
                $data = $json ? json_decode($json, true) : null;
                if (is_array($data) && !empty($data['tag_name'])) {
                    $latest = (string) $data['tag_name'];
                    break;
                }
            } elseif ($method === 'curl' && function_exists('curl_init')) {
                $ch = curl_init('https://api.github.com/techwiz18/retrobb/releases/latest');
                curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 5, CURLOPT_USERAGENT => 'RetroBB', CURLOPT_HTTPHEADER => ['Accept: application/json']]);
                $json = curl_exec($ch);
                curl_close($ch);
                $data = $json ? json_decode($json, true) : null;
                if (is_array($data) && !empty($data['tag_name'])) {
                    $latest = (string) $data['tag_name'];
                    break;
                }
            }
        } catch (\Throwable) {
        }
    }
    if ($latest !== null) {
        try {
            $pdo = \RetroBB\Core\Db::pdo();
            $up = $pdo->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)');
            $up->execute(['update_latest', $latest]);
            $up->execute(['update_checked_at', (string) time()]);
        } catch (\Throwable) {
        }
        return [$latest, version_compare(ltrim(RETROBB_VERSION, 'v'), ltrim($latest, 'v'), '>=')];
    }
    return [$cached !== '' ? $cached : null, null];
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
        $prefix = rtrim($parts['path'] ?? '', '/');
        if ($prefix !== '' && ($path === $prefix || str_starts_with($path, $prefix . '/'))) {
            $origin = ($parts['scheme'] ?? 'http') . '://' . ($parts['host'] ?? '');
            if (isset($parts['port'])) {
                $origin .= ':' . $parts['port'];
            }
            return $origin . $path;
        }
        return $base . $path;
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

function time_ago(string $datetime): string
{
    try {
        $t = new DateTime($datetime);
    } catch (Throwable) {
        // Unparseable input (e.g. legacy garbage in the column): show
        // nothing rather than echoing the raw value back into the page.
        return '';
    }
    $diff = time() - $t->getTimestamp();
    if ($diff < 60) {
        return 'just now';
    }
    if ($diff < 3600) {
        $m = (int) floor($diff / 60);
        return $m . ' min ago';
    }
    if ($diff < 86400) {
        $h = (int) floor($diff / 3600);
        return $h . ' hr ago';
    }
    if ($diff < 86400 * 30) {
        $d = (int) floor($diff / 86400);
        return $d . ' day' . ($d > 1 ? 's' : '') . ' ago';
    }
    return $t->format('M j, Y g:ia');
}

/** Absolute post date for last-post cells ("Sat Nov 07, 2026 6:00 pm"). */
function post_date(string $datetime): string
{
    try {
        $t = new DateTime($datetime);
    } catch (Throwable) {
        return '';
    }
    return $t->format('D M d, Y g:i a');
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

/**
 * Effective avatar limits: admin caps clamped by what the host allows
 * (upload_max_filesize / post_max_size win — the admin UI says so).
 * @return array{bytes:int, width:int, height:int}
 */
function avatar_limits(): array
{
    $bytes = \RetroBB\Core\Settings::int('avatar_max_kb') * 1024;
    foreach ([ini_get('upload_max_filesize'), ini_get('post_max_size')] as $h) {
        $cap = is_string($h) ? php_shorthand_bytes($h) : 0;
        if ($cap > 0) {
            $bytes = min($bytes, $cap);
        }
    }
    return [
        'bytes' => $bytes,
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
    $box = 'width:' . $w . 'px;aspect-ratio:' . $w . '/' . $h;
    return '<span class="avatar' . $lg . '" style="' . $box . ';font-size:' . (int) round(min($w, $h) * 0.46) . 'px;background:hsl(' . $hue . ',45%,55%)">' . e($initial) . '</span>';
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
