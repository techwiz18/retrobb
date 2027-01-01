# Two-step verification (MFA)

RetroBB supports optional MFA: one or more authenticator-app (TOTP) credentials
plus single-use recovery codes, and optionally passkeys. Password sign-in is
password plus a factor. A passkey can also sign in on its own (**Passkey
sign-in**, below and ADR 0009): it is a complete login with no password and no
second-factor prompt. Every account keeps its password either way. The
vocabulary (credential, recovery code, passkey sign-in, MFA reset, staff, super
admin) is defined in `GLOSSARY.md`.

## Board setup: `app_key`

TOTP secrets are encrypted at rest (AES-256-GCM), so the board needs a secret
key before anyone can enroll an authenticator app.

- **Fresh install:** the installer writes a random `app_key` into `config.php`
  as part of setup. Re-running the installer keeps the existing key rather than
  rotating it, so stored secrets stay readable.
- **Existing install:** a super admin opens **AdminCP → Security** and clicks
  **Generate app key**. That writes a random 64-hex key into `config.php` —
  merging the existing settings — and enrollment works from the next request.
  The key is not written to the database, and the Security page never offers to
  change a key that already exists. If the board cannot replace `config.php`
  safely (for example the file is not writable, or it is a single-file Docker
  mount), nothing is changed: the page shows the line to paste —
  `'app_key' => '<64 hex>',` — and the `RETROBB_APP_KEY` alternative, and the
  same key is shown only once. Alternatively, set `app_key` by hand as 64 hex
  characters (32 bytes), or set the `RETROBB_APP_KEY` environment variable (the
  env value wins when set). The example config documents the key:

  ```php
  'app_key' => getenv('RETROBB_APP_KEY') ?: '',
  ```

  Generate the value with any cryptographically secure random source.
- **Missing or malformed key:** members see only "Two-step verification isn't
  available on this board yet." on their security page, and both
  authenticator-app and passkey enrollment are refused. A super admin sees the
  actionable notice on the AdminCP dashboard and **AdminCP → Security**.
  Board pages and password-only sign-in are unaffected. Accounts that already
  enrolled a TOTP credential fail closed while the key is unusable: their codes
  cannot be decrypted, so they must sign in with a recovery code (or be reset).
- **Back up `config.php`, and never rotate `app_key` casually.** Changing it
  makes every stored TOTP secret unreadable. Enrolled members then need a
  recovery code or an MFA reset. Generation is logged as
  `mfa_app_key_generate` in the mod log (actor only, never the key).

Run the database updates after uploading a build with MFA
(migrations 021–023 add the credential and recovery-code tables, the passkey
credential-id index, and the `users.mfa_epoch` column that lets an MFA reset
evict live sessions): AdminCP → Dashboard ("Database updates"), or
`php bin/migrate.php` over SSH. There are no MFA-specific CLI commands.

## Enrolling factors (members)

The member entry point is **your name in the top bar → Edit profile →
Passkeys and two-step verification**, or `/settings/security` directly.

1. **Add authenticator app** (label is optional). The next page shows a QR
   code first: point the app's camera at it and the account is added. The
   **Can't scan? Enter this key** disclosure below carries the TOTP secret
   with a copy button and the `otpauth://` provisioning link, so enrollment
   never requires a camera. The code is generated on the board (pure PHP,
   inline SVG — no external service, no image endpoint), so the provisioning
   link never appears in a URL or an access log; a board name and username
   too long for the encoder's level-M capacity falls back to the key alone.
   The secret is RFC 6238: 6 digits, 30-second period, SHA-1, with one step
   of clock skew.
2. **Confirm a live code.** Nothing is stored until a current code proves the
   proposed secret, so a mistyped secret cannot lock the member out.
3. **Save the recovery codes.** On the first successful enrollment — the first
   authenticator app or the first passkey — the board shows ten single-use
   codes, grouped `xxxx-xxxx-xxxx-xxxx`; only hashes are stored. The codes
   stay on the Security page until the member confirms they are saved or signs
   out.

The Security page lists every enrolled credential and passkey with its label,
created time and last-used time, so an unrecognised device is visible. Adding
another authenticator app is the normal way to keep a backup device. Recovery
codes belong to the account, not the credential: a second authenticator does
not mint a new set.

## Signing in

After the password is accepted, an account with any credential goes to the
two-step verification screen instead of being signed in. The screen offers a
passkey when one is enrolled and passkeys are available, a code field for the
authenticator app, and a recovery-code field. Nothing else on the board sees a
half-signed-in visitor:
the pending state is held in the session for five minutes, discarded on any
other navigation, and the session is written only after the factor passes.
Signing out requires the factor again on the next sign-in.

