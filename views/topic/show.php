<?php /** @var array $topic */ /** @var array|null $forum */ /** @var array $forumAncestors */ /** @var array $posts */ /** @var array $reactions */ /** @var array $postActions */ /** @var bool $canModerate */ /** @var bool $canReply */ /** @var int $page */ /** @var int $pages */ /** @var int $perPage */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <?php foreach ($forumAncestors as $a): ?><a href="<?= e(\RetroBB\Core\Slug::forumUrl($a)) ?>"><?= e($a['name']) ?></a> &raquo; <?php endforeach; ?><?php if ($forum): ?><a href="<?= e(\RetroBB\Core\Slug::forumUrl($forum)) ?>"><?= e($forum['name']) ?></a> &raquo;<?php endif; ?> <?= e($topic['title']) ?></div>
<div class="maintitle"><?= e($topic['title']) ?></div>
<div class="actionrow">
  <span class="muted">by <?= username_html(['user_id' => $topic['user_id'], 'username' => $topic['author']]) ?> · <?= (int) $topic['views'] ?> views</span>
</div>
<?php if ($canModerate): ?>
<div class="modbar">
  <span class="modlabel">Moderation:</span>
  <form method="post" action="<?= e(url('/topic/' . (int) $topic['id'] . '/pinned')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn"><?= ((int) $topic['pinned'] === 1) ? 'Unpin' : 'Pin' ?></button></form>
  <form method="post" action="<?= e(url('/topic/' . (int) $topic['id'] . '/locked')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn"><?= ((int) $topic['locked'] === 1) ? 'Unlock' : 'Lock' ?></button></form>
  <a class="smallbtn" href="<?= e(url('/topic/' . (int) $topic['id'] . '/move')) ?>">Move</a>
  <a class="smallbtn" href="<?= e(url('/topic/' . (int) $topic['id'] . '/split')) ?>">Split</a>
  <a class="smallbtn" href="<?= e(url('/topic/' . (int) $topic['id'] . '/merge')) ?>">Merge…</a>
  <?php if ((int) $topic['deleted'] === 0): ?>
  <form method="post" action="<?= e(url('/topic/' . (int) $topic['id'] . '/delete')) ?>" style="display:inline" onsubmit="return confirm('Delete topic?')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger">Delete</button></form>
  <?php endif; ?>
</div>
<?php endif; ?>
<?php if ($canModerate && (int) $topic['deleted'] === 1): ?>
<div class="modbar">
  <span class="modlabel">Hidden:</span> this topic is deleted and only staff can see it.
  <form method="post" action="<?= e(url('/topic/' . (int) $topic['id'] . '/restore')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn">Restore</button></form>
  <form method="post" action="<?= e(url('/topic/' . (int) $topic['id'] . '/purge')) ?>" style="display:inline" onsubmit="return confirm('Delete this topic permanently?')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger">Purge</button></form>
