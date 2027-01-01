<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Guard;
use RetroBB\Core\ImagePolicy;
use RetroBB\Core\ImageStore;
use RetroBB\Core\Page;
use RetroBB\Core\Slug;
use RetroBB\Core\View;
use RetroBB\Models\User;
use RetroBB\Core\Db;

class ProfileController
{
    public function index(): void
    {
        // Members is a public, unbounded list: page it instead of loading
        // (and rendering) every account on one screen.
        $perPage = 50;
        $page = Page::fromRequest(User::count(), $perPage);
        $page->redirectIfOutOfRange();
        $users = User::paginate($page->page(), $perPage);
        page_users('members', array_column($users, 'id'));
        View::render('profile/index', [
            'users' => $users,
            'page' => $page,
            'pageTitle' => 'Members — ' . board_name(),
        ]);
    }

    public function show(string $segment): void
    {
        $parsed = Slug::parseSuffixed($segment, 'u');
        if (!$parsed) {
            Guard::notFound('/members/' . $segment);
        }
        [$uname, $id] = $parsed;
        $user = User::find($id);
        if (!$user) {
            Guard::notFound('/members/' . $segment);
        }
        $canonical = Slug::memberUrl($user);
        if (!\is_canonical($canonical)) {
            redirect($canonical, 301);
        }
        $pdo = Db::pdo();
        // Hide topics from forums the viewer may not view (issue #64).
        $st = $pdo->prepare('SELECT t.id, t.title, t.slug, p.created_at FROM posts p JOIN topics t ON t.id=p.topic_id WHERE p.user_id=? AND p.deleted=0 AND t.deleted=0 AND ' . \RetroBB\Core\ForumAccess::visibleSql(\RetroBB\Core\Auth::user(), 't.forum_id') . ' ORDER BY p.id DESC LIMIT 10');
        $st->execute([$id]);
        $recent = $st->fetchAll();
        $isMod = \RetroBB\Core\Auth::hasStaffPowers();
        $me = \RetroBB\Core\Auth::user();
        $isSelf = $me !== null && (int) $me['id'] === $id;
        View::render('profile/show', [
            'profile' => $user,
            'recent' => $recent,
            'warnings' => ($isMod || $isSelf) ? \RetroBB\Models\Moderation::warningsFor($me, $id) : [],
            'activeBan' => ($isMod || $isSelf) ? \RetroBB\Models\Moderation::activeBan($id) : null,
            'pageTitle' => $user['username'] . ' — ' . board_name(),
            'canonical' => canonical_url($canonical),
        ]);
    }

    public function warn(int $id): void
    {
        Guard::requireModerator();
        Guard::csrf('/members');
        $user = User::find($id);
        if (!$user) {
            redirect('/members');
        }
        $reason = trim((string) ($_POST['reason'] ?? ''));
        if (mb_strlen($reason) < 3) {
            $_SESSION['flash_error'] = 'Give a short warning reason.';
            redirect(\RetroBB\Core\Slug::memberUrl($user));
        }
        if (!\RetroBB\Models\Moderation::warn($id, (int) \RetroBB\Core\Auth::user()['id'], $reason)) {
            $_SESSION['flash_error'] = $user['user_group'] === 'admin'
                ? 'Admins cannot be warned.'
                : 'Only super admins can warn staff.';
            redirect(\RetroBB\Core\Slug::memberUrl($user));
        }
        $_SESSION['flash_ok'] = 'Warning recorded.';
        redirect(\RetroBB\Core\Slug::memberUrl($user));
    }

