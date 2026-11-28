# RetroBB

A self-hosted forum board. This glossary fixes the vocabulary for its
multi-factor authentication, so specs, code, tests and UI copy name the same
concept the same way.

## Multi-factor authentication

**MFA**:
Signing in with a password plus at least one enrolled second factor.
_Avoid_: 2FA (user-facing copy only), two-factor, 2-step

**Credential**:
One enrolled second factor on an account, carrying a label and a last-used
time.
_Avoid_: Factor device, token

**Factor type**:
The kind of a credential: authenticator app or passkey.
_Avoid_: Method, provider

**TOTP secret**:
The shared secret behind an authenticator-app credential, from which its codes
are derived.
_Avoid_: Key, seed, QR code

**Passkey**:
A credential held by a device's platform authenticator, proven without typing
a code.
_Avoid_: WebAuthn key, security key

**Recovery code**:
A single-use code that proves the second factor when no credential is
available.
_Avoid_: Backup code, rescue code

**MFA reset**:
A super admin clearing every credential and recovery code on another account,
returning it to the unenrolled state.
_Avoid_: Recovery, unlock, bypass

**Recent authentication**:
Having proven a factor within the last ten minutes, which sensitive account
changes require.
_Avoid_: Fresh login, session age

**Step-up**:
Proving the second factor again inside a signed-in session to gain recent
authentication.
_Avoid_: Re-auth, re-login

## Roles and access

**Staff**:
A member with moderator or administrator powers.
_Avoid_: Team, crew

**Super admin**:
An administrator holding the super tier, which grants board-wide powers such as
settings, plugins and MFA resets.
_Avoid_: Root, owner
