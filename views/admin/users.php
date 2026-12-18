<?php /** @var array $users */ /** @var \RetroBB\Core\Page $page */ ?>
<h1 class="maintitle">AdminCP — Users</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'users']); ?>
<?php $me = \RetroBB\Core\Auth::user(); $iAmSuper = \RetroBB\Core\Auth::isSuper(); ?>
<div class="recent-list">
<?php foreach ($users as $u): ?>
<div class="recent-row"><span><?= username_html($u) ?> <span class="group group-<?= e($u['user_group']) ?>"><?= e($u['user_group']) ?></span><?php if (!empty($u['is_super'])): ?> <b title="Unrestricted tier">super</b><?php endif; ?></span>
<span><?php if ($iAmSuper && (int) $u['id'] !== (int) ($me['id'] ?? 0) && $u['user_group'] === 'admin'): ?><form method="post" action="<?= e(url('/admin/user/' . (int) $u['id'] . '/super')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn"><?= !empty($u['is_super']) ? 'Revoke super' : 'Make super' ?></button></form> <?php endif; ?><?php if (isset($u['email_verified']) && (int) $u['email_verified'] === 0): ?><form method="post" action="<?= e(url('/admin/user/' . (int) $u['id'] . '/verify')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Mark this account's email address as verified">Verify email</button></form> <?php endif; ?><?php if ($iAmSuper && (int) $u['id'] !== (int) ($me['id'] ?? 0)): ?><form method="post" action="<?= e(url('/admin/user/' . (int) $u['id'] . '/mfa-reset')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Clear this member's authenticator apps and recovery codes">Reset MFA</button></form> <?php endif; ?><?php if ((int) $u['id'] !== (int) ($me['id'] ?? 0) && empty($u['is_super']) && ($iAmSuper || $u['user_group'] === 'member')): ?><a class="smallbtn" href="<?= e(url('/admin/user/' . (int) $u['id'] . '/erase')) ?>" title="Remove this member's personal data; their posts stay under Deleted user">Erase</a> <?php endif; ?><?php if ($iAmSuper): ?><form method="post" action="<?= e(url('/admin/user/' . (int) $u['id'] . '/group')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?>
<select name="group"><option value="member">member</option><option value="mod" <?= $u['user_group'] === 'mod' ? 'selected' : '' ?>>mod</option><option value="admin" <?= $u['user_group'] === 'admin' ? 'selected' : '' ?>>admin</option></select>
<button class="smallbtn">Set</button></form><?php endif; ?></span></div>
<?php endforeach; ?>
</div>
<?php \RetroBB\Core\View::partial('partials/page-pager', ['page' => $page]); ?>
