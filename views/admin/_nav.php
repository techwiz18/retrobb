<?php /** @var string|null $active */ ?>
<?php $isSuperNav = \RetroBB\Core\Auth::isSuper(); ?>
<nav class="adminnav">
  <a href="<?= e(url('/admin')) ?>" class="<?= ($active ?? '') === 'dashboard' ? 'on' : '' ?>">Dashboard</a>
  <?php if ($isSuperNav): ?><a href="<?= e(url('/admin/settings')) ?>" class="<?= ($active ?? '') === 'settings' ? 'on' : '' ?>">Settings</a>
  <a href="<?= e(url('/admin/features')) ?>" class="<?= ($active ?? '') === 'features' ? 'on' : '' ?>">Features</a>
  <a href="<?= e(url('/admin/theme')) ?>" class="<?= ($active ?? '') === 'theme' ? 'on' : '' ?>">Theme</a>
  <a href="<?= e(url('/admin/spam')) ?>" class="<?= ($active ?? '') === 'spam' ? 'on' : '' ?>">Spam protection</a>
  <a href="<?= e(url('/admin/security')) ?>" class="<?= ($active ?? '') === 'security' ? 'on' : '' ?>">Security</a><?php endif; ?>
  <a href="<?= e(url('/admin/structure')) ?>" class="<?= ($active ?? '') === 'structure' ? 'on' : '' ?>">Structure</a>
  <a href="<?= e(url('/admin/bans')) ?>" class="<?= ($active ?? '') === 'bans' ? 'on' : '' ?>">Bans</a>
  <a href="<?= e(url('/admin/users')) ?>" class="<?= ($active ?? '') === 'users' ? 'on' : '' ?>">Users</a>
  <a href="<?= e(url('/admin/erasures')) ?>" class="<?= ($active ?? '') === 'erasures' ? 'on' : '' ?>">Pending erasures</a>
  <a href="<?= e(url('/admin/modlog')) ?>" class="<?= ($active ?? '') === 'modlog' ? 'on' : '' ?>">Mod log</a>
  <?php if ($isSuperNav): ?><a href="<?= e(url('/admin/import')) ?>" class="<?= ($active ?? '') === 'import' ? 'on' : '' ?>">Import</a><?php endif; ?>
  <?php if ($isSuperNav): ?><a href="<?= e(url('/admin/plugins')) ?>" class="<?= ($active ?? '') === 'plugins' ? 'on' : '' ?>">Plugins</a><?php endif; ?>
  <?php if ($isSuperNav): ?><a href="<?= e(url('/admin/maintenance')) ?>" class="<?= ($active ?? '') === 'maintenance' ? 'on' : '' ?>">Maintenance</a><?php endif; ?>
  <a href="<?= e(url('/admin/reports')) ?>" class="<?= ($active ?? '') === 'queue' ? 'on' : '' ?>">Mod queue</a>
  <?php \RetroBB\Core\Hooks::render_template_hook('admin_nav', []); ?>
</nav>
