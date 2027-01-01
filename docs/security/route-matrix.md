# Route and authorization matrix

**Maintenance rule: every new route adds a row to this table in the same pull
request.** If the route changes state, add a probe to `scripts/authzcheck.py`;
the suite reads `public/index.php` and fails when a POST route has no probe.
If the route is read-only, add the row and the matching `readonly` /
`guardcheck` / `supertest` assertion. Removing a route removes its row.

Derived from `public/index.php` and the guards in each controller at the 1.0
audit freeze (commit `6a3736974563d532430f4ddb5c060ff2bf794835`, 2026-11-28).
Plugin routes are registered after this table and are not listed; see
*Plugin routes* below. The audit's findings and the go/no-go decision belong
in the audit report, not here.

## Tiers

| Tier | Guard | Meaning |
|---|---|---|
| `public` | none | No session required. Includes the auth forms; the guest-only ones redirect a signed-in visitor. |
| `public/guest` | `Csrf::verifyAnon()` | Sessionless preference switchers; the double-submit cookie is the only credential. |
| `member` | `Guard::requireLogin()` | Any signed-in account, plus the handler's feature and ownership policy. |
| `staff` | `Guard::requireModerator()` | Moderator or administrator. |
| `admin` | `Guard::requireAdmin()` | Administrator, super or not. A moderator is refused. |
| `super` | `Guard::requireSuper()` | Super administrator only. A non-super administrator is refused. |

## CSRF

| Value | Check | Used by |
|---|---|---|
| `session` | `Guard::csrf()` / `Guard::csrfThenReturn()` against `Csrf::token()` | 77 POST routes |
| `anon` | `Csrf::verifyAnon()` against the `retrobb_csrf` double-submit cookie | `POST /skin/...`, `POST /theme/...` |
| `—` | none | every GET |

Every POST route requires a token. A stale token renders the shared refusal
page (or flashes and returns) and the action never runs.

## Coverage

- **146 routes:** 67 GET, 79 POST.
- **Tiers:** public 30, public/guest 2, member 39, staff 28, admin 24, super 23.
- **CSRF:** 79/79 POST routes; 77 session tokens, 2 anonymous.
- **`authzcheck` column:** `yes` means `scripts/authzcheck.py` calls the
  pattern with no session, a member, a moderator, a non-super administrator
  and a super administrator, asserting the refusal or success at HTTP level
  and, for actions that really run, the stored row. Destructive super-only
  actions are driven with a stale token so the tier gate is proven without
  running them. `—` is a GET, covered by the read-only and guard suites.

