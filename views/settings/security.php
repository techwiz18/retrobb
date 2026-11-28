<?php /** @var array $credentials */ /** @var string[] $codes */ /** @var bool $keyReady */ /** @var string|null $error */ ?>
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
<div class="maintitle">Authenticator apps</div>
<?php if ($credentials === []): ?>
<div class="empty">No authenticator app is enrolled. Your account signs in with a password only.</div>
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
<div class="flash-error">MFA enrolment is unavailable: this board has no valid app key. Ask the site owner to set app_key in config.php.</div>
<?php endif; ?>
