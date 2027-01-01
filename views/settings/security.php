<?php /** @var array $credentials */ /** @var array $passkeys */ /** @var bool $hasAny */ /** @var bool $passkeysAvailable */ /** @var string[] $codes */ /** @var bool $keyReady */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/settings/profile')) ?>">Edit profile</a> &raquo; Security</div>
<h1 class="maintitle">Security</h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if ($codes !== []): ?>
<div class="flash-ok">Save these recovery codes now — each works once. They stay on this page until you confirm you have saved them, for up to 15 minutes.</div>
<form class="form narrow">
  <label>Recovery codes<br>
  <textarea id="recovery-codes" readonly rows="<?= count($codes) ?>" style="width:100%;font-family:monospace"><?= e(implode("\n", $codes)) ?></textarea></label><br><br>
  <button class="btn" type="button" onclick="var t=document.getElementById('recovery-codes');t.select();document.execCommand('copy');">Copy recovery codes</button>
</form>
<form method="post" action="<?= e(url('/settings/security/codes/dismiss')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <button class="btn" type="submit">I have saved these codes</button>
</form>
<?php endif; ?>
<h2 class="maintitle">Passkeys</h2>
<?php if (!$passkeysAvailable): ?>
<div class="empty">Passkeys need HTTPS or localhost. Your authenticator app keeps working; set a secure board URL to use passkeys.</div>
<?php else: ?>
  <?php if ($passkeys === []): ?>
  <div class="empty">No passkey is enrolled. A passkey proves your second factor without typing a code.</div>
  <?php else: ?>
  <div class="recent-list">
  <?php foreach ($passkeys as $p): ?>
  <div class="recent-row"><span><b><?= e($p['label']) ?></b> <span class="muted">(<?= !empty($p['discoverable']) ? 'Can sign you in' : 'Not used to sign in yet' ?>)</span></span><span class="recent-date">added <?= time_html((string) $p['created_at']) ?> · last used <?= $p['last_used_at'] ? time_html((string) $p['last_used_at']) : 'never' ?></span>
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
<h2 class="maintitle">Authenticator apps</h2>
<?php if ($credentials === []): ?>
<div class="empty">No authenticator app is enrolled.</div>
<?php else: ?>
<div class="recent-list">
<?php foreach ($credentials as $c): ?>
<div class="recent-row"><span><b><?= e($c['label']) ?></b></span><span class="recent-date">added <?= time_html((string) $c['created_at']) ?> · last used <?= $c['last_used_at'] ? time_html((string) $c['last_used_at']) : 'never' ?></span>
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
<h2 class="maintitle">Recovery codes</h2>
<form method="post" action="<?= e(url('/settings/security/regenerate')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <small class="muted">Your current unused codes stop working the moment new ones are generated.</small><br><br>
  <button class="btn" type="submit">Generate new recovery codes</button>
</form>
<?php endif; ?>
<?php if ($keyReady): ?>
<h2 class="maintitle">Add authenticator app</h2>
<form method="post" action="<?= e(url('/settings/security/enroll')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Label (so you can tell your devices apart)<br><input type="text" name="label" maxlength="64" placeholder="Authenticator app"></label><br><br>
  <button class="btn" type="submit">Add authenticator app</button>
</form>
<?php else: ?>
<div class="empty">Two-step verification isn't available on this board yet.</div>
<?php endif; ?>
