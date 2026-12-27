<?php /** @var array $topic */ /** @var array $posts */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(\RetroBB\Core\Slug::topicUrl($topic)) ?>"><?= e($topic['title']) ?></a> &raquo; Split</div>
<h1 class="maintitle">Split posts into a new topic</h1>
<p class="muted">Tick the posts to move out. The first post cannot be left alone — at least one post must stay.</p>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/topic/' . (int) $topic['id'] . '/split')) ?>" class="form">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>New topic title<br><input type="text" name="title" maxlength="120" required style="width:100%"></label><br><br>
  <?php foreach ($posts as $p): ?>
  <div class="recent-row">
    <span><label><input type="checkbox" name="post_ids[]" value="<?= (int) $p['id'] ?>"> <b><?= username_html(['user_id' => $p['user_id'], 'username' => $p['username']], false) ?></b> — <?= e(\RetroBB\Core\BBCode::excerpt($p['body_bbcode'], 90)) ?></label></span>
    <span class="recent-date"><?= time_html((string) $p['created_at']) ?></span>
  </div>
  <?php endforeach; ?>
  <br><button class="btn" type="submit">Split selected</button>
</form>
