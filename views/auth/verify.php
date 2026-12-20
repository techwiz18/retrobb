<?php
/** @var string $token */
/** @var bool $valid */
/** @var bool $verified */
?>
<h1 class="maintitle">Verify email</h1>
<?php if ($valid): ?>
<p>Confirm this address to finish activating your account. The link works once.</p>
<form method="post" action="<?= e(url('/verify-email')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="token" value="<?= e($token) ?>">
  <button class="btn" type="submit">Verify my email</button>
</form>
<?php elseif ($token !== ''): ?>
<div class="flash-error">That verification link is invalid or has expired.</div>
<?php endif; ?>
<?php if ($verified): ?>
<p>Your email address is verified. <a href="<?= e(url('/')) ?>">Back to the board</a>.</p>
<?php elseif ($valid): ?>
<?php elseif (\RetroBB\Core\Auth::check()): ?>
<p>Posts need a verified address. Ask for a fresh link and open it from your inbox.</p>
<form method="post" action="<?= e(url('/verify-email/resend')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <button class="btn" type="submit">Send a new link</button>
</form>
<?php else: ?>
<p><a href="<?= e(url('/login')) ?>">Sign in</a> to request a new activation link.</p>
<?php endif; ?>
