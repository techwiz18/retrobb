# Architecture Decision Records

One line per ADR, newest last.

- [0001](0001-password-reset-does-not-clear-mfa.md) — a password reset changes the password only; it never clears MFA.
- [0002](0002-proxy-credential-trust.md) — a reverse proxy proves itself with a credential or allowlist, never a bare header.
- [0003](0003-forum-visibility-applies-to-every-viewer.md) — forum visibility is decided per viewer; staff get no bypass and hidden content 404s.
- [0004](0004-one-page-address-for-every-list.md) — every list pages through `?page=`, and a page past the end redirects to the last page.
- [0005](0005-explicit-startup-graph.md) — one explicit startup graph, and web code never includes a CLI script.
- [0006](0006-versioning.md) — versions are `0.MINOR.0-beta.N` until 1.0, then plain `MAJOR.MINOR.PATCH`; `RETROBB_VERSION` is the single source of truth; only a MINOR or MAJOR may raise the minimum PHP version.
- [0007](0007-web-app-never-migrates.md) — the web app never runs Database updates; a behind core schema closes the board to non-staff and banners staff.
- [0008](0008-erasure-keeps-contributions-anonymised.md) — erasure keeps contributions, re-attributed to one locked Deleted user; DMs, moderation records and an email-fingerprinted ban survive.
- [0009](0009-passkey-sign-in-is-a-complete-login.md) — a user-verified discoverable passkey is a complete login for every account, staff included; the password and recovery routes stay.
- [0010](0010-placeholder-identities-are-reserved.md) — the board's stand-in accounts (Deleted user, Import placeholder) can never be claimed or signed in as; their names and emails are reserved and a fix-up never rewrites a member's email.
