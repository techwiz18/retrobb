<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Controllers\MfaController;
use RetroBB\Core\Auth;
use RetroBB\Core\ErasureResult;
use RetroBB\Core\Guard;
use RetroBB\Core\View;
use RetroBB\Models\Mfa;
use RetroBB\Models\PendingErasure;
use RetroBB\Models\User;

/** Members, groups, super grants and bans (issue #47). */
class UsersAdminController
{
    public function usersPage(): void
    {
        Guard::requireAdmin();
        $page = \RetroBB\Core\Page::fromRequest(User::count(), 50);
        $page->redirectIfOutOfRange();
        View::render('admin/users', [
            'users' => User::adminPage($page->page(), 50),
            'page' => $page,
            'pageTitle' => 'Users — AdminCP',
        ]);
    }

    public function bansPage(): void
    {
        Guard::requireAdmin();
        $page = \RetroBB\Core\Page::fromRequest(\RetroBB\Models\Moderation::banCount(), 50);
        $page->redirectIfOutOfRange();
        View::render('admin/bans', [
            'bans' => \RetroBB\Models\Moderation::banPage($page->page(), 50),
            'page' => $page,
            'pageTitle' => 'Bans — AdminCP',
        ]);
    }

    /** Members in a Pending erasure. Loading it also erases any whose period has ended. */
    public function erasuresPage(): void
    {
        Guard::requireAdmin();
        PendingErasure::processAllDue();
        View::render('admin/erasures', [
            'pending' => PendingErasure::listPending(),
            'pageTitle' => 'Pending erasures — AdminCP',
        ]);
    }

    /** Erase a pending member now. Only a super admin may erase staff. */
    public function runErasure(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin/erasures');
        MfaController::requireRecent('/admin/erasures');
        $target = User::find($id);
        if (!$target || !PendingErasure::isPending($target)) {
            Guard::flashThenReturn('/admin/erasures', 'That member is not pending erasure.');
        }
        if (in_array($target['user_group'], ['admin', 'mod'], true) && !Auth::isSuper()) {
            Guard::flashThenReturn('/admin/erasures', 'Only a super admin can erase a staff account.');
        }
        $res = PendingErasure::runNow($id, (int) Auth::user()['id']);
        if ($res === null) {
            Guard::flashThenReturn('/admin/erasures', 'That erasure is already being processed. Reload in a moment.');
        }
        if (!$res->ran) {
            Guard::flashThenReturn('/admin/erasures', 'Not erased: ' . ($res->refusal ?? $res->error ?? 'unknown reason') . '.');
        }
        Guard::flashThenReturn('/admin/erasures', 'Member erased.' . ($res->pluginFailures !== [] ? ' A plugin failed to clean up; see the server log.' : ''), true);
    }

