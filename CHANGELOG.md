# Changelog — RetroBB by techwiz.dad. Format follows keep-a-changelog loosely.

## [Unreleased]

## [1.0.0] - 2026-12-27
### Added
- A **Staff-only posting** button on the forum permissions page sets it up in
  one click, without changing who can view or reply.
- The forum permissions page and the README now explain how to make posting in a
  forum staff-only, and how that differs from hiding the forum.
- The Staff-only posting button warns when Mod or Admin still cannot start
  topics because the forum already blocks them, and says how to fix it.
- Sign in with a passkey: the login page has a "Sign in with a passkey" button (shown only when passkeys are available, the same rule as the Security page). A user-verified, discoverable passkey signs the member in with no username, password or second-factor prompt, under every two-step policy including staff. Failed attempts count against the sign-in throttle and give the generic "Invalid login." message; the password form, recovery codes and password reset are unchanged. Remember me applies to passkey sign-in. New routes `GET`/`POST /login/passkey`.
- New passkeys are registered as discoverable (resident-key) credentials, the groundwork for signing in with a passkey (#250). The Security page shows which passkeys can sign you in. A hardware key without resident-key support can no longer be registered as a passkey (use it with an authenticator app instead). Migration `034_passkey_discoverable.sql` adds the flag; run `bin/migrate.php`.
- Self-service erasure: the email now carries a second link, "Erase my account now", for members who do not want to wait 14 days. It opens a confirmation page; nothing is erased until they confirm there. Both links stop working once the erasure is cancelled or has run. Requests made before the update have no such link. Migration `035_erase_now_token.sql` adds the token; run `bin/migrate.php`.
- Plugin-author docs for catalogs (#217, spec #68): new `docs/plugin-catalogs.md` covers the zip layout, catalog format (format version 1) and how to compute the SHA-256, with every limit quoted from the code. `doccheck` now fails if that page drifts from the limits in `core/PluginCatalog.php` / `core/PluginInstaller.php` or if the route matrix lacks a row for an `/admin/plugins/*` route. The 1.0 audit's residual risk describes the install trust boundary (HTTPS plus digest guards transit, not a malicious catalog operator), `docs/privacy.md` states catalogs are contacted only on a super administrator's action with no member data, and the glossary defines catalog, catalog entry and staged plugin.
- Plugin catalogs (#214, spec #68): a super administrator can add operator-pinned HTTPS catalog URLs under AdminCP, Plugins and browse what they offer, each entry marked installed, available or update available (using the board's version comparison). No catalog is set by default and nothing is fetched in the background: catalogs are contacted only when the page is opened or refreshed (results are cached for five minutes; "Refresh catalogs" bypasses that). Fetches are time-, size- and entry-limited and redirects must stay on HTTPS; an unreachable or malformed catalog shows an error on that catalog only, and a host without outbound HTTP gets an explanation. Adding and removing a catalog is mod-logged. New setting `plugin_catalogs`, routes `POST /admin/plugins/catalog`, `/remove` and `/refresh`. Install and update from a catalog come in later tickets.
- Install from a catalog (#215, spec #68): each available catalog entry has an Install button. AdminCP downloads the zip over HTTPS (time- and size-limited, redirects stay on HTTPS), refuses it unless its SHA-256 equals the catalog entry's, then stages it exactly like a zip upload. The plugin arrives **disabled**. A digest mismatch, a zip whose folder differs from the entry `id`, or an existing folder is refused with a reason and leaves nothing on disk; the mod log records the install with its source catalog and every refusal. New route `POST /admin/plugins/catalog/install` (route-matrix 71e); `PluginCatalog::downloadVerified()` is the reusable download-and-verify step for updates.
- Update from a catalog (#216, spec #68): an installed plugin whose catalog entry has a greater version gets an Update button. The zip is downloaded, digest-checked, staged and validated first, then swapped in by renaming the old folder aside, moving the new one in and deleting the old only after success; on any failure (download, digest, extraction, validation, swap) the old version is restored and keeps loading. Enabled or disabled state, settings and migration records are untouched, and nothing is enabled, loaded or migrated in the request: new migrations are applied by the core migrator as after a manual copy. Mod log records old and new version and every refusal. New route `POST /admin/plugins/catalog/update` (route-matrix 71f).
- The board's default tagline is now "the old-school forum, reborn", matching the README and project website. New installs get it; existing boards keep their stored tagline (#234).
- Project website: the skin switcher is now the board's strip ("Skin: Classic Midnight Silver · Theme: Light Dark Auto", current choice bold, the rest link-styled buttons with 44px targets at 760px) instead of two dropdowns, reusing the board's `.skinswitch` rules; still `localStorage` only, JS off stays Classic Auto (#233, spec #218).
- Project website: board-style home page (category bands, stats strip, every section linked, channel label from `{{channel}}`), unique nav orders, a 760px mobile pass for all skins, and `sitecheck` rules that fail on duplicate nav orders and on pages not reachable from the home page. `scripts/sitemobile.py` is an optional headless-browser overflow check (skips without Playwright) (#230, spec #218).
- Project website: Midnight and Silver skins with a Light/Dark/Auto switcher, remembered in `localStorage` only (no cookies); JS off falls back to Classic Auto. `sitecheck` now fails on cookie access, non-`localStorage` storage, inline scripts, or a page that is not Classic + Auto in markup (#225, spec #218).
- MyBB 1.8 importer (spec #71): AdminCP → Import accepts a MyBB board (default prefix `mybb_`) alongside phpBB and SMF, bringing over users (MyBB passwords keep working and are upgraded on first login), categories, forums with nesting, topics and posts, with the same re-run guard. Like the other sources it skips polls, attachments, PMs, bans, avatars and permissions; the wizard and its completion page now say so, and the README importer notes and FAQ no longer say MyBB is unsupported (#211).
- Update closure: while the core schema is behind the application files, non-staff get a 503 with a fixed "being updated" notice (it wins over a custom board-closed message); staff, `/login` and `/logout` stay open, and the closure lifts once Database updates finish. New `Migrator::coreBehind()` is the cheap core-only check (#174, ADR 0007).
- The admin "database is behind" banner now also reports pending migrations of valid plugins, enabled or not; plugin-only pending never closes the board (#175).
- Account erasure foundation (#186, spec #184, ADR 0008): the Database update creates one locked **Deleted user** account for erased members' content to point at; it never appears in the member list, AdminCP Users, board stats, mentions or the MFA overview, and cannot be signed in to, banned, warned or promoted. Registration refuses the name "Deleted user" in any letter case. If a real member already holds that name (any case) when you run Database updates, they are renamed with a random number appended (for example "deleted USER 4821") so the account can be created. New `docs/privacy.md` states what erasure removes and keeps.
- Core erasure routine (#187, spec #184, ADR 0008): `Erasure::run($userId, $actorId)` re-attributes a member's posts, topics, last-poster slots, moderation records and sent alerts to the Deleted user, removes their personal data in one transaction and rolls everything back on a failure. It refuses the Deleted user, a super admin and the last admin. A direct message stays for the other party and is deleted once neither side holds it; the erased username is scrubbed from the free text of the modlog, reports, warnings, bans and alerts. An active ban keeps a salted fingerprint of the email (never the email) in the new `bans.email_fingerprint` column (migration 029), and registration and email change refuse that address until the ban is lifted; this needs the board's app key, and without one an erasure of a member under an active ban is refused. After the commit the avatar file is removed and the `member_erased` action fires for plugins (see the README). There is no route or page for it yet.
- Self-service erasure (#189, spec #184): account settings gains "Erase my account" (password, plus the second factor for a member who has one; unavailable with a note to contact an admin when no Board URL is set, because the cancel email could not be built). It starts a 14-day **Pending erasure**: every session and remember-me token is revoked, posting and messaging stop, and a single-use cancel link is emailed (hashed, expires when the period ends, at most 3 issued per hour). Signing in meanwhile shows only a cancel page; cancelling restores the account exactly. With no scheduler, the erasure runs on the first sign-in attempt for that account or when the new AdminCP "Pending erasures" page loads (which also lists who is pending and offers "Run now"); a database lock makes two simultaneous triggers erase once. Super admins and the last admin cannot start it. Migration 030 adds `users.erasure_requested_at` and the `erasure_cancels` table.
- AdminCP Users: an **Erase** action on each member opens a confirmation page (content stays under Deleted user, personal data is removed, it cannot be undone) and, once the member's username is typed, runs the erasure at once and logs it (#188, spec #184). Erasing a moderator or admin needs a super admin; a super admin, the last admin, the Deleted user and your own account are refused, and the message names the reason. Failed plugin `member_erased` callbacks are listed in the confirmation message.
- Data export (#190, spec #184): account settings gains "Download my data", a direct JSON download of the member's profile, topics, posts (BBCode), messages they still hold, reactions, alerts, drafts, warnings and bans against them and reports they filed, without password hash, MFA secrets, tokens, the mod log or other members' data. It needs the password again (and a recent second factor), is limited to once every 24 hours (new `users.last_export_at`, migration 031) and is never emailed. Plugins add a section through the new `member_export` filter; one that throws is skipped and listed in the file.
- AdminCP Plugins: a super administrator can upload a plugin zip (#213, spec #68). It is unpacked to a staging folder under `storage/`, checked like a hand-copied plugin (one top-level folder named for the plugin, manifest `id` equals the folder, bootstrap present; no `..`, absolute or drive paths, symlinks, or oversized contents) and then moved into `plugins/`, **disabled**: install never loads, enables or runs hooks for it. An existing folder is never overwritten. Installs and refusals are written to the mod log. Hosts without the PHP zip extension see an explanation instead of the form.
### Changed
- Docs: ADR 0009 records passkey sign-in; the two-step verification guide, README and glossary no longer call passkeys second-factor only, and the `attestation: none` rationale and the pending-erasure route-matrix note are updated (#250).
- A temporary ban's expiry is shown in the reader's own timezone and names it, on the sign-in and signed-out messages, the profile and both ban lists. Without JavaScript it shows the board's timezone, also named.
- The emails the board sends (email verification, password reset, account erasure and the reinstall code) are now formatted in the board's colours, with buttons for their links. Mail programs that do not show HTML still get a plain-text version.
- Dates and times across the board now follow one rule: recent stamps read relative ("3 hr ago"), older stamps and future deadlines show an exact time in the reader's own timezone, and "Joined" is a plain date. Post headers show one timestamp instead of the stored stamp plus a duplicate, and PMs, alerts, reports, settings and staff pages use the same display.
- Removed the decorative minimize/maximize/close buttons from the masthead. The Mod queue link now shows an accent-coloured count badge while reports are open instead of a plain "(N)" (#183).
- Classic retro pass: square corners, hard 1px bevels on buttons and inputs, flat category bands with a highlight edge instead of a glossy gradient, hard-offset shadows on the page and dropdowns, title-case category headers, and decorative title-bar buttons in the masthead (hidden on phones). Body text stays 15px.
- Midnight is now a phosphor terminal (green-bar paper in light, green on black in dark, amber accent) and Silver is platinum grey with a lilac accent, so the skin switcher changes eras instead of shades of blue.
- README Status, "Current pre-release" and roadmap now describe the 1.0 release candidate (they still said beta and listed shipped features as not built). `doccheck.py` checks the Status stage, "Not built yet" against shipped, and "Planned" against the current version; `doccheck.py --release` also requires the CHANGELOG to be cut for `RETROBB_VERSION`, and runs in `package-release.sh` and on a push to `live`.
### Fixed
- Asking for a new password-reset link from an expired one now sends the mail. That form posted to the reset page itself, so it showed the "invalid or expired" message again and no link was ever issued.
- AdminCP forum permissions: on narrow screens each group is a block with a
  labelled View, Reply and Start topics dropdown; screen readers hear the group
  and action for each one, and the desktop columns line up under their headings.
- Self-service erasure: an account whose 14 days have passed is now erased by ordinary visits to the board, guests included (checked at most once an hour, after the page is sent). Before, it waited until that member tried to sign in or an admin opened AdminCP, Pending erasures. The wording on the pages and in the email now matches.
- Passkey sign-in no longer refuses a passkey your device offers. Passkeys added before the feature, and those from password managers that do not report themselves as discoverable, got "Invalid login."; they now sign you in without being added again, and the Security page then shows **Can sign you in**.
- After a failed passkey sign-in, the password form on that page works again. It posted to the passkey route, so a correct password also got "Invalid login." The page you were heading to is kept too.
- A deleted topic no longer keeps a forum marked "new" for members who had not read it. Restoring it brings the marker back only if there are still unseen posts.
- Bans: only a real timestamp now lifts or expires a ban. A `lifted_at` holding stray text (a literal `NULL` from a hand edit or an import) used to read as a lifted ban, so the member could still log in and post, and the ModCP and AdminCP lists showed it as ended. One shared rule (`Moderation::IN_FORCE`, `Moderation::banState()`) now backs login, the per-request check, remember-me, the email-ban check, the active count and both erasure paths. The per-request check also fails closed: if the ban lookup errors, the session is signed out instead of treated as not banned.
- Migration 033 restores a real NULL default on `bans.lifted_at` and `bans.expires_at` and resets rows holding the text `NULL`: a bans table built by hand or imported with a text `NULL` default stored it on every new ban, so each ban was born lifted; `bansdefaulttest` covers it.
- The AdminCP dashboard's Import card names every board it can import from ("From phpBB, SMF or MyBB"); it still said phpBB / SMF only.
- Security settings: the "Recovery codes" and "Add authenticator app" headings
  span the full page width like the other sections, and Edit profile links there
  as "Passkeys and two-step verification", which is accurate with or without an
  enrolled factor.
- The 404 page now has its own title ("404 — Not found") instead of the board index title, and shows the path as the visitor typed it, including a subpath prefix such as `/forum`.
- Adding an authenticator app no longer fails with a 500 on MariaDB boards. Database updates that converted `latin1` tables to `utf8mb4` misread MariaDB's column defaults: nullable columns ended up defaulting to the text `NULL`, and string defaults gained literal quote marks. With `mfa_credentials.credential_id` in that state only one authenticator could exist on the whole board. This was also the source of the bad defaults that migrations 032 and 033 repaired. The conversion now reads defaults correctly, and running Database updates repairs every affected column and the rows holding the bad text; `mariadbdefaultstest` covers it on a real MariaDB.
- Password-reset, email-verification and MFA recovery-code tokens no longer read as already used on a board whose `used_at` column defaults to the text `NULL` (a hand-built or imported table): every link showed "invalid or expired" on arrival. Migration 032 restores a real `NULL` default and repairs unused rows; `usedatdefaulttest` covers it.
- The verify-email page no longer also shows "Send a new link" under the confirm button when the link is valid; it appears only for a missing, used or expired link.
- Erasure review fixes (spec #184): failed lookups in Pending erasure and the Deleted user id are logged instead of swallowed (an unseen failure could skip due erasures); erasure also deletes the `erase-password:` throttle rows and those of logins long enough to be cut at 191 characters; a message a member sent to themselves is deleted with them; nobody can address a message to the Deleted user. Self-service erasure still needs only the Board URL because the board cannot detect whether mail delivery works; `docs/privacy.md` says so.
- A recovery code refused because of a database error now leaves an `error_log` line (user id and error, never the code) instead of looking exactly like a wrong code; `mfatest` also signs in with a passkey-minted recovery code (#198).
- Reacting to a post no longer reloads the page and jumps you to the top: the reaction is sent in the background and that post's counts update in place. Without JavaScript, the redirect now returns to the same page of the topic instead of page one.
- The AdminCP update check always said "could not check for updates": it called the GitHub API without the `/repos/` path segment, so every request was a 404. It now uses the right URL, accepts only an HTTP 200 reply, and remembers a failed check for an hour so an offline host does not stall every dashboard load on two timeouts.
- Pressing a small button (most of the AdminCP and ModCP) no longer grows it and shifts the page: the pressed look is a one-pixel offset, not padding. The emoji picker's category tabs now work (`display:grid` was overriding the `hidden` attribute, so every category showed), and the DM composers carry the BBCode buttons like every other composer, all from one shared `partials/bbtoolbar` (#183).
### Internal
- Every POST form names its `action`, and `hygienecheck` fails on one that does not. `AuthController::registerSubmit()` reads the return path from a `next` field first, then from the query string, as sign-in does. New suite `formactiontest` submits forms where a browser would.
- `mfatest` replays the code that was accepted instead of computing it again, which sent a new valid code when a 30-second step passed in between.
- `branchcheck.py --install-hook` installs thin wrappers around the new `scripts/pre-push.sh` and `scripts/pre-commit.sh`, so an installed hook can no longer go stale; `branchcheck` warns when one differs. Without the script in the checkout, a push to `live` or `main` is refused. Reinstall once to replace an old copy.
- The pre-push hook requires `doccheck --release` only when the `live` build comes from a version tag; untagged builds between releases need the plain `doccheck`.
- `redirect()` is declared `never` instead of `void`; it always exited. `scripts/lint.sh` now also syntax-checks `views/` and `plugins/` and runs PHPStan at level 0, which catches a class used without its `use` line.
- Test coverage: a forum where Members are blocked from starting topics shows
  them no button and refuses the new-topic form and submit, while staff can
  still post.
- Passkey sign-in lifecycle tests (#254): remember-me cookie parity with the password path, step-up without a challenge right after passkey sign-in, the AdminCP MFA reset removing passkeys, and a password reset leaving them signing in.
- `mfatest` covers passkey sign-in failure handling and the throttle: every refusal case (including replayed, no-challenge and stale-challenge assertions) is counted, ten failures block even a valid passkey until the window passes, the password form is unaffected, and a failure for a real member is byte-identical to one for an unknown handle.
- `AuthController::completeSignIn()` is the single session-start path (erasure hold, login, factor-proof stamp, remember-me, `mfa_policy` check) for password, second-factor and passkey sign-in; `MfaController` shares one assertion check across step-up, the challenge and passkey sign-in. `Mfa::passkey()` now returns `discoverable`. `mfatest` gains `passkeyless_signin()` helpers and a `flags` argument on `SoftwareAuthenticator.assertion()`.
- `Mfa::addPasskey()` takes an optional trailing `bool $discoverable` and `Mfa::passkeys()` rows carry a `discoverable` column. `mfatest`'s `SoftwareAuthenticator` takes `discoverable=True` (resident key: reports `discoverable` in the registration payload and sends `userHandle` on assertions).
- New helpers `local_time_html()` and `ban_term_html()`. `AuthController::banMessage()` is gone: the `auth/login` view takes the ban row as `ban`, and a member signed out by a ban gets `$_SESSION['flash_ban']` (`expires_at`, `reason`) instead of a `flash_error` string.
- `PendingErasure::request()` also returns `eraseToken`; new `eraseTokenUsername()`, `eraseWithToken()` and `Mail::eraseNowLink()`; `tokenThrottleKey()` takes the link kind. Routes `GET` and `POST /erase-account/now`.
- New `Mail::sendMessage()` builds the HTML (`views/mail/message.php`) and plain-text versions of a mail from one description. `Mail::send()` takes an optional fourth argument, the HTML version, sent beside the plain text.
- `PendingErasure::sweep()` runs from a shutdown function in `public/index.php`, claimed through the runtime settings row `erasure_sweep_at`. New helper `finish_response()`. `processAllDue()` takes an optional time budget and lock wait, `processIfDue()` an optional lock wait.
- New `Mfa::markDiscoverable(int $credentialRowId)`; `mfa_credentials.discoverable` is now a label set at registration or first passkey sign-in, not a condition of it (ADR 0009 amendment). New `Import\Sources::namesOr()`.
- `AuthController::completeSignIn()` takes a `PROOF_*` constant (`PROOF_PASSWORD`, `PROOF_SECOND_FACTOR`, `PROOF_PASSKEY`) instead of a boolean; new shared helpers `AuthController::erasedOnSignIn()`, `banMessage()` and `signInSucceeded()`; `WebAuthn::userHandle()` and `WebAuthn::userIdFromHandle()` own the user-handle format; passkey sign-in refusals log a reason code server-side.
- `time_ago()` and `post_date()` are replaced by `time_html()`; `date_only_html()` replaces the inline Joined date truncation in the profile and post author views. Views emit that output as HTML instead of printing stored timestamps directly.
- `Guard::refererPath()` is now the only reader of `HTTP_REFERER`: the report
  queue chrome/return path and the skin/theme switcher go through it, and
  `guardcheck` fails on any other read (#160).
- cPanel-like test bench (#241): `sh scripts/cpanel-bench.sh <ns|auto> [suite…]` serves the board from Apache with the real `.htaccess` files and a docroot filled by running the tasks in `deploy/cpanel.yml`, then runs `cpanelcheck` (403 on code/config/data paths, no listings, assets, deploy keeps `config.php` and omits dev files, migrate logged OK) and `smoke`. Image `docker/Dockerfile.cpanel`; steps in `docs/ops/cpanel-bench.md`. Replaces the stale `apache-up.sh` and `apache-perms.sh`.
- Merge friction: changelog entries now go in `changelog.d/<issue>-<slug>.<category>.md` fragments (`scripts/changelog.py`; `assemble` folds them into `[Unreleased]` at release and `doccheck --release` fails while any remain), and the gate suites are discovered by `scripts/_suites.py` instead of a hand-kept `SUITES` list, so parallel PRs no longer collide on `CHANGELOG.md` or `runtests.py`.
- New `core/Http.php` (`Http::get()`, `allowedUrl()`, `unavailableReason()`: outbound fetch with stream wrapper then cURL, size and time caps, HTTPS-only redirects) and `core/PluginCatalog.php` (`urls()`, `parse()`, `fetchCatalog()`, `overview()`), both in `Bootstrap::FILES`, plus `controllers/Admin/PluginCatalogsAdminController.php`. Config keys `outbound_http_disabled` and `catalog_allow_http_private` (test board only) are documented in `core/Http.php`; `scripts/testenv.sh` sets the latter and `plugincheck` serves a local fixture catalog.
- Plugin catalog review fixes (#68): test and simulation hooks in `config.php` (none set on a real board): `catalog_allow_http_private` (test-only and security-weakening: allows plain http to loopback/private hosts; `plugincheck` now proves it is refused when unset), `plugin_zip_unavailable`, `plugin_update_fail_swap` and `outbound_http_disabled`. `Settings::coerce` for a setting flagged `catalog_urls` (`plugin_catalogs`) delegates to `PluginCatalog::normalize()`: every line must pass `Http::allowedUrl()` and at most 10 lines are kept, otherwise it returns null. New `PluginCatalog::isNewer()`; `PluginInstaller::replace()` takes an optional third argument, the installed version, and refuses a zip whose own manifest version is not greater; new `php_upload_clamp()` in `core/helpers.php` (shared by `avatar_limits()` and `PluginInstaller::uploadLimit()`); `storage/plugin-staging/` is git-ignored.
- New `PluginInstaller::stageZip()` / `install()` / `discard()` (core/PluginInstaller.php) are the reusable safe-extract seam for later catalog installs; `config.php` key `plugin_zip_unavailable` simulates a host without ZipArchive. The dev/test image now builds the `zip` extension (#213).
- Website docs section (#227, spec #218): `scripts/site_docs.py` (a dependency-free markdown renderer plus the docs generator, hooked into `build-site.py` through `GENERATORS`) publishes an explicit allowlist as `docs/*.html` with a Docs nav entry and index: install steps from the README, upgrade, migrations, reverse proxy, MFA, privacy, the security audit, a Design decisions page from the ADRs, the rendered changelog and a plugin-hooks page that links to the plugin docs. A doc not on the allowlist is never published, and links between published docs are rewritten (a link to an unlisted or excluded doc degrades to plain text, other repo files link to GitHub). `sitecheck` fails if a page under `docs/` is not generated from the allowlist or is sourced from an excluded doc (agents, branch-recovery, shallow-clone, proxy-cutover, ui-pass).
- Project website screenshots, Features and Gallery pages (#228, spec #218): `site/assets/shots/` holds optimised screenshots of Classic, Midnight and Silver in light and dark (board index, topic with postbits, member list, AdminCP Features, a 760px phone view) from a seeded throwaway test board, used by the new `site/pages/gallery.html` and a Features page that follows the README feature list; `scripts/capture-site-shots.py` regenerates them (steps in `site/README.md`).
- Website pages (#229, spec #218): Get help (GitHub Issues, link to the live board), Honest status (young project, largely AI pair-programmed, human-directed and reviewed, 1.0 release candidate, known gaps) and Roadmap, with nav entries; `scripts/sitehelp_test.py` pins the README wording and runs from `sitecheck.sh`.
- Website Download and Install pages (#226, spec #218): `site/pages/download.html` shows the baked-in version labelled "release candidate" while it has an `-rc` suffix (new `{{channel}}` placeholder in `scripts/build-site.py`) and links plainly to GitHub Releases; `site/pages/install.html` covers the cPanel zip and git-clone routes. Both are in the nav; `sitecheck_test.py` checks the requirements against the README.
- Project website tracer (#224, spec #218): `site/` holds the pages (`site/pages/*.html`, one file each, with `title`/`nav`/`order` header lines), a shared `site/layout.html` and one stylesheet that takes the Classic tokens from `public/assets/style-retro.css`; `python3 scripts/build-site.py` builds it into the git-ignored `dist/site/`, `sh scripts/sitecheck.sh` builds and checks it (internal links, version equals `RETROBB_VERSION`, no external resource loads), CI runs that as its own step, and `.github/workflows/pages.yml` deploys it from `main`. `site/` stays out of the runtime set, the release zip and `live`; maintainer steps are in `site/README.md`.
- New `Hooks::apply_filters_isolated()`, the filter twin of `do_action_isolated()`: a throwing callback is logged, skipped and returned instead of stopping the chain. New `core/DataExport.php` and `controllers/ExportController.php` (in `Bootstrap::FILES`), route `POST /settings/export`, and suite `exporttest`.
- `Erasure::MEMBER_COLUMNS` (core/Erasure.php) maps every member-referencing column to what erasure does with it; `erasuretest` fails the gate when a migration adds a member column (`user_id`, `*_by`, `actor_id`, `sender_id` ...) that is not in it, and the new column must also go into the Data export contents (#189).
- New `Hooks::do_action_isolated()` runs an action's callbacks so a throwing one is logged and returned instead of stopping the rest; new `Moderation::emailBanned()`; `Moderation::unban()` now lifts a ban that sits on the Deleted user; `User::create()` and `User::updateProfile()` refuse an email matching an active ban fingerprint; `Bootstrap::FILES` gains `core/Erasure.php` and `core/ErasureResult.php`.
- Dev tooling (#191): `lint.sh` runs ruff (in a throwaway container when the host has none, with `--no-cache` so nothing root-owned lands in the tree) and the static `hygienecheck`, which gains a rule that `config.php` is never `require_once`d; `prune-merged.sh` also deletes branches merged into `origin/live` and protects `live-build`; `build-live.sh` prints the `branchcheck --live-ref live-build` command; AGENTS.md documents the gate/testenv lifecycle; CODING_STANDARDS gains "Failures leave a trace".
- `Guard::maintenance(bool $schemaBehind = false)` takes a flag selecting the fixed update notice; the `errors/503` view now receives `heading` (replacing the old `updating` var) alongside `message`.
- `Guard::boardClosed()` also closes the board to non-staff when `Migrator::coreBehind()` is true, not only when `board_closed` is set.
- `Migrator::pending()` is now `coreBehind() || pluginPending()`; it globs plugin directories, so only the admin banner calls it. The per-request closure uses `coreBehind()` (#174, #175).

## [1.0.0-rc.2] - 2026-12-15
### Fixed
- Upgrading a board whose tables are MyISAM (MariaDB on cPanel defaults to it) no longer dies at migration 020: tables a migration references are converted to InnoDB first, so 021-028 apply. Admins now see a banner when the files are ahead of the database schema (`schema_level`), and the forum list logs the real SQL error instead of silently rendering categories with no forums (#169).
### Changed
- `live` is now a generated deploy branch: `scripts/build-live.sh` builds it from the runtime set (`scripts/runtime-set.txt`, shared with `package-release.sh`) plus site-only files, so cPanel no longer pulls agent notes, docs, scripts or tests. `branchcheck.py` now checks that live carries only runtime and site-only files (`lean`) and matches main's runtime files (`deploy`); `.cpanel.yml` comes from `deploy/cpanel.yml`. See `docs/ops/branch-recovery.md`.
- Release packages no longer include dev-only files: `bin/seed.php` (demo seeder), `bin/import-sqlite.php` (pre-1.0 SQLite rescue importer) and `public/router.php` (built-in dev server router). They stay in the repository; `package-release.sh` fails the build if one leaks, and `php bin/migrate.php --seed` now says so instead of crashing when the seeder is absent.

## [1.0.0-rc.1] - 2026-12-14
### Security
- Re-audit fixes (audit R-1 to R-4): a remember-me cookie no longer signs in past a second factor, and enrolling or resetting a factor revokes every remembered browser; changing your email needs your current password and leaves the new address unverified until its link is used; verification mail is capped at three per account per hour; the sign-in MFA gate, remember-me resume and forum permissions fail closed when the database cannot answer (only a missing table reads as "nothing configured").
### Added
- `scripts/prune-merged.sh` removes local branches (and their clean worktrees) already merged into `origin/main`; dry run by default, `--delete` to act, `--remote` for the matching `origin` branch. Covered by the `prunetest` suite (#140).

### Changed
- `scripts/prune-merged.sh` accepts branch names to limit a run, and `--help`; `branchcheck.py --install-hook` also installs a pre-commit hook that refuses commits on `workspace`; `lint.sh` says so when ruff is missing instead of skipping silently; `hygienecheck.py` no longer prints an invalid-escape warning (agent-environment retro).
- Post prose is capped at 34em so lines run about 75 characters instead of about 89 beside the avatar column (#127).
- Design-integrity review fixes (#125): the installer's active step, the avatar initial and the midnight light muted text now meet their contrast floors in every skin and mode (`Muted text on page background` joins `Theme::CONTRAST_PAIRS`), the retro page frame and avatar no longer paint an opaque white inset shadow (the design guard now scans `box-shadow`), and the AdminCP dashboard cards no longer borrow the flame and lock state icons.
- Design guard (issue #131, spec #125): the static hygiene suite now enforces
  the design contract with five rules, each proven on deliberately bad
  fixtures: no colour literal outside the token blocks (stylesheet, `<style>`
  blocks, inline styles), the stylesheet's token set equals `Theme::TOKENS`
  for every skin and mode, complete dark maps with matching auto maps, shipped
  palettes meeting every contrast pair (plus the avatar initial at its worst
  hue), and no decorative emoji in view chrome. The guard is file-level, not a
  browser; limits are listed in `scripts/hygienecheck.py`. Leaks it found are
  fixed: ban, plugin and installer status colours now use `.status-ok/-bad/-warn`
  tokens, the installer's requirement ticks read OK/Missing, the sitemap
  stylesheet uses the board stylesheet and tokens, and stray decorative
  emoji (mention alert, empty report queue, super-admin star) are gone.
  The theme suite adds the skin x theme render matrix.
- Board chrome hierarchy (issue #127, spec #125): the masthead is a solid
  `header-bg` surface with header-text tagline; the category band
  (`title-a` to `cat`) is the only gradient bar. Each page now has one `h1`
  and `h2` sections (page titles are plain headings with a rule, the empty
  "Board Index" bar is gone; the board index heading is "Forums"). Type is
  15px on a 1.55 line height on the 11/12/13/15/16/18px scale and the panel
  is 880px wide. AdminCP/ModCP in the user box are neutral small buttons;
  New/Pinned/Locked text badges render at every width. Class names and
  breakpoints are unchanged.

- Board accessibility (issue #128, spec #125): a skip link is the first
  focusable element and targets `main#main`; the search field has a visually
  hidden label (placeholder kept); one global `:focus-visible` ring uses the
  link token; the skin/theme controls are 24px tall (44px on phones); generated
  avatar initials are now 45% saturation / 38% lightness with white text, at or
  above 3:1 for every hue. No JavaScript added.
- Board chrome draws its own icons: one inline SVG sprite (folder, folder-new, topic, hot, lock, pin) replaces the system emoji on forum and topic rows, the Info Center, locked and warning notices and the AdminCP/ModCP card labels. Folders use the accent token; the rest follow the text colour. State icons carry a hidden text label. Reaction emoji and the picker are unchanged (#129).
- The theme token contract is complete (issue #126, spec #125): thirteen tokens
  (`header-bg`, `header-text`, `accent`, `accent-text`, `strong-text`,
  `code-bg`, `code-text`, `success-*`, `danger-*`, `warn-*`) join the existing
  twenty-two, every skin defines them in both modes, and the composer toolbar,
  locked notice, flash messages, group badges, code block, pill and avatar text
  now follow the active skin and mode instead of fixed colours. Every dark map
  now defines the category value that used to fall back to the light one.
  Existing override documents stay valid; the editor lists the new tokens.
  `Theme::shippedPalette()` and `Theme::effectivePalette()` expose the palettes.
- The AdminCP theme editor and the installer show the real palette (issue #130,
  spec #125). One server-rendered preview strip (masthead, category band, two
  forum rows with a folder, a link, a chip and a button) shows the selected skin
  and mode with the board's current colours; token inputs are grouped as Header,
  Surfaces, Text and links, Accent and chips, Bars and buttons, Inputs, Notices
  and Code. After a save, a text/background pair below 4.5:1 shows a non-blocking
  warning naming the pair; saving, validation and reset are unchanged. The
  installer's three hand-drawn swatches are now three cards, each with a light
  and a dark half using the shipped values, and midnight is described as navy
  bars on a white body. The silver light muted colour is darkened to reach 4.5:1
  on the bar background.
- Every CLI script now states its mode in one line (`Bootstrap::cli()`), which
  owns the empty-404 refusal of a direct web request, so a new `bin/` script
  cannot forget it and no script carries its own SAPI check or require list.

- Every list now pages through one `?page=N` address and the one shared pager:
  a `/topic/…/page-N` link redirects 301 to the query form, and an
  out-of-range page redirects 302 to the last page without being cached instead
  of rendering a blank list (issue #117, ADR 0004). The mod log takes `page`
  like every other list, so the old `modpage` parameter is gone.
- The AdminCP ban list, the mod log and the MFA enrollment overview page
  through one shared page value: an out-of-range `?page=` request now
  redirects 302 to the last page instead of rendering a blank list, and each
  renders through the shared pager (issue #116, ADR 0004). The mod log pages
  with `?page=N` like every other list; an old `?modpage=N` address renders
  page one and is no longer read or linked. The MFA overview keeps its
  enrollment filter on page links, and its model returns rows, counts, the
  normalised filter and the filter's total instead of a page and page count.
- The forum topic list pages through one shared page value: an out-of-range
  `?page=` request now redirects 302 to the last page instead of rendering a
  blank list, and the pager links `?page=N` with page one as the bare forum
  address (issue #113, ADR 0004).
- The members list, the ModCP ban list, private messages (inbox, sent, trash),
  alerts and the report queue use the same page value and pager: an
  out-of-range `?page=` request redirects 302 to the last page, and the
  members and ModCP bans pre-fetch clamp is gone (issue #115, ADR 0004).
### Internal
- `Moderation::postActionError()` now takes a required `bool $topicLocked` (third argument) instead of reading `$post['locked'] ?? 0`, so a caller that forgets the lock can no longer read as unlocked; `TopicController::show()` no longer patches `locked` onto post rows (#162).
- `scripts/runtests.py` now prints a failing suite's `FAIL` assertions in the gate summary instead of only the last output lines, so the failing check no longer hides behind server-log noise; `hygienecheck` covers `failure_lines`.
- `User::adminPage(int $page, int $perPage)` is new: one page of the AdminCP Users list, oldest first, with `email_verified`. `UsersAdminController::usersPage` no longer calls `User::all(50)` (#107).
- The design guard's contrast rule now also checks every text/background pair it can derive from the stylesheet (a rule that sets one token as `color` and tokens as `background`, gradients on both stops), not only `Theme::CONTRAST_PAIRS`, so an unlisted pair can no longer slip through. Limits are listed in the suite comments (#136).
- `CHANGELOG.md` now merges with git's `union` driver (`.gitattributes`), so parallel branches that each add a bullet to the same section keep both sides without a conflict. `hygienecheck` fails when the Unreleased or newest release section holds a duplicated bullet or a repeated `###` heading, with deliberately bad fixtures so the rule cannot go quiet (#135).
- New `icon(name, label)` helper in `core/helpers.php` renders a sprite icon (#129).
- `Theme` gains `shippedPalette($skin, $mode)`, `effectivePalette($skin, $mode, ?$doc)` and
  `shippedParseCount()`; `Theme::TOKENS` grows from 22 to 35 names (issue #126).
- New `Theme::contrast($a, $b)`, `Theme::failingPairs($palette)`, `Theme::GROUPS`,
  `Theme::CONTRAST_PAIRS`, and `core/ThemePreview.php` (`render($skin, $mode, ?$palette, $caption)`,
  `skinCard($skin, $label, $description)`) (issue #130).
- Avatar uploads now cross a shared image module (`core/ImageStore.php`,
  `core/ImagePolicy.php`, `core/ImageResult.php`, issue #94): the byte cap,
  type allowlist, generated names, move-or-resize and deletion live in one
  place with identical messages, folders and name formats, so the logo
  caller can move onto the same interface next (#95).
- The shared dev/test image `retrobb-php` now ships GD with PNG, JPEG and
  WebP support (issue #92), so the theme suite exercises the logo resize
  branch instead of skipping it.
- Uploaded board logos are no longer tracked by git: `public/logos/*` is
  ignored the way `public/avatars/*` already was, while the folder ships with
  a `.gitkeep` and its `.htaccess` stays tracked (issue #95).

- `Search::pageCount()` is removed; use `Page::pageCount()` (ADR 0004, #117).
  The forwarded-header helpers `proxy_header_name()`, `proxy_ranges()`,
  `proxy_list_valid()` and `proxy_range_matches()` in `core/helpers.php` are
  removed; `proxy_trust()` returns the `ProxyTrust` module that answers every
  forwarded-header question (#111).

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:4754d3bbf64ac3b77f7f57ee97ae1c681dbd3b393975cf3785248d23b763afd1 -->

- `ForumAccess::visibleSql()` (added with issue #99) is now the only way every
  topic listing scopes itself: search, the forum page's topic list, the merge
  picker, a profile's recent posts, the alerts list and its bell badge, and
  both sitemap lists take a required viewer (`?array`, null = guest) and apply
  the predicate inside their queries. The interim optional predicate/id-list
  parameters whose null meant "unfiltered" are gone — `Search::query()`,
  `Board::topics()`, `Notification::list()`, `Notification::unreadCount()`
  and `Moderation::warningsFor()` changed signature, so out-of-tree callers
  passing the old arguments will fail with an argument error. On upgrade,
  review calls to `Topic::search($q, $excludeId, $viewer)`:
  the third argument now takes the viewer instead of a forum-ID list.
- The moderation queue now requires a viewer:
  `Report::openList($viewer)` (optionally pass `$page` and `$perPage`) and
  `Report::openCount($viewer)`. `ForumAccess::forumIds()` is now private;
  external callers should scope their queries with the SQL predicate from
  `ForumAccess::visibleSql($viewer)`. It defaults to the `forum_id` column and
  the `ForumAccess::VIEW` action; pass the column and action as the optional
  second and third arguments.
- The sitemap is scoped to the current viewer. Signed-in responses use
  `Cache-Control: private, no-cache` and must be revalidated before reuse.
  Guests still receive `Cache-Control: public, max-age=3600` (issue #100).

<!-- /coderabbit-ai-generated:v1 -->
- The visibility rule is now guarded statically and at the boundary
  (issue #101): `hygienecheck` fails when a controller or model queries topics
  without the visibility module (the importer, `Post::find` and unread-id
  derivation are exempt) or when a module outside it builds a viewer forum-id
  list (the forum counter/recount queries are exempt), and the HTTP suite
  proves a member who may view no forum gets empty search, alerts and profile
  pages with a 200, a matching zero badge, and no server error.

### Fixed
- The AdminCP Users list now pages (50 per page, same pager and out-of-range redirect as the ban list) instead of stopping at the oldest 50 accounts, which left every later account unreachable (#107).
- Dark Midnight and dark Silver (and their Auto maps) now meet 4.5:1 on pairs the old guard never listed: the button label on the lighter gradient stop (`btn-a`) in both skins, and body text on Silver's table-header shade (`head-b`, behind the member-group badge). The three affected colours were darkened slightly (#136).
- The generated avatar initial now scales with its box instead of carrying an inline pixel size, so at 360px it fits the shrunken avatar rather than overflowing it; desktop proportion is unchanged (46% of the box). On phones the Skin and Theme switchers wrap as two whole groups, so "Auto" no longer sits alone on its own line (#142).
- `scripts/testenv.sh` now rejects an unknown positional argument with a usage message and exit 2 instead of silently building the default board on :8081 (#138).
- The alert bell badge now counts exactly the alerts the alerts page shows:
  both use one shared filter, so an alert with no topic (for example a
  warning) and an alert whose topic row is gone keep appearing and count, and
  alerts in forums the viewer may not view appear in neither (issue #100).
- The moderation report queue no longer leaks a hidden forum: the list, its
  count and the nav badge are filtered by the viewer's forum visibility, and
  the resolve form, warn form, handle, delete-post and warn-author endpoints
  return 404 for a report whose topic the viewer may not view — administrators
  included, with no bypass. A guessed report id changes nothing (issue #99).
- `/viewtopic.php?t=` now returns 404 for a topic in a forum the viewer may not
  view instead of 301-redirecting to a URL that carries its title; visible
  topics still redirect to their canonical URL (issue #99).
- A resized transparent masthead logo keeps its alpha channel instead of
  gaining a black background (issue #95): the logo upload path moved onto the
  shared image module, which applies PNG/WebP alpha when downscaling. The
  theme suite now uploads an oversized transparent PNG through the real form
  and asserts the stored file still carries an alpha channel, plus WebP
  transparency.
- The two-step verification enrollment page painted a blank white square
  instead of a scannable code (issue #87): `Qr::toSvg()` drew each dark run as
  a bare horizontal line, which encloses no area, so the filled path rendered
  nothing. Each run is now a closed 1-module-tall rectangle, and `qrcodcheck`
  fails if the SVG path is anything but filled rectangles.

## [0.7.0-beta.3] - 2026-11-30
### Added
- The installer's **Board URL** field now starts with the address the install
  is being completed on (`https://<host>/`, or the detected scheme), so
  canonical links, the sitemap and password-reset/verification email work
  without the operator guessing; it stays editable, is skipped for an IP,
  `localhost` or any host that is not a plain hostname, and is only stored
  when the form is submitted. The label now says what the field is for, and
  the success page points to **AdminCP → Settings** when it is left empty.

### Fixed
- A fresh install on a clean database no longer dies at the last step with the
  generic **Installation error** page (`Class "RetroBB\Core\PostBody" not
  found`, then `RetroBB\Models\Board`) before the welcome thread exists:
  `public/install.php` now loads `core/PostBody.php` and `models/Board.php`,
  which `Topic::create` needs, and `installcheck` completes the wizard on a
  clean database and asserts the seeded welcome topic belongs to the new owner.

## [0.7.0-beta.2] - 2026-11-30
### Fixed
- Fresh installs on hosts whose MySQL/MariaDB default engine is MyISAM (common
  on cPanel) no longer die part-way through the migrations with
  `ERROR 1824 Failed to open the referenced table 'users'`. The connection now
  pins `default_storage_engine=InnoDB`, so every table is created InnoDB
  (foreign keys and transactions work), and the installer refuses a server
  without InnoDB up front with a message naming the setting to ask the host
  for. `installcheck` now asserts the installed tables are InnoDB.

## [0.7.0-beta.1] - 2026-11-30
### Added
- MFA policy `everyone` (issue #81): **AdminCP → Security** gains a fourth
  two-step verification policy, **Required for everyone**, extending the
  existing prompt-based enforcement from staff to every account. A member
  the policy names who has not enrolled is sent to `/settings/security` at
  sign-in, sees the reminder banner while browsing (no session is ever
  broken mid-browse), and cannot start topics, reply or send private
  messages until they enroll — the posting gate that already required a
  verified address (issue #60), reused as-is, so browsing, reading and
  profile changes are untouched and a first enrollment still mints the ten
  recovery codes. There is no dated grace window: the prompt is the staff
  model, immediate and stateless, and turning the policy off restores
  normal access instantly with no data change. `docs/ops/mfa.md` documents
  the policy and the support path (super-admin MFA reset) for a member who
  loses every factor.
- Mass moderation (issue #66): staff get checkbox selection on a forum's topic
  list (with select-all-on-page) and a confirm step at `GET /mod/topics/bulk`.
  Confirming applies one action — move, delete, lock, unlock, pin or unpin —
  to the whole selection in a single transaction through
  `POST /mod/topics/bulk`: a refusal on any topic rolls the batch back, the
  flash reports every topic's outcome, and each affected topic is modlogged
  with the actor and action. Delete goes through the soft-delete path, a move
  offers and re-checks only destinations the actor may start topics in, and
  the selection is capped at `topics_per_page`.
- Soft deletions (issue #65): deleting a post or topic hides it and records who
  did it and when (`deleted`, `deleted_by`, `deleted_at` on both tables)
  instead of removing the row. Hidden content leaves forum and topic listings,
  search, the sitemap, profile histories, forum stats, last-post cells and the
  stored forum/user counts; staff see it in place with **Restore** and
  **Purge** controls and can still open a hidden topic by URL. Deleting a
  topic's opening post hides the whole topic, a purge is refused unless the
  content is already hidden (so counts are never refunded twice), and every
  hide, restore and purge is modlogged with the actor and target.
- MFA enrollment QR code (issue #79): the enrollment page shows a scannable
  QR code first, rendered as inline SVG by a new pure-PHP encoder
  (`core/Qr.php`, byte mode, error-correction level M, automatic version,
  4-module quiet zone — no GD, no JavaScript, no image endpoint, so the
  provisioning URI never appears in a URL or an access log). A
  "Can't scan? Enter this key" disclosure keeps the Base32 secret, a copy
  button and the `otpauth://` link for manual entry; confirming a code is
  unchanged. `scripts/qrcodcheck.py` verifies the encoder module-for-module
  against committed golden matrices generated by an independent Python
  implementation.
- AdminCP app-key provisioning (issue #78): **AdminCP → Security** (super admin,
  step-up) gains **Generate app key** when the board has none. It writes a
  random 64-hex `app_key` into `config.php` by merging the existing returned
  array through a sibling temp file and `rename()`, preserving the file mode, so
  a failed write cannot truncate a live config. An unwritable `config.php`
  shows the exact line to paste and the `RETROBB_APP_KEY` alternative instead;
  the key is never stored in the settings table. An existing key is shown as
  "key configured" with an 8-character fingerprint and is never rotated, and
  each generation is one `mfa_app_key_generate` mod-log entry with no secret.
  Member-facing copy for a keyless board is now neutral ("Two-step verification
  isn't available on this board yet."); the actionable notice lives on the
  AdminCP dashboard and Security tab.
- Email verification (issue #60): registration mails one single-use activation
  link (stored only as a SHA-256 hash, valid for a day), and a new link retires
  the old one. A member may sign in before verifying but cannot start topics,
  reply or send private messages until then — the refusal lands on
  `/verify-email`, which requests a fresh link. Staff can verify an account by
  hand from AdminCP (CSRF-guarded and modlogged), and the migration marks every
  existing account verified so an upgrade blocks nobody. Responses never reveal
  whether an address belongs to an account.
- Mobile stacking (issue #1): on phones topic rows become one wrapping meta
  line (title, author, replies, views, last post), post header/footer actions
  and recent/profile rows wrap instead of squeezing, composer inputs never
  widen the page, and Pinned/Locked survive as text badges when the icon cell
  is hidden. Desktop and dark-mode layouts are unchanged.
- Upgrade path verification (issue #12): `scripts/upgradetest.py` upgrades
  every tagged release to the working tree in CI, and `docs/ops/upgrade.md`
  walks an operator through the same steps.
- AdminCP theme customization (issue #15): the palette tokens per skin,
  separately for light and dark, plus per-skin switcher labels, a validated
  PNG/JPEG/WebP masthead logo and the tagline. Overrides live in one validated
  setting, reset per skin or everything at once, and a board with no overrides
  renders byte-identical to shipped.
- AdminCP Maintenance area (issue #16): database updates and the renamed
  **Rebuild post/PM HTML** tool moved off the dashboard onto `/admin/maintenance`
  (super-only, one dashboard card). The rebuild is on demand (after a renderer
  or formatter change), adds a write-free **Preview**, runs a full render rather
  than the old suspicious-row repair, and resumes in bounded batches with
  "run again to continue".
- `page_users` action (issue #23): fires once per page render, after the
  page's collections load and before the view, with the page context
  (`home`, `forum`, `topic`, `members`, `search`, `messages`) and the
  distinct, guest-free user ids that page will display — so plugins can
  batch-preload per-user data in one query instead of per row. Additive;
  existing per-row hooks (`post_username_html`, `postbit_user`) are
  unchanged. Documented in `plugins/hello-world/bootstrap.php`; covered by
  the `hookcheck` suite.
- Opt-in **Remember me** on sign-in (issue #27): a 30-day sliding cookie that
  keeps one browser signed in. The token rotates on every restore; only a
  SHA-256 hash of the validator is stored. Sign-out, password change, email
  reset and bans revoke it, and replaying a rotated cookie revokes every
  remembered browser for that member. Unchecked by default; registration never
  sets it. The control is a thumb-sized target on phones.
- Plugin staging (issue #28): a new folder in `plugins/` stays disabled until a
  super administrator enables it in AdminCP. A manifest declares an `id`
  equal to the folder name; a manifest without one (written for beta) is
  accepted for one release, uses the folder name and is flagged as legacy in
  AdminCP. A manifest that declares an `id` must match the folder exactly;
  invalid or renamed copies are listed with a plain-language reason and never
  load, while a one-time upgrade backfill keeps existing plugins enabled and
  still runs valid plugins' migrations while they are disabled. Uninstalling
  an invalid copy removes its files without ever executing it. After
  upgrading, run database updates (AdminCP or `php bin/migrate.php`) and check
  the plugins page for new reason strings.
- Clickable emoji picker in every post and PM composer (issue #29): category
  tabs over a thumb-sized grid insert at the cursor, the plain textarea keeps
  working without JavaScript, and the panel overlays the composer on wide
  screens but joins the flow above it on narrow ones.
- Board-wide closed state (issue #63): a super admin can close the board from
  AdminCP Settings with a configurable notice (CSRF-guarded, modlogged).
  Non-staff get the notice with HTTP 503 and `Retry-After` on every board
  route, while moderators and administrators browse and post normally.
  Sign-in, sign-out, the installer and static assets stay reachable, and
  reopening applies on the next request.
- Optional homepage link (issue #61): AdminCP Settings takes an absolute
  http(s) URL that adds one Home entry to the main nav on every skin; blank
  shows nothing, and relative, `javascript:` or malformed values are refused
  with a message instead of saved. Plugin nav links keep their order.
- Importer re-run guard (issue #62): every imported user, category, forum,
  topic and post records its local id in the new `import_links` table, so a
  retried or interrupted phpBB/SMF import skips rows it already created instead
  of duplicating them, and the AdminCP import page now says retries are safe.
  Run database updates after upgrading or the importer asks for them.
- Per-forum permissions by group (issue #64): each forum carries a
  view/reply/start matrix for guest, member, moderator and administrator,
  edited under **AdminCP → Structure → Permissions** (CSRF-guarded and
  modlogged). The board index, forum and topic pages, search and the sitemap
  hide what a viewer may not view, a direct URL answers 404 like a missing
  forum, posting is checked on the server, and move/split/merge only offer
  targets the actor may use. A forum with no overrides keeps today's
  behaviour: public, members may post. After upgrading, run database updates
  (AdminCP or `php bin/migrate.php`) to create the new table.

### Internal
- Soft deletion (#65) renamed `Post::delete($id)` and `Topic::delete($id)` to
  `Post::hide($id, $actorId)` and `Topic::hide($id, $actorId)`; the old names
  are gone, so out-of-tree callers fail with an undefined-method error.
  `Post::posts($topicId, $page, $perPage, bool $includeHidden = false)` gained
  a trailing parameter (staff views pass `true`).
- Sub-forums (#67): `Board::renameForum($id, $name, $desc, $categoryId, $parentId = 0)`
  gained a trailing `$parentId`, and `Board::addForum($categoryId, $name, $desc, $parentId = 0)`
  is new.
- Email verification (#60): `User::create($username, $email, $password, bool $verified = false)`
  gained a trailing `$verified`; the installer passes `true`.
- `AuthController::throttleKey()`, `loginBlocked($key, int $max = 10)`,
  `loginFailed()` and `loginCleared()` are now public static so
  `MfaController` shares the sign-in throttle (#53).
- `ImportController::importUser()`, `importTopic()` and `importPost()` (private)
  now return `bool`, and the private `mapTable()`, `putMap()` and `getMap()`
  were removed (#62).

### Fixed
- Staff can reply in locked topics (issue #30): moderators, administrators and
  the super admin keep the composer and their replies are accepted, while the
  topic stays locked for members. Locked replies still bump the topic, notify
  the starter and fire mentions.
- Sessions now actually last their configured idle and absolute limits. The
  board keeps session files in `storage/sessions` (outside the web root and
  the shared system temp dir) and aligns PHP's GC lifetime with the absolute
  limit, so a host's short stock collector cannot delete a live session early.
- HTTPS detection for the session and remember-me cookies shares one helper:
  direct HTTPS, or a forwarded protocol from a trusted proxy (a peer on
  `trusted_proxy_ips` or a valid proxy credential). Cookies are never marked
  Secure on plain HTTP. A forwarded protocol is trusted only when it carries a
  single value, so a proxy that appends rather than overwrites cannot be used
  to force the flag.

### Security
- **1.0 security audit (issue #13):** the frozen surface at `f06a1427` was
  reviewed end to end — 103 routes, authentication/sessions, authorization
  seams, output encoding, input handling, CSRF, host and proxy trust, secrets,
  abuse controls, response headers, dependencies and the installer. One High,
  five Medium, nine Low and two follow-ups were recorded; the High and every
  Medium are fixed, the accepted Lows are listed with reasons, and a
  fresh-context reviewer retested the High and proxy fixes. Report:
  `docs/security/audit-1.0.md`; maintained matrix:
  `docs/security/route-matrix.md`.
- Canonical-host enforcement requires the forwarded header's first value to
  be the Board URL's host (or `host:port` when the Board URL names a port),
  plus proof that the request came from the proxy: a direct peer in
  `trusted_proxy_ips`, or a matching `trusted_proxy_secret` sent in
  `trusted_proxy_secret_header` and compared with `hash_equals()`. A
  credential lets a proxy with a shared or changing source address (such as a
  Cloudflare Worker) prove itself without maintaining CDN ranges. An empty
  list trusts nobody; a malformed list fails closed. The explicit
  `trust_legacy_proxy_header` flag preserves a canonical forwarded-host
  exemption for one release only, but only when the proxy already sends the
  Board URL's host — a presence marker still needs the credential migration.
  Client IPs are unchanged: throttling, CAPTCHA and audit logs still use the
  direct peer, and forwarded chains are not parsed. See
  `docs/reverse-proxy.md` and `docs/ops/proxy-cutover.md`.
- **Upgrade note:** an empty `trusted_proxy_ips` no longer exempts the
  forwarded header. List the proxy address, configure a proxy credential, or
  set `trust_legacy_proxy_header => true` temporarily while migrating. The
  header must carry the Board URL's host (or the host and its port when the
  Board URL names one), not a presence flag: nginx should use
  `proxy_set_header X-Forwarded-Host $host;`. Without a usable trust method
  the proxy's requests are redirected to the Board URL (a redirect loop); the
  dashboard names that misconfiguration.

### Added
- Two-step verification (MFA, spec #49): members can enroll one or more
  authenticator-app (TOTP) credentials — shown as a text secret and an
  `otpauth://` link, confirmed with a live code before anything is stored — and
  receive ten single-use recovery codes, shown exactly once and stored as
  hashes. The security page lists each credential with a label, added time and
  last-used time, and can add a second authenticator or regenerate codes.
  TOTP secrets are encrypted at rest (AES-256-GCM) under a new `app_key`
  (64 hex characters, generated by the installer, also read from
  `RETROBB_APP_KEY`). A missing or malformed key refuses enrollment — both
  authenticator-app and passkey — with an explanation while the rest of the
  board, including password-only sign-in, is unaffected.
- Sign-in gate: an account with any credential is held after the password and
  sent to a single challenge offering an enrolled passkey, an authenticator
  code, or a recovery code. Wrong factors share one generic message; five
  failed proofs in fifteen minutes lock the challenge for fifteen minutes
  without spending password-login attempts. The session is written only after
  the factor passes, and a pending challenge expires after five minutes or on
  any other navigation.
- Passkeys (WebAuthn) as an optional second factor, verified server-side
  (single-use challenge, origin, RP ID hash, user-present/verified flags,
  ES256/RS256 signature, monotonic counter). Registration and sign-in offer
  passkeys only when the Board URL is HTTPS or localhost; elsewhere TOTP keeps
  working and the security page explains why passkeys are unavailable. A first
  passkey enrollment also mints the account's ten recovery codes, shown once.
- Step-up: adding or removing a credential or passkey, regenerating recovery
  codes, changing password or email, entering the AdminCP security area, and
  performing an MFA reset require a factor proved in the last ten minutes.
- Staff enforcement policy in AdminCP → Security: off (default), administrators
  only, or all staff. Unenrolled staff are redirected to enrollment at sign-in
  and on every staff surface, kept off staff pages until they enroll, and see a
  reminder banner across the board.
- Super-admin MFA reset in AdminCP → Users: clears another account's
  credentials and recovery codes in one transaction, is refused against the
  actor's own account, requires a recent factor proof, and writes an
  `mfa_reset` mod-log entry naming actor and target.
- User and operator guide in `docs/ops/mfa.md`: `app_key` setup and missing-key
  behaviour, enrollment, recovery, the enforcement policy, passkey
  availability, and the shipped routes. Password resets never clear MFA
  (ADR-0001).

### Security
- An MFA reset now bumps the target account's MFA epoch (migration 023,
  `users.mfa_epoch`), so every session minted before the reset is signed out on
  its next request. A session stolen before the reset can no longer stay signed
  in and enroll its own factor.
- Session-only MFA state — `mfa_new_codes`, `mfa_enroll` and
  `webauthn_challenge` — is cleared on sign-in and sign-out, so recovery codes
  or a half-finished enrollment can never render for the next account on a
  shared browser.

### Upgrading
- Run the database updates after upload (AdminCP → Dashboard, or
  `php bin/migrate.php`): migrations 021–023 add the MFA credential and
  recovery-code tables, the passkey credential-id index, and `users.mfa_epoch`.
  Existing boards must add `app_key` to `config.php` (or set
  `RETROBB_APP_KEY`) before anyone can enroll; until then enrollment is
  refused and every existing sign-in path behaves as before.

## [0.6.0-beta.2] — 2026-11-08 (pre-release)

### Added
- Plugin API: display hooks (`nav_links`, `userbox`, `profile_after`,
  `admin_nav`, `admin_dashboard`), server-side postbit hooks
  (`postbit_user`, `post_username_html` — now fired on every username site
  via `username_html()`), a `routes` action for plugin pages, and a
  lifecycle (per-plugin `migrations/`, `plugin_enabled`/`disabled`/
  `uninstalled` hooks, `plugin_setting()` helper, confirmed AdminCP
  uninstall that removes tables, settings, rows, and files).
- Mod queue stays inside AdminCP (`/admin/reports`, resolve/warn forms keep
  the admin chrome and return to the queue they came from).
- Mobile pass: 360px breakpoint (wrapping postheads, touch pagination),
  classic stacked last-post cells with truncated titles, tighter quote
  spacing.

### Fixed
- Race hardening (audit): one open report per post/reporter enforced by a
  unique key; password-reset tokens claimed atomically so a link works once;
  report handling locks the row, so two mods can't double-warn; login
  throttle keys on IP+account so one shared proxy can't lock out all logins.
- Atomicity: topic create/reply/move/split/merge/delete, post delete, and
  warn/ban now run inside transactions (`Db::transact`, joins an active one).
- Double-submit guard: forms disable their buttons on first submit (confirmed
  dialogs still work); plugin toggle flips atomically.
- Removed dead code (`Moderation::banList`, `Reaction::counts`); shared the
  LIKE-escape, staff-post rule, count-query, and board-name validation in one
  place each; new concurrent double-report regression test.

## [0.6.0-beta.1] — 2026-10-28 (pre-release)

### Added
- Continuous integration (`.github/workflows/ci.yml`): on every push and PR it
  runs the README/source doccheck, the main/live branch invariant, PHP lint,
  and the full regression suite against a fresh seeded board.
- Deterministic regression suite. `scripts/testenv.sh` builds a fresh, seeded
  `retrobb_test` board (canonical ids) on an isolated port, and
  `scripts/runtests.py` runs every suite against it in any order and exits
  non-zero on the first broken check. The suites share `scripts/_harness.py`
  and are self-contained — no hardcoded fixture ids, no dependence on another
  suite's leftovers — so they no longer rot against a drifted database.

### Changed
- The README opens with a **Status** section: RetroBB is beta, with a plain list
  of what is not built yet (email verification, maintenance mode, per-forum
  permissions, mass actions, soft deletions, sub-forums, MFA), the mobile
  caveat, importer gaps, and the GD requirement for avatar resizing. Invalid
  claims are now caught mechanically: `doccheck` fails if the README advertises
  stability while `RETROBB_VERSION` is a pre-release.

### Security
- `bin/migrate.php`, `bin/seed.php` and `bin/import-sqlite.php` refuse web
  execution. Trusted web entry (AdminCP database updates, the installer) sets an
  explicit constant first, so a deployment that loses its `.htaccess` can no
  longer run migrations, seeds or imports by URL. The installer's demo-content
  option was removed — it would have created known demo credentials on a real
  install; use `php bin/migrate.php --seed` for a local test drive.
- Stored XSS in bare `[url]…[/url]` links. The decoded URL was emitted as the
  link text without escaping, so HTML in the URL executed (`[url]http://x/…`).
  The fallback label is now escaped; `vulntest` covers the script and
  `img onerror` payloads; `php bin/rebuild-html.php` re-renders already-stored
  post/PM HTML (run it once after upgrading an existing board).
- The web installer can no longer be re-run just because
  `storage/installed.lock` is missing: a configured `config.php` plus any board
  content counts as installed, it fails closed when the database can't be
  checked, step order is enforced for POSTs (not just GET), and the success
  page needs the request that actually installed. On success it deletes itself
  (falling back to a non-PHP backup outside `public/`), sends baseline security
  headers, and no longer prints PDO errors. The dashboard also warns about a
  leftover `public/install.disabled.php`.
- Password-reset links no longer fall back to the request `Host`. With
  `board_url` blank, canonicals are relative, the sitemap omits its locs (its
  cache key now includes `board_url`), and reset mail refuses to send rather
  than mailing a link an attacker could point at their own host. The dashboard
  always warns when Board URL is unset. `scripts/hostcheck.py` covers it.
- State-changing GET routes now require POST plus a CSRF token. Import runs
  (`/admin/import/run`) no longer accept GET, so the session token stops
  leaking through Referer and server logs. The skin and theme switchers
  (`/skin/…`, `/theme/…`) likewise move to POST, closing the
  preference-fixation path where any page could embed the URL and pin a
  visitor's skin or theme. Read-markers (alerts, PM open, view counts) stay on
  GET by design.

## [0.5.0-beta.2] — 2026-10-18 (pre-release)
Security and performance follow-up to 0.5.0-beta.1, plus the first batch of
moderation fixes. Sessions now expire on the server, and the scans and
listings that a busy board hits hardest are bounded. No migration changes —
drop the files over any 0.5 beta.

### Added
- AdminCP plugin page: enable or disable installed plugins, super-admin only.
- ModCP home page and navigation, so the mod queue, bans, and reports have a
  front door instead of being reachable only by direct URL.

### Changed
- Sessions expire server-side: 30 minutes idle, 7 days absolute. Configurable
  with `session_idle_seconds` / `session_absolute_seconds` in `config.php`
  (or `RETROBB_SESSION_IDLE` / `RETROBB_SESSION_ABSOLUTE`); `0` disables
  either limit. Existing sessions adopt the clock on their next request
  instead of being logged out by the upgrade.
- Search stops at 50 pages. Deep `OFFSET`s over a leading-wildcard scan cost
  more than the results are worth.
- Members index pages at 50 per page instead of loading 200 accounts per hit.
- PM drafts tab counts with `COUNT(*)` instead of fetching 50 full rows.
- Ban history pages at 50 per page in both ModCP and AdminCP.
- Sitemap sends `Cache-Control` (one hour), `ETag`, and `Last-Modified`, and
  answers conditional requests with `304 Not Modified`.
- AdminCP dashboard warns when `board_url` is blank, since canonical links
  and password-reset emails otherwise build from the request `Host` header.
- Login, registration, mention, and import lookups no longer wrap the column
  in `LOWER()`. The collation is already case-insensitive, so the wrapper only
  forced a full table scan and ignored the unique indexes.

### Fixed
- Topic pagination stuck past page 2: page links used `?page=N`, which the
  `/topic/…/page-N` route never matched.
- Links dropped the deployment subpath when the board runs under one
  (e.g. `/forum`): pagination, the profile Edit button, and password-reset
  links in mail.
- Thread deletion now removes its posts, so post counts refund correctly.
- Super-admin flag could resurrect when a demoted user was re-promoted.
- CAPTCHA secret was readable by non-super admins on the spam page.
- Installer trusted a stale session, and `?force=0` did not re-run setup.
- Linked avatars accepted beacons disguised behind an image extension.
- `public/avatars/` had no `.htaccess` guard against script execution.
- Topic merge search treated `%` and `_` in the query as SQL wildcards.

## [0.5.0-beta.1] — 2026-10-15 (pre-release)
Moderation, avatars, subpath deployment, and a security pass. Tinkerers
welcome; back up before upgrading.

### Added
- ModCP bans page (mod-visible, admins included) with active / ended /
  expired states; unban notes on both mod and admin paths.
- Staff shields: nobody warns admins, mods can't ban staff, all group
  changes and site settings gated to the new super-admin tier (first admin
  bootstrapped, grant/revoke in AdminCP → Users).
- Avatars via upload (JPG/PNG/GIF, byte-validated, GD auto-resize when
  available) or link, with admin caps for size, dimensions, and per-mode
  toggles; display follows the caps in posts, profiles, and members.
- Subpath deployment (`RETROBB_BASE_PATH`) for reverse-proxy setups, with
  canonical-host enforcement and proxy-header exemption.
- Installer hardening: silent bounce for outsiders, super-admin + password
  + emailed code step-up for reinstalls, dashboard delete-installer notice.
- Login brute-force throttle (IP-backed), native DB prepares, secure
  session cookies under HTTPS, session rotation on password change.
- Version stamp plus cached latest-release check on the dashboard.
- Mobile: long titles/URLs wrap, stacked stats left-align, balanced footer.

### Changed
- Stock palette tracks the shared hub design tokens (all skins × themes,
  contrast-checked); active skin/theme now marked in the switcher.
- Forum topbar/category bars render from theme variables; footer unboxed.
- Release zips no longer ship the hello-world example or site plugins.

### Upgrading
- Run the database updates after upload (AdminCP → Dashboard, or
  `php bin/migrate.php`): migrations 013–016 add the super flag, avatar
  columns, login throttle table, and hot-path indexes. Back up first.

## [0.4.0-beta.3] — 2026-10-11 (pre-release)
Follow-up: deleting posts and topics hands each author their post count
back (floored at zero). No migration changes — drop over any 0.4 beta,
no database update needed.

## [0.4.0-beta.2] — 2026-10-11 (pre-release)
Small follow-up: staff can delete any post (was author-only), topic/reply
creation rejects user id 0, uniform button sizing in postbit and modbar.
No migration changes since beta.1 — drop the files over beta.1 and go
(no database update needed unless skipped).

## [0.4.0-beta.1] — 2026-10-11 (pre-release)
Search, importers, and account recovery. Tinkerers welcome; not production-hardened yet.

### Added
- Search across topic titles and post bodies (multi-term, snippets,
  query-preserving pagination, nav link).
- Importers for phpBB 3.x and SMF 2.x: stepped AdminCP run (users, forums,
  topics, posts, recount) with counts preview, id mapping, guest fallback,
  conflict renaming, and skipped-content notes. Legacy passwords keep working
  and upgrade silently on first login.
- Forgot-password flow (single-use emailed tokens, 1-hour expiry, throttles,
  enumeration-safe replies) plus password-confirm on profile changes.
- User post deletes with a configurable window (opening posts protected).
- Bare URLs auto-link; BBCode toolbar on the new-topic form.
- Shared-hosting front door (package-root `.htaccess` + fallback) and a lean
  release packager (`scripts/package-release.sh`).
- Drop-in upgrades: settings seeder never overwrites, migrations heal
  charsets, one-click database updates in AdminCP → Dashboard.

### Fixed
- Password storage review: no plaintext anywhere — modern hashes, one-way
  legacy imports, hashed reset tokens.
- Emoticon emoji no longer degrade to `?` (forced utf8mb4 connections,
  database/table healing in migrate).
- `Edited NULL` / `NULL` bio phantoms can no longer render; saves canonicalize.
- Fresh uploads without `config.php` route to the installer (was a 500).

## [0.3.0-beta.1] — 2026-10-09 (pre-release)
Social batch plus board control. Tinkerers welcome; not production-hardened yet.

### Added
- Mentions (@username links + alerts), alerts bell/dropdown (mention, reply,
  reaction, warning), reactions (like/thanks/funny), PMs (inbox/sent/trash,
  drafts, reply threading with quotes, unsent-changes guard).
- Per-user read tracking: real New markers on the index and forum lists
  (posts predating your account are never "new").
- Board-wide feature flags (alerts, PMs, reactions, mentions, skin selector,
  theme modes) with a stepped installer (all-on opt-outs) and a dedicated
  AdminCP → Features page; default theme always coerced to an allowed mode.
- SMF-style index: per-forum status icons, one-line Last-post cells, Info
  Center with newest-member link.
- Installer: stepped wizard (database → board → features → owner) with
  per-step validation, skin previews, welcome category/forum/thread, and
  self-disabling on success.
- Moderation: resolving a report requires a note; queue warn uses a
  mod-written reason; warnings link their reported post and fire alerts;
  unbans lift (history kept in Bans + mod log).
- BBCode: nested tags pair innermost-first, block-aware paragraphs, reply
  quotes collapse to one level, pre-fix stored HTML repairs itself on display.
- Migrations 005–010 (notifications, reactions, PMs, drafts, threading,
  read tracking, notification detail, warning context).

### Fixed (found by review + vulntest this cycle)
- Mentions no longer fire inside tag attributes, code blocks, or emails.
- Reactions notify on fresh adds only; PMs share the post flood control;
  blank drafts rejected; `.uID` recipient must match the name/slug.
- Installer writes an allowlisted skin; urlencode hrefs and layout class escaped.

## [Unreleased]
- Fixed: `php bin/migrate.php --seed` on a fresh database created the demo
  `admin` account without the super-admin tier, so AdminCP → Settings,
  Features, and Spam protection returned 403 on a brand-new board until
  `migrate.php` was run a second time. The super-admin bootstrap now also runs
  after the demo seed.
- MySQL 8 / MariaDB 10.6+ is now the only backend (SQLite removed pre-1.0).
  Beta SQLite boards can be rescued with `php bin/import-sqlite.php`.
- Settings saves use native upserts (fixes unchanged-value saves failing).

### Ideas (noted 2026-10-09, not scheduled)
- Drag-and-drop forum/category reordering (replaces ↑ ↓ buttons).
- Permissions on categories and forums by group; general permission system.
- Plugin management UI (add/edit/remove from AdminCP).
- Appearance customization beyond the shipped skins.
- More visual breakup across forum appearance (experiment).
- Forgot-password flow (email reset tokens).
- Mass actions on topics/posts (bulk move/delete/lock/pin from forum and mod views).
- Soft deletions (recoverable hides instead of hard deletes) → v0.5.
- Sub-forums (nested forum hierarchy; importers currently flatten).
- Optional homepage link in the nav (for boards with a dedicated home page) → v0.6.
- Post signatures (per-user BBCode block appended to posts, with opt-out) → v0.7.
- Query batching pass (mention lookups, PM tab counts, board subselects).
- Login throttle that survives cookie drops (persistent/IP-based).
- Reply alerts to all thread participants (currently the starter only).
- Import re-run guard (retries currently duplicate).
- Email verification (activation links; gated posting) → v0.5.

## [0.2.0-beta.1] — 2026-10-08 (pre-release)
First public pre-release. Tinkerers welcome; not production-hardened yet.

### Added
- Core forum: categories, forums, topics, posts, BBCode, profiles, member list.
- SEO URLs (`/forum/slug.f1`, `/topic/slug.t1`, `/members/name.u1`) with canonicals, sitemap.
- Hook/filter plugin API with hello-world example.
- Trust & safety: reports + mod queue, move/split/merge, warnings, temp/perm bans, mod log, flood control.
- Register hardening: honeypot plus pluggable CAPTCHA (builtin math, Turnstile, hCaptcha, reCAPTCHA).
- Category/forum ordering, post editing with window, dark mode (light/dark/auto).
- Profile editor (bio, email, password), member badges, SVG logo.
- MySQL 8 support (dialect migrations), SQLite WAL mode, lazy guest sessions.

### Fixed (found by testing this pre-release)
- Web installer fatal (double require), installer lock vs empty-DB dead end.
- Moderation 500s from strict-types route params; canonical pagination; open redirects.
- View-count inflation; ghost topics now redirect to the new location.
