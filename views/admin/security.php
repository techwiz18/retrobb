<?php /** @var array $settings */ /** @var bool $appKeyReady */ /** @var string|null $appKeyFingerprint */ /** @var string|null $pendingKey */ /** @var array $mfaOverview */ ?>
<div class="maintitle">AdminCP — Security</div>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'security']); ?>
<?php if (isset($_GET['saved'])): ?><div class="flash-ok">Settings saved.</div><?php endif; ?>
<?php $map = []; foreach ($settings as $s) $map[$s['key']] = $s['value']; $pol = $map['mfa_policy'] ?? 'off'; ?>
<div class="maintitle">App key</div>
<?php if ($pendingKey !== null): ?>
<div class="flash-error">The board could not safely update <code>config.php</code>, so no key was saved and nothing was changed. Add this line inside the array <code>config.php</code> returns:</div>
<pre style="overflow-x:auto"><code>'app_key' =&gt; '<?= e($pendingKey) ?>',</code></pre>
<div class="empty">Or set the environment variable <code>RETROBB_APP_KEY=<?= e($pendingKey) ?></code> in your hosting panel, then reload this page. Do not put the key in the database.</div>
<?php elseif (!$appKeyReady): ?>
<div class="flash-error"><b>Two-step verification is unavailable</b> because this board has no app key. Generate one so members can enroll an authenticator app or passkey.</div>
<form method="post" action="<?= e(url('/admin/security/app-key')) ?>" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<p class="muted">This adds a random 64-character key to <code>config.php</code>; back that file up first. The key is never shown to members and never stored in the database.</p>
<button class="btn" type="submit">Generate app key</button>
</form>
<?php else: ?>
<div class="empty"><b>App key configured</b> — fingerprint <code><?= e((string) $appKeyFingerprint) ?></code>. Two-step verification is available.</div>
<p class="muted" style="max-width:560px">The key is not rotated from here: changing it would make every enrolled authenticator app stop working.</p>
<?php endif; ?>
<div class="maintitle">Two-step verification</div>
<p class="muted" style="max-width:560px">Accounts this policy names who have not enrolled are sent to their security page and kept off staff pages — and, under everyone, unable to post — until they do.</p>
<form method="post" action="<?= e(url('/admin/settings')) ?>" class="form" style="max-width:560px">
<?= \RetroBB\Core\Csrf::field() ?>
<input type="hidden" name="return" value="security">
<label>Two-step verification<br><select name="mfa_policy">
<option value="off" <?= $pol === 'off' ? 'selected' : '' ?>>Optional for everyone</option>
<option value="admins" <?= $pol === 'admins' ? 'selected' : '' ?>>Required for administrators</option>
<option value="staff" <?= $pol === 'staff' ? 'selected' : '' ?>>Required for all staff</option>
<option value="everyone" <?= $pol === 'everyone' ? 'selected' : '' ?>>Required for everyone</option>
</select></label><br><br>
<button class="btn" type="submit">Save</button>
</form>
<?php $me = \RetroBB\Core\Auth::user(); $iAmSuper = \RetroBB\Core\Auth::isSuper(); ?>
<?php $mfaFilters = ['all' => 'All', 'enrolled' => 'Enrolled', 'not-enrolled' => 'Not enrolled', 'required-missing' => 'Required but missing']; ?>
<div class="maintitle">Enrollment overview</div>
<div class="mfa-filters">
<?php foreach ($mfaFilters as $key => $label): ?><a href="<?= e(url('/admin/security?filter=' . $key)) ?>" data-filter="<?= e($key) ?>" data-count="<?= (int) $mfaOverview['counts'][$key] ?>"<?= $mfaOverview['filter'] === $key ? ' class="on"' : '' ?>><?= e($label) ?> (<?= (int) $mfaOverview['counts'][$key] ?>)</a> <?php endforeach; ?>
</div>
<?php if ($mfaOverview['rows'] === []): ?>
<div class="empty">No members match this filter.</div>
<?php else: ?>
<table class="mfa-overview">
<thead><tr><th>Member</th><th>Group</th><th>Enrolled</th><th>Last used</th><th></th></tr></thead>
<tbody>
<?php foreach ($mfaOverview['rows'] as $row): ?>
<tr data-user="<?= (int) $row['id'] ?>" data-group="<?= e($row['user_group']) ?>" data-enrolled="<?= (int) $row['credential_count'] > 0 ? 'yes' : 'no' ?>">
<td><?= username_html($row) ?></td>
<td><span class="group group-<?= e($row['user_group']) ?>"><?= e($row['user_group']) ?></span></td>
<td class="mfa-enrolled"><?= (int) $row['credential_count'] > 0 ? 'Yes' : 'No' ?></td>
<td class="mfa-lastused"><?= $row['last_used_at'] ? e((string) $row['last_used_at']) : '—' ?></td>
<td><?php if ($iAmSuper && (int) $row['id'] !== (int) ($me['id'] ?? 0)): ?><form method="post" action="<?= e(url('/admin/user/' . (int) $row['id'] . '/mfa-reset')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="smallbtn" title="Clear this member's authenticator apps and recovery codes">Reset</button></form><?php endif; ?></td>
</tr>
<?php endforeach; ?>
</tbody>
</table>
<?php \RetroBB\Core\View::partial('partials/pagination', ['page' => $mfaOverview['page'], 'pages' => $mfaOverview['pages'], 'query' => '&filter=' . $mfaOverview['filter']]); ?>
<?php endif; ?>
