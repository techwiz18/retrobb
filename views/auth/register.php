<?php /** @var array $errors */ ?>
<?php
// The action drops the page's query string, so the return path travels as a field.
$next = $_POST['next'] ?? $_GET['next'] ?? '/';
$next = is_string($next) ? $next : '/';
?>
<h1 class="maintitle">Register</h1>
<?php foreach ($errors as $er): ?><div class="flash-error"><?= e($er) ?></div><?php endforeach; ?>
<form method="post" action="<?= e(url('/register')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <label>Username<br><input type="text" name="username" required></label><br><br>
  <label>Email<br><input type="email" name="email" required></label><br><br>
  <label>Password (8+ chars)<br><input type="password" name="password" required></label><br><br>
  <?= \RetroBB\Core\Captcha::widget() ?>
  <button class="btn" type="submit">Create account</button>
</form>
