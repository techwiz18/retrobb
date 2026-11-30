<?php /** @var array $forum */ /** @var array $cats */ /** @var array $parents */ /** @var string|null $error */ ?>
<div class="maintitle">AdminCP — Edit forum</div>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'structure']); ?>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/admin/forum/' . (int) $forum['id'] . '/rename')) ?>" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<label>Name<br><input name="name" value="<?= e($forum['name']) ?>" required maxlength="190" style="width:100%"></label><br><br>
<label>Description<br><input name="description" value="<?= e($forum['description']) ?>" maxlength="500" style="width:100%"></label><br><br>
<label>Category<br><select name="category_id"><?php foreach ($cats as $c): ?><option value="<?= (int) $c['id'] ?>" <?= (int) $c['id'] === (int) $forum['category_id'] ? 'selected' : '' ?>><?= e($c['title']) ?></option><?php endforeach; ?></select></label><br><br>
<label>Parent forum<br><select name="parent_id"><option value="0">— Top level —</option><?php foreach ($parents as $p): ?><option value="<?= (int) $p['id'] ?>" <?= (int) $p['id'] === (int) ($forum['parent_id'] ?? 0) ? 'selected' : '' ?>><?= e(str_repeat('— ', max(0, (int) $p['depth'] - 1)) . $p['name']) ?></option><?php endforeach; ?></select></label>
<small class="muted">A sub-forum lives in its parent's category, so Category is ignored when a parent is set.</small><br><br>
<button class="btn" type="submit">Save</button>
<a class="smallbtn" href="<?= e(url('/admin/forum/' . (int) $forum['id'] . '/permissions')) ?>">Permissions</a>
<a class="smallbtn" href="<?= e(url('/admin/structure')) ?>">Back to structure</a>
</form>
