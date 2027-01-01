<?php /** @var array $users */ /** @var \RetroBB\Core\Page $page */ ?>
<h1 class="maintitle">Members</h1>
<div class="recent-list">
<?php foreach ($users as $u): ?>
  <div class="recent-row"><span><?= avatar_html($u, 'mini') ?> <?= username_html($u) ?> <span class="group group-<?= e($u['user_group']) ?>"><?= e($u['user_group']) ?></span></span><span class="recent-date"><?= (int) $u['posts_count'] ?> <?= noun((int) $u['posts_count'], 'post') ?></span></div>
<?php endforeach; ?>
<?php if (!$users): ?><div class="empty">No members yet.</div><?php endif; ?>
</div>
<?php \RetroBB\Core\View::partial('partials/page-pager', ['page' => $page]); ?>
