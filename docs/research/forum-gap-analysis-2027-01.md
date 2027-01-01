# RetroBB 1.0.3 gap analysis (2027-01-01)

> Snapshot from before triage. The GitHub milestones are the current plan: the
> 1.0.4 items below are #343, #347 to #350, plus #355 and #357 found afterwards;
> the 1.1 core is #351 to #354 with #72, and #356 raises the PHP minimum.

## Method

- A disposable local board at `origin/main` (1.0.3), filled with multi-page threads,
  rich BBCode, a PM and a report, driven with Playwright as guest, member and admin
  at 1280px and 390px. No horizontal overflow on any page visited.
- Gaps checked against routes, schema, settings and source, not only screenshots.
- Competitor facts: [classic](research-classic.md) (phpBB 3.3.20, MyBB 1.8.41,
  SMF 2.1.8) and [modern](research-modern.md) (Discourse, Flarum, NodeBB, XenForo,
  Invision, Answer). Invision is thinly covered and `?` there means unverified.
- Not exercised: installer, importers, MFA/passkey flows, real mail delivery,
  plugin upload, Midnight/Silver skins.

Versioning rule ([ADR 0006](../adr/0006-versioning.md)): PATCH is fixes only;
MINOR adds features and additive migrations; MAJOR is for breaking changes.

## Where RetroBB already holds up

Quote and quick reply, edit marks and windows, unread markers, search, PMs with
drafts, sub-forums, per-forum permissions, pin/lock/move/merge/split, soft delete,
reports, warnings, mod log, flood control, CAPTCHA, email verification, offline
mode, plugins, mobile layout. Two-step verification with passkeys, self-service
erasure and data export are ahead of the three classic boards.

## 1.0.4: fixes only, no migrations

| # | Item | Evidence | Size |
|---|---|---|---|
| 1 | **Quote button mangles rich posts.** It copies rendered text, so an inner quote ("admin wrote:"), code, lists and formatting become the quoted member's own plain words. Fix: quote the BBCode source through the existing `BBCode::stripQuotes`, as PM replies do. | Reproduced; `public/assets/forum.js` quote handler | S |
| 2 | **Unsent reply, new topic or edit is lost** on reload or navigation. Only PM forms carry `data-compose-guard`. The guard must also watch `title`. | Reproduced on reply | S |
| 3 | Super-admin POSTs without MFA step-up (#343, already labelled bug; now in v1.1). | Issue tracker | S-M |
| 4 | "1 posts" / "1 topics" on the index and lists. | Reproduced on index | S |
| 5 | Reply textarea and the avatar file/URL inputs have no accessible label. | DOM check | S |

Also eligible, not examined here: audit findings R-5 to R-12, which the README
lists as open.

Decide: guests see no reaction counts (`views/topic/show.php` hides the whole
bar when signed out). Intentional or not?

## 1.1: members come back, public boards stay clean

Nothing below exists today unless noted.

| Item | Why | Size |
|---|---|---|
| Topic and forum subscriptions, with optional email | Core in phpBB, MyBB and SMF. The only mail sent today is account mail. Needs a MySQL queue drained on page hits, like the erasure sweep. Includes #72. | L |
| Mark all read, jump to first unread, "new posts" page | Core in all three. The read data is already stored. | M |
| Post preview | Core in all three. | S |
| Signatures | Core in all three; already promised in the README. | M |
| Registration controls: off switch, admin approval, board rules acceptance | No setting closes registration; `board_closed` closes the whole board to non-staff. | M |
| First-post approval queue; email and IP bans | Core in all three. IP storage needs a `docs/privacy.md` decision. | L |
| Atom feeds | Core in all three. | S |
| Toolbar buttons for `[u]`, `[s]`, `[list]`, `[img]` | The renderer already supports them. | S |
| Reply and new-topic drafts | Core in all three. | M |
| Search and sort on member list and AdminCP Users; search filters | Lists are paged only. | M |

The v1.1 milestone already holds #343, #287, #286, #263, #249, #206, #204, #161
and #158. Adding all of the above makes a very large release; subscriptions,
unread tools, preview and registration controls are the core I would keep.

## 1.2 and later: classic-board completeness

- Attachments and image upload (L), polls (L). Importers skip both today.
- Per-forum moderators, custom groups, post-count ranks, custom profile fields.
- Who's online (#282), collapsible categories (#279), redirect forums (#278),
  sub-forum design (#284).
- Ignore list, word censor, smilies management, custom BBCode, multi-quote,
  topic prefixes, print view.
- Mass email, database backup from AdminCP, pruning, recount tools.
- Translations (#70), read API (#69).

**2.0 only if needed:** replacing the fixed guest/member/mod/admin groups with a
custom group model may break plugins or schema compatibility. Decide the design
before starting per-forum moderators, so it is built once.

## Deliberately skip (or leave to plugins)

Live chat, federation, web push/PWA, social login, calendar, birthdays, accepted
answers, badges. They add hosting demands or drift from the early-2000s board.
