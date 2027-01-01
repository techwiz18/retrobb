# Developer changelog — RetroBB by techwiz.dad. Format follows keep-a-changelog loosely.

Internal changes for developers and contributors, release by release. For board administrator changes, see [CHANGELOG.md](CHANGELOG.md).

## [Unreleased]

## [1.0.4] - 2027-01-01

### Internal
- New `Auth::hasStaffPowers()` replaces `Auth::isMod()` on member routes;
  `ForumAccess::group()` answers `member` for staff who owe enrolment.
- `update_check()` returns `[latest, upToDate, newer]`; the choice of release
  lives in `Releases::scan()`.
- Versioning policy (ADR 0006): a minor release may raise the minimum PHP
  version, only to drop end-of-life versions and with notice in an earlier
  release; a patch release never does.

## [1.0.3] - 2027-01-01
### Internal
- Test suites share one persistent `mysql` client per database instead of a `docker exec` per query (~46ms each), cutting the full regression suite from ~9 minutes to under 3 minutes locally; the test board also sets `password_hash_test_fast` (bcrypt cost 4) so logins and account creation do not pay Argon2id's ~150ms per hash. Production boards keep Argon2id.
- `DeletedUser` now exposes the placeholder-identity reservation helpers (`isReservedName()`, `isReservedEmail()`, `importPlaceholderId()`, `setImportPlaceholderId()`, `generateEmail()`) and the canonical placeholder names and addresses; `isReservedName()` now also refuses an in-use placeholder name, and `DeletedUser::ensure()` generates its own sentinel address.
- `RememberToken::revokePresentedForOther()` drops a presented remember-me token that belongs to a different account on sign-in, and `RememberToken::revokeAllStrict()` deletes a member's tokens inside a caller's transaction.
- `Erasure::run()` accepts an optional `$stillPending` predicate checked against the locked member row; `ErasureResult::NOT_DUE` names that refusal and `PendingErasure::eraseDirect()` holds the per-member erasure lock around a direct AdminCP erase.
- `Mfa::VERIFY_THROTTLE_PREFIX` and `Mfa::ENROLL_THROTTLE_PREFIX` own the two-step verification throttle key prefixes shared by the sign-in challenge, step-up and erasure cleanup.
- `Board::stats()` accepts an optional viewer and an `$allForums` flag. Passing a viewer (null for a guest) scopes post and topic counts to the forums that viewer may see. Board-wide totals now require an explicit `$allForums = true`; the AdminCP dashboard passes it.

## [1.0.2] - 2026-12-31
### Internal
- Release announcements: drop the `Beta` title prefix now that RetroBB and OpenCredits are at 1.0; titles use `<tag> — <name>` or just `<tag>`. Body copy follows the release notes' Highlights in plain, human language.
- Added `PasswordReset::retire(int $userId)` to retire every unused reset token for an account; `EmailVerification` now records and checks the address a token was issued for (migration 036).

## [1.0.1] - 2026-12-28
### Internal
- The cPanel bench deploys configured and fresh package-root fixtures under a nested prefix (`/garden/board`, `/garden/forum`); `scripts/cpanelcheck.py` exercises the real root `.htaccess` for installer redirect, assets, routing, 404 and code/data forbid rules (#317).
- Add regression coverage for explicit `base_path` config precedence, reinstall preserving an existing `base_path`, unrecognized entry scripts, and the `public/` document-root root layout.
- Test SQL helpers reject database names outside `retrobb_[A-Za-z0-9_]+` before running SQL (issue #314).
- `hygienecheck` rejects PHP values inside inline `on*` event-handler attributes in `views/`, and the AdminCP theme colour picker uses a static sibling update instead of an interpolated handler id.
- Added the 2026-12-27 security audit report (`docs/security/audit-2026-12-27.md`) covering v1.0.0 at `14d6d03`: 1 High, 6 Medium and 14 Low findings, tracked as issues #290–#310.
- Agent-environment retro: `scripts/ticket-worktree.sh` accepts `--allow-dirty` (documented in `docs/agents/ticket-worker.md`) so an operator's uncommitted main-checkout work does not block worktree creation; `hygienecheck` rejects new empty catch blocks against a documented baseline; `doccheck` ignores `public_html/` and `www/` deployment examples; `_webtest.py` documents its `request()`/`session(follow=False)`/`sql(db=...)` helpers.
- Split the changelog into an admin-facing `CHANGELOG.md` and a developer-facing `DEVELOPER_CHANGELOG.md`: `internal` fragments assemble into the developer file, the rest into the admin file, and `doccheck --release` checks that both `[Unreleased]` sections are cut. The project website publishes both pages (Admin changelog and Developer changelog) from the allowlist, and `docs/ops/release.md` defines a sectioned release-notes template.
- README trimmed of old version history and stale notes, updated for the current 1.0 feature set and without a named AI model in the acknowledgements; the website Roadmap and Features pages match.
- Add `scripts/release-detector.py`, the offline-tested decision script that compares GitHub Releases bookmarks for RetroBB and OpenCredits, batches pending releases oldest-first into one session prompt, and outputs the next state without committing it until the prompt send is accepted.
- New `docs/ops/release-announcements.md` is the procedure for announcing RetroBB and OpenCredits releases: house style and BBCode rules, caps and condensation, posting through the live-only `release-hook` plugin and its retry matrix, failure issues and manual recovery, and the rollout, probes, secret rotation and off-switch runbook, including the route's security posture.
- Release-hook HTTP suite covers transactional record/topic rollback, soft-deleted and purged-topic repeats, duplicate-key concurrency and flood-window ordering; the live-only plugin re-checks the record before reporting `429` when a concurrent call commits (#16).
- Live-only `plugins/release-hook/` is carried forward by `scripts/build-live.sh`, accepted as site-only by `scripts/branchcheck.py`, excluded from the runtime set and release zips, and covered by `scripts/releasehooktest.py` (which materialises the plugin from `origin/live` and cleans up afterward) plus `scripts/livebuildtest.py`.
- The `POST /release-hook` route's security posture (shared-secret header, no session/CSRF, fixed config author and forums, setup-first 500 checks, 404 kill switches) is documented in `docs/security/release-hook.md` and the route-matrix plugin note.

## [1.0.0] - 2026-12-27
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

## [1.0.0-rc.1] - 2026-12-14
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

## [0.7.0-beta.1] - 2026-11-30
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
