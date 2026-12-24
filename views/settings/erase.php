<?php /** @var string|null $error */ /** @var bool $canEmail */ /** @var int $days */ /** @var bool $hasFactor */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/settings/profile')) ?>">Edit profile</a> &raquo; Erase my account</div>
<h1 class="maintitle">Erase my account</h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<p>Erasing removes your email, password, avatar and other personal data. Your posts and topics stay, shown as written by "Deleted user". Direct messages stay in the other person's copy. See <a href="<?= e(url('/settings/profile')) ?>">your profile settings</a> to change things instead.</p>
<p>Your account is erased once <?= (int) $days ?> days have passed. Until then you cannot post, and signing in only lets you cancel. Every device is signed out as soon as you ask.</p>
<p>We email you two links: one cancels the erasure, the other erases your account immediately if you do not want to wait. You can also cancel by signing in and pressing the cancel button.</p>
<?php if (!$canEmail): ?>
<div class="flash-error">This board cannot send email, so it cannot start an erasure for you. Contact an admin to have your account erased.</div>
<?php else: ?>
<form method="post" action="<?= e(url('/settings/erase')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Your password<br><input type="password" name="password" required autocomplete="current-password"></label><br><br>
  <?php if ($hasFactor): ?><small class="muted">You have already confirmed your second factor for this request.</small><br><br><?php endif; ?>
  <button class="btn" type="submit">Request erasure</button>
</form>
<?php endif; ?>