| # | Method | Path | Handler | Tier | CSRF | authzcheck |
|---|--------|------|---------|------|------|------------|
| 1 | GET | `/` | HomeController::index | public | — | — |
| 2 | GET | `/forum/([^/]+)` | ForumController::show | public | — | — |
| 3 | GET | `/topic/([^/]+?)(/page-\d+)?` | TopicController::show | public | — | — |
| 4 | POST | `/topic/([^/]+)/reply` | TopicController::reply | member | session | yes |
| 5 | GET | `/new-topic/(\d+)` | TopicController::newForm | member | — | — |
| 6 | POST | `/new-topic/(\d+)` | TopicController::newSubmit | member | session | yes |
| 7 | POST | `/topic/(\d+)/(pinned\|locked)` | TopicController::toggleFlag | staff | session | yes |
| 8 | POST | `/topic/(\d+)/delete` | TopicController::delete | staff | session | yes |
| 9 | GET | `/topic/(\d+)/move` | TopicController::moveForm | staff | — | — |
| 10 | POST | `/topic/(\d+)/move` | TopicController::moveSubmit | staff | session | yes |
| 11 | GET | `/topic/(\d+)/split` | TopicController::splitForm | staff | — | — |
| 12 | POST | `/topic/(\d+)/split` | TopicController::splitSubmit | staff | session | yes |
| 13 | GET | `/topic/(\d+)/merge` | TopicController::mergeForm | staff | — | — |
| 14 | POST | `/topic/(\d+)/merge` | TopicController::mergeSubmit | staff | session | yes |
| 15 | GET | `/post/(\d+)/edit` | TopicController::editPostForm | member | — | — |
| 16 | POST | `/post/(\d+)/edit` | TopicController::editPostSubmit | member | session | yes |
| 17 | POST | `/post/(\d+)/delete` | TopicController::deletePost | member | session | yes |
| 18 | GET | `/post/(\d+)/report` | ReportController::reportForm | member | — | — |
| 19 | POST | `/post/(\d+)/report` | ReportController::reportSubmit | member | session | yes |
| 20 | POST | `/post/(\d+)/react` | ReactionController::toggle | member | session | yes |
| 21 | GET | `/alerts` | AlertController::index | member | — | — |
| 22 | GET | `/pm` | PmController::inbox | member | — | — |
| 23 | GET | `/pm/sent` | PmController::sent | member | — | — |
| 24 | GET | `/pm/trash` | PmController::trash | member | — | — |
| 25 | GET | `/pm/drafts` | PmController::drafts | member | — | — |
| 26 | GET | `/pm/draft/new` | PmController::draftForm | member | — | — |
| 27 | POST | `/pm/draft/new` | PmController::draftSubmit | member | session | yes |
| 28 | GET | `/pm/draft/(\d+)` | PmController::draftForm | member | — | — |
| 29 | POST | `/pm/draft/(\d+)` | PmController::draftSubmit | member | session | yes |
| 30 | POST | `/pm/draft/(\d+)/discard` | PmController::draftDiscard | member | session | yes |
| 31 | GET | `/pm/new` | PmController::newForm | member | — | — |
| 32 | POST | `/pm/new` | PmController::newSubmit | member | session | yes |
| 33 | GET | `/pm/(\d+)` | PmController::show | member | — | — |
| 34 | POST | `/pm/(\d+)/delete` | PmController::delete | member | session | yes |
| 35 | GET | `/mod` | ModController::index | staff | — | — |
| 36 | GET | `/mod/reports` | ReportController::queue | staff | — | — |
| 37 | GET | `/mod/report/(\d+)/resolve` | ReportController::resolveForm | staff | — | — |
| 38 | GET | `/mod/report/(\d+)/warn` | ReportController::warnForm | staff | — | — |
| 39 | POST | `/mod/report/(\d+)/handle` | ReportController::handle | staff | session | yes |
| 40 | POST | `/mod/report/(\d+)/delete-post` | ReportController::deletePost | staff | session | yes |
| 41 | POST | `/mod/report/(\d+)/warn-author` | ReportController::warnAuthor | staff | session | yes |
| 42 | GET | `/mod/bans` | ModController::bans | staff | — | — |
| 43 | GET | `/register` | AuthController::registerForm | public | — | — |
| 44 | POST | `/register` | AuthController::registerSubmit | public | session | yes |
| 45 | GET | `/login` | AuthController::loginForm | public | — | — |
| 46 | POST | `/login` | AuthController::loginSubmit | public | session | yes |
| 47 | GET | `/forgot-password` | AuthController::forgotForm | public | — | — |
| 48 | POST | `/forgot-password` | AuthController::forgotSubmit | public | session | yes |
| 49 | GET | `/reset-password` | AuthController::resetForm | public | — | — |
| 50 | POST | `/reset-password` | AuthController::resetSubmit | public | session | yes |
| 51 | POST | `/logout` | AuthController::logout | public | session | yes |
| 52 | GET | `/members` | ProfileController::index | public | — | — |
| 53 | GET | `/settings/profile` | ProfileController::settingsForm | member | — | — |
| 54 | POST | `/settings/profile` | ProfileController::settingsSubmit | member | session | yes |
| 55 | GET | `/members/([^/]+)` | ProfileController::show | public | — | — |
| 56 | POST | `/members/(\d+)/warn` | ProfileController::warn | staff | session | yes |
| 57 | POST | `/members/(\d+)/ban` | ProfileController::ban | staff | session | yes |
| 58 | POST | `/members/unban/(\d+)` | ProfileController::unban | staff | session | yes |
| 59 | GET | `/admin` | Admin\MaintenanceAdminController::index | admin | — | — |
| 60 | GET | `/admin/maintenance` | Admin\MaintenanceAdminController::maintenancePage | super | — | — |
| 61 | GET | `/admin/settings` | Admin\SettingsAdminController::settingsPage | super | — | — |
| 62 | GET | `/admin/theme` | Admin\ThemeAdminController::themePage | super | — | — |
| 63 | POST | `/admin/theme/save` | Admin\ThemeAdminController::saveTheme | super | session | yes |
| 64 | POST | `/admin/theme/reset/(classic\|midnight\|silver)` | Admin\ThemeAdminController::resetSkin | super | session | yes |
| 65 | POST | `/admin/theme/reset-all` | Admin\ThemeAdminController::resetAll | super | session | yes |
| 66 | GET | `/admin/features` | Admin\SettingsAdminController::featuresPage | super | — | — |
| 67 | POST | `/admin/features` | Admin\SettingsAdminController::saveFeatures | super | session | yes |
| 68 | GET | `/admin/import` | ImportController::form | super | — | — |
| 69 | GET | `/admin/plugins` | Admin\PluginsAdminController::pluginsPage | super | — | — |
| 70 | POST | `/admin/plugin/([A-Za-z0-9_-]+)` | Admin\PluginsAdminController::pluginToggle | super | session | yes |
| 71 | POST | `/admin/plugin/([A-Za-z0-9_-]+)/uninstall` | Admin\PluginsAdminController::pluginUninstall | super | session | yes |
| 71a | POST | `/admin/plugins/upload` | Admin\PluginsAdminController::pluginUpload | super | session | yes |
| 71b | POST | `/admin/plugins/catalog` | Admin\PluginCatalogsAdminController::add | super | session | yes |
| 71c | POST | `/admin/plugins/catalog/remove` | Admin\PluginCatalogsAdminController::remove | super | session | yes |
| 71d | POST | `/admin/plugins/catalog/refresh` | Admin\PluginCatalogsAdminController::refresh | super | session | yes |
| 71e | POST | `/admin/plugins/catalog/install` | Admin\PluginCatalogsAdminController::install | super | session | yes |
| 71f | POST | `/admin/plugins/catalog/update` | Admin\PluginCatalogsAdminController::update | super | session | yes |
| 72 | POST | `/admin/import/test` | ImportController::test | super | session | yes |
| 73 | POST | `/admin/import/run` | ImportController::run | super | session | yes |
| 74 | GET | `/admin/spam` | Admin\SettingsAdminController::spamPage | super | — | — |
| 75 | GET | `/admin/structure` | Admin\StructureAdminController::structurePage | admin | — | — |
| 76 | GET | `/admin/bans` | Admin\UsersAdminController::bansPage | admin | — | — |
| 77 | GET | `/admin/users` | Admin\UsersAdminController::usersPage | admin | — | — |
| 78 | GET | `/admin/modlog` | Admin\MaintenanceAdminController::modlogPage | admin | — | — |
| 79 | GET | `/admin/reports` | ReportController::queue | staff | — | — |
| 80 | GET | `/admin/report/(\d+)/resolve` | ReportController::resolveForm | staff | — | — |
| 81 | GET | `/admin/report/(\d+)/warn` | ReportController::warnForm | staff | — | — |
| 82 | POST | `/admin/settings` | Admin\SettingsAdminController::saveSettings | super | session | yes |
| 83 | POST | `/admin/add-forum` | Admin\StructureAdminController::addForum | admin | session | yes |
| 84 | POST | `/admin/add-category` | Admin\StructureAdminController::addCategory | admin | session | yes |
| 85 | POST | `/admin/user/(\d+)/group` | Admin\UsersAdminController::setGroup | super | session | yes |
| 86 | POST | `/admin/user/(\d+)/super` | Admin\UsersAdminController::superToggle | super | session | yes |
| 87 | POST | `/admin/category/(\d+)/move/(up\|down)` | Admin\StructureAdminController::moveCategory | admin | session | yes |
| 88 | GET | `/admin/category/(\d+)/edit` | Admin\StructureAdminController::editCategoryForm | admin | — | — |
| 89 | POST | `/admin/category/(\d+)/rename` | Admin\StructureAdminController::renameCategory | admin | session | yes |
| 90 | POST | `/admin/category/(\d+)/delete` | Admin\StructureAdminController::deleteCategory | admin | session | yes |
| 91 | POST | `/admin/forum/(\d+)/move/(up\|down)` | Admin\StructureAdminController::moveForum | admin | session | yes |
| 92 | GET | `/admin/forum/(\d+)/edit` | Admin\StructureAdminController::editForumForm | admin | — | — |
| 93 | POST | `/admin/forum/(\d+)/rename` | Admin\StructureAdminController::renameForum | admin | session | yes |
| 94 | POST | `/admin/forum/(\d+)/delete` | Admin\StructureAdminController::deleteForum | admin | session | yes |
| 95 | POST | `/admin/unban/(\d+)` | Admin\UsersAdminController::unban | admin | session | yes |
| 96 | POST | `/admin/migrate` | Admin\MaintenanceAdminController::runMigrate | super | session | yes |
| 97 | POST | `/admin/repair-html` | Admin\MaintenanceAdminController::repairHtml | super | session | yes |
| 98 | GET | `/sitemap\.xml` | SitemapController::xml | public | — | — |
| 99 | GET | `/sitemap\.xsl` | SitemapController::xsl | public | — | — |
| 100 | GET | `/search` | SearchController::index | public | — | — |
| 101 | POST | `/skin/([a-z0-9]+)` | closure (skin switcher) | public/guest | anon | yes |
| 102 | POST | `/theme/(light\|dark\|auto)` | closure (theme switcher) | public/guest | anon | yes |
| 103 | GET | `/viewtopic\.php` | closure (legacy topic redirect) | public | — | — |
| 104 | GET | `/login/mfa` | MfaController::challengeForm | public | — | — |
| 105 | POST | `/login/mfa` | MfaController::challengeSubmit | public | session | yes |
| 106 | GET | `/settings/security` | MfaController::securityPage | member | — | — |
| 107 | POST | `/settings/security/enroll` | MfaController::startEnrollment | member | session | yes |
| 108 | GET | `/settings/security/enroll` | MfaController::enrollmentPage | member | — | — |
| 109 | POST | `/settings/security/enroll/confirm` | MfaController::confirmEnrollment | member | session | yes |
| 110 | GET | `/settings/security/stepup` | MfaController::stepUpForm | member | — | — |
| 111 | POST | `/settings/security/stepup` | MfaController::stepUpSubmit | member | session | yes |
| 112 | POST | `/settings/security/remove` | MfaController::removeCredential | member | session | yes |
| 113 | POST | `/settings/security/regenerate` | MfaController::regenerateCodes | member | session | yes |
| 114 | GET | `/settings/security/passkey/new` | MfaController::passkeyNewForm | member | — | — |
| 115 | POST | `/settings/security/passkey/new` | MfaController::passkeyAdd | member | session | yes |
| 116 | GET | `/admin/security` | Admin\SettingsAdminController::securityPage | super | — | — |
| 117 | POST | `/admin/user/(\d+)/mfa-reset` | Admin\UsersAdminController::mfaReset | super | session | yes |
| 118 | POST | `/admin/security/app-key` | Admin\SettingsAdminController::generateAppKey | super | session | yes |
| 119 | GET | `/admin/forum/(\d+)/permissions` | Admin\StructureAdminController::permissionsForm | admin | — | — |
| 120 | POST | `/admin/forum/(\d+)/permissions` | Admin\StructureAdminController::savePermissions | admin | session | yes |
| 121 | GET | `/verify-email` | AuthController::verifyEmailPage | public | — | — |
| 122 | POST | `/verify-email` | AuthController::verifyEmailSubmit | public | session | yes |
| 123 | POST | `/verify-email/resend` | AuthController::resendVerification | member | session | yes |
| 124 | POST | `/admin/user/(\d+)/verify` | Admin\UsersAdminController::verifyUser | admin | session | yes |
| 125 | POST | `/topic/(\d+)/restore` | TopicController::restore | staff | session | yes |
| 126 | POST | `/topic/(\d+)/purge` | TopicController::purge | staff | session | yes |
| 127 | POST | `/post/(\d+)/restore` | TopicController::restorePost | staff | session | yes |
| 128 | POST | `/post/(\d+)/purge` | TopicController::purgePost | staff | session | yes |
| 129 | GET | `/mod/topics/bulk` | ModController::bulkForm | staff | — | — |
| 130 | POST | `/mod/topics/bulk` | ModController::bulkSubmit | staff | session | yes |
| 131 | POST | `/settings/export` | ExportController::download | member | session | yes |
| 132 | GET | `/admin/user/(\d+)/erase` | Admin\UsersAdminController::eraseForm | admin | — | — |
| 133 | POST | `/admin/user/(\d+)/erase` | Admin\UsersAdminController::erase | admin | session | yes |
| 134 | GET | `/login/erasure` | ErasureController::pendingPage | public | — | — |
| 135 | POST | `/login/erasure` | ErasureController::pendingCancel | public | session | yes |
| 136 | GET | `/erase-account/cancel` | ErasureController::cancelLinkPage | public | — | — |
| 137 | POST | `/erase-account/cancel` | ErasureController::cancelLinkSubmit | public | session | yes |
| 138 | GET | `/settings/erase` | ErasureController::settingsForm | member | — | — |
| 139 | POST | `/settings/erase` | ErasureController::settingsSubmit | member | session | yes |
| 140 | GET | `/admin/erasures` | Admin\UsersAdminController::erasuresPage | admin | — | — |
| 141 | POST | `/admin/erasures/(\d+)/run` | Admin\UsersAdminController::runErasure | admin | session | yes |
| 142 | GET | `/login/passkey` | MfaController::passkeySignInOptions | public | — | — |
| 143 | POST | `/login/passkey` | MfaController::passkeySignIn | public | session | yes |
| 144 | POST | `/admin/forum/(\d+)/permissions/staff-only` | Admin\StructureAdminController::staffOnlyPosting | admin | session | yes |
| 145 | GET | `/erase-account/now` | ErasureController::nowLinkPage | public | — | — |
| 146 | POST | `/erase-account/now` | ErasureController::nowLinkSubmit | public | session | yes |
| 147 | POST | `/settings/security/codes/dismiss` | MfaController::dismissCodes | member | session | yes |

