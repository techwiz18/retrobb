# Privacy and data retention (for board operators)

What RetroBB keeps about members, and what it removes when a member is erased or exports their data. Operator-facing and factual; it is not legal advice. The decision record is [ADR 0008](adr/0008-erasure-keeps-contributions-anonymised.md).

## Erasure

Erasure removes a member's identity and personal data. Their contributions stay, attributed to the shared **Deleted user** account. A member can ask for it (password and MFA, then a 14-day **Pending erasure** with an email cancel link) or an admin can do it at once; only a super admin can erase staff, and a super admin or the last admin can never be erased.

**Removed**
- The user row: email, bio, avatar URL, password hash, username.
- The avatar file.
- Reactions the member gave and alerts they received.
- Read-tracking, drafts, password resets, login-throttle rows, remember-me tokens.
- MFA credentials and recovery codes, and email verification records.
- A pending self-service request's cancel tokens (the request itself is the member's row).

**Kept, and why**
- Posts and topics, as written, so threads other members replied to stay readable. Quotes in other posts are untouched.
- Direct messages, in the other party's copy; a message is deleted once neither side holds it.
- Bans, warnings, reports and modlog entries, re-pointed to the Deleted user with the erased username scrubbed from their free text, so the moderation history stays intact.
- For an active ban only, a salted one-way fingerprint of the email (never the email), so erasing cannot be used to evade the ban.

The ban fingerprint is an HMAC of the lowercased email keyed from the board's `app_key`, so a board without one cannot erase a member who is under an active ban (the erasure is refused and nothing changes). It stops that address registering or being set on another account until the ban is lifted or expires; lifting it needs no special step. Plugins hear about an erasure through the `member_erased` action and purge their own data; core never reaches into plugin tables.

Per-post IP addresses are not stored. The username becomes free to register straight away.

### Pending erasure (self-service)

A member asks from account settings with their password (and second factor, if enrolled). Nothing is removed yet: the account records the request time, every session and remember-me token is revoked, posting and messaging stop, and a single-use cancel link is emailed. The link is stored only as a hash, works once, stops working when the 14 days end, and at most three are issued per member per hour; wrong tokens are throttled per address. Signing in during the period shows only a cancel page, and cancelling restores the account exactly as it was. Content stays visible under the member's name until erasure.

There is no scheduler. After 14 days the erasure runs on the first sign-in attempt for that account, or when an admin loads AdminCP, Pending erasures (which lists who is pending and since when, and offers "Run now" to erase early). A database lock makes two simultaneous triggers erase once. A member the routine refuses (for example one who became the last admin during the period) stays pending and is reported in the server log.

## Data export

A member can download a JSON copy of the personal data the board holds about them, after re-entering their password, once per 24 hours. It is delivered directly to them and never emailed. It leaves out secrets (password hash, MFA secrets, tokens). Plugins can add their own sections.

## Email

Self-service erasure sends a confirmation and a cancel link, so it needs the board's email to be configured. Without email, an admin erases the account on request.
