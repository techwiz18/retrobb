<?php /** @var array $forum */ /** @var array $overrides */ ?>
<h1 class="maintitle">AdminCP — Forum permissions: <?= e($forum['name']) ?></h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'structure']); ?>
<p class="muted">One row per group. “Inherit” follows the parent forum (or the built-in group setting at top level).</p>
<p><b>Staff-only posting</b> (for announcements): set Member “Start topics” to Block and leave Mod and Admin on Inherit or Allow. If theirs reads “Inherit (block)” because a parent forum blocks them, choose Allow. The button does that for you, but a Block already set on this forum for Mod or Admin stays: choose Allow for them and save. Members can still read and reply.</p>
<form method="post" action="<?= e(url('/admin/forum/' . (int) $forum['id'] . '/permissions/staff-only')) ?>">
<?= \RetroBB\Core\Csrf::field() ?>
<button class="btn" type="submit">Staff-only posting</button>
<span class="muted">Sets and saves this for you; unsaved changes in the table below are not kept.</span>
</form>
<p>This is different from a hidden forum, which a viewer may not view at all: to hide this one from guests and members, set View to Block for Guest and Member.</p>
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
