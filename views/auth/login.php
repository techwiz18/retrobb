<?php /** @var string|null $error */ /** @var array|null $ban active ban row that refused the sign-in */ ?>
<?php
// This page also renders at /login/passkey after a refusal, so each form names
// its own action and the return path comes from the failed POST first.
$next = $_POST['next'] ?? $_GET['next'] ?? '/';
$next = is_string($next) ? $next : '/';
?>
<h1 class="maintitle">Log in</h1>
<?php if (!empty($error)): ?><div class="flash-error"><?= e($error) ?></div><?php endif; ?>
<?php if (!empty($ban)): ?><div class="flash-error">This account is banned <?= ban_term_html($ban) ?>. Reason: <?= e($ban['reason']) ?></div><?php endif; ?>
<form method="post" action="<?= e(url('/login')) ?>" class="form narrow">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <label>Username or email<br><input type="text" name="login" required></label><br><br>
  <label>Password<br><input type="password" name="password" required></label><br><br>
  <label class="remember-label"><input type="checkbox" name="remember" value="1" class="remember"> Remember me</label><br><br>
  <button class="btn" type="submit">Log in</button>
  <p class="muted">No account? <a href="<?= e(url('/register')) ?>">Register</a> · <a href="<?= e(url('/forgot-password')) ?>">Forgot password?</a></p>
</form>
<?php if (\RetroBB\Core\WebAuthn::available()): ?>
<form method="post" action="<?= e(url('/login/passkey')) ?>" class="form narrow passkey-signin">
  <?= \RetroBB\Core\Csrf::field() ?>
  <input type="hidden" name="next" value="<?= e($next) ?>">
  <input type="hidden" name="passkey" id="passkey-field" value="">
  <p class="muted">Or skip the password:</p>
  <button class="btn" type="button" id="passkey-btn">Sign in with a passkey</button>
  <label class="remember-label"><input type="checkbox" name="remember" value="1" class="remember"> Remember me</label>
  <span id="passkey-status" class="muted" role="status"></span>
</form>
<?php \RetroBB\Core\View::partial('partials/webauthn_js', ['passkeyOptions' => null, 'passkeyMode' => 'get', 'passkeyOptionsUrl' => url('/login/passkey')]); ?>
<?php endif; ?>
