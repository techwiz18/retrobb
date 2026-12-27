<?php /** @var array $items */ /** @var int $total */ /** @var \RetroBB\Core\Page $page */ /** @var array $tabs */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; Private messages</div>
<h1 class="maintitle">Inbox (<?= (int) $total ?>)</h1>
<?php \RetroBB\Core\View::partial('pm/_tabs', ['tabs' => $tabs, 'active' => 'inbox']); ?>
<?php if (!$items): ?>
<p class="muted">No messages yet.</p>
<?php else: ?>
<div class="recent-list">
<?php foreach ($items as $m): ?>
  <div class="recent-row"><span>
    <?= empty($m['read_at']) ? '<b>' : '' ?><a href="<?= e(url('/pm/' . (int) $m['id'])) ?>"><?= e($m['subject']) ?></a><?= empty($m['read_at']) ? '</b>' : '' ?>
    <br><small class="muted">from <?= username_html(['user_id' => $m['sender_id'], 'username' => $m['sender_name']], false) ?> · <?= time_html((string) $m['created_at']) ?><?= empty($m['read_at']) ? ' · <b>unread</b>' : '' ?></small>
  </span></div>
<?php endforeach; ?>
</div>
<?php \RetroBB\Core\View::partial('partials/page-pager', ['page' => $page]); ?>
<?php endif; ?>
