<?php /** @var array $post */ /** @var bool $is_first */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(\RetroBB\Core\Slug::topicUrl(['id' => $post['topic_id'], 'title' => $post['topic_slug']])) ?>"><?= e($post['topic_title']) ?></a> &raquo; Edit post</div>
<h1 class="maintitle">Edit post</h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/post/' . (int) $post['id'] . '/edit')) ?>" class="form" data-compose-guard>
  <?= \RetroBB\Core\Csrf::field() ?>
  <?php if ($is_first): ?>
  <label>Subject (renames the thread)<br><input type="text" name="title" value="<?= e($post['topic_title']) ?>" maxlength="120" required style="width:100%"></label><br><br>
  <?php endif; ?>
  <?php \RetroBB\Core\View::partial('partials/bbtoolbar'); ?>
  <textarea name="body" aria-label="Message (BBCode)" rows="8" required style="width:100%"><?= e($post['body_bbcode']) ?></textarea><br><br>
  <button class="btn" type="submit">Save edit</button>
</form>
