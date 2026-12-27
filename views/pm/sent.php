<?php /** @var array $items */ /** @var int $total */ /** @var \RetroBB\Core\Page $page */ /** @var array $tabs */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/pm')) ?>">Messages</a> &raquo; Sent</div>
<h1 class="maintitle">Sent (<?= (int) $total ?>)</h1>
<?php \RetroBB\Core\View::partial('pm/_tabs', ['tabs' => $tabs, 'active' => 'sent']); ?>
<?php if (!$items): ?>
<p class="muted">Nothing sent yet.</p>
<?php else: ?>
<div class="recent-list">
<?php foreach ($items as $m): ?>
  <div class="recent-row"><span>
    <a href="<?= e(url('/pm/' . (int) $m['id'])) ?>"><?= e($m['subject']) ?></a>
    <br><small class="muted">to <?= username_html(['user_id' => $m['recipient_id'], 'username' => $m['recipient_name']], false) ?> · <?= time_html((string) $m['created_at']) ?><?= empty($m['read_at']) ? ' · <b>unread</b>' : ' · read' ?></small>
  </span></div>
<?php endforeach; ?>
</div>
<?php \RetroBB\Core\View::partial('partials/page-pager', ['page' => $page]); ?>
<?php endif; ?>
