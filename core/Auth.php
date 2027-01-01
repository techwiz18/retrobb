<?php
declare(strict_types=1);

namespace RetroBB\Core;

class Auth
{
    /** How long a password-verified, factor-pending sign-in may wait. */
    public const MFA_PENDING_TTL = 300;

    /**
     * Start the session. With $create=false (lazy mode) no session or cookie
     * is created for first-time guests — the session only resumes when the
     * client already sent a session cookie. Returns whether a session is active.
     */
    public static function startSession(bool $create = true): bool
    {
        if (session_status() !== PHP_SESSION_NONE) {
            return true;
        }
        if (!$create && empty($_COOKIE[session_name()])) {
            return false;
        }
        self::configureSession();
        // Harden the session cookie (no JS access, same-site only).
        // Path follows the install: subpath boards scope it to the prefix.
        // Secure goes on automatically under HTTPS (never force it: plain-HTTP
        // dev installs would silently lose their sessions).
        session_set_cookie_params([
            'lifetime' => 0,
            'path' => \base_path() ?: '/',
            'httponly' => true,
            'samesite' => 'Lax',
            'secure' => \request_is_https(),
        ]);
        session_start();
        return true;
    }

    /**
     * Point PHP's file handler at a board-owned directory outside the web
     * root and align the GC lifetime with the absolute session limit, so a
     * host's stock collector (often 24 minutes) cannot delete a live session
     * before the idle window. Hosts that forbid it keep the current defaults.
     */
    private static function configureSession(): void
    {
        [, $abs] = self::sessionLimits();
        $dir = dirname(__DIR__) . '/storage/sessions';
        if (!is_dir($dir)) {
            @mkdir($dir, 0700, true);
        }
        if (is_dir($dir) && is_writable($dir)) {
            @ini_set('session.save_path', $dir);
        }
        // Reject session ids the app did not mint, and never accept one from
        // the URL. Both are PHP defaults on hardened hosts, not every host.
        @ini_set('session.use_strict_mode', '1');
        @ini_set('session.use_only_cookies', '1');
        // 0 disables the absolute limit: keep files until the app decides.
        @ini_set('session.gc_maxlifetime', (string) ($abs > 0 ? $abs : 2147483647));
    }

    public static function user(): ?array
    {
        if (!self::startSession(false)) {
            return null;
        }
        return $_SESSION['user'] ?? null;
    }

    /**
     * Idle + absolute session limits in seconds (0 disables one). Config wins,
     * env overrides it, sane defaults cover an untouched install.
     *
     * @return array{0:int,1:int} [idle, absolute]
     */
    private static function sessionLimits(): array
    {
        $envIdle = getenv('RETROBB_SESSION_IDLE');
        $envAbs = getenv('RETROBB_SESSION_ABSOLUTE');
        $idle = ($envIdle === false || $envIdle === '')
            ? (int) \config_value('session_idle_seconds', 1800)
            : (int) $envIdle;
        $abs = ($envAbs === false || $envAbs === '')
            ? (int) \config_value('session_absolute_seconds', 604800)
            : (int) $envAbs;
        return [max(0, $idle), max(0, $abs)];
    }

    public static function login(array $user): void
    {
        self::startSession();
        session_regenerate_id(true);
        // A sign-in or registration that switches accounts on this browser must
        // not leave the previous member's remember-me cookie live; a same-member
        // token (rememberResume() just rotated it) is left alone.
        \RetroBB\Models\RememberToken::revokePresentedForOther((int) $user['id']);
        // Start both clocks here: validateSession() enforces them from now on.
        $_SESSION['auth_at'] = time();
        $_SESSION['seen_at'] = time();
        $_SESSION['credential'] = self::credential($user);
        unset($_SESSION['mfa_pending'], $_SESSION['mfa_new_codes'], $_SESSION['mfa_enroll'],
            $_SESSION['webauthn_challenge'], $_SESSION['erasure_cancel']);
        self::forgetImportSource();
        // A new sign-in has not proven a factor yet; the challenge marks it.
        unset($_SESSION['mfa_recent_at'], $_SESSION['password_at']);
        $_SESSION['user'] = [
            'id' => (int) $user['id'],
            'username' => $user['username'],
            'user_group' => $user['user_group'],
            // Pre-tier schemas lack the column: super_known=false keeps old
            // behavior (every admin acts super) until migrate runs.
            'is_super' => (int) ($user['is_super'] ?? 0),
            'super_known' => array_key_exists('is_super', $user),
            // Pre-024 rows read as verified, so an upgrade blocks nobody.
            'email_verified' => self::emailVerified($user),
        ];
        // An MFA reset bumps the account epoch; validateSession() signs out a
        // session whose epoch no longer matches the live row.
        $_SESSION['mfa_epoch'] = (int) ($user['mfa_epoch'] ?? 0);
    }

