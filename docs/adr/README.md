# Architecture Decision Records

One line per ADR, newest last.

- [0001](0001-password-reset-does-not-clear-mfa.md) — a password reset changes the password only; it never clears MFA.
- [0002](0002-proxy-credential-trust.md) — a reverse proxy proves itself with a credential or allowlist, never a bare header.
- [0003](0003-forum-visibility-applies-to-every-viewer.md) — forum visibility is decided per viewer; staff get no bypass and hidden content 404s.
- [0005](0005-explicit-startup-graph.md) — one explicit startup graph, and web code never includes a CLI script.
