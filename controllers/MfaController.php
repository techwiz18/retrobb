<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\B64;
use RetroBB\Core\Crypto;
use RetroBB\Core\Guard;
use RetroBB\Core\Qr;
use RetroBB\Core\Totp;
use RetroBB\Core\View;
use RetroBB\Core\WebAuthn;
use RetroBB\Models\Mfa;

/**
 * Member security settings: TOTP enrollment, recovery codes and passkeys
 * (spec #49, tickets #52/#53/#57), plus the sign-in challenge every enrolled
 * account must pass between "password verified" and Auth::login().
 *
 * The proposed secret and the labels live in the session between the two
 * enrollment steps, so a client can never name the secret it is confirming.
 * Sensitive changes re-use the sign-in challenge as a step-up (ticket #54).
 * A discoverable passkey is also a complete login on its own
 * (passkeySignIn(), ADR 0009); any other credential is a second factor and
 * the password is required first.
 */
class MfaController
{
    /** How long a half-finished enrollment stays valid. */
    private const ENROLL_TTL = 900;

    /** Failed confirmations allowed per IP+account before a 15-minute pause. */
    private const ENROLL_MAX_FAILURES = 5;

    private const CODES_CAPPED = 'Too many attempts at authenticator codes on this account.'
        . ' Use a passkey or recovery code, or wait 15 minutes.';

    public function securityPage(): void
    {
        Guard::requireLogin('/settings/security');
        $me = Auth::user();
        $this->renderSecurity((int) $me['id'], null, self::pendingCodes());
    }

    /** POST: the member has saved their new recovery codes. */
    public function dismissCodes(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        unset($_SESSION['mfa_new_codes']);
        redirect('/settings/security');
    }

    /** Hold a fresh set for display until the member dismisses it. */
    private static function showCodes(array $codes): void
    {
        $_SESSION['mfa_new_codes'] = $codes;
    }

    /**
     * The set awaiting dismissal. Viewing does not use it up: any GET would
     * (#359). It goes with dismissal, sign-out or the session.
     *
     * @return string[]
     */
    private static function pendingCodes(): array
    {
        $codes = $_SESSION['mfa_new_codes'] ?? null;
        return is_array($codes) ? $codes : [];
    }

