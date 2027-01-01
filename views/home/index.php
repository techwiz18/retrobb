<?php /** @var array $cats */ /** @var array $stats */ /** @var array $unreadForums */ ?>
<h1 class="maintitle">Forums</h1>
<?php foreach ($cats as $cat): ?>
<h2 class="cat-row"><?= e($cat['title']) ?></h2>
<div class="forum-list">
  <?php \RetroBB\Core\View::partial('partials/forum-rows', ['forums' => $cat['forums'], 'unreadForums' => $unreadForums]); ?>
</div>
<?php endforeach; ?>

<h2 class="maintitle">Info Center</h2>
<div class="infocenter">
  <div class="recent-row"><span><?= icon('topic') ?> <b><?= (int) $stats['posts'] ?></b> <?= noun((int) $stats['posts'], 'post') ?> in <b><?= (int) $stats['topics'] ?></b> <?= noun((int) $stats['topics'], 'topic') ?> by <b><?= (int) $stats['users'] ?></b> <?= noun((int) $stats['users'], 'member') ?>. Newest member: <?= username_html(['user_id' => $stats['newest_id'] ?? 0, 'username' => $stats['newest']]) ?></span></div>
</div>
<?php \RetroBB\Core\Hooks::render_template_hook('board_index_after', ['cats' => $cats]); ?>
