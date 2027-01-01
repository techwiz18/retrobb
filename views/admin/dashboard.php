<?php /** @var array $stats */ /** @var int $openReports */ /** @var int $activeBans */ /** @var bool $installPresent */ /** @var bool $installDisabledPresent */ /** @var array $update */ /** @var bool $canonicalUnset */ /** @var bool $proxyHeaderIgnored */ /** @var bool $appKeyMissing */ ?>
<h1 class="maintitle">AdminCP — Dashboard</h1>
<?php \RetroBB\Core\View::partial('admin/_nav', ['active' => 'dashboard']); ?>
<?php [$latest, $upToDate, $newer] = $update + [null, null, null]; ?>
<div class="statsbar">Running <b>RetroBB <?= e(RETROBB_VERSION) ?></b><?php if ($latest !== null): ?> · latest release: <b><?= e($latest) ?></b><?php if ($upToDate === true): ?> (up to date)<?php elseif ($upToDate === false): ?> — <a href="https://github.com/techwiz18/retrobb/releases"><b>update available</b></a><?php endif; ?><?php elseif ($newer === null): ?> · <span class="muted">could not check for updates</span><?php endif; ?><?php if ($newer !== null): ?> · newer release series: <a href="https://github.com/techwiz18/retrobb/releases"><b><?= e($newer) ?></b></a><?php endif; ?></div>
<?php if (!empty($installPresent)): ?><div class="flash-error"><b>Security:</b> <code>public/install.php</code> is still on the server — anyone reaching it can probe your install. Delete it via your hosting panel. A future reinstall also needs <code>storage/installed.lock</code> removed.</div><?php endif; ?>
<?php if (!empty($installDisabledPresent)): ?><div class="flash-error"><b>Security:</b> <code>public/install.disabled.php</code> is still on the server and is still executable. Delete it via your hosting panel.</div><?php endif; ?>
<?php if (!empty($canonicalUnset)): ?><div class="flash-error"><b>Action needed:</b> no <a href="<?= e(url('/admin/settings')) ?>">Board URL</a> is set. Canonical tags fall back to relative URLs, the sitemap omits its links, and <b>password-reset email is disabled</b> (it will not send a link built from a request's Host). Set the board's real address to restore them.</div><?php endif; ?>
<?php if (!empty($proxyHeaderIgnored)): ?><div class="flash-error"><b>Action needed:</b> a forwarded proxy header is configured, but no usable proxy trust is set, so the header is ignored. Add the proxy's address (IPv4/IPv6 or CIDR) to <code>trusted_proxy_ips</code>, or set <code>trusted_proxy_secret</code> and <code>trusted_proxy_secret_header</code>, in <code>config.php</code> (or the matching <code>RETROBB_*</code> environment variables).</div><?php endif; ?>
<?php if (!empty($appKeyMissing)): ?><div class="flash-error"><b>Action needed:</b> two-step verification is unavailable because this board has no app key. <a href="<?= e(url('/admin/security')) ?>">Generate one in AdminCP → Security</a> so members can enroll an authenticator app or passkey.</div><?php endif; ?>
<?php if ($openReports > 0): ?><div class="flash-error"><a href="<?= e(url('/admin/reports')) ?>"><b><?= $openReports ?> open report<?= $openReports === 1 ? '' : 's' ?></b> in the mod queue</a></div><?php endif; ?>
<div class="dash-grid">
  <?php $dashSuper = \RetroBB\Core\Auth::isSuper(); ?>
  <?php if ($dashSuper): ?><a class="dash-card" href="<?= e(url('/admin/settings')) ?>"><b><?= icon('folder') ?> Settings</b><small>Board name, tagline, flood, edit window</small></a>
  <a class="dash-card" href="<?= e(url('/admin/features')) ?>"><b><?= icon('pin') ?> Features</b><small>Alerts, PMs, reactions, mentions, skins &amp; themes</small></a>
  <a class="dash-card" href="<?= e(url('/admin/spam')) ?>"><b><?= icon('topic') ?> Spam protection</b><small>Honeypot + CAPTCHA providers</small></a><?php endif; ?>
  <a class="dash-card" href="<?= e(url('/admin/structure')) ?>"><b><?= icon('folder') ?> Structure</b><small>Categories &amp; forums, ordering</small></a>
  <a class="dash-card" href="<?= e(url('/admin/bans')) ?>"><b><?= icon('folder') ?> Bans<?= $activeBans > 0 ? ' (' . $activeBans . ' active)' : '' ?></b><small>Ban list &amp; unban</small></a>
  <a class="dash-card" href="<?= e(url('/admin/users')) ?>"><b><?= icon('topic') ?> Users (<?= (int) $stats['users'] ?>)</b><small>Groups &amp; roles</small></a>
  <a class="dash-card" href="<?= e(url('/admin/modlog')) ?>"><b><?= icon('topic') ?> Mod log</b><small>Every moderation action</small></a>
  <?php if ($dashSuper): ?><a class="dash-card" href="<?= e(url('/admin/import')) ?>"><b><?= icon('folder-new') ?> Import</b><small>From <?= e(\RetroBB\Core\Import\Sources::namesOr()) ?></small></a><?php endif; ?>
  <?php if ($dashSuper): ?><a class="dash-card" href="<?= e(url('/admin/plugins')) ?>"><b><?= icon('pin') ?> Plugins</b><small>Enable / disable extensions</small></a><?php endif; ?>
  <?php if ($dashSuper): ?><a class="dash-card" href="<?= e(url('/admin/maintenance')) ?>"><b><?= icon('pin') ?> Maintenance</b><small>Database updates, content rebuilds</small></a><?php endif; ?>
  <?php \RetroBB\Core\Hooks::render_template_hook('admin_dashboard', []); ?>
</div>
<div class="statsbar"><b><?= (int) $stats['topics'] ?></b> topics · <b><?= (int) $stats['posts'] ?></b> posts · <b><?= (int) $stats['users'] ?></b> members · newest: <b><?= e($stats['newest']) ?></b></div>
