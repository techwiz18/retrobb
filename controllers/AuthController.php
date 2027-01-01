<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\Guard;
use RetroBB\Core\View;
use RetroBB\Models\Mfa;
use RetroBB\Models\User;

class AuthController
{
    /**
     * 10 failures in 15 minutes from one IP+account blocks it (MFA enrollment
     * passes its own lower limit). Shared with MfaController; the key's
     * account half namespaces MFA attempts so they never block logins.
     * Table may predate migration: fail open.
     */
    public static function throttleKey(string $ip, string $login): string
    {
        // Per-account, not per-IP alone: behind a shared proxy every visitor
        // is one REMOTE_ADDR, so a bare-IP bucket lets 10 bad guesses lock
        // out all logins (finding: audit). An attacker can still lock one
        // known account — standard trade-off, 10 tries is the cost.
        // Bound to the column width (191) or a long email login would make the
        // insert throw and the throttle silently stop counting.
        return mb_substr($ip . '|' . mb_strtolower(trim($login)), 0, 191);
    }

    public static function loginBlocked(string $key, int $max = 10): bool
    {
        try {
            $st = \RetroBB\Core\Db::pdo()->prepare('SELECT attempts, last_at FROM login_attempts WHERE ip=?');
            $st->execute([$key]);
            $row = $st->fetch();
            if (!$row) {
                return false;
            }
            if (strtotime((string) $row['last_at']) < time() - 900) {
                \RetroBB\Core\Db::pdo()->prepare('DELETE FROM login_attempts WHERE ip=?')->execute([$key]);
                return false;
            }
            return (int) $row['attempts'] >= $max;
        } catch (\Throwable) {
            return false;
        }
    }

    public static function loginFailed(string $key): void
    {
        if ($key === '' || $key === '|') {
            return;
        }
        try {
            $pdo = \RetroBB\Core\Db::pdo();
            $pdo->prepare('INSERT INTO login_attempts (ip, attempts, last_at) VALUES (?,1,NOW()) ON DUPLICATE KEY UPDATE attempts=attempts+1, last_at=NOW()')->execute([$key]);
            $pdo->exec("DELETE FROM login_attempts WHERE last_at < NOW() - INTERVAL 1 DAY");
        } catch (\Throwable) {
            // Pre-migration boards keep the session throttle only.
        }
    }

    public static function loginCleared(string $key): void
    {
        if ($key === '' || $key === '|') {
            return;
        }
        try {
            \RetroBB\Core\Db::pdo()->prepare('DELETE FROM login_attempts WHERE ip=?')->execute([$key]);
        } catch (\Throwable) {
        }
    }