    /** $forgetDevice also deletes the presented remember-me token (sign-out, ban). */
    public static function logout(bool $forgetDevice = false): void
    {
        self::startSession();
        if ($forgetDevice) {
            \RetroBB\Models\RememberToken::revokePresented();
        }
        unset($_SESSION['user'], $_SESSION['auth_at'], $_SESSION['seen_at'], $_SESSION['credential'],
            $_SESSION['mfa_pending'], $_SESSION['mfa_recent_at'], $_SESSION['password_at'], $_SESSION['mfa_new_codes'],
            $_SESSION['mfa_enroll'], $_SESSION['webauthn_challenge'], $_SESSION['mfa_epoch'],
            $_SESSION['erasure_cancel']);
        self::forgetImportSource();
        session_regenerate_id(true);
    }

    /**
     * Record that a factor was just proven (sign-in challenge or step-up).
     * The step-up window is measured from here.
     */
    public static function markMfaRecent(): void
    {
        self::startSession();
        $_SESSION['mfa_recent_at'] = time();
    }

    /**
     * Record that the account password was just proven in this session. It is
     * what stands in for a factor while the account has none (#364).
     */
    public static function markPasswordProven(): void
    {
        self::startSession();
        $_SESSION['password_at'] = time();
    }

    /** Drop the importer's source-database credentials from the session. */
    public static function forgetImportSource(): void
    {
        unset($_SESSION['import_cfg'], $_SESSION['import_cfg_at'], $_SESSION['import_token'],
            $_SESSION['import_tally'], $_SESSION['import_started']);
    }

    /** They lapse 30 minutes after the last step of a run (#365). */
    private static function expireImportSource(): void
    {
        $ttl = (int) \setting('import_credential_seconds', '0');
        if (time() - (int) ($_SESSION['import_cfg_at'] ?? 0) > ($ttl > 0 ? $ttl : 1800)) {
            self::forgetImportSource();
        }
    }

    /** Unix time of the last password proof in this session, or 0. */
    public static function passwordProvenAt(): int
    {
        return self::startSession(false) ? (int) ($_SESSION['password_at'] ?? 0) : 0;
    }

    /** Unix time of the last factor proof in this session, or 0. */
    public static function mfaRecentAt(): int
    {
        return self::startSession(false) ? (int) ($_SESSION['mfa_recent_at'] ?? 0) : 0;
    }

    /** New session id, same data: call after privilege changes (password change). */
    public static function rotate(): void
    {
        if (session_status() === PHP_SESSION_ACTIVE) {
            session_regenerate_id(true);
        }
    }

    public static function check(): bool
    {
        return self::user() !== null;
    }

    public static function isAdmin(): bool
    {
        $u = self::user();
        return $u !== null && $u['user_group'] === 'admin';
    }

    public static function isMod(): bool
    {
        $u = self::user();
        return $u !== null && in_array($u['user_group'], ['admin', 'mod'], true);
    }

    /**
     * Staff, and free to act as staff: an account an MFA policy names has no
     * powers on member routes until it enrolls (#361). Staff pages use
     * Guard, which sends the same account to enrollment.
     */
    public static function hasStaffPowers(): bool
    {
        return self::isMod() && !\RetroBB\Models\Mfa::enrollmentRequired(self::user());
    }

    /** Unrestricted tier: flagged super admins (first admin bootstrapped). */
    public static function isSuper(): bool
    {
        $u = self::user();
        if ($u === null || $u['user_group'] !== 'admin') {
            return false;
        }
        if (!($u['super_known'] ?? false)) {
            return true;
        }
        return ($u['is_super'] ?? 0) === 1;
    }

