<?php /** @var string|null $error */ ?>
<div class="maintitle">Two-step verification</div>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<p class="muted">Enter the code from your authenticator app, or use one of your recovery codes.</p>
<form method="post" action="<?= e(url('/login/mfa')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Authenticator code<br><input type="text" name="code" inputmode="numeric" autocomplete="one-time-code" autofocus required></label><br><br>
  <button class="btn" type="submit">Verify</button>
</form>
<form method="post" action="<?= e(url('/login/mfa')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Recovery code<br><input type="text" name="recovery" autocomplete="off" placeholder="xxxx-xxxx-xxxx-xxxx" required></label><br><br>
  <button class="btn" type="submit">Use recovery code</button>
</form>
<p class="muted"><a href="<?= e(url('/login')) ?>">Cancel and sign in again</a></p>
