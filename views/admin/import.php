<?php /** @var string $stage */ /** @var string|null $error */ ?>
<?php
// The chunked importer advances by POST, not a URL (issue #2): step/offset/t
// stay in the body so the session token never lands in Referer or logs.
$nextStep = is_array($next ?? null) ? (string) ($next['step'] ?? 'users') : 'users';
$nextOffset = is_array($next ?? null) ? (int) ($next['offset'] ?? 0) : 0;
$importToken = (string) ($token ?? ($_SESSION['import_token'] ?? ''));
?>
<h1 class="maintitle">AdminCP — Import</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'import']); ?>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if ($stage === 'form'): ?>
<p class="muted">Bring over users (passwords keep working), categories, forums, topics and posts from phpBB 3.x, SMF 2.x or MyBB 1.8. Your existing board stays put — imports only add. Skipped: polls, attachments, PMs, bans, avatars, permissions. Retries are safe: rows already imported are skipped, so a stopped or interrupted import can simply be run again.</p>
<form method="post" action="<?= e(url('/admin/import/test')) ?>" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<label>Source board<br><select name="source" id="imp-source"><?php foreach (\RetroBB\Core\Import\Sources::keys() as $key): ?><option value="<?= e($key) ?>" data-prefix="<?= e(\RetroBB\Core\Import\Sources::prefix($key)) ?>"><?= e(\RetroBB\Core\Import\Sources::option($key)) ?></option><?php endforeach; ?></select></label><br><br>
<h2 class="cat-row">Source database (read-only access is enough)</h2>
<div class="admin-grid">
  <label>Host<br><input name="host" value="127.0.0.1"></label>
  <label>Port<br><input name="port" value="3306" size="6"></label>
  <label>Database<br><input name="db" required></label>
  <label>Username<br><input name="user" required></label>
  <label>Password<br><input type="password" name="pass"></label>
  <label>Table prefix<br><input name="prefix" id="imp-prefix" value="<?= e(\RetroBB\Core\Import\Sources::prefix(\RetroBB\Core\Import\Sources::keys()[0])) ?>"></label>
</div>
<br><small class="muted">The password is used for this import only — it is kept in your session while the import runs and never saved in settings.</small><br><br>
<button class="btn" type="submit">Check &amp; count →</button>
</form>
<script>(function () { var s = document.getElementById('imp-source'), p = document.getElementById('imp-prefix'); if (s && p) { s.addEventListener('change', function () { p.value = s.options[s.selectedIndex].getAttribute('data-prefix') || ''; }); } })();</script>
<?php elseif ($stage === 'counts'): ?>
<?php /** @var array $counts */ /** @var string $source */ ?>
<div class="recent-list">
  <div class="recent-row"><span>Users</span><b><?= (int) $counts['users'] ?></b></div>
  <div class="recent-row"><span>Categories + forums</span><b><?= (int) $counts['forums'] ?></b></div>
  <div class="recent-row"><span>Topics</span><b><?= (int) $counts['topics'] ?></b></div>
  <div class="recent-row"><span>Posts</span><b><?= (int) $counts['posts'] ?></b></div>
</div>
<form method="post" action="<?= e(url('/admin/import/run')) ?>" class="imp-next">
<?= \RetroBB\Core\Csrf::field() ?>
<input type="hidden" name="step" value="<?= e($nextStep) ?>">
<input type="hidden" name="offset" value="<?= $nextOffset ?>">
<input type="hidden" name="t" value="<?= e($importToken) ?>">
<button class="btn" type="submit">Start <?= e(\RetroBB\Core\Import\Sources::name($source)) ?> import →</button>
</form>
<?php elseif ($stage === 'run'): ?>
<?php /** @var string $step */ /** @var array $tally */ ?>
<h2 class="maintitle">Importing: <?= e($step) ?>…</h2>
<div class="recent-list">
  <div class="recent-row"><span>Users</span><b><?= (int) ($tally['users'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Forums</span><b><?= (int) ($tally['forums'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Topics</span><b><?= (int) ($tally['topics'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Posts</span><b><?= (int) ($tally['posts'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Skipped</span><b><?= (int) ($tally['skipped'] ?? 0) ?></b></div>
</div>
<form method="post" action="<?= e(url('/admin/import/run')) ?>" id="imp-next" class="imp-next">
<?= \RetroBB\Core\Csrf::field() ?>
<input type="hidden" name="step" value="<?= e($nextStep) ?>">
<input type="hidden" name="offset" value="<?= $nextOffset ?>">
<input type="hidden" name="t" value="<?= e($importToken) ?>">
<button class="btn" type="submit">Continue →</button>
</form>
<script>setTimeout(function () { var f = document.getElementById('imp-next'); if (f) { f.submit(); } }, 800);</script>
<?php elseif ($stage === 'done'): ?>
<?php /** @var array $tally */ /** @var string $source */ ?>
<div class="flash-ok">Import finished.</div>
<div class="recent-list">
  <div class="recent-row"><span>Users</span><b><?= (int) ($tally['users'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Forums</span><b><?= (int) ($tally['forums'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Topics</span><b><?= (int) ($tally['topics'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Posts</span><b><?= (int) ($tally['posts'] ?? 0) ?></b></div>
  <div class="recent-row"><span>Skipped</span><b><?= (int) ($tally['skipped'] ?? 0) ?></b></div>
</div>
<p class="muted">Imported members log in with their old <?= e(\RetroBB\Core\Import\Sources::name($source)) ?> passwords (upgraded silently on first login). Guest posts belong to the Guest account.</p>
<p class="muted">Not imported: polls, attachments, PMs, bans, avatars, permissions. Forums nested deeper than the board allows are flattened.</p>
<p><a class="btn" href="<?= e(url('/')) ?>">Visit the board</a></p>
<?php endif; ?>