    /**
     * Whether the signed-in account's email address is confirmed (#60). A
     * session or row from before the migration reads as verified, so an
     * upgrade never blocks an existing member.
     */
    public static function isVerified(): bool
    {
        $u = self::user();
        return $u !== null && self::emailVerified($u) === 1;
    }

    /**
     * shim: pre-024 rows/sessions lack email_verified and must read as verified;
     * delete when the oldest supported schema always has the column.
     */
    private static function emailVerified(array $user): int
    {
        return (int) ($user['email_verified'] ?? 1);
    }

    /** Refresh group in session after admin change. */
    public static function refresh(array $freshUser): void
    {
        self::startSession();
        if (isset($_SESSION['user']) && (int) $_SESSION['user']['id'] === (int) $freshUser['id']) {
            $_SESSION['user']['user_group'] = $freshUser['user_group'];
            $_SESSION['user']['username'] = $freshUser['username'];
            $_SESSION['user']['is_super'] = (int) ($freshUser['is_super'] ?? 0);
            $_SESSION['user']['super_known'] = array_key_exists('is_super', $freshUser);
            $_SESSION['user']['email_verified'] = self::emailVerified($freshUser);
            if (array_key_exists('password_hash', $freshUser)) {
                $_SESSION['credential'] = self::credential($freshUser);
            }
        }
    }

    /** Fingerprint of the credential the session was minted with. */
    private static function credential(array $user): string
    {
        return hash('sha256', (string) ($user['password_hash'] ?? ''));
    }

    /**
     * Drop a half-finished sign-in unless this request is the challenge
     * itself. A pending user is never signed in, and any other navigation
     * (or waiting past the TTL) ends the attempt.
     */
    private static function expireMfaPending(): void
    {
        $pending = $_SESSION['mfa_pending'];
        $path = Router::currentPath();
        $onChallenge = $path === '/login/mfa' || Router::stripBase($path) === '/login/mfa';
        // Browsers fetch the favicon in the background, not as a navigation.
        $background = $path === '/favicon.ico' || Router::stripBase($path) === '/favicon.ico';
        if (!is_array($pending) || !isset($pending['uid'], $pending['at'])
            || time() - (int) $pending['at'] > self::MFA_PENDING_TTL
            || (!$onChallenge && !$background)) {
            unset($_SESSION['mfa_pending']);
        }
    }

