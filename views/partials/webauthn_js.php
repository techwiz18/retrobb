<?php
/**
 * Passkey client glue (ticket #57): no build step, no raw values in JS.
 * The server-rendered options are embedded as JSON and parsed here; the
 * credential result goes back in the form's hidden `passkey` field.
 *
 * @var array|null $passkeyOptions  options.publicKey payload, or null
 * @var string $passkeyMode         'create' or 'get'
 */
if (empty($passkeyOptions)) {
    return;
}
$passkeyJson = json_encode($passkeyOptions,
    JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT | JSON_UNESCAPED_SLASHES);
?>
<script type="application/json" id="passkey-options"><?= $passkeyJson ?></script>
<script>
(function () {
  var optsEl = document.getElementById('passkey-options');
  var field = document.getElementById('passkey-field');
  var btn = document.getElementById('passkey-btn');
  var status = document.getElementById('passkey-status');
  var mode = <?= $passkeyMode === 'create' ? "'create'" : "'get'" ?>;
  if (!optsEl || !field || !btn) { return; }
  var options = JSON.parse(optsEl.textContent).publicKey;

  function toBytes(value) {
    var text = value.replace(/-/g, '+').replace(/_/g, '/');
    while (text.length % 4) { text += '='; }
    var binary = atob(text);
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) { bytes[i] = binary.charCodeAt(i); }
    return bytes;
  }

  function fromBytes(buffer) {
    var bytes = new Uint8Array(buffer);
    var binary = '';
    for (var i = 0; i < bytes.length; i++) { binary += String.fromCharCode(bytes[i]); }
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  options.challenge = toBytes(options.challenge);
  if (options.user && options.user.id) { options.user.id = toBytes(options.user.id); }
  (options.allowCredentials || []).forEach(function (c) { c.id = toBytes(c.id); });
  (options.excludeCredentials || []).forEach(function (c) { c.id = toBytes(c.id); });

  btn.addEventListener('click', function () {
    if (!window.PublicKeyCredential || !navigator.credentials) {
      if (status) { status.textContent = 'This browser does not support passkeys.'; }
      return;
    }
    btn.disabled = true;
    var promise = mode === 'create'
      ? navigator.credentials.create({ publicKey: options })
      : navigator.credentials.get({ publicKey: options });
    promise.then(function (credential) {
      if (!credential) { throw new Error('no credential'); }
      var out;
      if (mode === 'create') {
        out = {
          credentialId: fromBytes(credential.rawId),
          clientDataJSON: fromBytes(credential.response.clientDataJSON),
          attestationObject: fromBytes(credential.response.attestationObject),
          discoverable: !!(credential.getClientExtensionResults
            && (credential.getClientExtensionResults().credProps || {}).rk === true)
        };
      } else {
        out = {
          credentialId: fromBytes(credential.rawId),
          clientDataJSON: fromBytes(credential.response.clientDataJSON),
          authenticatorData: fromBytes(credential.response.authenticatorData),
          signature: fromBytes(credential.response.signature)
        };
      }
      field.value = JSON.stringify(out);
      btn.form.submit();
    }).catch(function () {
      btn.disabled = false;
      if (status) {
        status.textContent = mode === 'create'
          ? 'The passkey was not created. Try again or use an authenticator app.'
          : 'The passkey was not used. Try again or use a code below.';
      }
    });
  });
})();
</script>
