<?php /** @var string|null $error */ /** @var array|null $passkeyOptions */ ?>
<div class="maintitle">Two-step verification</div>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if (!empty($passkeyOptions)): ?>
<div class="maintitle">Use your passkey</div>
<p class="muted">Confirm with the passkey saved on this device — there is no code to type.</p>
<form method="post" action="<?= e(url('/login/mfa')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="passkey" id="passkey-field" value="">
  <button class="btn" type="button" id="passkey-btn">Use passkey</button>
  <span id="passkey-status" class="muted"></span>
</form>
<p class="muted">Or use a code from your authenticator app instead.</p>
<?php endif; ?>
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
<?php \RetroBB\Core\View::partial('partials/webauthn_js', ['passkeyOptions' => $passkeyOptions ?? null, 'passkeyMode' => 'get']); ?>
