<?php /** @var array $plugins @var array $catalogs */ ?>
<h1 class="maintitle">AdminCP — Plugins</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'plugins']); ?>
<p class="muted">Drop-in extensions from <code>plugins/</code>. Code runs as the site owner — only enable what you trust. New folders start off; changes take effect on the next page load.</p>
<?php \RetroBB\Core\View::partial('admin/_plugin_catalogs', ['catalogs' => $catalogs]); ?>
<h2 class="subtitle">Installed</h2>
<div class="recent-list">
<?php foreach ($plugins as $p): ?>
<div class="recent-row"><span><b><?= e($p['name']) ?></b><?php if ($p['version'] !== ''): ?> <span class="muted"><?= e($p['version']) ?></span><?php endif; ?> <?= $p['enabled'] ? '<b class="status-ok">[on]</b>' : '<span class="muted">[off]</span>' ?><br>
<small class="muted"><?= e($p['description']) ?><?php if ($p['author'] !== ''): ?> · by <?= e($p['author']) ?><?php endif; ?></small>
<?php if (!$p['valid']): ?><br><small class="status-bad"><?= e($p['reason']) ?></small><?php elseif ($p['legacy']): ?><br><small class="status-warn">Legacy manifest: add "id": "<?= e($p['name']) ?>" before the next release.</small><?php endif; ?></span>
<span><?php if ($p['valid']): ?><form method="post" action="<?= e(url('/admin/plugin/' . $p['name'])) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn"><?= $p['enabled'] ? 'Disable' : 'Enable' ?></button></form> <?php endif; ?><form method="post" action="<?= e(url('/admin/plugin/' . $p['name'] . '/uninstall')) ?>" style="display:inline" onsubmit="return confirm('Uninstall <?= e($p['name']) ?>? Its tables, settings, AND files are removed.')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger">Uninstall</button></form></span></div>
<?php endforeach; ?>
<?php if (!$plugins): ?><div class="empty">No plugins installed.</div><?php endif; ?>
</div>
