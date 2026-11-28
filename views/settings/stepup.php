<?php /** @var string|null $error */ /** @var string $next */ ?>
<div class="breadcrumb"><a href="<?= e(url('/settings/security')) ?>">Security</a> &raquo; Confirm</div>
<div class="maintitle">Confirm it's you</div>
<p class="muted">This change needs a fresh code from your authenticator app.</p>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/settings/security/stepup')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <label>Authenticator code<br><input type="text" name="code" inputmode="numeric" autocomplete="one-time-code" autofocus required></label><br><br>
  <button class="btn" type="submit">Confirm</button>
</form>
<form method="post" action="<?= e(url('/settings/security/stepup')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <label>Recovery code<br><input type="text" name="recovery" autocomplete="off" placeholder="xxxx-xxxx-xxxx-xxxx" required></label><br><br>
  <button class="btn" type="submit">Use recovery code</button>
</form>
<p class="muted"><a href="<?= e(url('/settings/security')) ?>">Cancel</a></p>
