<?php /** @var array $passkeyOptions */ /** @var string $label */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/settings/security')) ?>">Security</a> &raquo; Add passkey</div>
<div class="maintitle">Add passkey</div>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<p>Your browser will ask you to confirm with this device's screen lock, fingerprint or hardware authenticator. Nothing is stored until the device answers the challenge.</p>
<form method="post" action="<?= e(url('/settings/security/passkey/new')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Label (so you can tell your devices apart)<br><input type="text" name="label" maxlength="64" value="<?= e($label) ?>" placeholder="This device"></label><br><br>
  <input type="hidden" name="passkey" id="passkey-field" value="">
  <button class="btn" type="button" id="passkey-btn">Create passkey</button>
  <span id="passkey-status" class="muted"></span>
</form>
<p class="muted"><a href="<?= e(url('/settings/security')) ?>">Cancel</a></p>
<?php \RetroBB\Core\View::partial('partials/webauthn_js', ['passkeyOptions' => $passkeyOptions, 'passkeyMode' => 'create']); ?>
