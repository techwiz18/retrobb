<?php /** @var array $forums */ /** @var array $unreadForums */ ?>
<?php foreach ($forums as $f): ?>
<?php $hasNew = !empty($unreadForums[(int) $f['id']]); ?>
<div class="forum-row<?= ($f['depth'] ?? 1) > 1 ? ' forum-child' : '' ?>">
  <div class="forum-icon" title="<?= $hasNew ? 'New posts' : 'No new posts' ?>"><?= $hasNew ? icon('folder-new', 'New posts') : icon('folder', 'No new posts') ?></div>
  <div class="forum-main">
    <a class="forum-name" href="<?= e(\RetroBB\Core\Slug::forumUrl($f)) ?>"><?= e($f['name']) ?></a><?php if ($hasNew): ?> <span class="pill topic-flag">New</span><?php endif; ?>
    <div class="forum-desc"><?= e($f['description']) ?></div>
  </div>
  <div class="forum-stats"><b><?= (int) $f['posts_count'] ?></b> <?= noun((int) $f['posts_count'], 'post') ?><br><b><?= (int) $f['topics_count'] ?></b> <?= noun((int) $f['topics_count'], 'topic') ?></div>
  <div class="forum-last">
    <?php if (!empty($f['last_topic_id'])): ?>
      <?php $lastUrl = \RetroBB\Core\Slug::topicUrl(['id' => $f['last_topic_id'], 'slug' => $f['last_slug'], 'title' => $f['last_title'] ?? '']); ?>
      <a class="lastpost-title" href="<?= e($lastUrl) ?>"><?= e($f['last_title'] ?? 'View') ?></a>
      <small class="muted">by <?= username_html(['user_id' => $f['last_user_id'] ?? 0, 'username' => $f['last_user'] ?? '?']) ?> <a href="<?= e($lastUrl) ?>" title="Jump to last post">»</a><br><?= time_html((string) ($f['last_at'] ?? '')) ?></small>
    <?php else: ?><small>No posts yet</small><?php endif; ?>
  </div>
</div>
<?php if (!empty($f['children'])): ?>
  <?php \RetroBB\Core\View::partial('partials/forum-rows', ['forums' => $f['children'], 'unreadForums' => $unreadForums]); ?>
<?php endif; ?>
<?php endforeach; ?>
