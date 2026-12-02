# Architecture Decision Records

One line per ADR, newest last.

- [0001](0001-password-reset-does-not-clear-mfa.md) — a password reset changes the password only; it never clears MFA.
- [0002](0002-proxy-credential-trust.md) — a reverse proxy proves itself with a credential or allowlist, never a bare header.
- [0003](0003-explicit-startup-graph.md) — one explicit startup graph, and web code never includes a CLI script.
