<?php /** @var array $forum */ /** @var array $ancestors */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <?php foreach ($ancestors as $a): ?><a href="<?= e(\RetroBB\Core\Slug::forumUrl($a)) ?>"><?= e($a['name']) ?></a> &raquo; <?php endforeach; ?><a href="<?= e(\RetroBB\Core\Slug::forumUrl($forum)) ?>"><?= e($forum['name']) ?></a> &raquo; New topic</div>
<h1 class="maintitle">New topic in <?= e($forum['name']) ?></h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/new-topic/' . (int) $forum['id'])) ?>" class="form" data-compose-guard>
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Subject<br><input type="text" name="title" maxlength="120" required style="width:100%"></label><br><br>
  <?php \RetroBB\Core\View::partial('partials/bbtoolbar'); ?>
  <label>Message (BBCode)<br><textarea name="body" rows="10" required style="width:100%"></textarea></label><br><br>
  <button class="btn" type="submit">Post topic</button>
</form>
