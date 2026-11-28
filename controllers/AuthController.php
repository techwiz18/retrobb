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
        // Local paths only: a control character or "//host" never redirects off-site.
        redirect(Guard::localPath((string) ($_GET['next'] ?? '/')));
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
            $msg = 'This account is banned' . ($ban['expires_at'] ? ' until ' . $ban['expires_at'] : ' permanently') . '. Reason: ' . $ban['reason'];
            View::render('auth/login', ['pageTitle' => 'Log in', 'error' => $msg]);
            return;
        }
        // The password is only the first factor. Hold the intent in the
        // session and leave Auth::login() to the challenge; nothing else on
        // the board may see this visitor as signed in.
        if (Mfa::hasAnyCredential((int) $user['id'])) {
            $_SESSION[$key] = 0;
            self::loginCleared($tkey);
            $_SESSION['mfa_pending'] = [
                'uid' => (int) $user['id'],
                'at' => time(),
                'next' => Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/')),
            ];
            redirect('/login/mfa');
        }
        $_SESSION[$key] = 0;
        self::loginCleared($tkey);
        Auth::login($user);
        // Opt-in, after the full sign-in: registration and a pending
        // second-factor challenge never reach this line with a token.
        if (!empty($_POST['remember'])) {
            \RetroBB\Models\RememberToken::issue((int) $user['id']);
        }
        // Staff under an MFA policy who have not enrolled land on enrollment,
        // not the board: the surfaces themselves enforce it on every request.
        if (Mfa::enrollmentRequired($user)) {
            Guard::flashThenReturn('/settings/security',
                'Two-step verification is required for staff. Add an authenticator app to continue.');
        }
        redirect(Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/')));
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
                    \RetroBB\Core\Mail::send(
                        $user['email'],
                        'Password reset for ' . board_name(),
                        "Someone asked to reset the password for '" . $user['username'] . "' on " . board_name() . ".\n\n"
                        . $link . "\n\n"
                        . "The link works once and expires in an hour. Ignore this mail if it wasn't you."
                    );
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
