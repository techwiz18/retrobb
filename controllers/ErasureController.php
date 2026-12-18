<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\Guard;
use RetroBB\Core\Mail;
use RetroBB\Core\Passwords;
use RetroBB\Core\View;
use RetroBB\Models\Mfa;
use RetroBB\Models\PendingErasure;
use RetroBB\Models\User;

/**
 * A member's own erasure (issue #189, spec #184): ask for it from account
 * settings, then cancel from the emailed link or from the one page a Pending
 * erasure can sign in to. The erasure itself is Erasure::run() (ADR 0008).
 */
class ErasureController
{
    /** How long a signed-in-but-pending visitor may sit on the cancel page. */
    private const CANCEL_TTL = 600;

    // --- asking for it (member) -------------------------------------------

    public function settingsForm(): void
    {
        Guard::requireLogin('/settings/erase');
        // A member with a second factor proves it before the form shows.
        MfaController::requireRecent('/settings/erase');
        $this->renderForm(null);
    }

    public function settingsSubmit(): void
    {
        Guard::requireLogin('/settings/erase');
        Guard::csrf('/settings/erase');
        $me = Auth::user();
        $user = User::find((int) $me['id']);
        if ($user === null) {
            Guard::notFound('/settings/erase');
        }
        if (!PendingErasure::emailConfigured()) {
            Guard::flashThenReturn('/settings/erase', 'This board cannot send email, so it cannot start an erasure for you. Contact an admin.');
        }
        // The factor is proven first (unenrolled members have nothing to prove).
        MfaController::requireRecent('/settings/erase');
        // A hijacked session must not be able to guess the password at will.
        $tkey = AuthController::throttleKey((string) ($_SERVER['REMOTE_ADDR'] ?? ''), 'erase-password:' . (string) $user['username']);
        if (AuthController::loginBlocked($tkey)) {
            Guard::flashThenReturn('/settings/erase', 'Too many attempts. Wait a few minutes and try again.');
        }
        if (!Passwords::verify((string) ($_POST['password'] ?? ''), $user)) {
            AuthController::loginFailed($tkey);
            Guard::flashThenReturn('/settings/erase', 'That password is not right.');
        }
        AuthController::loginCleared($tkey);
        $res = PendingErasure::request((int) $user['id']);
        if (!$res['ok']) {
            Guard::flashThenReturn('/settings/erase', $res['error']);
        }
        $link = Mail::cancelErasureLink($res['token']);
        $sent = $link !== '' && Mail::send(
            (string) $user['email'],
            'Erasure of your ' . board_name() . ' account',
            "You asked to erase the account '" . $user['username'] . "' on " . board_name() . ".\n\n"
            . 'It will be erased in ' . PendingErasure::DAYS . " days. Until then you cannot post or sign in except to cancel.\n\n"
            . "To keep your account, open this link and confirm:\n\n"
            . $link . "\n\n"
            . 'The link works once and stops working when the ' . PendingErasure::DAYS . " days end. "
            . "You can also cancel by signing in with your password.\n\n"
            . "If you did not ask for this, cancel it now and change your password."
        );
        // The request already revoked every session, this one included.
        Auth::logout(true);
        $_SESSION['flash_ok'] = $sent
            ? 'Erasure requested. Check your email: the link there cancels it, and so does signing in within ' . PendingErasure::DAYS . ' days.'
            : 'Erasure requested, but the email could not be sent. Sign in within ' . PendingErasure::DAYS . ' days to cancel it.';
        redirect('/login');
    }

    // --- cancelling from the emailed link (public) -------------------------

    public function cancelLinkPage(): void
    {
        $token = trim((string) ($_GET['token'] ?? ''));
        View::render('auth/erasure-cancel', [
            'pageTitle' => 'Cancel erasure — ' . board_name(),
            'token' => $token,
            'valid' => $token !== '' && PendingErasure::checkToken($token),
            'done' => false,
        ]);
    }

    public function cancelLinkSubmit(): void
    {
        Guard::csrf('/login');
        $token = trim((string) ($_POST['token'] ?? ''));
        $tkey = PendingErasure::tokenThrottleKey();
        $id = null;
        if (!AuthController::loginBlocked($tkey, PendingErasure::MAX_BAD_TOKENS)) {
            $id = PendingErasure::cancelWithToken($token);
            if ($id === null) {
                AuthController::loginFailed($tkey);
            }
        }
        if ($id === null) {
            View::render('auth/erasure-cancel', [
                'pageTitle' => 'Cancel erasure — ' . board_name(),
                'token' => '', 'valid' => false, 'done' => false,
            ]);
            return;
        }
        View::render('auth/erasure-cancel', [
            'pageTitle' => 'Cancel erasure — ' . board_name(),
            'token' => '', 'valid' => false, 'done' => true,
        ]);
    }

    // --- signing in while pending (public) ---------------------------------

    /**
     * Park a password-verified (and, if enrolled, factor-verified) member of a
     * Pending erasure on the cancel page. They are not signed in: nothing else
     * on the board sees them.
     */
    public static function holdForCancel(array $user, bool $factorProven): never
    {
        $_SESSION['erasure_cancel'] = [
            'uid' => (int) $user['id'],
            'at' => time(),
            'factor' => $factorProven,
        ];
        redirect('/login/erasure');
    }

    public function pendingPage(): void
    {
        $user = $this->heldMember();
        View::render('auth/erasure-pending', [
            'pageTitle' => 'Erasure pending — ' . board_name(),
            'dueAt' => PendingErasure::dueAt($user),
        ]);
    }

    public function pendingCancel(): void
    {
        Guard::csrf('/login');
        $held = $_SESSION['erasure_cancel'] ?? null;
        $user = $this->heldMember();
        unset($_SESSION['erasure_cancel']);
        if (!PendingErasure::cancelSignedIn((int) $user['id'])) {
            Guard::flashThenReturn('/login', 'That erasure can no longer be cancelled.');
        }
        $fresh = User::find((int) $user['id']);
        if ($fresh === null) {
            redirect('/login');
        }
        Auth::login($fresh);
        if (!empty($held['factor'])) {
            Auth::markMfaRecent();
        }
        $_SESSION['flash_ok'] = 'Erasure cancelled. Your account is back as it was.';
        redirect('/');
    }

    /** The member the cancel page is for, or the visitor goes back to sign in. */
    private function heldMember(): array
    {
        $held = $_SESSION['erasure_cancel'] ?? null;
        if (!is_array($held) || !isset($held['uid'], $held['at'])
            || time() - (int) $held['at'] > self::CANCEL_TTL || Auth::check()) {
            unset($_SESSION['erasure_cancel']);
            redirect('/login');
        }
        $user = User::find((int) $held['uid']);
        if ($user === null || !PendingErasure::isPending($user)) {
            unset($_SESSION['erasure_cancel']);
            redirect('/login');
        }
        return $user;
    }

    private function renderForm(?string $error): void
    {
        $me = Auth::user();
        View::render('settings/erase', [
            'pageTitle' => 'Erase my account — ' . board_name(),
            'error' => $error,
            'canEmail' => PendingErasure::emailConfigured(),
            'days' => PendingErasure::DAYS,
            'hasFactor' => Mfa::hasAnyCredential((int) $me['id']),
        ]);
    }
}
