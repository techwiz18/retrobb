<?php /** @var string $token */ /** @var ?string $username */ /** @var string $state */ ?>
<h1 class="maintitle">Erase my account now</h1>
<?php if ($state === 'erased'): ?>
<div class="flash-ok">Your account has been erased.</div>
<p>Your posts and topics stay, shown as written by "Deleted user". <a href="<?= e(url('/')) ?>">Back to the board</a>.</p>
<?php elseif ($state === 'refused'): ?>
<div class="flash-error">Your account could not be erased, and nothing changed. Contact an admin.</div>
<?php elseif ($state === 'busy'): ?>
<div class="flash-error">That erasure is already being processed. Open the link again in a moment to check.</div>
<?php elseif ($username !== null): ?>
<p>This erases the account <b><?= e($username) ?></b> immediately, without waiting for the <?= (int) \RetroBB\Models\PendingErasure::DAYS ?> days to end. <b>It cannot be undone.</b></p>
<p>Your email, password, avatar and other personal data are removed. Your posts and topics stay, shown as written by "Deleted user".</p>
<form method="post" action="<?= e(url('/erase-account/now')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="token" value="<?= e($token) ?>">
  <button class="btn" type="submit">Erase my account now</button>
</form>
<p>If you close this page without pressing the button, the <?= (int) \RetroBB\Models\PendingErasure::DAYS ?> days simply carry on. To keep your account, use the other link in the same email.</p>
<?php else: ?>
<div class="flash-error">That link is invalid or already used, or the erasure was cancelled or has already run.</div>
<p><a href="<?= e(url('/')) ?>">Back to the board</a></p>
<?php endif; ?>
