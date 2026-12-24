<?php /** @var array $post */ /** @var string|null $error */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; Report post</div>
<h1 class="maintitle">Report post by <?= username_html($post, false) ?></h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/post/' . (int) $post['id'] . '/report')) ?>" class="form">
  <?= \RetroBB\Core\Csrf::field() ?>
  <label>Why does this post need moderator attention?<br>
  <textarea name="reason" rows="4" required maxlength="500" style="width:100%" placeholder="Spam, abuse, off-topic..."></textarea></label><br><br>
  <button class="btn" type="submit">Send report</button>
</form>
