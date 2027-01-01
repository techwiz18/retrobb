<?php /** @var array $forums */ ?>
<?php foreach ($forums as $f): ?>
<div class="recent-row"><span<?= ($f['depth'] ?? 1) > 1 ? ' style="padding-left:' . (((int) $f['depth'] - 1) * 16) . 'px"' : '' ?>>
  <form method="post" action="<?= e(url('/admin/forum/' . (int) $f['id'] . '/move/up')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Move up">↑</button></form>
  <form method="post" action="<?= e(url('/admin/forum/' . (int) $f['id'] . '/move/down')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Move down">↓</button></form>
  <?= e($f['name']) ?> <a class="smallbtn" href="<?= e(url('/admin/forum/' . (int) $f['id'] . '/edit')) ?>">Edit</a>
  <a class="smallbtn" href="<?= e(url('/admin/forum/' . (int) $f['id'] . '/permissions')) ?>">Permissions</a>
  <form method="post" action="<?= e(url('/admin/forum/' . (int) $f['id'] . '/delete')) ?>" style="display:inline" onsubmit="return confirm('Delete this forum? Only empty ones can go.')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger" type="submit">Delete</button></form></span><span class="recent-date"><?= (int) $f['topics_count'] ?> <?= noun((int) $f['topics_count'], 'topic') ?> / <?= (int) $f['posts_count'] ?> <?= noun((int) $f['posts_count'], 'post') ?></span></div>
<?php if (!empty($f['children'])): ?>
<?php \RetroBB\Core\View::partial('admin/_structure-forums', ['forums' => $f['children']]); ?>
<?php endif; ?>
<?php endforeach; ?>
