<?php /** @var string|null $message */ ?>
<h1 class="maintitle">403 — Forbidden</h1>
<?php if (!empty($message)): ?><div class="flash-error"><?= e($message) ?></div><?php endif; ?>
<p>You don't have permission. <a href="<?= e(url('/')) ?>">Back to index</a>.</p>