    /**
     * Re-validate the session against the DB on every request: a demoted
     * staffer loses powers immediately, a banned user is logged out at once.
     * Safe to call pre-install (tables may not exist yet).
     */
    public static function validateSession(): void
    {
        // No session at all (or a guest session) but a remember-me cookie:
        // restore a fresh ordinary session. Login is the only code that sets
        // the user, so a token can only ever carry fully authenticated trust.
        if (session_status() === PHP_SESSION_NONE && empty($_COOKIE[session_name()])) {
            if (empty($_COOKIE[\RetroBB\Models\RememberToken::COOKIE]) || !self::rememberResume()) {
                return;
            }
        }
        if (!self::startSession(false)) {
            return;
        }
        if (!empty($_SESSION['mfa_pending'])) {
            self::expireMfaPending();
        }
        if (isset($_SESSION['import_cfg'])) {
            self::expireImportSource();
        }
        if (empty($_SESSION['user'])) {
            if (empty($_COOKIE[\RetroBB\Models\RememberToken::COOKIE]) || !self::rememberResume()) {
                return;
            }
        }
        $now = time();
        // Sessions minted before limits existed adopt the clock once, then
        // age normally — an upgrade must not log everyone out mid-session.
        if (!isset($_SESSION['auth_at'])) {
            $_SESSION['auth_at'] = $now;
            $_SESSION['seen_at'] = $now;
        }
        [$idleLimit, $absLimit] = self::sessionLimits();
        $started = (int) $_SESSION['auth_at'];
        $seen = (int) ($_SESSION['seen_at'] ?? $started);
        if (($absLimit > 0 && $now - $started > $absLimit)
            || ($idleLimit > 0 && $now - $seen > $idleLimit)) {
            // A remembered browser survives the ordinary limits: the token
            // mints a fresh session and both clocks restart. Everyone else
            // keeps today's sign-out.
            if (self::rememberResume()) {
                return;
            }
            self::logout();
            $_SESSION['flash_error'] = 'Your session expired. Please log in again.';
            return;
        }
        $_SESSION['seen_at'] = $now;
        $id = (int) $_SESSION['user']['id'];
        try {
            $fresh = \RetroBB\Models\User::find($id);
        } catch (\Throwable) {
            return;
        }
        if (!$fresh || $fresh['user_group'] === DeletedUser::GROUP) {
            self::logout(true);
            return;
        }
        // A Pending erasure (#189) locks the account: no session survives it.
        if (!empty($fresh['erasure_requested_at'])) {
            self::logout(true);
            return;
        }
        // A password change or reset must evict every other ordinary session.
        // Sessions minted before this fingerprint existed adopt it once, so an
        // upgrade does not sign everyone out.
        $credential = self::credential($fresh);
        if (!isset($_SESSION['credential'])) {
            $_SESSION['credential'] = $credential;
        } elseif (!hash_equals($_SESSION['credential'], $credential)) {
            self::logout(true);
            $_SESSION['flash_error'] = 'Your password changed. Please log in again.';
            return;
        }
        // An MFA reset bumped the account epoch: a session minted before it is
        // dead even if the cookie survived. Pre-migration rows/sessions both
        // read as 0, so existing sign-ins are unaffected.
        if ((int) ($fresh['mfa_epoch'] ?? 0) !== (int) ($_SESSION['mfa_epoch'] ?? 0)) {
            self::logout();
            $_SESSION['flash_error'] = 'Your security settings changed. Please log in again.';
            return;
        }
        $_SESSION['user']['username'] = $fresh['username'];
        $_SESSION['user']['user_group'] = $fresh['user_group'];
        $_SESSION['user']['is_super'] = (int) ($fresh['is_super'] ?? 0);
        $_SESSION['user']['super_known'] = array_key_exists('is_super', $fresh);
        $_SESSION['user']['email_verified'] = self::emailVerified($fresh);
        try {
            $ban = \RetroBB\Models\Moderation::activeBan($id);
        } catch (\Throwable) {
            // Cannot tell whether this member is banned: refuse, never skip.
            // The users row just read fine, so this is a real fault, not a
            // pre-install board.
            self::logout();
            $_SESSION['flash_error'] = 'Sign-in is temporarily unavailable. Try again shortly.';
            return;
        }
        if ($ban) {
            \RetroBB\Models\RememberToken::revokeAll($id);
            self::logout(true);
            // Data, not a flash_error string: the layout renders the expiry as markup.
            $_SESSION['flash_ban'] = ['expires_at' => $ban['expires_at'], 'reason' => $ban['reason']];
        }
    }

    /**
     * Restore a fully authenticated session from the remember-me token.
     * Revalidates the account at the same trust level as a password sign-in:
     * missing/banned owners are refused and their tokens revoked.
     */
    private static function rememberResume(): bool
    {
        $id = \RetroBB\Models\RememberToken::resume();
        if ($id === null || $id <= 0) {
            return false;
        }
        try {
            $user = \RetroBB\Models\User::find($id);
            $ban = \RetroBB\Models\Moderation::activeBan($id);
        } catch (\Throwable) {
            \RetroBB\Models\RememberToken::clearCookie();
            return false;
        }
        if (!$user || $ban || $user['user_group'] === DeletedUser::GROUP || !empty($user['erasure_requested_at'])) {
            \RetroBB\Models\RememberToken::revokeAll($id);
            \RetroBB\Models\RememberToken::clearCookie();
            return false;
        }
        // A token issued before a factor was enrolled must not skip it, and an
        // unknown answer must not either (audit R-1/R-4).
        $state = \RetroBB\Models\Mfa::credentialState($id);
        if ($state === true) {
            \RetroBB\Models\RememberToken::revokeAll($id);
            \RetroBB\Models\RememberToken::clearCookie();
            return false;
        }
        if ($state === null) {
            return false;
        }
        // login() snapshots group and super status from the live row and
        // starts both clocks; no factor state is cached in the token.
        self::login($user);
        return true;
    }
}
