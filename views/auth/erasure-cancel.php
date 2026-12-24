<?php /** @var string $token */ /** @var bool $valid */ /** @var bool $done */ ?>
<h1 class="maintitle">Cancel erasure</h1>
<?php if ($done): ?>
<div class="flash-ok">Erasure cancelled. Your account is back as it was.</div>
<p><a href="<?= e(url('/login')) ?>">Sign in</a>.</p>
<?php elseif ($valid): ?>
<p>Confirm that you want to keep your account. The link works once.</p>
<form method="post" action="<?= e(url('/erase-account/cancel')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="token" value="<?= e($token) ?>">
  <button class="btn" type="submit">Keep my account</button>
</form>
<?php else: ?>
<div class="flash-error">That link is invalid, already used, or the erasure period has ended.</div>
<p>If your account is still pending erasure, <a href="<?= e(url('/login')) ?>">sign in</a> to cancel it.</p>
<?php endif; ?>
