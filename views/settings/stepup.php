<?php /** @var string|null $error */ /** @var string $next */ /** @var array|null $passkeyOptions */ /** @var bool $passwordOnly */ ?>
<div class="breadcrumb"><a href="<?= e(url('/settings/security')) ?>">Security</a> &raquo; Confirm</div>
<h1 class="maintitle">Confirm it's you</h1>
<p class="muted"><?= empty($passwordOnly) ? 'This change needs a fresh proof of your second factor.' : 'Setting up two-step verification needs your password again.' ?></p>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if (!empty($passwordOnly)): ?>
<form method="post" action="<?= e(url('/settings/security/stepup')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <label>Password<br><input type="password" name="password" autocomplete="current-password" autofocus required></label><br><br>
  <button class="btn" type="submit">Confirm</button>
</form>
<?php else: ?>
<?php if (!empty($passkeyOptions)): ?>
<form method="post" action="<?= e(url('/settings/security/stepup')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <input type="hidden" name="passkey" id="passkey-field" value="">
  <button class="btn" type="button" id="passkey-btn">Use passkey</button>
  <span id="passkey-status" class="muted"></span>
</form>
<p class="muted">Or use a code from your authenticator app.</p>
<?php endif; ?>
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
<?php endif; ?>
<p class="muted"><a href="<?= e(url('/settings/security')) ?>">Cancel</a></p>
<?php \RetroBB\Core\View::partial('partials/webauthn_js', ['passkeyOptions' => $passkeyOptions ?? null, 'passkeyMode' => 'get']); ?>