    public function setGroup(int $id): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        MfaController::requireRecent('/admin/users');
        // never demote yourself
        if (Auth::user() && (int) Auth::user()['id'] === $id) {
            redirect('/admin');
        }
        User::setGroup($id, (string) ($_POST['group'] ?? 'member'));
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'setgroup', 'user', $id, '-> ' . (string) ($_POST['group'] ?? 'member'));
        redirect('/admin/users');
    }

    /** Grant/revoke the super tier. Supers manage supers, never themselves. */
    public function superToggle(int $id): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin');
        MfaController::requireRecent('/admin/users');
        $me = Auth::user();
        if ($me && (int) $me['id'] === $id) {
            redirect('/admin/users');
        }
        $target = User::find($id);
        if (!$target || ($target['user_group'] ?? '') !== 'admin') {
            redirect('/admin/users');
        }
        $on = !((int) ($target['is_super'] ?? 0) === 1);
        User::setSuper($id, $on);
        \RetroBB\Core\Modlog::log((int) $me['id'], $on ? 'super_grant' : 'super_revoke', 'user', $id, $target['username']);
        redirect('/admin/users');
    }

    /** Super-admin MFA reset: clears another member's factors and logs it (ticket #56). */
    public function mfaReset(int $id): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/users');
        MfaController::requireRecent('/admin/users');
        $me = Auth::user();
        // A hijacked super session must not strip its own second factor.
        if ($me === null || (int) $me['id'] === $id) {
            redirect('/admin/users');
        }
        $target = User::find($id);
        if (!$target) {
            Guard::flashThenReturn('/admin/users', 'That member no longer exists.');
        }
        if (!Mfa::resetForUser($id)) {
            Guard::flashThenReturn('/admin/users', 'Could not reset MFA — try again.');
        }
        \RetroBB\Core\Modlog::log((int) $me['id'], 'mfa_reset', 'user', $id, (string) $target['username']);
        Guard::flashThenReturn('/admin/users', 'MFA reset for ' . $target['username'] . '.', true);
    }

    /** Staff verify an account by hand (ticket #60): for boards without mail. */
    public function verifyUser(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin/users');
        $target = User::find($id);
        if (!$target) {
            Guard::flashThenReturn('/admin/users', 'That member no longer exists.');
        }
        if (!User::markVerified($id)) {
            Guard::flashThenReturn('/admin/users', 'Could not verify that member — try again.');
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'verify_email', 'user', $id, (string) $target['username']);
        Guard::flashThenReturn('/admin/users', $target['username'] . ' marked as verified.', true);
    }

    /** Why the signed-in admin may not erase $target here, or null when they may. */
    private static function eraseBlock(?array $target): ?string
    {
        if ($target === null || ($target['user_group'] ?? '') === \RetroBB\Core\DeletedUser::GROUP) {
            return 'That member no longer exists.';
        }
        if ((int) $target['id'] === (int) Auth::user()['id']) {
            return 'You cannot erase your own account here. Use the erase option in your own account settings.';
        }
        if ((int) ($target['is_super'] ?? 0) === 1) {
            return 'A super admin cannot be erased. Remove their super status first.';
        }
        if (in_array($target['user_group'], ['admin', 'mod'], true) && !Auth::isSuper()) {
            return 'Erasing a moderator or admin needs a super admin.';
        }
        return null;
    }

    /** Confirmation page for erasing a member (ticket #188, ADR 0008). */
    public function eraseForm(int $id): void
    {
        Guard::requireAdmin();
        MfaController::requireRecent('/admin/users');
        $target = User::find($id);
        $block = self::eraseBlock($target);
        if ($block !== null) {
            Guard::flashThenReturn('/admin/users', $block);
        }
        View::render('admin/erase-member', [
            'target' => $target,
            'pageTitle' => 'Erase member — AdminCP',
        ]);
    }

    /** Erase a member at once, on request. The typed username is the confirmation. */
    public function erase(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin/users');
        MfaController::requireRecent('/admin/users');
        $target = User::find($id);
        $block = self::eraseBlock($target);
        if ($block !== null) {
            Guard::flashThenReturn('/admin/users', $block);
        }
        $back = '/admin/user/' . $id . '/erase';
        if (trim((string) ($_POST['username'] ?? '')) !== $target['username']) {
            Guard::flashThenReturn($back, 'The username you typed did not match, so nothing was erased.');
        }
        $result = PendingErasure::eraseDirect($id, (int) Auth::user()['id']);
        if ($result === null) {
            Guard::flashThenReturn($back, 'Another erasure or cancellation is running for this member, so nothing was erased. Try again.');
        }
        if (!$result->ran) {
            $why = match ($result->refusal) {
                ErasureResult::SUPER_ADMIN => 'A super admin cannot be erased.',
                ErasureResult::LAST_ADMIN => 'The last remaining admin cannot be erased.',
                ErasureResult::NOT_FOUND, ErasureResult::DELETED_USER => 'That member no longer exists.',
                ErasureResult::NO_APP_KEY => 'This member is under an active ban and the board has no app key, so their email cannot be fingerprinted. Generate the app key under Security first, then erase them.',
                default => 'The erasure failed and was rolled back; nothing changed. See the PHP error log.',
            };
            Guard::flashThenReturn('/admin/users', $why);
        }
        $msg = 'Member erased. Their posts and topics now show as Deleted user.';
        if ($result->pluginFailures !== []) {
            $names = array_map(static fn(array $f): string => $f['callback'], $result->pluginFailures);
            $msg .= ' ' . count($names) . ' plugin callback(s) failed and were logged: ' . implode(', ', $names) . '.';
            Guard::flashThenReturn('/admin/users', $msg);
        }
        Guard::flashThenReturn('/admin/users', $msg, true);
    }

    public function unban(int $banId): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $unbannedId = \RetroBB\Models\Moderation::unban($banId, (int) Auth::user()['id'], (string) ($_POST['reason'] ?? ''));
        if ($unbannedId < 0) {
            Guard::flashThenReturn('/admin/bans', 'Only super admins can lift staff bans.');
        }
        redirect('/admin/bans');
    }
}