Wrong codes, wrong recovery codes and unknown factors all return the same
message, so a stranger with the password learns nothing about which part
failed. Five failed proofs within fifteen minutes lock the challenge for
fifteen minutes; the counter is keyed per IP and account and is separate from
the password-login throttle. Enrollment confirmation has its own five-attempt
throttle.

Wrong authenticator-app codes are also counted per account, across all
addresses: after 20 in a 15-minute window, codes are refused for that account
until it lapses. Passkeys and recovery codes are not counted, so the owner can
still sign in while someone else is guessing.

### Passkey sign-in

When passkeys are available (secure Board URL, below) the login page also has a
**Sign in with a passkey** button. It asks the device for a passkey with no
username typed; the member is found from the user handle in the assertion. A
verified, user-verified assertion from a stored passkey signs the
member in completely, whatever `mfa_policy` says and for staff too: there is no
password, no second-factor prompt and no enrollment redirect, and the
ten-minute step-up window starts at sign-in. The remember-me checkbox beside
the button sets the same cookie as the password form. Any stored passkey the
device offers can sign in, including one registered before passkey sign-in
existed. The Security page shows **Can sign you in** when the browser reported
the passkey as discoverable or it has already signed the member in, and **Not
used to sign in yet** otherwise. Every failure (unknown or removed credential,
no user handle, wrong origin, stale or replayed challenge, counter regression, no
user verification) shows the same "Invalid login." message and counts against
the per-IP sign-in throttle. The password form, recovery codes and password
reset are unchanged, so losing a device never locks a member out.

## Recovery

- **Lost device, codes to hand:** enter a recovery code at the sign-in
  challenge. Codes work once, ignore case and separators, and count as a valid
  factor proof for step-up.
- **Lost device, no codes:** ask a super admin for an MFA reset (below).
- **A member who loses every factor** (no device, no recovery codes) has no
  self-service path, by design: the password-reset flow never touches MFA
  (ADR-0001), so a hijacked email inbox cannot strip the second factor. The
  support path is a super admin MFA reset — **AdminCP → Users → Reset MFA** —
  which clears every factor and signs the member out everywhere. The member
  then signs in with the password alone and enrolls a fresh authenticator
  app; the first enrollment mints a new recovery-code set, shown exactly
  once. Under the `everyone` policy the member cannot post again until that
  re-enrollment, so after a reset tell the member to enroll straight away.
  A member who still holds one recovery code needs no help at all: codes
  work at the sign-in challenge.
- **Password reset never clears MFA** (ADR-0001,
  `docs/adr/0001-password-reset-does-not-clear-mfa.md`). Resetting a password
  changes the password only; it does not remove, disable or bypass MFA, and the
  reset flow does not reveal whether the account has MFA. This stops a
  compromised email inbox from becoming full account takeover.
- **Regenerate recovery codes** from the Security page. It requires a recent
  factor proof, and every unused old code stops working immediately; used codes
  stay as audit rows and cannot sign in.
- **Sole super admin:** store your recovery codes somewhere off the board.
  Nobody can perform an MFA reset for you, and losing every factor plus the
  recovery codes has no unattended recovery path.

## Enforcement

AdminCP → **Security** (super admins) sets **Two-step verification**:

- `off` — **Optional for everyone**, the default. Upgrading a board cannot lock
  anyone out.