    public function ban(int $id): void
    {
        Guard::requireModerator();
        Guard::csrf('/members');
        $user = User::find($id);
        if (!$user) {
            redirect('/members');
        }
        if ($user['user_group'] === 'admin') {
            $_SESSION['flash_error'] = 'Admins cannot be banned here.';
            redirect(\RetroBB\Core\Slug::memberUrl($user));
        }
        $reason = trim((string) ($_POST['reason'] ?? ''));
        $daysRaw = trim((string) ($_POST['days'] ?? ''));
        $days = $daysRaw === '' ? null : max(1, min(3650, (int) $daysRaw));
        if (mb_strlen($reason) < 3) {
            $_SESSION['flash_error'] = 'Give a short ban reason.';
            redirect(\RetroBB\Core\Slug::memberUrl($user));
        }
        $banId = \RetroBB\Models\Moderation::ban($id, (int) \RetroBB\Core\Auth::user()['id'], $reason, $days);
        if ($banId === 0) {
            $_SESSION['flash_error'] = $user['user_group'] === 'admin'
                ? 'Admins cannot be banned here.'
                : 'Only super admins can ban staff.';
            redirect(\RetroBB\Core\Slug::memberUrl($user));
        }
        \RetroBB\Core\Auth::refresh($user);
        $_SESSION['flash_ok'] = 'User banned.';
        redirect(\RetroBB\Core\Slug::memberUrl($user));
    }

    public function unban(int $banId): void
    {
        Guard::requireModerator();
        Guard::csrf('/members');
        $unbannedId = \RetroBB\Models\Moderation::unban($banId, (int) \RetroBB\Core\Auth::user()['id'], (string) ($_POST['reason'] ?? ''));
        if ($unbannedId < 0) {
            $_SESSION['flash_error'] = 'Only super admins can lift staff bans.';
        } elseif ($unbannedId > 0) {
            $_SESSION['flash_ok'] = 'Ban lifted.';
        } else {
            $_SESSION['flash_error'] = 'That ban no longer exists.';
        }
        // Land on the member profile: mods can see it, while /admin/bans
        // is admin-only (bouncing a mod there is a 403).
        $banUser = $unbannedId > 0 ? User::find($unbannedId) : null;
        redirect($banUser ? \RetroBB\Core\Slug::memberUrl($banUser) : '/members');
    }

    public function settingsForm(): void
    {
        Guard::requireLogin('/settings/profile');
        $me = \RetroBB\Core\Auth::user();
        $user = User::find((int) $me['id']);
        \RetroBB\Core\View::render('profile/edit', [
            'edituser' => $user, 'pageTitle' => 'Edit profile — ' . board_name(),
            'error' => null,
        ]);
    }

