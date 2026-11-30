<?php /** @var string $secret */ /** @var string $otpauth */ /** @var string|null $qr */ /** @var string $label */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/settings/security')) ?>">Security</a> &raquo; Add authenticator app</div>
<div class="maintitle">Add authenticator app</div>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if ($qr !== null): ?>
<p>Point your authenticator app&rsquo;s camera at this code to add the account:</p>
<div style="text-align:center"><?= $qr ?></div>
<details>
  <summary>Can&rsquo;t scan? Enter this key</summary>
  <p>In your authenticator app choose &ldquo;add account manually&rdquo; and enter this key:</p>
  <p><code id="totp-secret"><?= e($secret) ?></code> <button class="btn" type="button" onclick="var t=document.getElementById('totp-secret');t.select();document.execCommand('copy');">Copy key</button></p>
  <p>Or open this link on the device that has the app:</p>
  <p><code id="otpauth-uri"><?= e($otpauth) ?></code></p>
</details>
<?php else: ?>
<p>In your authenticator app choose &ldquo;add account manually&rdquo; and enter this key:</p>
<p><code id="totp-secret"><?= e($secret) ?></code></p>
<p>Or open this link on the device that has the app:</p>
<p><code id="otpauth-uri"><?= e($otpauth) ?></code></p>
<?php endif; ?>
<form method="post" action="<?= e(url('/settings/security/enroll/confirm')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Code from the app<br><input type="text" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="7" required></label><br><br>
  <button class="btn" type="submit">Confirm and turn on</button>
</form>
<p class="muted">Nothing is stored until a current code confirms the key. Label: <?= e($label) ?>.</p>
