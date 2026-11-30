<?php /** @var array $forum */ /** @var array $overrides */ ?>
<div class="maintitle">AdminCP — Forum permissions: <?= e($forum['name']) ?></div>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'structure']); ?>
<p class="muted">One row per group. “Inherit” follows the parent forum (or the built-in group setting at top level); a forum made staff-only is a blocked guest and member view.</p>
<form method="post" action="<?= e(url('/admin/forum/' . (int) $forum['id'] . '/permissions')) ?>" class="form">
<?= \RetroBB\Core\Csrf::field() ?>
<?php $effective = \RetroBB\Core\ForumAccess::matrix((int) $forum['id']); ?>
<table class="recent-list" style="width:100%">
  <tr class="recent-row"><th>Group</th><th>View</th><th>Reply</th><th>Start topics</th></tr>
  <?php foreach (\RetroBB\Core\ForumAccess::GROUPS as $group): ?>
  <tr class="recent-row">
    <td><b><?= e($group) ?></b></td>
    <?php foreach (\RetroBB\Core\ForumAccess::ACTIONS as $action): ?>
    <?php $raw = $overrides[$group][$action] ?? null; ?>
    <td><select name="perm_<?= e($group) ?>_<?= e($action) ?>">
      <option value="" <?= $raw === null ? 'selected' : '' ?>>Inherit (<?= !empty($effective[$group][$action]) ? 'allow' : 'block' ?>)</option>
      <option value="1" <?= $raw === true ? 'selected' : '' ?>>Allow</option>
      <option value="0" <?= $raw === false ? 'selected' : '' ?>>Block</option>
    </select></td>
    <?php endforeach; ?>
  </tr>
  <?php endforeach; ?>
</table>
<br><button class="btn" type="submit">Save permissions</button>
<a class="smallbtn" href="<?= e(url('/admin/forum/' . (int) $forum['id'] . '/edit')) ?>">Edit forum</a>
<a class="smallbtn" href="<?= e(url('/admin/structure')) ?>">Back to structure</a>
</form>
