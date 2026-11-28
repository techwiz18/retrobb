<?php /** @var array $settings */ ?>
<div class="maintitle">AdminCP — Security</div>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'security']); ?>
<?php if (isset($_GET['saved'])): ?><div class="flash-ok">Settings saved.</div><?php endif; ?>
<p class="muted" style="max-width:560px">Staff under this policy who have not enrolled an authenticator app are sent to their security page and kept off staff pages until they do.</p>
<?php $map = []; foreach ($settings as $s) $map[$s['key']] = $s['value']; $pol = $map['mfa_policy'] ?? 'off'; ?>
<form method="post" action="<?= e(url('/admin/settings')) ?>" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<input type="hidden" name="return" value="security">
<label>Two-step verification<br><select name="mfa_policy">
<option value="off" <?= $pol === 'off' ? 'selected' : '' ?>>Optional for everyone</option>
<option value="admins" <?= $pol === 'admins' ? 'selected' : '' ?>>Required for administrators</option>
<option value="staff" <?= $pol === 'staff' ? 'selected' : '' ?>>Required for all staff</option>
</select></label><br><br>
<button class="btn" type="submit">Save</button>
</form>
