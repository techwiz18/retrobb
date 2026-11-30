<?php /** @var array $topics */ /** @var string $action */ /** @var array $cats */ /** @var string $return */ ?>
<div class="breadcrumb"><a href="<?= e(url('/')) ?>">Index</a> &raquo; <a href="<?= e(url('/mod')) ?>">ModCP</a> &raquo; Bulk action</div>
<div class="maintitle">Confirm bulk <?= e($action) ?> — <?= count($topics) ?> topic(s)</div>
<?php \RetroBB\Core\View::partial('mod/_nav', ['active' => 'dashboard']); ?>
<div class="recent-list">
<?php foreach ($topics as $t): ?>
<div class="recent-row"><span><a href="<?= e(\RetroBB\Core\Slug::topicUrl($t)) ?>"><?= e($t['title']) ?></a> <small class="muted">in <?= e($t['forum_name']) ?></small></span><span class="recent-date"><?= e($t['author']) ?></span></div>
<?php endforeach; ?>
</div>
<form method="post" action="<?= e(url('/mod/topics/bulk')) ?>" class="form">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="action" value="<?= e($action) ?>">
  <input type="hidden" name="return" value="<?= e($return) ?>">
  <?php foreach ($topics as $t): ?><input type="hidden" name="topic_ids[]" value="<?= (int) $t['id'] ?>"><?php endforeach; ?>
  <?php if ($action === 'move'): ?>
    <?php if ($cats): ?>
    <label>Destination forum<br>
    <select name="forum_id">
      <?php foreach ($cats as $c): ?>
      <optgroup label="<?= e($c['title']) ?>">
        <?php foreach (\RetroBB\Models\Board::flatten($c['forums']) as $f): ?>
        <option value="<?= (int) $f['id'] ?>"><?= e(str_repeat('— ', max(0, (int) ($f['depth'] ?? 1) - 1)) . $f['name']) ?></option>
        <?php endforeach; ?>
      </optgroup>
      <?php endforeach; ?>
    </select></label><br><br>
    <?php else: ?>
    <p class="muted">You cannot move topics into any forum.</p>
    <?php endif; ?>
  <?php endif; ?>
  <?php if ($action !== 'move' || $cats): ?>
  <button class="btn" type="submit">Confirm <?= e($action) ?></button>
  <?php endif; ?>
  <a class="btn" href="<?= e(url($return)) ?>">Cancel</a>
</form>
