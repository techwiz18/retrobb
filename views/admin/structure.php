<?php /** @var array $cats */ /** @var array $parents */ ?>
<div class="maintitle">AdminCP — Structure</div>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'structure']); ?>
<div class="admin-grid">
<div>
<div class="cat-row">Add category</div>
<form method="post" action="<?= e(url('/admin/add-category')) ?>" class="form"><?= \RetroBB\Core\Csrf::field() ?><input name="title" placeholder="Category title" required> <button class="btn" type="submit">Add</button></form>
<div class="cat-row">Add forum</div>
<form method="post" action="<?= e(url('/admin/add-forum')) ?>" class="form"><?= \RetroBB\Core\Csrf::field() ?>
<select name="category_id"><?php foreach ($cats as $c): ?><option value="<?= (int) $c['id'] ?>"><?= e($c['title']) ?></option><?php endforeach; ?></select>
<select name="parent_id"><option value="0">— Top level —</option><?php foreach ($parents as $p): ?><option value="<?= (int) $p['id'] ?>"><?= e(str_repeat('— ', max(0, (int) $p['depth'] - 1)) . $p['name']) ?></option><?php endforeach; ?></select>
<input name="name" placeholder="Forum name" required>
<input name="description" placeholder="Description" style="width:100%">
<button class="btn" type="submit">Add forum</button></form>
</div>
<div>
<div class="cat-row">Order (↑↓ to reorder)</div>
<?php foreach ($cats as $c): ?>
<div class="struct-cat">
  <form method="post" action="<?= e(url('/admin/category/' . (int) $c['id'] . '/move/up')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Move up">↑</button></form>
  <form method="post" action="<?= e(url('/admin/category/' . (int) $c['id'] . '/move/down')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Move down">↓</button></form>
  <?= e($c['title']) ?> <a class="smallbtn" href="<?= e(url('/admin/category/' . (int) $c['id'] . '/edit')) ?>">Edit</a>
  <form method="post" action="<?= e(url('/admin/category/' . (int) $c['id'] . '/delete')) ?>" style="display:inline" onsubmit="return confirm('Delete this category? Only empty ones can go.')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger" type="submit">Delete</button></form>
</div>
<div class="recent-list">
<?php \RetroBB\Core\View::partial('admin/_structure-forums', ['forums' => $c['forums']]); ?>
</div>
<?php endforeach; ?>
</div>
</div>
