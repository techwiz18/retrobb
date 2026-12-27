<?php /** @var array $pending */ ?>
<h1 class="maintitle">AdminCP — Pending erasures</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'erasures']); ?>
<p class="muted">Members who asked to erase their own account. Each is erased <?= (int) \RetroBB\Models\PendingErasure::DAYS ?> days after the request unless they cancel, or sooner if they confirm the erase-now link in their email. Overdue ones are erased by ordinary visits to the board (checked at most once an hour), or at once when this page loads. Their posts stay under "Deleted user".</p>
<div class="recent-list">
<?php foreach ($pending as $p): ?>
<?php $due = \RetroBB\Models\PendingErasure::dueAt($p); ?>
<div class="recent-row"><span><b><?= username_html($p, false) ?></b> <span class="group group-<?= e($p['user_group']) ?>"><?= e($p['user_group']) ?></span><br>
<small class="muted">asked <?= time_html((string) $p['erasure_requested_at']) ?> · due <?= $due !== null ? local_time_html(date('Y-m-d H:i:s', $due)) : 'soon' ?></small></span>
<span><form method="post" action="<?= e(url('/admin/erasures/' . (int) $p['id'] . '/run')) ?>" style="white-space:nowrap"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Erase this member now, without waiting for the period to end">Run now</button></form></span></div>
<?php endforeach; ?>
<?php if (!$pending): ?><div class="empty">No erasures are pending.</div><?php endif; ?>
</div>
