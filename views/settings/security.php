<?php /** @var array $credentials */ /** @var array $passkeys */ /** @var bool $hasAny */ /** @var bool $passkeysAvailable */ /** @var string[] $codes */ /** @var bool $keyReady */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/settings/profile')) ?>">Edit profile</a> &raquo; Security</div>
<div class="maintitle">Security</div>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if ($codes !== []): ?>
<div class="flash-ok">Save these recovery codes now — each works once and they will not be shown again.</div>
<form class="form narrow">
  <label>Recovery codes<br>
  <textarea id="recovery-codes" readonly rows="<?= count($codes) ?>" style="width:100%;font-family:monospace"><?= e(implode("\n", $codes)) ?></textarea></label><br><br>
  <button class="btn" type="button" onclick="var t=document.getElementById('recovery-codes');t.select();document.execCommand('copy');">Copy recovery codes</button>
</form>
<?php endif; ?>
<div class="maintitle">Passkeys</div>
<?php if (!$passkeysAvailable): ?>
<div class="empty">Passkeys need HTTPS or localhost. Your authenticator app keeps working; set a secure board URL to use passkeys.</div>
<?php else: ?>
  <?php if ($passkeys === []): ?>
  <div class="empty">No passkey is enrolled. A passkey proves your second factor without typing a code.</div>
  <?php else: ?>
  <div class="recent-list">
  <?php foreach ($passkeys as $p): ?>
  <div class="recent-row"><span><b><?= e($p['label']) ?></b></span><span class="recent-date">added <?= e(time_ago((string) $p['created_at'])) ?> · last used <?= $p['last_used_at'] ? e(time_ago((string) $p['last_used_at'])) : 'never' ?></span>
  <form method="post" action="<?= e(url('/settings/security/remove')) ?>">
    <?= \RetroBB\Core\Csrf::field() ?>
    <input type="hidden" name="credential" value="<?= (int) $p['id'] ?>">
    <button class="btn" type="submit">Remove</button>
  </form>
  </div>
  <?php endforeach; ?>
  </div>
  <?php endif; ?>
  <p><a class="btn" href="<?= e(url('/settings/security/passkey/new')) ?>">Add passkey</a></p>
<?php endif; ?>
<div class="maintitle">Authenticator apps</div>
<?php if ($credentials === []): ?>
<div class="empty">No authenticator app is enrolled.</div>
<?php else: ?>
<div class="recent-list">
<?php foreach ($credentials as $c): ?>
<div class="recent-row"><span><b><?= e($c['label']) ?></b></span><span class="recent-date">added <?= e(time_ago((string) $c['created_at'])) ?> · last used <?= $c['last_used_at'] ? e(time_ago((string) $c['last_used_at'])) : 'never' ?></span>
<form method="post" action="<?= e(url('/settings/security/remove')) ?>">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="credential" value="<?= (int) $c['id'] ?>">
  <button class="btn" type="submit">Remove</button>
</form>
</div>
<?php endforeach; ?>
</div>
<?php endif; ?>
<?php if ($hasAny): ?>
<form method="post" action="<?= e(url('/settings/security/regenerate')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <div class="maintitle">Recovery codes</div><br>
  <small class="muted">Your current unused codes stop working the moment new ones are generated.</small><br><br>
  <button class="btn" type="submit">Generate new recovery codes</button>
</form>
<?php endif; ?>
<?php if ($keyReady): ?>
<form method="post" action="<?= e(url('/settings/security/enroll')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <div class="maintitle">Add authenticator app</div><br>
  <label>Label (so you can tell your devices apart)<br><input type="text" name="label" maxlength="64" placeholder="Authenticator app"></label><br><br>
  <button class="btn" type="submit">Add authenticator app</button>
</form>
<?php else: ?>
<div class="flash-error">MFA enrollment is unavailable: this board has no valid app key. Ask the site owner to set app_key in config.php.</div>
<?php endif; ?>