    public function startEnrollment(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (Crypto::key() === null) {
            $this->renderSecurity((int) $me['id'],
                "Two-step verification isn't available on this board yet.",
                []);
            return;
        }
        // A first factor needs the password, so a stolen session cannot plant
        // one; a further one needs the factor already enrolled.
        self::requireEnrollmentProof('/settings/security');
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
        // The pending secret must not outlive the factor proof that started
        // the enrollment (audit L-1): ENROLL_TTL is longer than the step-up
        // window. A first factor has nothing to prove, so this is a no-op.
        self::requireEnrollmentProof('/settings/security/enroll');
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
        // Confirming swaps the authenticator, so it needs the same recent
        // proof as starting the enrollment (audit L-1).
        self::requireEnrollmentProof('/settings/security/enroll');
        $me = Auth::user();
        $pending = $this->pendingEnrollment();
        if ($pending === null) {
            Guard::flashThenReturn('/settings/security', 'That setup expired — start again.');
        }
        // Its own key namespace, so guessing codes cannot lock out password
        // logins (and vice versa).
        $tkey = AuthController::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            Mfa::ENROLL_THROTTLE_PREFIX . (string) $me['username']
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
                "Two-step verification isn't available on this board yet.");
        }
        $codes = Mfa::activateTotp((int) $me['id'], (string) $pending['label'], $cipher, $step);
        unset($_SESSION['mfa_enroll']);
        AuthController::loginCleared($tkey);
        if ($codes !== []) {
            self::showCodes($codes);
        }
        Guard::flashThenReturn('/settings/security', 'Authenticator app added.', true);
    }

    public function challengeForm(): void
    {
        if (Auth::check()) {
            redirect('/');
        }
        $pending = $this->pendingSignIn();
        if ($pending === null) {
            redirect('/login');
        }
        $user = \RetroBB\Models\User::find((int) $pending['uid']);
        if ($user === null) {
            unset($_SESSION['mfa_pending']);
            redirect('/login');
        }
        $this->renderChallenge(null, $user);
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
        // enrollment attempt (and vice versa).
        $tkey = AuthController::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            Mfa::VERIFY_THROTTLE_PREFIX . (string) $user['username']
        );
        if (AuthController::loginBlocked($tkey, Mfa::MAX_SIGNIN_FAILURES)) {
            $this->renderChallenge('Too many attempts. Wait a few minutes and try again.', $user);
            return;
        }
        $akey = self::accountCodeKey((string) $user['username']);
        if ($akey !== null && AuthController::loginBlocked($akey, Mfa::MAX_ACCOUNT_TOTP_FAILURES)) {
            $this->renderChallenge(self::CODES_CAPPED, $user);
            return;
        }
        $ok = $this->verifyProof((int) $user['id']);
        if (!$ok) {
            AuthController::loginFailed($tkey);
            if ($akey !== null) {
                AuthController::loginFailed($akey);
            }
            // One message for every failure: never say which factor was
            // wrong, or whether one exists at all.
            $this->renderChallenge(
                'That sign-in could not be completed. Check your code and try again.', $user);
            return;
        }
        AuthController::signInSucceeded($tkey);
        if ($akey !== null) {
            AuthController::loginCleared($akey);
        }
        unset($_SESSION['mfa_pending']);
        // Shared with the password and passkey paths; the factor was proven,
        // so protected changes are open for the step-up window.
        AuthController::completeSignIn($user,
            Guard::localPath((string) ($pending['next'] ?? '/')), false,
            AuthController::PROOF_SECOND_FACTOR);
    }

    // --- passkey sign-in, no password (ticket #252, spec #250) -----------

    /** GET /login/passkey: a fresh assertion challenge with an empty allow-list. */
    public function passkeySignInOptions(): void
    {
        if (Auth::check() || !WebAuthn::available()) {
            Guard::notFound('/login/passkey');
        }
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        echo json_encode(WebAuthn::assertionOptions([]), JSON_UNESCAPED_SLASHES);
    }

    /**
     * POST /login/passkey: verify a discoverable assertion and start the
     * session. The member comes from the authenticator's user handle plus a
     * credential stored for that member, never from a typed username. A passkey
     * is a complete login for every account and every mfa_policy value.
     * Every refusal shows the same generic failure and counts against the
     * passkey sign-in's own per-IP bucket (`ip|passkey-signin`, ADR 0009).
     * The reason of each refusal goes to the server log only.
     */
    public function passkeySignIn(): void
    {
        Guard::csrf('/login');
        if (Auth::check()) {
            redirect('/');
        }
        $tkey = AuthController::throttleKey((string) ($_SERVER['REMOTE_ADDR'] ?? ''), 'passkey-signin');
        if (AuthController::loginBlocked($tkey)) {
            // Already blocked: do not extend the window.
            $this->passkeySignInRefused('throttled');
            return;
        }
        $user = null;
        $reason = 'unavailable';
        if (WebAuthn::available()) {
            // Spend the challenge first: one assertion attempt per challenge.
            $challenge = WebAuthn::takeChallenge(WebAuthn::TYPE_GET);
            $data = self::decodeAssertion(trim((string) ($_POST['passkey'] ?? '')));
            $userId = $data !== null ? WebAuthn::userIdFromHandle($data['userHandle']) : null;
            $credential = null;
            if ($challenge === null) {
                $reason = 'no-challenge';
            } elseif ($data === null) {
                $reason = 'bad-payload';
            } elseif ($userId === null) {
                $reason = 'bad-user-handle';
            } else {
                $credential = Mfa::passkey($data['credentialId'], $userId);
                $reason = 'unknown-credential';
            }
            if ($credential !== null) {
                if (!self::checkAssertion($data, $credential, $challenge)) {
                    $reason = 'assertion-rejected';
                } else {
                    // The stored flag is a label, not a gate: a verified answer
                    // to an empty allow-list that carries the member's handle
                    // is itself proof that the passkey is discoverable. Older
                    // rows and password managers that do not report credProps
                    // are flagged here, on first use (ADR 0009).
                    if ((int) ($credential['discoverable'] ?? 0) !== 1) {
                        Mfa::markDiscoverable((int) $credential['id']);
                    }
                    $user = \RetroBB\Models\User::find($userId);
                    $reason = 'user-missing';
                }
            }
        }
        if ($user === null) {
            $this->passkeySignInRefused($reason, $tkey);
            return;
        }
        // The same due-erasure rule as the password path: the account is gone.
        if (AuthController::erasedOnSignIn($user)) {
            $this->passkeySignInRefused('erased', $tkey);
            return;
        }
        $ban = \RetroBB\Models\Moderation::activeBan((int) $user['id']);
        if ($ban) {
            View::render('auth/login', ['pageTitle' => 'Log in', 'ban' => $ban]);
            return;
        }
        AuthController::signInSucceeded($tkey);
        AuthController::completeSignIn($user,
            Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/')),
            !empty($_POST['remember']), AuthController::PROOF_PASSKEY);
    }

    /**
     * The one generic refusal page for passkey sign-in. The reason code is
     * for the operator's log only (never the page, never credential bytes).
     * Pass the throttle key to count the attempt; omit it when the IP is
     * already blocked.
     */
    private function passkeySignInRefused(string $reason, ?string $tkey = null): void
    {
        error_log('RetroBB passkey sign-in refused: ' . $reason);
        if ($tkey !== null) {
            AuthController::loginFailed($tkey);
        }
        View::render('auth/login', ['pageTitle' => 'Log in', 'error' => 'Invalid login.']);
    }

    // --- step-up (ticket #54) -------------------------------------------

    public function stepUpForm(): void
    {
        Guard::requireLogin('/settings/security');
        $me = Auth::user();
        // No factor at all (not "unknown"): the password is the proof.
        if (Mfa::credentialState((int) $me['id']) === false) {
            $this->renderPasswordProof(null, $this->stepUpNext());
            return;
        }
        if (!Mfa::hasAnyCredential((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'Add a second factor first.');
        }
        $this->renderStepUp(null, $this->stepUpNext(), $me);
    }

    public function stepUpSubmit(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        $next = $this->stepUpNext();
        if (Mfa::credentialState((int) $me['id']) === false) {
            $user = \RetroBB\Models\User::find((int) $me['id']);
            $result = $user === null ? 'wrong'
                : AuthController::confirmPassword($user, (string) ($_POST['password'] ?? ''));
            if ($result !== 'ok') {
                $this->renderPasswordProof($result === 'blocked'
                    ? 'Too many attempts. Wait a few minutes and try again.'
                    : 'That password did not match. Try again.', $next);
                return;
            }
            Auth::markPasswordProven();
            redirect($next);
        }
        if (!Mfa::hasAnyCredential((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'Add a second factor first.');
        }
        // Same key namespace as the sign-in challenge: a wrong code must
        // never spend a password attempt, and vice versa.
        $tkey = AuthController::throttleKey(
            (string) ($_SERVER['REMOTE_ADDR'] ?? ''),
            Mfa::VERIFY_THROTTLE_PREFIX . (string) $me['username']
        );
        if (AuthController::loginBlocked($tkey, Mfa::MAX_SIGNIN_FAILURES)) {
            $this->renderStepUp('Too many attempts. Wait a few minutes and try again.', $next, $me);
            return;
        }
        $akey = self::accountCodeKey((string) $me['username']);
        if ($akey !== null && AuthController::loginBlocked($akey, Mfa::MAX_ACCOUNT_TOTP_FAILURES)) {
            $this->renderStepUp(self::CODES_CAPPED, $next, $me);
            return;
        }
        $ok = $this->verifyProof((int) $me['id']);
        if (!$ok) {
            AuthController::loginFailed($tkey);
            if ($akey !== null) {
                AuthController::loginFailed($akey);
            }
            $this->renderStepUp('That code did not match. Try again.', $next, $me);
            return;
        }
        AuthController::loginCleared($tkey);
        if ($akey !== null) {
            AuthController::loginCleared($akey);
        }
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
        if ($me === null) {
            return;
        }
        $state = Mfa::credentialState((int) $me['id']);
        // Only a definite "no credential" skips step-up. Unknown (a DB fault)
        // is treated as having a factor so the request is sent to step-up,
        // whose own hasAnyCredential gate fails closed too (audit L-3).
        if ($state === false || Mfa::recentlyAuthenticated()) {
            return;
        }
        redirect('/settings/security/stepup?next=' . rawurlencode(Guard::localPath($next)));
    }

    /**
     * requireRecent() for adding a factor: an account with none has only its
     * password to prove, and must (#364).
     */
    private static function requireEnrollmentProof(string $next): void
    {
        $me = Auth::user();
        if ($me === null) {
            return;
        }
        if (Mfa::credentialState((int) $me['id']) !== false) {
            self::requireRecent($next);
            return;
        }
        if (!Mfa::passwordRecentlyProven()) {
            redirect('/settings/security/stepup?next=' . rawurlencode(Guard::localPath($next)));
        }
    }

    public function removeCredential(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (!Mfa::hasAnyCredential((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'There is no second factor to remove.');
        }
        self::requireRecent('/settings/security');
        $ok = Mfa::removeCredential((int) $me['id'], (int) ($_POST['credential'] ?? 0));
        Guard::flashThenReturn('/settings/security',
            $ok ? 'Second factor removed.' : 'That second factor was already gone.', $ok);
    }

    public function regenerateCodes(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (!Mfa::hasAnyCredential((int) $me['id'])) {
            Guard::flashThenReturn('/settings/security', 'Add a second factor first.');
        }
        self::requireRecent('/settings/security');
        $codes = Mfa::regenerateRecoveryCodes((int) $me['id']);
        if ($codes === []) {
            Guard::flashThenReturn('/settings/security', 'Could not generate new codes — try again.');
        }
        self::showCodes($codes);
        Guard::flashThenReturn('/settings/security', 'New recovery codes generated. Save them now.', true);
    }

    // --- passkeys (ticket #57) -------------------------------------------

    /**
     * Show the registration page. A first factor needs a recent password,
     * a further one a step-up with an enrolled factor.
     */
    public function passkeyNewForm(): void
    {
        Guard::requireLogin('/settings/security');
        $me = Auth::user();
        if (Crypto::key() === null) {
            Guard::flashThenReturn('/settings/security',
                "Two-step verification isn't available on this board yet.");
        }
        if (!WebAuthn::available()) {
            Guard::flashThenReturn('/settings/security',
                'Passkeys need HTTPS or localhost, so they are unavailable on this board URL.'
                . ' Your authenticator app keeps working.');
        }
        self::requireEnrollmentProof('/settings/security/passkey/new');
        View::render('settings/passkey_new', $this->passkeyNewVars($me, null));
    }

    /** Verify the attestation the browser posted, then store the passkey. */
    public function passkeyAdd(): void
    {
        Guard::requireLogin('/settings/security');
        Guard::csrf('/settings/security');
        $me = Auth::user();
        if (Crypto::key() === null) {
            Guard::flashThenReturn('/settings/security',
                "Two-step verification isn't available on this board yet.");
        }
        if (!WebAuthn::available()) {
            Guard::flashThenReturn('/settings/security',
                'Passkeys need HTTPS or localhost, so they are unavailable on this board URL.'
                . ' Your authenticator app keeps working.');
        }
        self::requireEnrollmentProof('/settings/security/passkey/new');
        $label = mb_substr(trim((string) ($_POST['label'] ?? '')), 0, 64);
        if ($label === '') {
            $label = 'Passkey';
        }
        $payload = trim((string) ($_POST['passkey'] ?? ''));
        $data = $payload !== '' ? json_decode($payload, true) : null;
        $challenge = WebAuthn::takeChallenge(WebAuthn::TYPE_CREATE);
        $clientData = is_array($data)
            ? B64::decode((string) ($data['clientDataJSON'] ?? '')) : null;
        $attestation = is_array($data)
            ? B64::decode((string) ($data['attestationObject'] ?? '')) : null;
        // credProps.rk as reported by the browser (forwarded by
        // views/partials/webauthn_js.php, requested in
        // WebAuthn::registrationOptions); anything but true is unset. Some
        // password managers never report it: passkeySignIn() sets the flag
        // when the passkey proves itself.
        $discoverable = is_array($data) && ($data['discoverable'] ?? null) === true;
        $result = ($challenge !== null && $clientData !== null && $attestation !== null)
            ? WebAuthn::verifyRegistration($clientData, $attestation, $challenge)
            : null;
        if ($result === null || !Mfa::addPasskey((int) $me['id'], $label,
                (string) $result['credential_id'], (string) $result['public_key'],
                (int) $result['sign_count'], $discoverable)) {
            // One message for every failure: a stranger never learns which
            // check refused the credential.
            View::render('settings/passkey_new', $this->passkeyNewVars($me,
                'That passkey could not be added. Try again, or use an authenticator app.'));
            return;
        }
        // Recovery codes belong to the account, so a first passkey mints them
        // too. The passkey is already stored: a failure here must not 500.
        $codes = [];
        try {
            $codes = Mfa::ensureRecoveryCodes((int) $me['id']);
        } catch (\Throwable) {
        }
        if ($codes !== []) {
            self::showCodes($codes);
        }
        Guard::flashThenReturn('/settings/security', 'Passkey added.', true);
    }

    /**
     * The account-wide throttle key when this request is guessing an
     * authenticator code, null for a passkey or recovery code. Follows
     * verifyProof()'s precedence.
     */
    private static function accountCodeKey(string $username): ?string
    {
        if (trim((string) ($_POST['passkey'] ?? '')) !== ''
                || trim((string) ($_POST['recovery'] ?? '')) !== '') {
            return null;
        }
        return AuthController::throttleKey('', Mfa::ACCOUNT_THROTTLE_PREFIX . $username);
    }

    /**
     * One factor proof for this user: passkey, recovery code, or TOTP code.
     * Shared by the sign-in challenge and step-up so both gates agree.
     */
    private function verifyProof(int $userId): bool
    {
        $passkey = trim((string) ($_POST['passkey'] ?? ''));
        if ($passkey !== '') {
            return $this->verifyPasskeyProof($userId, $passkey);
        }
        // Recovery codes are accepted case- and separator-insensitively.
        $recovery = trim((string) ($_POST['recovery'] ?? ''));
        if ($recovery !== '') {
            return Mfa::useRecoveryCode($userId, $recovery);
        }
        return Mfa::verifyTotp($userId, (string) ($_POST['code'] ?? ''));
    }

    /**
     * Verify a posted assertion for this user and advance its counter. Shared
     * by the sign-in challenge and step-up so both gates agree.
     */
    private function verifyPasskeyProof(int $userId, string $payload): bool
    {
        $challenge = WebAuthn::takeChallenge(WebAuthn::TYPE_GET);
        $data = self::decodeAssertion($payload);
        if ($challenge === null || $data === null) {
            return false;
        }
        $credential = Mfa::passkey($data['credentialId'], $userId);
        return $credential !== null && self::checkAssertion($data, $credential, $challenge);
    }

    /**
     * Decode a posted assertion payload, or null when any part is missing.
     *
     * @return array{credentialId:string,clientData:string,authData:string,signature:string,userHandle:?string}|null
     */
    private static function decodeAssertion(string $payload): ?array
    {
        $data = $payload !== '' ? json_decode($payload, true) : null;
        if (!is_array($data)) {
            return null;
        }
        $credentialId = (string) ($data['credentialId'] ?? '');
        $clientData = B64::decode((string) ($data['clientDataJSON'] ?? ''));
        $authData = B64::decode((string) ($data['authenticatorData'] ?? ''));
        $signature = B64::decode((string) ($data['signature'] ?? ''));
        if ($credentialId === '' || $clientData === null || $authData === null || $signature === null) {
            return null;
        }
        return [
            'credentialId' => $credentialId,
            'clientData' => $clientData,
            'authData' => $authData,
            'signature' => $signature,
            'userHandle' => is_string($data['userHandle'] ?? null) ? $data['userHandle'] : null,
        ];
    }

    /**
     * Verify a decoded assertion against a stored credential and advance its
     * counter: the one check behind step-up, the second-factor challenge and
     * passkey sign-in, so the first-factor path is no weaker.
     */
    private static function checkAssertion(array $data, array $credential, string $challenge): bool
    {
        $count = WebAuthn::verifyAssertion($data['clientData'], $data['authData'], $data['signature'],
            (string) $credential['public_key'], (int) $credential['sign_count'], $challenge);
        return $count !== null && Mfa::recordPasskeyUse((int) $credential['id'], $count);
    }

    /** @return array|null assertion options when this user has a usable passkey */
    private function passkeyAssertionOptions(?array $user): ?array
    {
        if ($user === null || !WebAuthn::available()) {
            return null;
        }
        $ids = array_column(Mfa::passkeys((int) $user['id']), 'credential_id');
        return $ids === [] ? null : WebAuthn::assertionOptions($ids);
    }

    private function passkeyNewVars(array $me, ?string $error): array
    {
        return [
            'passkeyOptions' => WebAuthn::registrationOptions(
                (int) $me['id'],
                (string) $me['username'],
                array_column(Mfa::passkeys((int) $me['id']), 'credential_id')
            ),
            'label' => '',
            'error' => $error,
            'pageTitle' => 'Add passkey — ' . board_name(),
        ];
    }

    /** The requested local path, never an off-site one. */
    private function stepUpNext(): string
    {
        return Guard::localPath((string) ($_POST['next'] ?? $_GET['next'] ?? '/settings/security'));
    }

    private function renderPasswordProof(?string $error, string $next): void
    {
        View::render('settings/stepup', [
            'error' => $error,
            'next' => $next,
            'passkeyOptions' => null,
            'passwordOnly' => true,
            'pageTitle' => "Confirm it's you — " . board_name(),
        ]);
    }

    private function renderStepUp(?string $error, string $next, ?array $user = null): void
    {
        View::render('settings/stepup', [
            'error' => $error,
            'next' => $next,
            'passkeyOptions' => $this->passkeyAssertionOptions($user),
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

    private function renderChallenge(?string $error, ?array $user = null): void
    {
        View::render('auth/mfa', [
            'error' => $error,
            'passkeyOptions' => $this->passkeyAssertionOptions($user),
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
            'passkeys' => Mfa::passkeys($userId),
            'hasAny' => Mfa::hasAnyCredential($userId),
            'passkeysAvailable' => WebAuthn::available(),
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
            // Inline SVG: the provisioning URI never travels in a URL
            // (no image endpoint, nothing to cache or log), and null only
            // for an absurd board-name/username pair, where the key below
            // is the whole enrollment story.
            'qr' => Qr::svg($uri),
            'label' => (string) $pending['label'],
            'error' => $error,
            'pageTitle' => 'Add authenticator app — ' . board_name(),
        ];
    }
}