    /**
     * Check the signed-in member's current password for a sensitive action.
     * Failures share login_attempts under confirm-password:<username> so the
     * login throttle's limit and expiry apply. Returns 'ok', 'wrong' or
     * 'blocked' (the password was not checked).
     */
    public static function confirmPassword(array $user, string $password): string
    {
        $tkey = self::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            'confirm-password:' . (string) $user['username']);
        if (self::loginBlocked($tkey)) {
            return 'blocked';
        }
        if (!\RetroBB\Core\Passwords::verify($password, $user)) {
            self::loginFailed($tkey);
            return 'wrong';
        }
        self::loginCleared($tkey);
        Auth::markPasswordProven();
        return 'ok';
    }

    public function registerForm(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        View::render('auth/register', ['pageTitle' => 'Register — ' . board_name(), 'errors' => []]);
    }

    public function registerSubmit(): void
    {
        Guard::csrf('/');
        $cap = \RetroBB\Core\Captcha::verify($_POST);
        if (!$cap['ok']) {
            View::render('auth/register', ['pageTitle' => 'Register', 'errors' => [$cap['error'] ?? 'CAPTCHA failed.']]);
            return;
        }
        $res = User::create(trim((string) ($_POST['username'] ?? '')), trim((string) ($_POST['email'] ?? '')), (string) ($_POST['password'] ?? ''));
        if (!$res['ok']) {
            View::render('auth/register', ['pageTitle' => 'Register', 'errors' => $res['errors']]);
            return;
        }
        $user = User::find($res['id']);
        Auth::login($user);
        Auth::markPasswordProven();
        // Best effort: the account exists and works for reading either way.
        $sent = $user ? self::sendActivation($user) : false;
        $_SESSION['flash_ok'] = $sent
            ? 'Account created. Check your email for the activation link — posting opens once you verify.'
            : 'Account created. Verify your email to post; ask the board admin if no link arrives.';
        // Local paths only: a control character or "//host" never redirects off-site.
        redirect(Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/')));
    }

    /**
     * Mail one activation link (#60), returning whether it went out. Silent
     * when the board cannot build an absolute link: exactly as with a reset, a
     * link made from the request Host could point at an attacker's site.
     */
    public static function sendActivation(array $user): bool
    {
        $token = \RetroBB\Models\EmailVerification::issue((int) $user['id']);
        if ($token === '') {
            return false;
        }
        $link = \RetroBB\Core\Mail::verifyLink($token);
        if ($link === '') {
            error_log('RetroBB: activation mail not sent — set Board URL in AdminCP (a safe link needs it).');
            return false;
        }
        return \RetroBB\Core\Mail::sendMessage((string) ($user['email'] ?? ''), 'Verify your email for ' . board_name(), [
            'heading' => 'Verify your email address',
            'intro' => 'Welcome to ' . board_name() . ", '" . $user['username'] . "'. Open this link to verify your email address.",
            'sections' => [['link' => $link, 'button' => 'Verify my email']],
            'footer' => [
                'The link works once and expires in a day.',
                'You can sign in now; starting topics, replying and sending private messages need the verified address.',
            ],
        ]);
    }

    /** GET /verify-email: confirm button for a live link, or the resend page. */
    public function verifyEmailPage(): void
    {
        $token = trim((string) ($_GET['token'] ?? ''));
        View::render('auth/verify', [
            'pageTitle' => 'Verify email — ' . board_name(),
            'token' => $token,
            'valid' => $token !== '' && \RetroBB\Models\EmailVerification::check($token) !== null,
            'verified' => Auth::check() && Auth::isVerified(),
        ]);
    }

    /** POST /verify-email: burn the token, mark the account verified. */
    public function verifyEmailSubmit(): void
    {
        Guard::csrf('/verify-email');
        $res = \RetroBB\Models\EmailVerification::consume((string) ($_POST['token'] ?? ''));
        if (!$res['ok']) {
            Guard::flashThenReturn('/verify-email',
                'That verification link is invalid or has expired. Request a new one below.');
        }
        // The acting session learns it at once; everyone else on the next request.
        if (Auth::check() && (int) Auth::user()['id'] === $res['user_id']) {
            $fresh = User::find((int) $res['user_id']);
            if ($fresh) {
                Auth::refresh($fresh);
            }
        }
        Guard::flashThenReturn('/verify-email', 'Email verified — you can post now.', true);
    }

    /**
     * POST /verify-email/resend: retire the old link and mail a fresh one.
     * The answer is the same for a verified account, so it reveals nothing.
     */
    public function resendVerification(): void
    {
        Guard::requireLogin('/verify-email');
        Guard::csrf('/verify-email');
        if (!Auth::isVerified()) {
            $user = User::find((int) Auth::user()['id']);
            if ($user) {
                self::sendActivation($user);
            }
        }
        Guard::flashThenReturn('/verify-email',
            'If your account still needs verifying, a fresh link is on its way. Check spam if it does not arrive.', true);
    }

    public function loginForm(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        View::render('auth/login', ['pageTitle' => 'Log in — ' . board_name(), 'error' => null]);
    }

    public function loginSubmit(): void
    {
        Guard::csrf('/');
        $login = trim((string) ($_POST['login'] ?? ''));
        $pass = (string) ($_POST['password'] ?? '');
        // IP+account throttle (the session counter alone resets with cookies).
        // Behind a proxy REMOTE_ADDR is the proxy — the account half keeps
        // one address from locking out every login (see throttleKey).
        $ip = (string) ($_SERVER['REMOTE_ADDR'] ?? '');
        $tkey = self::throttleKey($ip, $login);
        if (self::loginBlocked($tkey)) {
            View::render('auth/login', ['pageTitle' => 'Log in', 'error' => 'Invalid login.']);
            return;
        }
        // naive throttle
        $key = 'login_attempts';
        $_SESSION[$key] = ($_SESSION[$key] ?? 0) + 1;
        if ($_SESSION[$key] > 20) {
            View::render('auth/login', ['pageTitle' => 'Log in', 'error' => 'Too many attempts. Wait a bit.']);
            return;
        }
        $user = User::findByLogin($login);
        // No scheduler: a due Pending erasure runs on the first sign-in attempt
        // for that account (#189). The account is then simply not found.
        if ($user && self::erasedOnSignIn($user)) {
            $user = null;
        }
        if (!$user || !\RetroBB\Core\Passwords::verify($pass, $user)) {
            self::loginFailed($tkey);
            View::render('auth/login', ['pageTitle' => 'Log in', 'error' => 'Invalid login.']);
            return;
        }
        // Imported accounts carry legacy hashes: upgrade to modern on success.
        if (($user['auth_scheme'] ?? 'modern') !== 'modern') {
            try {
                \RetroBB\Core\Db::pdo()->prepare("UPDATE users SET password_hash=?, auth_scheme='modern', passwd_salt='' WHERE id=?")
                    ->execute([password_hash_safe($pass), $user['id']]);
            } catch (\Throwable) {
                // Pre-011 tables: keep the legacy hash, it still verifies.
            }
            // Auth::login() fingerprints the credential: use the stored row so
            // a just-upgraded hash does not invalidate the fresh session.
            $user = User::find((int) $user['id']) ?? $user;
        }
        $ban = \RetroBB\Models\Moderation::activeBan((int) $user['id']);
        if ($ban) {
            View::render('auth/login', ['pageTitle' => 'Log in', 'ban' => $ban]);
            return;
        }
        // The password is only the first factor. Hold the intent in the
        // session and leave Auth::login() to the challenge; nothing else on
        // the board may see this visitor as signed in.
        $mfaState = Mfa::credentialState((int) $user['id']);
        if ($mfaState === null) {
            // Cannot tell whether a second factor is owed: refuse, never skip.
            View::render('auth/login', ['pageTitle' => 'Log in', 'error' => 'Sign-in is temporarily unavailable. Try again shortly.']);
            return;
        }
        $next = Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/'));
        if ($mfaState === true) {
            self::signInSucceeded($tkey);
            $_SESSION['mfa_pending'] = [
                'uid' => (int) $user['id'],
                'at' => time(),
                'next' => $next,
            ];
            redirect('/login/mfa');
        }
        self::signInSucceeded($tkey);
        self::completeSignIn($user, $next, !empty($_POST['remember']), self::PROOF_PASSWORD);
    }

    /**
     * No scheduler: a due Pending erasure runs on the first sign-in attempt
     * for that account (#189). True means the account is now gone and the
     * caller must treat it as not found.
     */
    public static function erasedOnSignIn(array $user): bool
    {
        return \RetroBB\Models\PendingErasure::isDue($user)
            && \RetroBB\Models\PendingErasure::processIfDue((int) $user['id']);
    }

    /** A sign-in step passed: reset the session counter and the IP throttle row. */
    public static function signInSucceeded(string $tkey): void
    {
        $_SESSION['login_attempts'] = 0;
        self::loginCleared($tkey);
    }

    /**
     * What the member proved before completeSignIn(). Password alone is not a
     * complete proof when an account owes a second factor; a second factor
     * after the password, or a passkey (ADR 0009), is.
     */
    public const PROOF_PASSWORD = 'password';
    public const PROOF_SECOND_FACTOR = 'second-factor';
    public const PROOF_PASSKEY = 'passkey';

    /**
     * Start the session for a member whose proof is complete: the single path
     * behind password sign-in, the second-factor challenge and passkey
     * sign-in (#252), so erasure hold, session start, proof stamping,
     * remember-me and the mfa_policy check cannot drift apart.
     *
     * $proof is one of the PROOF_* constants. Anything but PROOF_PASSWORD is
     * a complete proof: the session is stamped as a recent proof and the
     * policy is satisfied, since the account holds a credential by
     * definition. Never returns.
     */
    public static function completeSignIn(array $user, string $next, bool $remember, string $proof): never
    {
        $proofComplete = $proof !== self::PROOF_PASSWORD;
        // A Pending erasure signs in to one page only (cancel), after the factor too.
        if (\RetroBB\Models\PendingErasure::isPending($user)) {
            ErasureController::holdForCancel($user, $proofComplete);
        }
        Auth::login($user);
        // A second factor is only ever asked for after the password.
        if ($proof !== self::PROOF_PASSKEY) {
            Auth::markPasswordProven();
        }
        if ($proofComplete) {
            // Protected changes are open for the step-up window.
            Auth::markMfaRecent();
        }
        // Opt-in, after the full sign-in: registration and a pending
        // second-factor challenge never reach this line with a token.
        if ($remember) {
            \RetroBB\Models\RememberToken::issue((int) $user['id']);
        }
        // A policy subject who has not enrolled lands on enrollment, not the
        // board: the surfaces themselves enforce it on every request.
        if (!$proofComplete && Mfa::enrollmentRequired($user)) {
            Guard::flashThenReturn('/settings/security',
                Mfa::policy() === 'everyone'
                    ? 'Two-step verification is required for every account. Add an authenticator app to continue.'
                    : 'Two-step verification is required for staff. Add an authenticator app to continue.');
        }
        redirect($next);
    }

    public function logout(): void
    {
        Guard::csrf('/');
        // Explicit sign-out forgets this browser, not just the session.
        Auth::logout(true);
        redirect('/');
    }

    public function forgotForm(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        View::render('auth/forgot', ['pageTitle' => 'Forgot password', 'sent' => false]);
    }

    public function forgotSubmit(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        Guard::csrf('/login');
        // Session throttle on top of the per-user one in the model.
        $_SESSION['pwreset_attempts'] = ($_SESSION['pwreset_attempts'] ?? 0) + 1;
        if ($_SESSION['pwreset_attempts'] > 10) {
            View::render('auth/forgot', ['pageTitle' => 'Forgot password', 'sent' => true]);
            return;
        }
        $login = trim((string) ($_POST['login'] ?? ''));
        // Same message either way: never reveal whether an account exists.
        $user = $login !== '' ? User::findByLogin($login) : null;
        if ($user) {
            $token = \RetroBB\Models\PasswordReset::issue((int) $user['id']);
            // A reset link must never be built from the request Host (H1). If
            // the owner hasn't set Board URL, refuse to send rather than
            // mailing a link an attacker could point at their own host.
            $link = $token !== '' ? \RetroBB\Core\Mail::resetLink($token) : '';
            if ($token !== '' && !empty($user['email'])) {
                if ($link === '') {
                    error_log('RetroBB: password reset not sent — set Board URL in AdminCP (a safe reset link needs it).');
                } else {
                    \RetroBB\Core\Mail::sendMessage($user['email'], 'Password reset for ' . board_name(), [
                        'heading' => 'Reset your password',
                        'intro' => "Someone asked to reset the password for '" . $user['username'] . "' on " . board_name() . '. Open this link to choose a new one.',
                        'sections' => [['link' => $link, 'button' => 'Choose a new password']],
                        'footer' => ["The link works once and expires in an hour. Ignore this mail if it wasn't you."],
                    ]);
                }
            }
        }
        View::render('auth/forgot', ['pageTitle' => 'Forgot password', 'sent' => true]);
    }

    public function resetForm(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        $token = (string) ($_GET['token'] ?? '');
        if (!\RetroBB\Models\PasswordReset::check($token)) {
            View::render('auth/forgot', ['pageTitle' => 'Forgot password', 'sent' => false, 'badlink' => true]);
            return;
        }
        View::render('auth/reset', ['pageTitle' => 'Set new password', 'token' => $token, 'error' => null]);
    }

    public function resetSubmit(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        $token = (string) ($_POST['token'] ?? '');
        Guard::csrf('/login');
        $pass = (string) ($_POST['password'] ?? '');
        $pass2 = (string) ($_POST['password2'] ?? '');
        if ($pass !== $pass2) {
            View::render('auth/reset', ['pageTitle' => 'Set new password', 'token' => $token, 'error' => 'Passwords do not match.']);
            return;
        }
        $res = \RetroBB\Models\PasswordReset::consume($token, $pass);
        if (!$res['ok']) {
            View::render('auth/forgot', ['pageTitle' => 'Forgot password', 'sent' => false, 'badlink' => true]);
            return;
        }
        $_SESSION['flash_ok'] = 'Password set — log in with the new one.';
        redirect('/login');
    }
}
