# RetroBB

A self-hosted forum board. This glossary fixes the vocabulary for its
authentication, forum permissions, proxy trust and plugin concepts so specs,
code, tests and UI copy name the same concept the same way.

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
_Avoid_: Key, seed

**QR code**:
The scannable square on the enrollment page that carries the `otpauth://`
provisioning link into the authenticator app.
_Avoid_: Scan code, barcode

**Provisioning link**:
The `otpauth://` URI that hands an authenticator app the TOTP secret, issuer
and account label in one string.
_Avoid_: otpauth URL, setup link

**Passkey**:
A credential held by a device's platform authenticator, proven without typing
a code.
_Avoid_: WebAuthn key, security key

**Passkey sign-in**:
Signing in from the login page with a passkey alone, no username, password or
second-factor prompt. Only a passkey the device can find by itself (a
discoverable one) can do it.
_Avoid_: Passwordless login, passkey login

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

## Forums and permissions

**Guest**:
A signed-out **Viewer**.
_Avoid_: Anonymous, unregistered user

**Viewer**:
The user a request acts as: the signed-in member, or a **Guest** when signed out.
_Avoid_: Current user, actor

**Forum permission**:
One group's allow, block or inherit setting for one action on one forum; an
unset setting inherits up the forum tree.
_Avoid_: ACL, forum rule

**Staff-only posting**:
Blocking Members from starting topics in a forum while Mods and Admins still
can, as for announcements. It does not hide the forum or close replies.
_Avoid_: Staff forum, staff-only forum, read-only forum

**Forum visibility**:
Whether the viewer may view a forum. A forum the viewer may not view is hidden
from every listing and every URL.
_Avoid_: Read access, forum access

**Hidden forum**:
A forum the current viewer may not view.
_Avoid_: Private forum, restricted forum, staff forum

**Visible topic**:
A topic in a forum the viewer may view.
_Avoid_: Readable topic, allowed topic

## Hosts and proxies

**Board URL**:
The configured public address of the board. Its host is the canonical host.
_Avoid_: Site URL, base URL

**Base path**:
The leading URL path under which the board is served when it is not at a
domain root, such as `/forum`; empty for a root installation. A board uploaded
into a site subfolder has that subfolder as its base path.
_Avoid_: Subpath prefix, subfolder, mount point

**Canonical host**:
The hostname in the Board URL. Every other hostname is foreign.
_Avoid_: Public host, domain

**Canonical-host redirect**:
The 301 that sends a foreign-host request to the Board URL.
_Avoid_: Host redirect, domain redirect

**Trusted proxy**:
A reverse proxy allowed to assert the Board URL's host for a request it
forwarded.
_Avoid_: Proxy allowlist, reverse proxy (alone)

**Proxy credential**:
A high-entropy secret a trusted proxy presents to prove it forwarded the
request.
_Avoid_: Shared secret, API key

**Proxy trust**:
The decision that a request genuinely came from a trusted proxy, made before
accepting a forwarded host or protocol. Legacy proxy header mode may accept
a canonical forwarded host without a trusted address or credential when
neither is configured. The forwarded protocol still requires a trusted proxy.
_Avoid_: Proxy check, proxy detection, header trust

**Forwarded host header**:
The header carrying the public hostname from the trusted proxy to the origin.
_Avoid_: Proxy header, host override

**Legacy proxy header mode**:
The temporary, explicit mode that accepts a canonical forwarded host without
an address or credential.
_Avoid_: Compatibility mode, unsafe mode

## Plugins

**Plugin identity**:
The value that names a plugin, equal to its directory name.
_Avoid_: Plugin name, plugin slug

**Manifest ID**:
The `id` field that declares a plugin identity in its manifest.
_Avoid_: Plugin key, plugin GUID

**Legacy manifest**:
A plugin manifest written before manifest IDs, identified by its directory
name until it is updated.
_Avoid_: Old plugin, beta plugin

**Catalog**:
An operator-pinned HTTPS URL of a JSON list of installable plugins. None is
configured by default, and it is contacted only when a super administrator
opens or refreshes the plugins page.
_Avoid_: Plugin store, repository, marketplace

**Catalog entry**:
One plugin a catalog offers: its plugin identity, name, version, description,
author, zip URL and zip SHA-256. All seven fields are required.
_Avoid_: Listing, package

**Staged plugin**:
A plugin directory that is on disk but is not enabled, so it is listed and
validated but never loaded. Zip upload and catalog install both leave a plugin
staged.
_Avoid_: Pending plugin, inactive plugin

## Startup

**Entry point**:
The first PHP file a run executes: the front controller for web requests,
the installer wizard for setup, or a CLI script for maintenance.
_Avoid_: Boot file, index

**Mode**:
The kind of run an entry point declares to the startup module: web,
installer or CLI, deciding which hardening and fallback apply.
_Avoid_: Context, environment

**Fallback page**:
The last-resort page an entry point renders when its own rendering cannot be
trusted: the themed 500 view for the web, the `file:line` page for the
installer, the uncaught-exception trace for the CLI.
_Avoid_: Error template, 500 page (alone)
## Lists and pages

**Page**:
One numbered slice of a listing, such as the second page of a forum's topics.
_Avoid_: Slice, offset, chunk, screen

**Page count**:
The number of pages a listing has, never less than one.
_Avoid_: Total pages, pages

**Pager**:
The control on a listing that links its pages.
_Avoid_: Pagination bar, page numbers

**Out-of-range page**:
A requested page number greater than the page count.
_Avoid_: Invalid page, overflow page

## Upgrades

**Schema level**:
How far the database's structure has been brought forward by migrations.
_Avoid_: DB version, migration level

**Behind**:
The state where the application files expect a newer schema level than the
database has.
_Avoid_: Out of date, unmigrated

**Database updates**:
Bringing the database forward to the schema level the files expect, whether
run from AdminCP, the command line or the deploy.
_Avoid_: Migration run, upgrade step

**Update closure**:
The closure that applies to non-staff visitors while the core schema is
behind. It is separate from the owner-chosen board closed setting; if both
apply, the update closure's notice wins.
_Avoid_: Maintenance mode

## Account erasure and data export

**Erasure**:
Removing a member's identity and personal data while their contributions stay,
attributed to the **Deleted user**. Started by the member or an admin.
_Avoid_: Account deletion, hard delete, GDPR delete

**Pending erasure**:
The 14-day period after a member asks to erase their own account, during which
they can only sign in to cancel. It ends early if they cancel or confirm the
emailed erase-now link. Admin-started erasure skips it.
_Avoid_: Grace period, soft delete, deactivation

**Deleted user**:
The single shared **placeholder identity** that content is attributed to after
**Erasure**.
_Avoid_: Ghost user, anonymous

**Data export**:
A member's own copy of the personal data the board holds about them, excluding
secrets, delivered directly to them.
_Avoid_: Backup, data dump

**Ban fingerprint**:
A one-way hash of an erased member's email kept with an active ban so erasure
cannot evade it.
_Avoid_: Email hash

## Placeholder identities

**Placeholder identity**:
A board-owned stand-in that no member may claim or sign in as, such as the
**Deleted user** and the **Import placeholder**.
_Avoid_: System account, sentinel, ghost account

**Import placeholder**:
The **placeholder identity** that imported content with no matching author is
attributed to. It is displayed as `Guest` but is not a signed-out **Guest**.
_Avoid_: Guest placeholder, guest account
