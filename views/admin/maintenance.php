<?php /** @var bool $resume */ ?>
<div class="maintitle">AdminCP — Maintenance</div>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'maintenance']); ?>
<?php if (isset($_GET['migrated'])): ?><div class="flash-ok">Database updates ran clean.</div><?php endif; ?>
<div class="admin-grid">
  <div class="dash-card">
    <b>Database updates</b>
    <p class="muted">After uploading a new release, run the database updates here — the same migrator as <code>php bin/migrate.php</code>, with no shell access needed. Safe to run any time: updates only ever add.</p>
    <form method="post" action="<?= e(url('/admin/migrate')) ?>"><?= \RetroBB\Core\Csrf::field() ?><button class="btn" type="submit">Run database updates</button></form>
  </div>
  <div class="dash-card">
    <b>Rebuild post/PM HTML</b>
    <p class="muted">Re-renders stored post and PM HTML from its BBCode source. Only needed after a renderer or formatter change — this is not a routine action. Only rows whose output changed are written, and repeats are safe.</p>
    <form method="post" action="<?= e(url('/admin/repair-html')) ?>">
    <?= \RetroBB\Core\Csrf::field() ?>
    <p><label>Scan bound (advanced; blank = default)<br><input type="number" name="scan" min="1" max="50000" placeholder="2000" style="width:100px"></label></p>
    <button class="btn" type="submit" name="op" value="preview">Preview</button>
    <button class="btn" type="submit" name="op" value="run"><?= $resume ? 'Continue rebuild' : 'Run rebuild' ?></button>
    </form>
    <?php if ($resume): ?><p class="muted">A rebuild is in progress. Run again to continue where it stopped.</p><?php endif; ?>
  </div>
  <?php /* Future maintenance cards: add one .dash-card section here with its own
           form + CSRF, and its action to MaintenanceAdminController. The
           dashboard and nav partial need no change. */ ?>
</div>
