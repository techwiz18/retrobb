# Erasure keeps contributions, anonymised, under one locked Deleted user

Status: accepted

Erasing a member removes their identity and personal data but keeps what they wrote. Posts and topics stay as written and are re-attributed to a single shared **Deleted user** account. Quotes of the member in other posts are left alone. In a direct message the other party keeps their copy; a message is deleted once neither side holds it, and the erased member's drafts are deleted. Bans, warnings, reports and modlog entries are kept and re-pointed to the **Deleted user**, with the erased username scrubbed from their free-text fields. An active ban keeps a salted one-way **Ban fingerprint** of the email (never the email) so erasure cannot be used to evade it. The username is freed at once; a member already named "Deleted user" is renamed with a random number when the Database update creates the account.

The **Deleted user** is a real, locked `users` row (group `deleted`, an unusable password, never listed, searched, mentioned, banned, edited or promoted), found through `DeletedUser::id()` and never by a hard-coded id.

**Considered options**:
- Deleting the member's posts and topics: guts threads other members replied to and quoted, and the board loses its history for one person's departure.
- A null `user_id` on content: every list, topic and profile query joins `users` by id with an inner join, so each would need rewriting and would silently drop the rows it missed. A sentinel row keeps the joins working unchanged.
- Per-erasure random names ("Deleted user 4821"): every erasure would mint an account that leaks how many members left and makes a member list of ghosts. One shared stand-in carries no such signal.
- Deleting the other party's copy of a DM: it destroys a conversation that belongs to someone who did not ask for it.
- Dropping moderation records: bans and warnings would lapse and the audit trail would have holes. Keeping them re-pointed preserves both without the person.
- Keeping the plain email on a ban: it is personal data the erasure exists to remove. A salted hash can still match a returning address and reveals nothing otherwise.

**Consequences**: content tables keep pointing at a user row, so no query changes shape. Everything that enumerates `users` (member list, AdminCP Users, board stats, mention lookup, MFA overview, login lookup) must skip the group `deleted`; a new listing adds that filter. Registration refuses the reserved name in any letter case. The Database update creates the account last, after any demo seed, so a fresh board's owner keeps the first ids, and the installer ignores it when deciding whether a board already holds content.