## Notes

- **Self-service erasure (#189).** `/settings/erase` is member-tier and also
  needs the password and, for an enrolled member, `MfaController::requireRecent`.
  `/login/erasure` is public but needs the `erasure_cancel` session state that
  only a verified sign-in of a Pending erasure sets: password plus factor, or a
  passkey sign-in (both end in `AuthController::completeSignIn()`).
  `/erase-account/cancel` and `/erase-account/now` are public and the single-use
  emailed token is the credential (a GET only shows the confirm button); each
  link has its own token and its own per-address throttle for wrong ones. Any
  dispatched request may also, at most once an hour board-wide and after the
  response, erase members whose 14 days have ended (`PendingErasure::sweep()`).
  `GET /admin/erasures` is admin-tier and, as a side effect, erases
  members whose 14 days have ended; `Run now` on a staff member needs a super
  admin.

- **Step-up and credential routes.** `/settings/security/*` POSTs and the
  enrollment GET (`GET /settings/security/enroll`), `/admin/security*`,
  `/admin/user/N/mfa-reset`, direct member erasure
  (`GET`/`POST /admin/user/N/erase`), super-tier group and super grants
  (`POST /admin/user/N/group`, `/admin/user/N/super`), plugin management
  (`POST /admin/plugins/upload`, `/admin/plugin/NAME`,
  `/admin/plugin/NAME/uninstall`) and catalog management
  (`POST /admin/plugins/catalog*`), settings and theme saves
  (`POST /admin/settings`, `/admin/features`, `/admin/theme/*`), the importer
  (`POST /admin/import/*`), maintenance (`POST /admin/migrate`,
  `/admin/repair-html`), and the profile email/password POSTs
  carry the tier guard plus `MfaController::requireRecent` (step-up).
  `/login/mfa` is public but needs an `mfa_pending` session;
  `POST /login/passkey` is public and the single-use challenge plus a
  user-verified assertion from a stored credential, with its user handle, is the
  credential (every failure is one generic refusal, counted by the per-IP
  sign-in throttle); `/verify-email`
  is public and the single-use token is the credential.
- **Session-state GETs (re-audit 2026-12-14).** `GET /login/mfa`,
  `/settings/security/stepup`, `/settings/security/passkey/new` and
  `/settings/security/enroll` write a WebAuthn challenge or enrollment state
  into the session (`GET /login/passkey` does the same for the login page and
  returns 404 on an insecure Board URL); `GET /settings/security` consumes the one-time
  `mfa_new_codes` display (Low, see audit R-5).
- **No destructive GET.** Four GETs write a read marker or cache, not security
  state: `/topic/...` bumps `topics.views`, `/alerts` marks the viewer's alerts
  read, `/pm/{id}` marks that message read, and `/admin` refreshes the cached
  update-check row. `scripts/readonly.py` pins the accepted set.
- **Per-record policy sits under the tier.** Post edit/delete use
  `Moderation::postActionError` (ownership, edit/delete window, staff-post
  shield, locked topic); PM and draft reads/writes are scoped to the acting
  user; the report queue takes a row lock; warn/ban use the staff-target
  shield. The matrix records the primary guard; the handler enforces the
  record rule after it.
- **Deletes are hides (#65).** `POST /topic/{id}/delete` and
  `POST /post/{id}/delete` set the row's `deleted` flag; only the staff
  `restore`/`purge` routes remove content for good. Purging is refused unless
  the row is already hidden, so a purge never refunds the counters twice.
- **Bulk actions (#66).** `GET /mod/topics/bulk` is the confirm step and
  `POST` applies one batch in a single transaction: a refusal on any topic
  rolls the whole batch back. The selection is capped at `topics_per_page`,
  every selected topic must be visible to the actor, and a move destination
  must pass `ForumAccess::allowed(..., START)` — the same check as a
  single-topic move.
- **`/admin/reports` and `/admin/report/{id}/...` are staff, not admin.** They
  are the shared moderation queue with AdminCP chrome. A moderator may use
  them; a non-super administrator may not use the super-only routes.
- **Plugin routes.** A plugin registers its own routes through the `routes`
  hook after the core table, and core wins collisions. The plugin owns its
  route's authorization; the plugin code is trusted once installed. A plugin
  shipping a privileged route must document its own tier and test it. The
  live-only `plugins/release-hook/` route `POST /release-hook` uses a
  shared-secret header instead of a session/CSRF token and fixed config author
  and forums; see [release-hook.md](release-hook.md).
- **Installer.** `public/install.php` is outside the front controller and
  deletes itself after a successful install. It is covered by
  `scripts/installcheck.py` and the audit's installer section, not by this
  router table.
- **Auth forms.** `POST /register`, `/login`, `/login/mfa`, `/forgot-password`,
  `/reset-password`, `/verify-email` and `/logout` are public by tier, but every
  POST requires a session token. `authzcheck` drives a stale-token POST for each
  session type and asserts no account, reset token or logout happened; the full
  flows live in `scripts/sessiontest.py`.

## Adding a route

1. Add the `$r->get(...)` / `$r->post(...)` line in `public/index.php`.
2. Add a row here with the narrowest tier that fits and the CSRF mechanism.
3. Call the shared guard first in the handler; never write a refusal by hand
   (`scripts/guardcheck.py` enforces the seam).
4. Add the `authzcheck` probe for a POST route, or explain in the pull request
   why the route is not sensitive enough to drive. For a GET, add the
   read-only or render assertion.
5. Run `sh scripts/gate.sh <ns> authzcheck readonly guardcheck supertest`.
