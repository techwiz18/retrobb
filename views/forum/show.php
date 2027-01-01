<?php /** @var array $forum */ /** @var array $ancestors */ /** @var array $children */ /** @var array $unreadForums */ /** @var bool $canStart */ /** @var bool $canModerate */ /** @var array $topics */ /** @var array $unread */ /** @var \RetroBB\Core\Page $page */ /** @var int $total */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <?php foreach ($ancestors as $a): ?><a href="<?= e(\RetroBB\Core\Slug::forumUrl($a)) ?>"><?= e($a['name']) ?></a> &raquo; <?php endforeach; ?><?= e($forum['name']) ?></div>
<h1 class="maintitle"><?= e($forum['name']) ?></h1>
<div class="subtitle"><?= e($forum['description']) ?></div>
<div class="actionrow">
  <?php if (\RetroBB\Core\Auth::check() && $canStart): ?>
    <a class="btn" href="<?= e(url('/new-topic/' . (int) $forum['id'])) ?>">+ New Topic</a>
  <?php elseif (!\RetroBB\Core\Auth::check()): ?>
    <a class="btn" href="<?= e(url('/login?next=' . urlencode('/new-topic/' . $forum['id']))) ?>">Log in to post</a>
  <?php else: ?>
    <span class="muted">New topics are closed in this forum.</span>
  <?php endif; ?>
  <span class="muted"><?= $total ?> <?= noun((int) $total, 'topic') ?> · page <?= $page->page() ?>/<?= $page->pageCount() ?></span>
</div>
<?php if ($children): ?>
<h2 class="maintitle">Sub-forums</h2>
<div class="forum-list">
  <?php \RetroBB\Core\View::partial('partials/forum-rows', ['forums' => $children, 'unreadForums' => $unreadForums]); ?>
</div>
<?php endif; ?>
<div class="topic-list">
  <?php if (!empty($canModerate)): ?>
  <form method="get" action="<?= e(url('/mod/topics/bulk')) ?>">
  <input type="hidden" name="return" value="<?= e(\RetroBB\Core\Slug::forumUrl($forum)) ?>">
  <div class="actionrow">
    <label><input type="checkbox" data-bulk-all> Select all on page</label>
    <span>
      <select name="action" aria-label="Bulk action">
        <option value="lock">Lock</option><option value="unlock">Unlock</option>
        <option value="pin">Pin</option><option value="unpin">Unpin</option>
        <option value="move">Move…</option><option value="delete">Delete</option>
      </select>
      <button class="btn" type="submit">Bulk action</button>
    </span>
  </div>
  <?php endif; ?>
  <div class="topic-head"><span></span><span>Topic</span><span class="c">Replies</span><span class="c">Views</span><span class="r">Last post</span></div>
  <?php foreach ($topics as $t): ?>
  <?php
    if ((int) $t['locked'] === 1) { $icon = 'lock'; $iconTitle = 'Locked'; }
    elseif ((int) $t['pinned'] === 1) { $icon = 'pin'; $iconTitle = 'Pinned'; }
    elseif ((int) $t['posts_count'] >= 10 || (int) $t['views'] >= 100) { $icon = 'hot'; $iconTitle = 'Hot topic'; }
    else { $icon = 'topic'; $iconTitle = 'Topic'; }
  ?>
  <div class="topic-row">
    <div class="topic-icon" title="<?= $iconTitle ?>"><?= icon($icon, $iconTitle) ?></div>
    <div><?php if (!empty($canModerate)): ?><input type="checkbox" name="topic_ids[]" value="<?= (int) $t['id'] ?>" aria-label="Select <?= e($t['title']) ?>"> <?php endif; ?><a class="topic-title" href="<?= e(\RetroBB\Core\Slug::topicUrl($t)) ?>"><?= e($t['title']) ?></a><?php if ((int) $t['pinned'] === 1): ?><span class="pill topic-flag">Pinned</span><?php endif; ?><?php if ((int) $t['locked'] === 1): ?><span class="pill topic-flag">Locked</span><?php endif; ?><?php if (!empty($unread[(int) $t['id']])): ?> <span class="pill">New</span><?php endif; ?><br><small>by <?= username_html(['user_id' => $t['user_id'], 'username' => $t['author']]) ?> · <?= time_html((string) $t['created_at']) ?></small></div>
    <div class="c"><?= max(0, (int) $t['posts_count'] - 1) ?></div>
    <div class="c"><?= (int) $t['views'] ?></div>
    <div class="r"><small class="muted">by <?= username_html(['user_id' => $t['last_user_id'] ?? 0, 'username' => $t['last_user'] ?? $t['author']]) ?> <a href="<?= e(\RetroBB\Core\Slug::topicUrl($t)) ?>" title="Jump to last post">»</a><br><?= time_html((string) ($t['last_post_at'] ?? '')) ?></small></div>
  </div>
  <?php endforeach; ?>
  <?php if (!$topics): ?><div class="empty">No topics yet. Be the first!</div><?php endif; ?>
  <?php if (!empty($canModerate)): ?>
  </form>
  <?php endif; ?>
</div>
<?php \RetroBB\Core\View::partial('partials/page-pager', ['page' => $page]); ?>
