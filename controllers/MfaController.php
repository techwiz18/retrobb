<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\Crypto;
use RetroBB\Core\Guard;
use RetroBB\Core\Totp;
use RetroBB\Core\View;
use RetroBB\Models\Mfa;

/**
 * Member security settings: TOTP enrolment and recovery codes (spec #49,
 * tickets #52/#53), plus the sign-in challenge every enrolled account must
 * pass between "password verified" and Auth::login().
 *
 * The proposed secret and the labels live in the session between the two
 * enrolment steps, so a client can never name the secret it is confirming.
 * Sensitive changes re-use the sign-in challenge as a step-up (ticket #54);
 * staff enforcement and passkeys are later tickets.
 */
class MfaController
{
    /** How long a half-finished enrolment stays valid. */
    private const ENROLL_TTL = 900;

    /** Failed confirmations allowed per IP+account before a 15-minute pause. */
    private const ENROLL_MAX_FAILURES = 5;

    public function securityPage(): void
    {
        Guard::requireLogin('/settings/security');
        $me = Auth::user();
        $codes = $_SESSION['mfa_new_codes'] ?? [];
        unset($_SESSION['mfa_new_codes']);
        $this->renderSecurity((int) $me['id'], null, is_array($codes) ? $codes : []);
    }

    public function startEnrollment(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (Crypto::key() === null) {
            $this->renderSecurity((int) $me['id'],
                'MFA enrolment is unavailable: this board has no valid app key. Ask the site owner to set app_key in config.php.',
                []);
            return;
        }
        // A first factor is initial enrolment; a second one swaps the safety
        // net, so it needs a recent proof of the factor already enrolled.
        self::requireRecent('/settings/security');
        $label = mb_substr(trim((string) ($_POST['label'] ?? '')), 0, 64);
        $_SESSION['mfa_enroll'] = [
            'secret' => Totp::generateSecret(),
            'label' => $label !== '' ? $label : 'Authenticator app',
            'at' => time(),
        ];
        redirect('/settings/security/enroll');
    }

    public function enrollmentPage(): void
    {
        Guard::requireLogin('/settings/security/enroll');
        $me = Auth::user();
        $pending = $this->pendingEnrollment();
        if ($pending === null) {
            Guard::flashThenReturn('/settings/security', 'That setup expired — start again.');
        }
        View::render('settings/enroll', $this->enrollVars($pending, null, (string) $me['username']));
    }

