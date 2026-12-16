<?php /** @var string|null $message @var bool|null $updating */ ?>
<h1 class="maintitle"><?= !empty($updating) ? 'Board updating' : 'Board closed' ?></h1>
<p><?= nl2br(e($message ?? 'The board is closed for maintenance. Please check back soon.')) ?></p>
<p><a href="<?= e(url('/login')) ?>">Sign in</a> if you are staff.</p>
