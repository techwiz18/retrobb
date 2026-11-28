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
 * ticket #52). The proposed secret and the labels live in the session between
 * the two enrolment steps, so a client can never name the secret it is
 * confirming. Removal, regeneration, the sign-in gate and passkeys are later
 * tickets.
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
