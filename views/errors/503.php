<?php /** @var string|null $message */ ?>
<div class="maintitle">Board closed</div>
<p><?= nl2br(e($message ?? 'The board is closed for maintenance. Please check back soon.')) ?></p>
<p><a href="<?= e(url('/login')) ?>">Sign in</a> if you are staff.</p>