</div>
<?php endif; ?>
<?php foreach ($posts as $i => $p): ?>
<div class="postbit" id="p<?= (int) $p['id'] ?>" data-username="<?= e($p['username']) ?>">
  <?php if ($canModerate && (int) ($p['deleted'] ?? 0) === 1): ?>
  <div class="hiddennote muted">
    Hidden post — only staff can see it.
    <form method="post" action="<?= e(url('/post/' . (int) $p['id'] . '/restore')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn">Restore</button></form>
    <form method="post" action="<?= e(url('/post/' . (int) $p['id'] . '/purge')) ?>" style="display:inline" onsubmit="return confirm('Delete this post permanently?')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger">Purge</button></form>
  </div>
  <?php endif; ?>
  <?php $me = \RetroBB\Core\Auth::user(); ?>
  <div class="posthead">
    <a class="postnum" href="#p<?= (int) $p['id'] ?>">#<?= (($page - 1) * $perPage) + $i + 1 ?></a>
    <span class="postdate"><?= e($p['created_at']) ?> (<?= e(time_ago($p['created_at'])) ?>)</span>
    <?php if ($me): ?>
    <span class="postactions">
      <button type="button" class="smallbtn quotebtn" data-post="<?= (int) $p['id'] ?>">Quote</button>
      <?php if (!empty($postActions[(int) $p['id']]['edit'])): ?>
        <a class="smallbtn" href="<?= e(url('/post/' . (int) $p['id'] . '/edit')) ?>">Edit</a>
      <?php endif; ?>
      <?php if (!empty($postActions[(int) $p['id']]['delete'])): ?>
        <form method="post" action="<?= e(url('/post/' . (int) $p['id'] . '/delete')) ?>" style="display:inline" onsubmit="return confirm('Delete this post?')"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn danger" type="submit">Delete</button></form>
      <?php endif; ?>
      <?php if ((int) $p['user_id'] !== (int) $me['id']): ?>
        <a class="smallbtn" href="<?= e(url('/post/' . (int) $p['id'] . '/report')) ?>">Report</a>
      <?php endif; ?>
    </span>
    <?php endif; ?>
  </div>
  <div class="postbody">
    <div class="postleft">
      <?= avatar_html($p) ?>
      <b class="postuser"><?= username_html($p) ?></b>
      <span class="group group-<?= e($p['user_group']) ?>"><?= e($p['user_group']) ?></span>
      <?php \RetroBB\Core\Hooks::render_template_hook('postbit_user', ['post' => $p]); ?>
      <small class="postmeta"><?= (int) $p['user_posts'] ?> posts<br>Joined <?= e(substr($p['user_since'], 0, 10)) ?></small>
    </div>
    <div class="postright"><?= \RetroBB\Core\PostBody::display($p['body_bbcode'], $p['body_html']) ?><?php $editedTs = strtotime((string) ($p['edited_at'] ?? '')); ?><?php if ($editedTs > 0): ?><div class="editedmark">Edited <?= e(time_ago($p['edited_at'])) ?></div><?php endif; ?></div>
  </div>
  <?php if ($me && feature('reactions')): ?>
  <?php $rc = $reactions[(int) $p['id']] ?? []; ?>
  <div class="postfoot">
    <?php foreach (['like' => '👍', 'thanks' => '🙏', 'funny' => '😄'] as $rk => $emoji): ?>
      <form method="post" action="<?= e(url('/post/' . (int) $p['id'] . '/react')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><input type="hidden" name="reaction" value="<?= $rk ?>"><button class="smallbtn" title="<?= $rk ?>"><?= $emoji ?><?= !empty($rc[$rk]) ? ' ' . (int) $rc[$rk] : '' ?></button></form>
    <?php endforeach; ?>
  </div>
  <?php endif; ?>
</div>
<?php \RetroBB\Core\Hooks::render_template_hook('postbit_after', ['post' => $p]); ?>
<?php endforeach; ?>
<?php \RetroBB\Core\View::partial('partials/pagination', ['page' => $page, 'pages' => $pages, 'base' => \RetroBB\Core\Slug::topicUrl($topic)]); ?>

<div id="reply" class="replybox">
<?php if (\RetroBB\Core\Auth::check()): ?>
  <?php if (!$canReply): ?>
    <div class="locked">Replies are closed in this forum.</div>
  <?php elseif ((int) $topic['locked'] === 1 && !$canModerate): ?>
    <div class="locked">🔒 This topic is locked.</div>
  <?php else: ?>
  <div class="maintitle">Post a reply</div>
  <form method="post" action="<?= e(\RetroBB\Core\Slug::topicUrl($topic)) ?>/reply">
    <?= \RetroBB\Core\Csrf::field() ?>
    <div class="bbtoolbar">
      <button type="button" data-bb="[b][/b]"><b>B</b></button>
      <button type="button" data-bb="[i][/i]"><i>i</i></button>
      <button type="button" data-bb="[url][/url]">url</button>
      <button type="button" data-bb="[quote][/quote]">quote</button>
      <button type="button" data-bb="[code][/code]">code</button>
      <?php \RetroBB\Core\View::partial('partials/emoji'); ?>
    </div>
    <textarea id="replybox-ta" name="body" rows="6" required placeholder="Write like it's 2003... (BBCode supported)"></textarea>
    <button class="btn" type="submit">Submit reply</button>
  </form>
  <?php endif; ?>
<?php else: ?>
  <a class="btn" href="<?= e(url('/login?next=' . urlencode(\RetroBB\Core\Slug::topicUrl($topic)))) ?>">Log in to reply</a>
<?php endif; ?>
</div>
