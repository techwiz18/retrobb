# A discoverable passkey is a complete login

Status: accepted, amended 2026-12-23 (see Amendment)

The login page offers **Passkey sign-in**. A user-verified assertion from a stored discoverable passkey signs the member in with no username, password or second-factor prompt. It is a complete login for every account and satisfies every `mfa_policy` value (`off`, `admins`, `staff`, `everyone`), staff included, so an account whose only factor is a passkey is not sent to enrollment. This reverses the earlier position that passkeys are a second factor only.

The member is found from the assertion: the options carry an empty allow-list, the authenticator returns a user handle, and the credential id must match a stored, discoverable credential of that member. A new flag on the credential table records "discoverable". Registration moves from `residentKey: preferred` to `required`, and the flag is stored true only when the browser reports the credential as discoverable. Existing rows default to not discoverable: they keep working as a second factor, cannot sign in, and the Security page labels them. A hardware key without resident-key support can no longer be registered as a passkey; the registration page says so and points to an authenticator app.

Assertion verification is unchanged: single-use session challenge, client-data type and origin, RP ID hash, user-present and user-verified flags, ES256/RS256 signature, non-regressing counter. `userVerification` stays `required` and attestation stays `none`. That is sound for sign-in as it was for a second factor: the board trusts the credential the member registered while signed in, not the authenticator's make, and there is no allow-list to maintain.

Failed passkey sign-ins count against their own per-IP bucket (`ip|passkey-signin`, 10 failures per 15 minutes), separate from the password throttle, so passkey noise cannot lock out password sign-in or the reverse; they return the same generic error as a password failure. The refusal reason is written to the server error log only, never to the page. Unknown, removed, non-discoverable, wrong-origin, stale-challenge, replayed and counter-regressed assertions are indistinguishable. The password sign-in and passkey sign-in share one session-start path (erasure hold, login, factor-proof stamp, remember-me, policy check). A passkey sign-in stamps the recent-factor-proof time, so step-up keeps its "any factor within ten minutes" rule. The remember-me checkbox sits beside the button and sets the same cookie lifetime. The button appears only when passkeys are available (a secure Board URL).

Unchanged: password plus a second factor, recovery codes, password reset (ADR 0001: a reset leaves MFA intact, so passkeys survive it), and every account keeping a password. The AdminCP MFA reset clears passkeys with the other credentials.

**Considered options**:
- A passkey as a second factor only (the status quo): members who register a passkey still type a username and password first, which is not what "passkey" promises.
- Username-first passkey flow: needs an account lookup before authentication, which leaks which usernames exist or needs decoys; discoverable credentials avoid it.
- Treating a passkey sign-in as weaker than password plus factor for staff, so staff still need a second factor: a user-verified passkey is already two things (possession and a PIN or biometric), and the carve-out would push staff to enrol a factor they do not need.
- Accepting non-discoverable credentials by asking for a username: that is the username-first flow again, and would leave the allow-list path to guess accounts with.
- Passkey-only accounts that disable the password: out of scope (#249); losing a device must never lock anyone out while recovery relies on the password plus a recovery code.

**Consequences**: a stolen unlocked device with a discoverable passkey can sign in without knowing the password, so the passkey's own user verification is the whole defence; the sign-in throttle and the generic error limit guessing, and the MFA reset signs every session out and removes the passkeys. Members with a pre-existing passkey must register it again to sign in with it. A new route pair (`GET`/`POST /login/passkey`) sits in `docs/security/route-matrix.md` with an `authzcheck` probe. Step-up cannot yet require a different factor than the one used to sign in.

## Amendment 2026-12-23: the stored flag is a label, not a gate

Sign-in no longer requires the stored discoverable flag. The flag came only from `credProps.rk` at registration, which passkeys older than the flag never had and which a browser or password manager may leave out. The device's picker still offered those passkeys, so members picked one and got "Invalid login."

The gate added nothing: sign-in sends an empty allow-list, so an answer that carries the member's user handle and passes every assertion check already shows that the credential is discoverable. Such a sign-in now sets the flag. An assertion with no user handle is still refused, and every other check is unchanged. This replaces the statements above that existing rows cannot sign in and must be registered again. The security effect is that a passkey registered as a second factor is also a complete login wherever the device offers it.