- `admins` — required for administrators.
- `staff` — required for all staff (moderators and administrators).
- `everyone` — required for every account, staff and members alike (ticket
  #81).

The policy is evaluated at sign-in and again on every gated surface. An
unenrolled account the policy names that signs in is sent to
`/settings/security` with a prompt rather than refused or logged out, and
sees a reminder banner on every page. Staff are kept off ModCP and AdminCP
routes until they enroll. Under `everyone` the member-facing gate is
posting: new topics, replies and private messages redirect to
`/settings/security` until the account enrolls — the same posting gate that
already required a verified address (ticket #60), so browsing, reading and
profile changes are untouched. No session is ever broken: a member signed in
before the policy was raised keeps browsing with the banner, and turning the
policy off restores normal access immediately with no data change. There is
no dated grace window — the prompt is the staff model, immediate and
stateless, so nothing tracks a per-board deadline. Enrollment is account-wide:
once a credential exists, every later sign-in for that account goes through
the challenge. With the policy off it is a no-op for everyone.

Entering AdminCP → Security, and saving it through `/admin/settings` with
`return=security`, requires a recent factor proof when the super admin has a
credential. A super admin with no credential has nothing to prove.

## Passkeys

Passkeys are optional and offered only when the board URL is secure: the
**Board URL** setting (AdminCP → Settings) must be `https://…`, or `http://`
with a localhost host (`localhost`, `127.0.0.1`, `[::1]`). On a plain-HTTP
board the Security page explains that passkeys need HTTPS or localhost, and
authenticator apps keep working — security is not all-or-nothing.

The relying party is the Board URL's host and the origin is its full
scheme://host[:port]; neither is taken from the request `Host`. Registration
is requested with `residentKey: required`, and a credential is stored as
discoverable when the browser reports it so, or at its first passkey sign-in; a
hardware key without
resident-key support cannot be registered as a passkey (use it with an
authenticator app). Registration, second-factor use and passkey sign-in
verify the single-use session challenge, client-data type and
origin, RP ID hash, user-present and user-verified flags, the ES256/RS256
signature against the stored public key, and that the signature counter has not
gone backwards. Attestation statements are accepted without evaluation
(`attestation: none`), for second-factor use and for passkey sign-in alike. That
is enough because the board trusts the credential the member registered while
signed in (behind a step-up once the account has a factor), not the make or
model of the authenticator. There is no authenticator allow-list. Adding or removing a passkey requires a
recent factor proof when the account already has one.

## Step-up (recent authentication)

Sensitive changes require a factor proved in the last ten minutes. If the
window has passed, the request is sent to `/settings/security/stepup` (the same
challenge, throttle and generic errors as sign-in) and the change is not
applied until it passes. Protected actions:

- adding a further credential or passkey (starting, viewing or confirming the
  pending enrollment), or removing one
- regenerating recovery codes
- changing password or email address
- performing an MFA reset
- entering AdminCP → Security and saving its policy
- changing a member's group or granting/revoking the super-admin tier
- uploading, enabling, disabling or uninstalling a plugin
- saving the board, spam, feature or theme settings, and resetting a theme
- testing or running an import
- running database updates or the content repair
- adding, removing, installing, updating or refreshing plugin catalogs

A member with no credential has nothing to prove, so their password-only flows
stay as they were, with one exception: enrolling a first authenticator or
passkey needs the password, proved in the same ten minutes (signing in with it
counts). Otherwise the confirm screen asks for it, including when an
enforcement policy sent the member to enrol.

## Super-admin MFA reset

AdminCP → **Users** → **Reset MFA** on the target account
(`POST /admin/user/<id>/mfa-reset`). It is super-admin only, refused against
the actor's own account (a hijacked super session must not strip its own second
factor), and requires a recent factor proof. It clears every credential (passkeys
included) and recovery code in one transaction and bumps the account's `mfa_epoch`, so every
session minted before the reset is signed out on its next request — a stolen
cookie cannot survive the reset and enroll its own factor. The account returns
to the unenrolled state, so any enforcement policy applies to it again
immediately. Every reset is written to the mod log as `mfa_reset`, naming the
actor and the target username, and appears on AdminCP → Mod log.

## Routes

All member routes require a signed-in account except the sign-in challenge
and the passkey sign-in pair.
State-changing requests carry the board CSRF token.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/settings/security` | credentials, passkeys, recovery-code regeneration |
| POST | `/settings/security/enroll` | start TOTP enrollment (step-up if a factor exists) |
| GET | `/settings/security/enroll` | show the pending QR code, secret and `otpauth://` link (step-up if a factor exists) |
| POST | `/settings/security/enroll/confirm` | confirm a live code and store the credential (step-up if a factor exists) |
| GET, POST | `/settings/security/stepup` | prove a factor for recent authentication |
| POST | `/settings/security/remove` | remove a credential or passkey |
| POST | `/settings/security/regenerate` | replace unused recovery codes |
| POST | `/settings/security/codes/dismiss` | hide new recovery codes once saved |
| GET, POST | `/settings/security/passkey/new` | register a passkey |
| GET, POST | `/login/mfa` | sign-in challenge after the password |
| GET | `/login/passkey` | fresh assertion challenge for the login page's passkey button (404 on an insecure Board URL) |
| POST | `/login/passkey` | verify the assertion and start the session (passkey sign-in) |
| GET | `/admin/security` | staff enforcement policy and app key (super admin) |
| POST | `/admin/security/app-key` | generate a missing app key (super admin) |
| POST | `/admin/settings` | save `mfa_policy` with `return=security` (super admin) |
| POST | `/admin/user/<id>/mfa-reset` | reset another account's MFA (super admin) |

## Checking a board

`scripts/mfatest.py` exercises enrollment, sign-in, recovery, step-up,
enforcement, reset, app-key provisioning and passkeys over HTTP against the
disposable test board and asserts the stored truth (encrypted secrets, hashed
recovery codes, the config file). `scripts/qrcodcheck.py` verifies the
enrollment QR encoder against committed golden matrices generated by an
independent implementation, so no camera is needed in the suite. Run them
through `python3 scripts/runtests.py mfatest qrcodcheck`, or
`sh scripts/gate.sh <ns> mfatest qrcodcheck`.
