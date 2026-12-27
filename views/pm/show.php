<?php /** @var array $pm */ /** @var array|null $parent */ /** @var array $replies */ /** @var string $otherName */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/pm')) ?>">Messages</a> &raquo; <?= e($pm['subject']) ?></div>
<h1 class="maintitle"><?= e($pm['subject']) ?></h1>
<div class="actionrow"><span class="muted">from <?= username_html(['user_id' => $pm['sender_id'], 'username' => $pm['sender_name']], false) ?> to <?= username_html(['user_id' => $pm['recipient_id'], 'username' => $pm['recipient_name']], false) ?> · <?= time_html((string) $pm['created_at']) ?></span></div>
<?php if ($parent): ?><div class="actionrow"><span class="muted">In reply to <a href="<?= e(url('/pm/' . (int) $parent['id'])) ?>"><?= e($parent['subject']) ?></a> from <?= username_html(['user_id' => $parent['sender_id'], 'username' => $parent['sender_name']], false) ?></span></div><?php endif; ?>
<div class="postbit"><div class="postbody"><div class="postright" style="width:100%"><?= \RetroBB\Core\PostBody::display($pm['body_bbcode'], $pm['body_html']) ?></div></div></div>
<?php if ($replies): ?>
<h2 class="maintitle">Replies in this thread (<?= count($replies) ?>)</h2>
<div class="recent-list">
<?php foreach ($replies as $r): ?>
  <div class="recent-row"><span><a href="<?= e(url('/pm/' . (int) $r['id'])) ?>"><?= e($r['subject']) ?></a><br><small class="muted">from <?= username_html(['user_id' => $r['sender_id'], 'username' => $r['sender_name']], false) ?> · <?= time_html((string) $r['created_at']) ?></small></span></div>
<?php endforeach; ?>
</div>
<?php endif; ?>
<p><a class="smallbtn" href="<?= e(url('/pm/new?to=' . urlencode($otherName) . '&reply_to=' . (int) $pm['id'])) ?>">Reply</a> <a class="smallbtn" href="<?= e(url('/pm')) ?>">Back to inbox</a>
<form method="post" action="<?= e(url('/pm/' . (int) $pm['id'] . '/delete')) ?>" style="display:inline" onsubmit="return confirm('Delete this message?')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger" type="submit">Delete</button></form></p>
