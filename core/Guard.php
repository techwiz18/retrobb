<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * The one way a request is refused or sent home (issue #36).
 *
 * A controller says what the visitor must be, then does its work. Guard either
 * returns (the visitor qualifies) or renders the board's normal page and ends
 * the request — so a controller never writes a status code, an error-view
 * name, or `http_response_code`/`View::render`/`exit` itself.
 *
 *   Guard::requireAdmin();                 // staff page
 *   Guard::requireSuper();                 // site-critical action
 *   Guard::requireFeature('pms', '/pm');   // a board feature that is switched off
 *   Guard::csrf('/admin');                 // every POST handler, before the write
 *   Guard::notFound('/admin/category/3/edit'); // a missing record
 *   Guard::flashThenReturn('/admin/structure', 'Saved.'); // after a write
 *
 * Refusals always render the board chrome and a message. A failed CSRF check
 * re-shows the submitted fields behind a fresh token, so a long form is not
 * silently thrown away.
 *
 * Guests are refused by requireAdmin() (they are not staff) with the normal
 * 403 page, so AdminCP never reveals whether a page exists. requireLogin() is
 * for member-only pages: it sends guests to the login form and brings them
 * back afterwards. Every controller goes through these; core/Guard.php is the
 * only place a refusal is rendered, and scripts/guardcheck.py fails the suite
 * if one comes back.
 *
 * Return paths: every destination goes through localPath(), so a request
 * value can never become an off-site redirect. HTTP_REFERER has exactly one
 * reader, refererPath(), which returns only a validated local path (plus
 * query); guardcheck fails on any other read. Prefer passing the local path
 * you mean; use refererPath() only to return the caller to where they came from.
 */
final class Guard
{
    /** Never echoed back into the retry page: a stale token must not leak a secret. */
    private const SECRET_FIELDS = ['password', 'password2', 'email_password', 'current', 'new', 'new2', 'pass', 'captcha_secret', 'token', 'code', 'recovery', 'totp_secret', 'passkey'];

    /** A secret can arrive under a new name (email_password, an add-on's
     *  API secret); keep the exact list and refuse any pass/secret/token-like
     *  name so a missing entry cannot echo it. */
    private static function isSecretField(string $name): bool
    {
        return in_array($name, self::SECRET_FIELDS, true)
            || preg_match('/(?:pass|secret|token)/i', $name) === 1;
    }

    /** Send guests to the login form, then back to $next (the current URL by default). */
    public static function requireLogin(string $next = ''): void
    {
        if (Auth::check()) {
            return;
        }
        $to = self::localPath($next !== '' ? $next : Router::currentPath());
        redirect('/login?next=' . rawurlencode($to));
    }

    /**
     * Posting needs a confirmed address (ticket #60), then an enrolled factor
     * when the MFA policy names the account (ticket #81). Refuse to the
     * verify page, which says what to do and offers a fresh link; a policy
     * subject is sent to enrollment instead.
     */
    public static function requireVerified(): void
    {
        if (!Auth::isVerified()) {
            self::flashThenReturn('/verify-email',
                'Verify your email address before posting. Request a new link below.');
        }
        self::requireEnrollment();
    }

    /** Require staff (moderator or administrator). */
    public static function requireModerator(): void
    {
        if (!Auth::isMod()) {
            self::forbidden();
        }
        self::requireEnrollment();
    }

    /** Require an administrator. */
    public static function requireAdmin(): void
    {
        if (!Auth::isAdmin()) {
            self::forbidden();
        }
        self::requireEnrollment();
    }

    /** Require a super administrator. */
    public static function requireSuper(): void
    {
        if (!Auth::isSuper()) {
            self::forbidden();
        }
        self::requireEnrollment();
    }

    /**
     * An account an MFA policy names that has not enrolled is sent to
     * enrollment, not refused: the caller already admitted the visitor (the
     * role or posting gate), so this is a prompt (spec #49, ticket #81). With
     * the policy off it is a no-op for everyone.
     */
    private static function requireEnrollment(): void
    {
        if (\RetroBB\Models\Mfa::enrollmentRequired(Auth::user())) {
            redirect('/settings/security');
        }
    }

    /**
     * The visitor may not do this (a per-record rule, after the role check):
     * render the 403 page with board chrome, and optionally say why.
     */
    public static function forbidden(string $message = ''): never
    {
        http_response_code(403);
        View::render('errors/403', ['pageTitle' => 'Forbidden', 'message' => $message]);
        exit;
    }

    /**
     * The record does not exist: render the 404 page and stop. The page echoes
     * the path as the visitor typed it, so the subpath prefix is put back when
     * the caller passed an app-relative path (#200).
     */
    public static function notFound(string $path = ''): never
    {
        $base = \base_path();
        if ($path !== '' && $base !== '' && $path !== $base && !str_starts_with($path, $base . '/')) {
            $path = $base . '/' . ltrim($path, '/');
        }
        http_response_code(404);
        View::render('errors/404', [
            'pageTitle' => '404 — Not found — ' . \board_name(),
            'path' => $path,
        ]);
        exit;
    }

    /** A switched-off feature does not exist: render the 404 page and stop. */
    public static function requireFeature(string $feature, string $path = ''): void
    {
        if (!feature($feature)) {
            self::notFound($path);
        }
    }

    /**
     * Board-wide closed state (#63): every board route renders the notice for
     * non-staff. Staff keep working, and the sign-in/logout paths stay open so
     * a staff member can reach AdminCP and reopen the board.
     */
    public static function boardClosed(string $path = ''): void
    {
        // Staff who still owe enrollment pass only to go and enroll (#361).
        if (Auth::hasStaffPowers() || (Auth::isMod() && str_starts_with(
            Router::stripBase($path !== '' ? $path : Router::currentPath()) ?? '', '/settings/security'))) {
            return;
        }
        $schemaBehind = Migrator::coreBehind();
        if (!$schemaBehind && setting('board_closed', '0') !== '1') {
            return;
        }
        $path = $path !== '' ? $path : Router::currentPath();
        $bare = Router::stripBase($path) ?? $path;
        foreach ([$path, $bare] as $open) {
            if (in_array($open, ['/login', '/login/mfa', '/login/passkey', '/logout'], true)) {
                return;
            }
        }
        self::maintenance($schemaBehind);
    }

    /** The board is closed: the notice page, 503, and a Retry-After hint.
     *  $schemaBehind picks the fixed update notice (core schema behind the
     *  files) over the owner's closed message; title, heading and message
     *  all follow that one choice. */
    public static function maintenance(bool $schemaBehind = false): never
    {
        http_response_code(503);
        header('Retry-After: 300');
        [$title, $message] = $schemaBehind
            ? ['Board updating', 'The board is being updated and will be back shortly.']
            : ['Board closed', setting('board_closed_message', Settings::DEFS['board_closed_message']['default'])];
        View::render('errors/503', [
            'pageTitle' => $title . ' — ' . board_name(),
            'heading' => $title,
            'message' => $message,
        ]);
        exit;
    }

    /**
     * Enforce the posted form token. On failure, render a normal page that
     * repeats the submitted fields behind a fresh token so the visitor can
     * retry; the action itself never runs. $cancel is where "Cancel" goes.
     *
     * Call once, first thing in a POST handler. File uploads and password
     * fields are not repeated (HTML cannot pre-fill a file, and a secret must
     * not be echoed); every other scalar field is kept.
     */
    public static function csrf(string $cancel = '/'): void
    {
        $token = $_POST['csrf'] ?? null;
        if (Csrf::verify(is_string($token) ? $token : null)) {
            return;
        }
        $fields = [];
        foreach ($_POST as $name => $value) {
            if ($name === 'csrf' || !is_scalar($value) || self::isSecretField((string) $name)) {
                continue;
            }
            $fields[(string) $name] = (string) $value;
        }
        View::render('errors/refused', [
            'pageTitle' => 'Session expired — ' . board_name(),
            'title' => 'Session expired',
            'message' => 'Your security token expired, so nothing was saved. Your input is below — send it again.',
            'action' => self::localPath(Router::currentPath()),
            'cancel' => self::localPath($cancel),
            'fields' => $fields,
        ]);
        exit;
    }

    /**
     * Enforce the posted form token. A stale token flashes $message and
     * returns to $path instead of re-showing the form — for one-button
     * actions (a queue decision) where the submitted fields are not worth
     * repeating.
     */
    public static function csrfThenReturn(string $path, string $message): void
    {
        $token = $_POST['csrf'] ?? null;
        if (!Csrf::verify(is_string($token) ? $token : null)) {
            self::flashThenReturn($path, $message);
        }
    }

    /** Flash a message and redirect to a local path (never off-site). */
    public static function flashThenReturn(string $path, string $message, bool $ok = false): never
    {
        $_SESSION[$ok ? 'flash_ok' : 'flash_error'] = $message;
        redirect(self::localPath($path));
    }

    /**
     * Return $path when it is local (`/…`), otherwise $fallback. Rejects
     * absolute URLs, scheme-relative `//host`, backslash tricks and control
     * characters (header injection); the fallback is checked the same way and
     * finally collapses to `/`.
     */
    public static function localPath(?string $path, string $fallback = '/'): string
    {
        foreach ([$path, $fallback, '/'] as $candidate) {
            if (self::isLocal($candidate)) {
                return $candidate;
            }
        }
        return '/';
    }

    /**
     * The local path (and query) the request came from, or $fallback. The
     * Referer header is client-controlled: only its path and query are kept,
     * and the result goes through localPath(), so it can never be an
     * off-site or `//host` redirect. This is the only place the header is read.
     */
    public static function refererPath(string $fallback = '/'): string
    {
        $ref = $_SERVER['HTTP_REFERER'] ?? '';
        $parts = is_string($ref) && $ref !== '' ? parse_url($ref) : false;
        if (!is_array($parts) || ($parts['path'] ?? '') === '') {
            return self::localPath($fallback);
        }
        $query = ($parts['query'] ?? '') !== '' ? '?' . $parts['query'] : '';
        return self::localPath($parts['path'] . $query, $fallback);
    }

    private static function isLocal(?string $path): bool
    {
        return $path !== null && $path !== ''
            && $path[0] === '/'
            && !str_starts_with($path, '//')
            && !str_contains($path, '\\')
            && preg_match('/[\x00-\x1F\x7F]/', $path) === 0;
    }
}
