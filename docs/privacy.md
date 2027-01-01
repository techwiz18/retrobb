# Privacy and data retention (for board operators)

What RetroBB keeps about members, and what it removes when a member is erased or exports their data. Operator-facing and factual; it is not legal advice. The decision record is [ADR 0008](adr/0008-erasure-keeps-contributions-anonymised.md).

## Erasure

Erasure removes a member's identity and personal data. Their contributions stay, attributed to the shared **Deleted user** account. A member can ask for it (password and MFA, then a 14-day **Pending erasure** with emailed links to cancel it or to erase at once) or an admin can do it at once (AdminCP, Users, Erase, after typing the username); only a super admin can erase staff, and a super admin or the last admin can never be erased.

**Removed**
- The user row: email, bio, avatar URL, password hash, username.
- The avatar file.
- Reactions the member gave and alerts they received.
- Read-tracking, drafts, password resets, login and two-step verification
  throttle rows, remember-me tokens.
- MFA credentials and recovery codes, and email verification records.
- A pending self-service request's emailed-link tokens (the request itself is the member's row).

**Kept, and why**
- Posts and topics, as written, so threads other members replied to stay readable. Quotes in other posts are untouched.
- Direct messages, in the other party's copy; a message is deleted once neither side holds it.
- Bans, warnings, reports and modlog entries, re-pointed to the Deleted user with the erased username scrubbed from their free text, so the moderation history stays intact.
- For an active ban only, a salted one-way fingerprint of the email (never the email), so erasing cannot be used to evade the ban.

The ban fingerprint is an HMAC of the lowercased email keyed from the board's `app_key`, so a board without one cannot erase a member who is under an active ban (the erasure is refused and nothing changes). It stops that address registering or being set on another account until the ban is lifted or expires; lifting it needs no special step. Plugins hear about an erasure through the `member_erased` action and purge their own data; core never reaches into plugin tables.

Per-post IP addresses are not stored. The username becomes free to register straight away.

### Pending erasure (self-service)

A member asks from account settings with their password (and second factor, if enrolled). Nothing is removed yet: the account records the request time, every session and remember-me token is revoked, posting and messaging stop, and one email goes out with two links: one cancels, the other ("Erase my account now") erases at once. Each link has its own token, stored only as a hash; neither can do the other's job. Opening either link changes nothing until the member confirms on the page. Both die when either is used, when the member cancels after signing in, and when the 14 days end. At most three emails are issued per member per hour, and wrong tokens are throttled per address. Signing in during the period shows only a cancel page, and cancelling restores the account exactly as it was. Erasing at once skips the rest of the 14 days and cannot be undone; it needs the emailed link, not just a sign-in, because the wait also protects a member whose account was broken into. Content stays visible under the member's name until erasure.

There is no scheduler and no cron job to set up. Once the 14 days have passed, an ordinary visit to the board, guests included, runs the erasure: page views check for overdue accounts at most once an hour for the whole board, after the page has been sent. On a board nobody visits, it waits for the next visit. It also runs on a sign-in attempt for that account, and when an admin loads AdminCP, Pending erasures (which lists who is pending and since when, and offers "Run now" to erase early). A database lock makes two simultaneous triggers erase once. A member the routine refuses (for example one who became the last admin during the period) stays pending, is tried again at the next check, and is reported in the server log each time.

## Data export

A member can download a JSON copy of the personal data the board holds about them from account settings ("Download my data"), after re-entering their password (and proving their second factor if they have one), once every 24 hours. It is delivered directly to them and never emailed, and `users.last_export_at` records when the last one was made.

**Included:** username, email, bio, avatar URL, join date and group; their topics and posts (with the BBCode source); direct messages they sent or received and still hold (naming only the other party's username); reactions they gave; alerts they received; message drafts; warnings and bans issued against them (the reason and dates, not who issued them); reports they filed.

**Left out:** the password hash and salt, MFA secrets and recovery codes, remember-me tokens and sessions, the mod log, reports filed about them, who issued a warning or ban, read-tracking, and other members' profile data. A member's own list of what is held is therefore the sections above; a new column that holds personal data about the member joins `DataExport::build()` (core/DataExport.php).

Plugins add their own section through the `member_export` filter (see the README). A plugin that throws is skipped and noted in the file under `skipped_plugins`; the rest of the export is unaffected.

## Plugin catalogs

No plugin catalog is configured by default. Catalogs you add under AdminCP, Plugins are contacted only when a super administrator opens or refreshes that page, never in the background. The request is a plain GET for the catalog file, and installing or updating from a catalog is a plain GET for that entry's zip; the board sends no member data, only a generic `RetroBB` user agent. A zip a super administrator uploads is unpacked on the server and goes nowhere else. Installs, updates and catalog changes are written to the mod log with the catalog URL, not any member data.

## Email

Self-service erasure emails links to cancel or to erase at once, so it needs a Board URL (Settings) to build them; without one it is unavailable and an admin erases the account on request. The board sends mail through PHP's `mail()` and cannot tell whether the host actually delivers it, so it does not check that: if mail is broken on your host the request still starts, the member is told the email could not be sent, and signing in within 14 days still lets them cancel. Erasing at once then needs an admin.
