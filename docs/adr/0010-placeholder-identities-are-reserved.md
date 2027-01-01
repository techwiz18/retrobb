# Placeholder identities are reserved and never member-claimable

Status: accepted

The board owns two stand-in accounts: the **Deleted user** that erased members'
content is attributed to, and the **Import placeholder** that imported content
with no matching author is attributed to. No member may claim either identity:
registration and email change refuse both the canonical and any in-use
placeholder name or email, and no password can sign in as either. The
**Deleted user**'s name is part of its visible identity, so a member already
holding it is renamed; its email is generated as a non-deliverable address
rather than a fixed one, so the Database update never rewrites a member's email
to make room. The importer records its placeholder's user id internally and
never adopts an existing `Guest` account: an importer-created placeholder and a
member who claimed the name are indistinguishable.

**Considered options**:
- Renaming an email squatter like the username squatter: consistent with the
  existing rename, but it rewrites a real member's row for an address that is
  not deliverable. A generated sentinel email avoids touching that row.
- Adopting an existing `Guest` by exact name and email: preserves attribution
  on boards that already imported, but a member could have held both values
  and kept receiving imported guest content.
- A dedicated user group for the import placeholder: would make it findable
  and hidden from listings, but every listing, login and permission query
  would need to learn the new group; an internal setting keeps the change
  local.
- Reserving only the fixed `deleted-user@retrobb.invalid` and
  `guest@example.invalid` values: a future placeholder's generated name or an
  existing sentinel email would still be claimable; the rule checks both the
  canonical values and the actual placeholder rows.

**Consequences**: registration (and the installer, which uses
`User::create()`), profile email change and the importer's own user creation
share one reservation rule. The **Import placeholder** remains a visible member
for now, unlike the **Deleted user**, which is excluded from every listing by
its group. On a board that already imported, an existing `Guest` account stays
untouched and new guest-authored content goes to a newly created placeholder,
so imported content can be split across both. Members can no longer register
or change to `Guest` or `guest@example.invalid`, even before an import runs.
