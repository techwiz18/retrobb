<?php /** @var ?int $dueAt */ ?>
<h1 class="maintitle">Erasure pending</h1>
<p>This account is set to be erased<?= $dueAt ? ' soon after ' . local_time_html(date('Y-m-d H:i:s', $dueAt)) : '' ?>. You cannot use it until then, but you can cancel and keep it.</p>
<form method="post" action="<?= e(url('/login/erasure')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <button class="btn" type="submit">Cancel erasure and keep my account</button>
</form>
<p>To erase it now instead of waiting, use the "erase your account now" link in the email we sent when you asked.</p>
<p><a href="<?= e(url('/login')) ?>">Back to sign in</a></p>
