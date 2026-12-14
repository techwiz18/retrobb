<?php /** @var array $cats */ /** @var array $stats */ /** @var array $unreadForums */ ?>
<div class="maintitle">Board Index</div>
<?php foreach ($cats as $cat): ?>
<div class="cat-row"><?= e($cat['title']) ?></div>
<div class="forum-list">
  <?php \RetroBB\Core\View::partial('partials/forum-rows', ['forums' => $cat['forums'], 'unreadForums' => $unreadForums]); ?>
</div>
<?php endforeach; ?>

<div class="maintitle">Info Center</div>
<div class="infocenter">
  <div class="recent-row"><span><?= icon('topic') ?> <b><?= (int) $stats['posts'] ?></b> posts in <b><?= (int) $stats['topics'] ?></b> topics by <b><?= (int) $stats['users'] ?></b> members. Newest member: <?= username_html(['user_id' => $stats['newest_id'] ?? 0, 'username' => $stats['newest']]) ?></span></div>
</div>
<?php \RetroBB\Core\Hooks::render_template_hook('board_index_after', ['cats' => $cats]); ?>
