<?php /** @var array $target */ ?>
<h1 class="maintitle">AdminCP — Erase member</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'users']); ?>
<div class="flash-error">You are about to erase <b><?= e($target['username']) ?></b>. This cannot be undone.</div>
<ul>
<li>Their posts and topics stay, shown under <b>Deleted user</b>.</li>
<li>Their personal data is removed: email address, avatar, profile fields, sign-in sessions, MFA, drafts, alerts and reactions. A direct message stays for the other person.</li>
<li>Moderation records stay, with their name replaced by Deleted user.</li>
<li>It takes effect at once. There is no pending period and no way to restore the account.</li>
</ul>
<form method="post" action="<?= e(url('/admin/user/' . (int) $target['id'] . '/erase')) ?>" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<label>Type the username <b><?= e($target['username']) ?></b> to confirm<br><input name="username" required maxlength="190" autocomplete="off" style="width:100%"></label><br><br>
<button class="btn" type="submit">Erase member</button>
<a class="smallbtn" href="<?= e(url('/admin/users')) ?>">Cancel</a>
</form>
