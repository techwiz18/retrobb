<?php
/** @var array{unavailable:string,catalogs:array} $catalogs Catalog overview (core/PluginCatalog.php). @var bool $zipAvailable */
$stateLabel = ['available' => 'Available', 'installed' => 'Installed', 'update' => 'Update available'];
?>
<h2 class="subtitle">Catalogs</h2>
<p class="muted">Catalogs are plugin lists you choose to trust; none is configured by default. They are contacted only when you open or refresh this page, and the board sends them no member data. Each URL must be https://.</p>
<?php if ($catalogs['unavailable'] !== ''): ?><div class="flash-error">Outbound HTTP is not available, so catalogs cannot be read. <?= e($catalogs['unavailable']) ?> Hand-copying plugins into <code>plugins/</code> still works.</div><?php endif; ?>
<div class="recent-list">
<?php foreach ($catalogs['catalogs'] as $c): ?>
<div class="recent-row" data-catalog-url="<?= e($c['url']) ?>" style="flex-wrap:wrap"><span><b><?= e($c['url']) ?></b>
<?php if ($c['error'] !== ''): ?><br><small class="status-bad catalog-error">This catalog could not be used: <?= e($c['error']) ?></small><?php endif; ?>
<?php if ($c['skipped']): ?><br><small class="status-warn"><?= count($c['skipped']) ?> entries skipped: <?= e(implode('; ', array_slice($c['skipped'], 0, 10))) ?></small><?php endif; ?></span>
<span><form method="post" action="<?= e(url('/admin/plugins/catalog/remove')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><input type="hidden" name="url" value="<?= e($c['url']) ?>"><button class="smallbtn danger">Remove</button></form></span></div>
<?php foreach ($c['entries'] as $en): ?>
<div class="recent-row" data-catalog-entry="<?= e($en['id']) ?>" style="flex-wrap:wrap"><span><b><?= e($en['name']) ?></b> <span class="muted"><?= e($en['id']) ?> <?= e($en['version']) ?></span><br>
<small class="muted"><?= e($en['description']) ?> · by <?= e($en['author']) ?> · from <?= e($c['url']) ?></small></span>
<span class="catalog-state"><?= e($stateLabel[$en['state']]) ?><?php if ($en['installed_version'] !== ''): ?> <small class="muted">(installed <?= e($en['installed_version']) ?>)</small><?php endif; ?>
<?php if ($en['state'] === 'available'): ?><?php if ($zipAvailable && $catalogs['unavailable'] === ''): ?><form method="post" action="<?= e(url('/admin/plugins/catalog/install')) ?>" style="display:inline" onsubmit="return confirm('Install <?= e($en['id']) ?> from this catalog? It is downloaded, checked against the catalog digest and left disabled.')"><?= \RetroBB\Core\Csrf::field() ?><input type="hidden" name="url" value="<?= e($c['url']) ?>"><input type="hidden" name="id" value="<?= e($en['id']) ?>"> <button class="smallbtn">Install</button></form><?php elseif (!$zipAvailable): ?><br><small class="status-warn">Install is unavailable: this host has no zip extension.</small><?php endif; ?><?php endif; ?>
<?php if ($en['state'] === 'update'): ?><?php if ($zipAvailable && $catalogs['unavailable'] === ''): ?><form method="post" action="<?= e(url('/admin/plugins/catalog/update')) ?>" style="display:inline" onsubmit="return confirm('Update <?= e($en['id']) ?> to <?= e($en['version']) ?>? The new version is downloaded, checked against the catalog digest and swapped in; the old version is kept if anything fails. Enabled state and settings are unchanged.')"><?= \RetroBB\Core\Csrf::field() ?><input type="hidden" name="url" value="<?= e($c['url']) ?>"><input type="hidden" name="id" value="<?= e($en['id']) ?>"> <button class="smallbtn">Update</button></form><?php elseif (!$zipAvailable): ?><br><small class="status-warn">Update is unavailable: this host has no zip extension.</small><?php endif; ?><?php endif; ?></span></div>
<?php endforeach; ?>
<?php endforeach; ?>
<?php if (!$catalogs['catalogs']): ?><div class="empty">No catalogs configured.</div><?php endif; ?>
</div>
<form method="post" action="<?= e(url('/admin/plugins/catalog')) ?>" class="inline-form" style="margin:.5em 0"><?= \RetroBB\Core\Csrf::field() ?>
<input type="url" name="url" placeholder="https://example.org/catalog.json" maxlength="500" required style="max-width:100%;width:28em"> <button class="smallbtn">Add catalog</button></form>
<?php if ($catalogs['catalogs'] && $catalogs['unavailable'] === ''): ?><form method="post" action="<?= e(url('/admin/plugins/catalog/refresh')) ?>" style="margin:.5em 0"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn">Refresh catalogs</button></form><?php endif; ?>
