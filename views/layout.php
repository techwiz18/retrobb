<?php /** @var string $content */ /** @var string|null $pageTitle */ /** @var string|null $metaDesc */ /** @var string|null $canonical */
$user = \RetroBB\Core\Auth::user();
$skinClass = 'skin-' . skin() . ' theme-' . theme();
$title = $pageTitle ?? (board_name() . ' — ' . setting('board_tagline', ''));
// Optional external homepage (issue #61): coerced again at render so a bad
// value written straight to the DB can never become a live link.
$homeNav = \RetroBB\Core\Settings::coerce('homepage_url', setting('homepage_url', '')) ?? '';
?>
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= e($title) ?></title>
<?php if (!empty($metaDesc)): ?><meta name="description" content="<?= e(mb_substr($metaDesc, 0, 160)) ?>"><?php endif; ?>
<?php if (!empty($canonical)): ?><link rel="canonical" href="<?= e($canonical) ?>"><?php endif; ?>
<meta property="og:title" content="<?= e($title) ?>">
<meta property="og:type" content="website">
<link rel="stylesheet" href="<?= e(url('/assets/style-retro.css') . '?v=' . (int) @filemtime(dirname(__DIR__) . '/public/assets/style-retro.css')) ?>"><?= \RetroBB\Core\Theme::overrideStyle() ?>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect x='3' y='4' width='26' height='25' rx='2' fill='%233A6EA5'/%3E%3Crect x='9' y='4' width='14' height='9' fill='%23c9d2e4'/%3E%3Crect x='19' y='4' width='4' height='9' fill='%23232c40'/%3E%3Crect x='6' y='17' width='20' height='9' rx='1' fill='%23f4f6fb'/%3E%3Crect x='9' y='20' width='14' height='2' fill='%2398a5b3'/%3E%3C/svg%3E">
<?php \RetroBB\Core\Hooks::do_action('head'); ?>
<?php $avaCol = (function () { try { $l = avatar_limits(); return max(170, min((int) $l['width'] + 20, 320)); } catch (\Throwable) { return 170; } })(); ?>
<style>:root{--ava-post-col:<?= (int) $avaCol ?>px}</style>
</head>
<body class="<?= e($skinClass) ?>">
<a class="skip-link" href="#main">Skip to content</a>
<svg class="icon-sprite" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg"><defs>
<symbol id="i-folder" viewBox="0 0 24 24"><path d="M2 5h7l2 2.5h11V20H2z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></symbol>
<symbol id="i-folder-new" viewBox="0 0 24 24"><path d="M2 5h7l2 2.5h11V20H2z" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M17 9.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z" fill="currentColor"/></symbol>
<symbol id="i-topic" viewBox="0 0 24 24"><path d="M3 4h18v12H10l-5 4v-4H3z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></symbol>
<symbol id="i-hot" viewBox="0 0 24 24"><path d="M12 2c1 4 6 6 6 12a6 6 0 0 1-12 0c0-3 2-4 3-6 1 1 1 2 2 2 1-2 1-5 1-8z" fill="currentColor"/></symbol>
<symbol id="i-lock" viewBox="0 0 24 24"><path d="M7 10V7a5 5 0 0 1 10 0v3" fill="none" stroke="currentColor" stroke-width="2"/><rect x="4" y="10" width="16" height="11" rx="2" fill="currentColor"/></symbol>
<symbol id="i-pin" viewBox="0 0 24 24"><path d="M9 2h6v2l-1 1v5l3 4H7l3-4V5L9 4zM12 14v8" fill="currentColor" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></symbol>
</defs></svg>
<?php \RetroBB\Core\Hooks::render_template_hook('header', []); ?>
<?php \RetroBB\Core\Hooks::do_action('header'); ?>
<div class="page-wrap">
  <?php if (\RetroBB\Core\Hooks::apply_filters('show_default_header', true)): ?>
  <div class="topbar">
    <div class="logo"><a href="<?= e(url('/')) ?>"><?php if (($logoSrc = board_logo_url()) !== ''): ?><img src="<?= e($logoSrc) ?>" alt="<?= e(board_name()) ?>" style="height:22px;vertical-align:-4px"><?php else: ?><svg class="floppy" viewBox="0 0 32 32" aria-hidden="true"><rect x="3" y="4" width="26" height="25" rx="2" fill="#3A6EA5"/><rect x="9" y="4" width="14" height="9" fill="#c9d2e4"/><rect x="19" y="4" width="4" height="9" fill="#232c40"/><rect x="6" y="17" width="20" height="9" rx="1" fill="#f4f6fb"/><rect x="9" y="20" width="14" height="2" fill="#98a5b3"/></svg><?php endif; ?> <?= e(board_name()) ?></a> <span class="tagline"><?= e(setting('board_tagline', '')) ?></span></div>
    <div class="userbox">
      <?php if ($user): ?>
        <?php $showAlerts = feature('alerts'); $showPms = feature('pms'); ?>
        <?php $ac = $showAlerts ? \RetroBB\Models\Notification::unreadCount((int) $user['id'], $user) : 0; ?>
        <?php $pc = $showPms ? \RetroBB\Models\Pm::unreadCount((int) $user['id']) : 0; ?>
        <span class="dropwrap"><?= username_html($user) ?> <button type="button" class="dropbtn" id="userdrop-btn" aria-haspopup="true" aria-expanded="false" title="Your account">▾<?php if ($ac + $pc > 0): ?> <span class="pill"><?= $ac + $pc ?></span><?php endif; ?></button><span class="dropmenu" id="userdrop-menu"><a href="<?= e(url('/settings/profile')) ?>">Edit profile</a><?php if ($showAlerts): ?><a href="<?= e(url('/alerts')) ?>">Alerts<?php if ($ac > 0): ?> <span class="pill"><?= $ac ?></span><?php endif; ?></a><?php endif; ?><?php if ($showPms): ?><a href="<?= e(url('/pm')) ?>">Messages<?php if ($pc > 0): ?> <span class="pill"><?= $pc ?></span><?php endif; ?></a><?php endif; ?></span></span>
        <?php if ($user['user_group'] === 'admin'): ?> <a class="smallbtn" href="<?= e(url('/admin')) ?>">AdminCP</a><?php endif; ?>
        <?php if (\RetroBB\Core\Auth::isMod()): ?> <a class="smallbtn" href="<?= e(url('/mod')) ?>">ModCP</a><?php endif; ?>
        <form method="post" action="<?= e(url('/logout')) ?>" style="display:inline"><?= \RetroBB\Core\Csrf::field() ?><button class="linkbtn" type="submit">Log out</button></form>
      <?php else: ?>
        <span class="guestauth"><a class="smallbtn" href="<?= e(url('/login')) ?>">Log in</a> <a class="smallbtn primary" href="<?= e(url('/register')) ?>">Register</a></span>
      <?php endif; ?>
      <?php \RetroBB\Core\Hooks::render_template_hook('userbox', ['user' => $user]); ?>
    </div>
  </div>
  <nav class="navrow"><?php if ($homeNav !== ''): ?><a href="<?= e($homeNav) ?>">Home</a> · <?php endif; ?><a href="<?= e(url('/')) ?>">Board Index</a> · <a href="<?= e(url('/members')) ?>">Members</a> · <a href="<?= e(url('/search')) ?>">Search</a> · <a href="<?= e(url('/sitemap.xml')) ?>">Sitemap</a><?php \RetroBB\Core\Hooks::render_template_hook('nav_links', []); ?>
    <?php if (\RetroBB\Core\Auth::isMod()): ?>
      · <a href="<?= e(url('/mod/reports')) ?>"><b>Mod queue</b><?php $qc = \RetroBB\Models\Report::openCount($user); if ($qc > 0): ?> <span class="queuebadge" title="<?= $qc ?> open report<?= $qc === 1 ? '' : 's' ?>"><?= $qc ?></span><?php endif; ?></a>
    <?php endif; ?>
    <?php $allowedThemes = allowed_themes(); ?>
    <?php if (feature('skin_selector') || count($allowedThemes) > 1): ?>
    <div class="skinswitch">
      <?php // Switchers are POST + CSRF (issue #2): a GET let any page embed the
            // URL and pin a visitor's skin/theme. They use the sessionless
            // double-submit token (Csrf::anonField) because guests get no session.
            // The current value stays a label. ?>
      <?php if (feature('skin_selector')): ?><span class="switchgroup">Skin:
        <?php $curSkin = skin(); foreach (skin_labels() as $sk => $label): ?><?php if ($sk === $curSkin): ?><b class="on"><?= e($label) ?></b><?php else: ?><form method="post" action="<?= e(url('/skin/' . $sk)) ?>" class="switchform"><?= \RetroBB\Core\Csrf::anonField() ?><button class="switchbtn" type="submit"><?= e($label) ?></button></form><?php endif; ?> <?php endforeach; ?></span>
      <?php endif; ?>
      <?php if (feature('skin_selector') && count($allowedThemes) > 1): ?> · <?php endif; ?>
      <?php if (count($allowedThemes) > 1): ?><span class="switchgroup">Theme:
        <?php $curTheme = theme(); foreach ($allowedThemes as $i => $tm): ?><?= $i > 0 ? ' ' : ' ' ?><?php if ($tm === $curTheme): ?><b class="on"><?= ucfirst($tm) ?></b><?php else: ?><form method="post" action="<?= e(url('/theme/' . $tm)) ?>" class="switchform"><?= \RetroBB\Core\Csrf::anonField() ?><button class="switchbtn" type="submit"><?= ucfirst($tm) ?></button></form><?php endif; ?><?php endforeach; ?></span>
      <?php endif; ?>
    </div>
    <?php endif; ?>
  </nav>
  <?php endif; ?>

  <?php if (!empty($_SESSION['flash_error'])): ?><div class="flash-error"><?= e($_SESSION['flash_error']); unset($_SESSION['flash_error']); ?></div><?php endif; ?>
  <?php if (!empty($_SESSION['flash_ban'])): ?><div class="flash-error">Your account has been banned <?= ban_term_html($_SESSION['flash_ban']) ?>. Reason: <?= e($_SESSION['flash_ban']['reason']); unset($_SESSION['flash_ban']); ?></div><?php endif; ?>
  <?php if (!empty($_SESSION['flash_ok'])): ?><div class="flash-ok"><?= e($_SESSION['flash_ok']); unset($_SESSION['flash_ok']); ?></div><?php endif; ?>
  <?php if ($user && $user['user_group'] === 'admin' && \RetroBB\Core\Migrator::pending()): ?><div class="flash-error">The database is behind these files, so forums may be missing. <a href="<?= e(url('/admin/maintenance')) ?>">Run Database updates</a>.</div><?php endif; ?>
  <?php if ($user && ($wc = \RetroBB\Models\Moderation::warningCount((int) $user['id'])) > 0): ?><div class="flash-error"><?= icon('hot') ?> You have <?= $wc ?> warning<?= $wc === 1 ? '' : 's' ?> on record. <a href="<?= e(\RetroBB\Core\Slug::memberUrl($user)) ?>">View your profile</a> for details.</div><?php endif; ?>
  <?php if (\RetroBB\Models\Mfa::enrollmentRequired($user)): ?><div class="flash-error"><?php if (\RetroBB\Models\Mfa::policy() === 'everyone'): ?>Two-step verification is required for every account. <a href="<?= e(url('/settings/security')) ?>">Add an authenticator app</a> to keep posting.<?php else: ?>Two-step verification is required for staff. <a href="<?= e(url('/settings/security')) ?>">Add an authenticator app</a> to keep your staff access.<?php endif; ?></div><?php endif; ?>

  <main id="main"><?= $content ?></main>

  <footer class="footer">
    <?php if (\RetroBB\Core\Hooks::apply_filters('show_default_footer', true)): ?>
    <div>Powered by <b>RetroBB</b> by <a href="https://techwiz.dad">techwiz.dad</a> · Old-school soul, modern code · <?= date('Y') ?></div>
    <?php endif; ?>
    <?php \RetroBB\Core\Hooks::render_template_hook('footer', []); ?>
    <?php \RetroBB\Core\Hooks::do_action('footer'); ?>
  </footer>
</div>
<script src="<?= e(url('/assets/forum.js') . '?v=' . (int) @filemtime(dirname(__DIR__) . '/public/assets/forum.js')) ?>"></script>
</body>
</html>
