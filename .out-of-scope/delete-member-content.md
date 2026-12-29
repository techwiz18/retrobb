# Delete a member's content on erasure

This board does not delete a member's posts and topics when the member is erased.
Erasure removes identity and personal data and keeps contributions, anonymised
under the shared **Deleted user** account, as recorded in
[ADR 0008](../docs/adr/0008-erasure-keeps-contributions-anonymised.md).

## Why this is out of scope

ADR 0008 explicitly rejects deleting a member's posts and topics: it guts
threads other members replied to and quoted, and the board loses its history
for one person's departure. That holds for an opt-in "also delete their content"
mode too — the content other members replied to is not only the erased member's.

The decision is about the board's history, not a missing feature. Revisiting it
starts by amending or replacing ADR 0008.

## Prior requests

- #237: "Admin: option to fully delete a member and their content (not just erase)"
