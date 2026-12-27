<?php /** @var array $items */ /** @var int $total */ /** @var \RetroBB\Core\Page $page */ /** @var array $tabs */ /** @var int $me */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/pm')) ?>">Messages</a> &raquo; Trash</div>
<h1 class="maintitle">Trash (<?= (int) $total ?>)</h1>
<?php \RetroBB\Core\View::partial('pm/_tabs', ['tabs' => $tabs, 'active' => 'trash']); ?>
<p class="muted">Deleted messages stay here until both sides deleted them — then they're gone for good.</p>
<?php if (!$items): ?>
<p class="muted">Trash is empty.</p>
<?php else: ?>
<div class="recent-list">
<?php foreach ($items as $m): ?>
  <div class="recent-row"><span>
    <?= e($m['subject']) ?>
    <br><small class="muted"><?= (int) $m['sender_id'] === (int) $me ? 'to ' . username_html(['user_id' => $m['recipient_id'], 'username' => $m['recipient_name']], false) : 'from ' . username_html(['user_id' => $m['sender_id'], 'username' => $m['sender_name']], false) ?> · <?= time_html((string) $m['created_at']) ?></small>
  </span></div>
<?php endforeach; ?>
</div>
<?php \RetroBB\Core\View::partial('partials/page-pager', ['page' => $page]); ?>
<?php endif; ?>