    public function settingsSubmit(): void
    {
        Guard::requireLogin('/settings/profile');
        Guard::csrf('/settings/profile');
        $me = \RetroBB\Core\Auth::user();
        $user = User::find((int) $me['id']);
        $which = (string) ($_POST['form'] ?? 'profile');
        if ($which === 'password') {
            // A stolen session must not replace the password; the factor is
            // proven first (unenrolled members have nothing to prove).
            MfaController::requireRecent('/settings/profile');
            if ((string) ($_POST['new'] ?? '') !== (string) ($_POST['new2'] ?? '')) {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => 'New passwords do not match.']);
                return;
            }
            $confirm = AuthController::confirmPassword($user, (string) ($_POST['current'] ?? ''));
            if ($confirm === 'blocked') {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => 'Too many attempts. Wait a few minutes and try again.']);
                return;
            }
            if ($confirm !== 'ok') {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => 'Current password is wrong.']);
                return;
            }
            $res = User::changePassword((int) $me['id'], (string) ($_POST['current'] ?? ''), (string) ($_POST['new'] ?? ''));
            if (!$res['ok']) {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => $res['error']]);
                return;
            }
            \RetroBB\Core\Auth::rotate();
            \RetroBB\Core\Auth::refresh(User::find((int) $me['id']));
            \RetroBB\Models\RememberToken::clearCookie();
            $_SESSION['flash_ok'] = 'Password changed.';
            redirect(\RetroBB\Core\Slug::memberUrl($user));
        }
        $res = null;
        if ($which === 'avatar') {
            $err = $this->handleAvatar((int) $me['id'], $user);
            if ($err !== null) {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => User::find((int) $me['id']), 'pageTitle' => 'Edit profile', 'error' => $err]);
                return;
            }
            $_SESSION['flash_ok'] = 'Avatar updated.';
            redirect(\RetroBB\Core\Slug::memberUrl(User::find((int) $me['id'])));
        }
        $newEmail = trim((string) ($_POST['email'] ?? ''));
        // Only a real email change needs the factor; a bio-only edit does not.
        if ($newEmail !== (string) $user['email']) {
            MfaController::requireRecent('/settings/profile');
            // A hijacked session must not redirect recovery mail (audit R-2).
            $confirm = AuthController::confirmPassword($user, (string) ($_POST['email_password'] ?? ''));
            if ($confirm === 'blocked') {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => 'Too many attempts. Wait a few minutes and try again.']);
                return;
            }
            if ($confirm !== 'ok') {
                \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => 'Enter your current password to change your email.']);
                return;
            }
        }
        $res = User::updateProfile((int) $me['id'], $newEmail, (string) ($_POST['bio'] ?? ''));
        if (!$res['ok']) {
            \RetroBB\Core\View::render('profile/edit', ['edituser' => $user, 'pageTitle' => 'Edit profile', 'error' => $res['error']]);
            return;
        }
        if (!empty($res['email_changed'])) {
            \RetroBB\Core\Auth::refresh(User::find((int) $me['id']));
            $fresh = User::find((int) $me['id']);
            $sent = $fresh !== null && \RetroBB\Controllers\AuthController::sendActivation($fresh);
            $_SESSION['flash_ok'] = $sent
                ? 'Profile updated. Check your new address for a verification link; posting resumes once you verify it.'
                : 'Profile updated. Your new address needs verifying, but no verification link could be sent — request a new one from the verification page.';
            redirect(\RetroBB\Core\Slug::memberUrl($fresh ?? $user));
        }
        $_SESSION['flash_ok'] = 'Profile updated.';
        redirect(\RetroBB\Core\Slug::memberUrl(User::find((int) $me['id'])));
    }

    /**
     * Avatar choice (own profile only — settingsSubmit already scoped).
     * Returns an error string, or null on success.
     */
    private function handleAvatar(int $id, array $user): ?string
    {
        $kind = (string) ($_POST['avatar_kind'] ?? 'none');
        if ($kind === 'upload' && !feature('avatars_upload')) {
            return 'Avatar uploads are disabled.';
        }
        if ($kind === 'link' && !feature('avatars_link')) {
            return 'Linked avatars are disabled.';
        }
        if ($kind !== 'upload' && $kind !== 'link') {
            ImageStore::remove(ImagePolicy::avatar($id), (string) ($user['avatar_file'] ?? ''));
            User::updateAvatar($id, 'none', '', '');
            return null;
        }
        if ($kind === 'link') {
            $url = mb_substr(trim((string) ($_POST['avatar_url'] ?? '')), 0, 500);
            if (!avatar_link_ok($url)) {
                return 'Give a direct https link ending in .jpg, .png, .gif, .webp or .avif.';
            }
            ImageStore::remove(ImagePolicy::avatar($id), (string) ($user['avatar_file'] ?? ''));
            User::updateAvatar($id, 'link', $url, '');
            return null;
        }
        // Upload: validate the actual bytes, never the client-supplied name.
        $f = $_FILES['avatar'] ?? null;
        if (!is_array($f) || ($f['error'] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK) {
            return 'Choose an image file to upload.';
        }
        $res = ImageStore::stage($f, ImagePolicy::avatar($id));
        if (!$res->ok) {
            return (string) $res->message;
        }
        ImageStore::remove(ImagePolicy::avatar($id), (string) ($user['avatar_file'] ?? ''));
        User::updateAvatar($id, 'upload', '', $res->name);
        return null;
    }
}