    public function confirmEnrollment(): void
    {
        Guard::requireLogin('/settings/security/enroll');
        Guard::csrf('/settings/security/enroll');
        $me = Auth::user();
        $pending = $this->pendingEnrollment();
        if ($pending === null) {
            Guard::flashThenReturn('/settings/security', 'That setup expired — start again.');
        }
        // Its own key namespace, so guessing codes cannot lock out password
        // logins (and vice versa).
        $tkey = AuthController::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            'mfa-enroll:' . (string) $me['username']
        );
        if (AuthController::loginBlocked($tkey, self::ENROLL_MAX_FAILURES)) {
            View::render('settings/enroll', $this->enrollVars($pending,
                'Too many attempts. Wait a few minutes and try again.', (string) $me['username']));
            return;
        }
        $step = Totp::verify((string) $pending['secret'], (string) ($_POST['code'] ?? ''));
        if ($step === null) {
            AuthController::loginFailed($tkey);
            View::render('settings/enroll', $this->enrollVars($pending,
                'That code did not match. Check the app and try again.', (string) $me['username']));
            return;
        }
        // Confirm before store: only a code proven against the proposed secret
        // reaches the database, and only as a Crypto envelope.
        $cipher = Crypto::encrypt((string) $pending['secret']);
        if ($cipher === null) {
            Guard::flashThenReturn('/settings/security',
                'MFA enrolment is unavailable: this board has no valid app key.');
        }
        $codes = Mfa::activateTotp((int) $me['id'], (string) $pending['label'], $cipher, $step);
        unset($_SESSION['mfa_enroll']);
        AuthController::loginCleared($tkey);
        if ($codes !== []) {
            $_SESSION['mfa_new_codes'] = $codes;
        }
        Guard::flashThenReturn('/settings/security', 'Authenticator app added.', true);
    }

    public function challengeForm(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        if ($this->pendingSignIn() === null) {
            redirect('/login');
        }
        $this->renderChallenge(null);
    }

    public function challengeSubmit(): void
    {
        Guard::csrf('/login/mfa');
        if (Auth::check()) {
            redirect('/');
        }
        $pending = $this->pendingSignIn();
        $user = $pending !== null ? \RetroBB\Models\User::find((int) $pending['uid']) : null;
        if ($user === null) {
            unset($_SESSION['mfa_pending']);
            redirect('/login');
        }
        // A ban that landed after the password was accepted still wins.
        if (\RetroBB\Models\Moderation::activeBan((int) $user['id'])) {
            unset($_SESSION['mfa_pending']);
            redirect('/login');
        }
        // Own key namespace: a wrong code must never spend a password or
        // enrolment attempt (and vice versa).
        $tkey = AuthController::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            'mfa-verify:' . (string) $user['username']
        );
        if (AuthController::loginBlocked($tkey, Mfa::MAX_SIGNIN_FAILURES)) {
            $this->renderChallenge('Too many attempts. Wait a few minutes and try again.');
            return;
        }
        // Recovery codes are accepted case- and separator-insensitively.
        $recovery = trim((string) ($_POST['recovery'] ?? ''));
        $ok = $recovery !== ''
            ? Mfa::useRecoveryCode((int) $user['id'], $recovery)
            : Mfa::verifyTotp((int) $user['id'], (string) ($_POST['code'] ?? ''));
        if (!$ok) {
            AuthController::loginFailed($tkey);
            // One message for every failure: never say which factor was
            // wrong, or whether one exists at all.
            $this->renderChallenge('That sign-in could not be completed. Check your code and try again.');
            return;
        }
        AuthController::loginCleared($tkey);
        $_SESSION['login_attempts'] = 0;
        unset($_SESSION['mfa_pending']);
        Auth::login($user);
        // The factor was proven: protected changes are open for the window.
        Auth::markMfaRecent();
        redirect(Guard::localPath((string) ($pending['next'] ?? '/')));
    }

    // --- step-up (ticket #54) -------------------------------------------

    public function stepUpForm(): void
    {
        Guard::requireLogin('/settings/security');
        $me = Auth::user();
        if (!Mfa::hasTotp((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'Add an authenticator app first.');
        }
        $this->renderStepUp(null, $this->stepUpNext());
    }

    public function stepUpSubmit(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        $next = $this->stepUpNext();
        if (!Mfa::hasTotp((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'Add an authenticator app first.');
        }
        // Same key namespace as the sign-in challenge: a wrong code must
        // never spend a password attempt, and vice versa.
        $tkey = AuthController::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            'mfa-verify:' . (string) $me['username']
        );
        if (AuthController::loginBlocked($tkey, Mfa::MAX_SIGNIN_FAILURES)) {
            $this->renderStepUp('Too many attempts. Wait a few minutes and try again.', $next);
            return;
        }
        $recovery = trim((string) ($_POST['recovery'] ?? ''));
        $ok = $recovery !== ''
            ? Mfa::useRecoveryCode((int) $me['id'], $recovery)
            : Mfa::verifyTotp((int) $me['id'], (string) ($_POST['code'] ?? ''));
        if (!$ok) {
            AuthController::loginFailed($tkey);
            $this->renderStepUp('That code did not match. Try again.', $next);
            return;
        }
        AuthController::loginCleared($tkey);
        Auth::markMfaRecent();
        redirect($next);
    }

    /**
     * Send an enrolled member to the step-up screen unless a factor was
     * proven inside the window. A member with no credential has nothing to
     * prove, so this returns (and their password-only flows stay as they
     * were). Public so the AdminCP security area (ticket #55) can gate entry.
     */
    public static function requireRecent(string $next): void
    {
        $me = Auth::user();
        if ($me === null || !Mfa::hasTotp((int) $me['id']) || Mfa::recentlyAuthenticated()) {
            return;
        }
        redirect('/settings/security/stepup?next=' . rawurlencode(Guard::localPath($next)));
    }

    public function removeCredential(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (!Mfa::hasTotp((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'There is no authenticator app to remove.');
        }
        self::requireRecent('/settings/security');
        $ok = Mfa::removeCredential((int) $me['id'], (int) ($_POST['credential'] ?? 0));
        Guard::flashThenReturn('/settings/security',
            $ok ? 'Authenticator app removed.' : 'That authenticator app was already gone.', $ok);
    }

    public function regenerateCodes(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (!Mfa::hasTotp((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'Add an authenticator app first.');
        }
        self::requireRecent('/settings/security');
        $codes = Mfa::regenerateRecoveryCodes((int) $me['id']);
        if ($codes === []) {
            Guard::flashThenReturn('/settings/security', 'Could not generate new codes — try again.');
        }
        $_SESSION['mfa_new_codes'] = $codes;
        Guard::flashThenReturn('/settings/security', 'New recovery codes generated. Save them now.', true);
    }

    /** The requested local path, never an off-site one. */
    private function stepUpNext(): string
    {
        return Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/settings/security'));
    }

    private function renderStepUp(?string $error, string $next): void
    {
        View::render('settings/stepup', [
            'error' => $error,
            'next' => $next,
            'pageTitle' => "Confirm it's you — " . board_name(),
        ]);
    }

    /** The password-verified, factor-pending sign-in, if still valid. */
    private function pendingSignIn(): ?array
    {
        $pending = $_SESSION['mfa_pending'] ?? null;
        if (!is_array($pending) || !isset($pending['uid'], $pending['at'])
            || time() - (int) $pending['at'] > Auth::MFA_PENDING_TTL) {
            unset($_SESSION['mfa_pending']);
            return null;
        }
        return $pending;
    }

    private function renderChallenge(?string $error): void
    {
        View::render('auth/mfa', [
            'error' => $error,
            'pageTitle' => 'Two-step verification — ' . board_name(),
        ]);
    }

    private function pendingEnrollment(): ?array
    {
        $pending = $_SESSION['mfa_enroll'] ?? null;
        if (!is_array($pending)
            || !isset($pending['secret'], $pending['label'], $pending['at'])
            || !is_string($pending['secret']) || $pending['secret'] === ''
            || time() - (int) $pending['at'] > self::ENROLL_TTL) {
            unset($_SESSION['mfa_enroll']);
            return null;
        }
        return $pending;
    }

    /** @param string[] $codes */
    private function renderSecurity(int $userId, ?string $error, array $codes): void
    {
        View::render('settings/security', [
            'credentials' => Mfa::credentials($userId),
            'codes' => $codes,
            'keyReady' => Crypto::key() !== null,
            'error' => $error,
            'pageTitle' => 'Security — ' . board_name(),
        ]);
    }

    private function enrollVars(array $pending, ?string $error, string $account): array
    {
        $issuer = board_name();
        $uri = 'otpauth://totp/' . rawurlencode($issuer) . ':' . rawurlencode($account)
            . '?secret=' . rawurlencode((string) $pending['secret'])
            . '&issuer=' . rawurlencode($issuer) . '&algorithm=SHA1&digits=6&period=30';
        return [
            'secret' => (string) $pending['secret'],
            'otpauth' => $uri,
            'label' => (string) $pending['label'],
            'error' => $error,
            'pageTitle' => 'Add authenticator app — ' . board_name(),
        ];
    }
}
