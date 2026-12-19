<?php /** @var string|null $error */ /** @var bool $canEmail */ /** @var int $days */ /** @var bool $hasFactor */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/settings/profile')) ?>">Edit profile</a> &raquo; Erase my account</div>
<h1 class="maintitle">Erase my account</h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<p>Erasing removes your email, password, avatar and other personal data. Your posts and topics stay, shown as written by "Deleted user". Direct messages stay in the other person's copy. See <a href="<?= e(url('/settings/profile')) ?>">your profile settings</a> to change things instead.</p>
<p>It happens <?= (int) $days ?> days after you ask. Until then you cannot post or sign in except to cancel, and every device is signed out now. We email you a link that cancels it; signing in with your password cancels it too.</p>
<?php if (!$canEmail): ?>
<div class="flash-error">This board cannot send email, so it cannot start an erasure for you. Contact an admin to have your account erased.</div>
<?php else: ?>
<form method="post" action="<?= e(url('/settings/erase')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Your password<br><input type="password" name="password" required autocomplete="current-password"></label><br><br>
  <?php if ($hasFactor): ?><small class="muted">You have already confirmed your second factor for this request.</small><br><br><?php endif; ?>
  <button class="btn" type="submit">Erase my account in <?= (int) $days ?> days</button>
</form>
<?php endif; ?>
