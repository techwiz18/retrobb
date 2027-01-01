# RetroBB 1.0 security audit

**Reviewed commit:** `f06a142733f09f72aa1bfb0b476956fa69b120cc` (`spec/agent-ready-1-30`)
**Initial review:** `6a3736974563d532430f4ddb5c060ff2bf794835`
**Audit dates:** 2026-11-28 — initial review at `6a37369`, independent challenge at
`813b4b18`, re-verification at `f06a1427`
**Auditor:** fresh-context security reviewer (read-only; product code unchanged
during the review)
**Ticket:** issue #13 — 1.0 security audit

RetroBB's 1.0 surface was reviewed end to end at the code freeze: 103 routes
(51 GET, 52 POST), authentication and sessions, authorization seams, output
encoding, input handling, CSRF, host and proxy trust, secrets, abuse controls,
response headers, dependencies and the installer/upgrade path. The review found
no Critical issue and one High (legacy stored HTML still rendered as raw HTML on
boards upgraded from pre-C1 releases). The High and all five original Mediums
are fixed; the two follow-ups introduced by the fixes are closed or recorded
(NEW-2 fixed, NEW-3 accepted), and nine Lows are fixed or accepted in writing.
A fresh-context reviewer reproduced the High independently, found the first
repair incomplete, and re-verified the second repair at the reviewed commit.
The route surface is maintained as
[`docs/security/route-matrix.md`](route-matrix.md).

---

## Scope and exclusions

**In scope:** core application code; the router and every route; controllers;
models; views and templates; the AdminCP; the web installer; CLI scripts
reachable from the web; the shipped plugin example; configuration defaults and
the shipped web-server snippets.

**Out of scope:** the host OS, PHP runtime, MySQL server and web-server
configuration beyond the shipped snippets; third-party plugin code (the plugin
trust boundary is documented, not sandboxed); load, performance and
denial-of-service testing beyond the abuse controls; a paid third-party
penetration test or compliance certification; dependency CVE scanning (there
are no Composer/npm runtime dependencies to scan).

---

## Method

The audit walked twelve areas in the ticket's order:

1. Route inventory and authorization
2. Authentication and sessions
3. Authorization seams
4. Output encoding
5. Input handling
6. CSRF
7. Host, redirect and proxy trust
8. Secrets and configuration
9. Abuse controls
10. Response headers
11. Dependencies and supply chain
12. Installer and upgrade

Evidence came from reading the source at the reviewed commit and from HTTP and
database probes against the disposable board `retrobb_60` on `:8160`. The
proxy-trust probes used a throwaway database copy and a temporary container so
the shared board's configuration was never changed. `retrobb_live` was not
touched; every probe row was removed.

The route inventory was generated from `public/index.php` and the guards in the
handlers, not from memory. The result is the maintained
[route and authorization matrix](route-matrix.md): **103 routes — 51 GET, 52
POST; 52/52 POST routes are CSRF-protected; no destructive state-changing GET
exists; no unguarded privileged handler was found; no raw IDOR was found.**
Per-record policy (PM/draft ownership, post edit/delete windows, staff shields,
report row locks) sits under the route tier and is recorded in the matrix.
`scripts/authzcheck.py` drives the matrix, so a new POST route without a probe
fails the suite rather than relying on review.

---

## Re-running this audit

Split by area, never one mega-pass. Dispatch one fresh-context reviewer per
section of the method above, each reading only the files its area needs and
writing its rows and findings to a shared findings file; past roughly 150k
tokens a reviewer stops connecting a suspicious line to a missing guard, which
is the judgement this work depends on. Then one fix pass works from the findings
file, and a fresh-context challenger attempts every Critical/High reproduction
and re-verifies the repair path before sign-off. A green suite is evidence for
the finding it covers; the challenge is what turns "fixed" into "verified" — the
first challenge of this audit caught H1 only half-fixed while its suite was
green.

## Findings

### Summary

| ID | Severity | Status | Finding |
|----|----------|--------|---------|
| H1 | High | **Fixed** | Legacy stored HTML rendered raw on upgraded boards (stored XSS) |
| M1 | Medium | **Fixed** | Moderator could merge or split a super-admin's topic |
| M2 | Medium | **Fixed** | Moderator could lift a super-issued sanction on staff |
| M3 | Medium | **Fixed** | Password change/reset left other ordinary sessions valid |
| M4 | Medium | **Fixed** | Canonical-host exemption checked header presence, not value |
| M5 | Medium | **Fixed** | No route-tier regression gate; hookcheck fixture coupling |
| NEW-2 | Medium (operational) | **Fixed** | M4's value check broke `host:port` and custom proxy headers |
| L1 | Low | **Fixed** | Numeric public slugs returned 500 instead of 404 |
| L2 | Low | **Accepted** | No registration or search rate limit |
| L3 | Low | **Fixed** | CSRF retry echoed a password-reset bearer token |
| L4 | Low | **Fixed** | `X-Powered-By` not removed by the front controller |
| L5 | Low | **Accepted** | Root-docroot `.htaccess` does not block `views/` or `plugins/` |
| L6 | Low | **Accepted** | Example plugin does a global string replace over rendered HTML |
| L7 | Low | **Accepted** | Read-marker GETs are CSRF-triggerable |
| L8 | Low | **Fixed** | Session strict mode/cookies-only were host defaults |
| L9 | Low | **Accepted** | No CSP or HSTS by design |
| NEW-3 | Low | **Accepted** | Widened handler detector false-positives on innocent quoted values |

No Critical findings were confirmed.

### H1 — Legacy stored HTML was still rendered raw on upgraded boards

**Status:** Fixed

- **Surface:** `core/PostBody.php:26-32` (display chose stored HTML unless the
  row looked structurally stale), `core/HtmlRepair.php:37-68` (hostility
  detector) and `:197` (targeted repair skipped rows the detector missed);
  reachable through `views/topic/show.php:47` and `views/pm/show.php:6`.
- **Impact:** a board upgraded from a release before the C1 bare-`[url]` fix can
  still hold attacker-planted `body_html`. Viewing the post or PM executes it in
  the viewer's session; an administrator viewing the topic lets the attacker act
  with admin authority. New posts and fresh installs were already safe.
- **Fix:** `PostBody::display()` re-renders stored HTML that
  `HtmlRepair::looksSuspicious()` flags, and escapes it when the row has no
  BBCode source. The detector now treats whitespace, `/`, a closing quote and
  `=` as attribute boundaries, so the executable adjacency forms
  (`<img src="x"/onerror=…>`, `<img src="x"onerror=…>`, `<img/src=…>`) are
  caught on display **and** by the targeted repair, which shares the detector.
- **Regression tests:** `scripts/vulntest.py:160-215` seeds legacy post and PM
  rows (spaced and adjacency forms, plus a no-source row) and asserts the
  payloads never reach the topic or PM page; `scripts/postbodycheck.py:73-111`
  covers the three adjacency forms, the no-source escape, legitimate angle
  brackets/`[code]`, and the targeted repair; `scripts/rebuildcheck.py:136-144`
  pins the repair of adjacent and malformed tags.

### M1 — A moderator could merge or split a super-admin's topic

**Status:** Fixed

- **Surface:** `controllers/TopicController.php:236` (split), `:274` (merge),
  shared rule at `:372-378`; previously merge/split had no staff-topic check
  even though `delete` refused the same action at `:175`.
- **Impact:** a moderator could delete (absorb) a topic authored by a super
  admin, performing the destructive action the delete endpoint reserves for
  super admins, or gut a staff topic with split.
- **Fix:** delete, split and merge share `staffTopicGuard()`: another staffer's
  topic is super-admin territory for every destructive action.
- **Regression test:** `scripts/modflow.py:170-178` — a mod is refused on merge
  and split of a super's topic, the topic and its posts survive, and the same
  mod can still merge a member topic.

### M2 — A moderator could lift a super-issued sanction on staff

**Status:** Fixed

- **Surface:** `models/Moderation.php:84-104` (`unban()` had no target-tier
  policy), `controllers/ProfileController.php:119-134` and
  `controllers/Admin/UsersAdminController.php:69-78`.
- **Impact:** a moderator could undo a sanction only a super admin was allowed
  to impose, restoring a staff account's access — the same boundary `ban()` and
  `warn()` already enforced.
- **Fix:** `Moderation::unban()` resolves the target group and the actor's super
  state through `staffContext()`/`staffTargetRefused()` and returns `-1` before
  the update; both callers flash the shared refusal.
- **Regression test:** `scripts/modflow.py:422-438` — another mod is refused and
  `lifted_at` stays null, while a super can still lift a staff ban;
  `scripts/authzcheck.py:539-551` covers a mod lifting a member ban.

### M3 — Password change/reset did not invalidate other ordinary sessions

**Status:** Fixed

- **Surface:** `core/Auth.php:95` and `:234-243`; remember-me tokens were
  already revoked on password change and reset.
- **Impact:** a stolen session cookie survived the victim's password change or
  email reset, so account recovery did not evict the attacker.
- **Fix:** the session stores a SHA-256 fingerprint of the credential it was
  minted with; `validateSession()` compares it with the fresh row, logs out on
  mismatch, and adopts the current fingerprint once for sessions that predate
  it. A legacy phpass hash upgrade re-mints the fingerprint instead of logging
  the user out.
- **Regression test:** `scripts/sessiontest.py:506-519` — the acting browser
  stays logged in, other ordinary sessions are evicted and cannot post, and
  remember-me cookies cannot resume after a password change.

### M4 — Canonical-host exemption checked the forwarded header's presence, not its value

**Status:** Fixed

- **Surface:** `core/helpers.php:240-278`, with the documented nginx example in
  `docs/reverse-proxy.md`.
- **Impact:** under the documented `proxy_set_header X-Forwarded-Host $host`
  setup, `$host` is client-controlled, so `Host: evil.example` was forwarded as
  `X-Forwarded-Host: evil.example` and the trusted peer skipped the canonical
  host 301. The app's own URLs never used the request Host, so the impact was
  serving the board under an attacker-chosen host/phishing, not token theft.
- **Fix:** the exemption requires the configured header's first comma-separated
  value to be the Board URL's host (or `host:port` when the Board URL names
  that port), plus proxy proof: a direct peer in `trusted_proxy_ips` or a
  matching high-entropy credential compared with `hash_equals()`. The proxy
  contract — set, never append; the host header carries the canonical host —
  is documented in `docs/reverse-proxy.md` and `config.example.php`.
- **Compatibility:** an empty `trusted_proxy_ips` trusts nobody. A proxy whose
  source address is shared or unstable uses a credential instead; the explicit
  `trust_legacy_proxy_header` flag preserves the old value-only exemption for
  one release as a migration path. A malformed list still fails closed.
- **Regression test:** `scripts/hostcheck.py:184-215` covers the exploit value,
  canonical host, `host:port`, wrong port, first-value wins, and untrusted peer.

### M5 — No route-tier regression gate; hookcheck fixture coupling

**Status:** Fixed

- **Surface:** no authorization suite existed, and `scripts/hookcheck.py`
  asserted "no flash-error anywhere" while acting as a shared fixture account.
- **Impact:** a new route with a wrong tier, or a regression like M1/M2, could
  ship without a failing test; the warning banner made the hook suite
  non-deterministic.
- **Fix:** `scripts/authzcheck.py` drives all 52 POST routes with five sessions
  (none, member, moderator, non-super administrator, super), asserting the
  documented tier at HTTP level and stored truth for actions that actually run;
  421 tier checks in total. Destructive super-only actions are driven with a
  stale token so the tier gate is proven without running them. The suite is in
  `scripts/runtests.py:41` and has a static check that fails when a POST route
  has no probe. `scripts/hookcheck.py:107-118` now uses a fresh probe member, so
  inherited warnings cannot fail the run.
- **Regression test:** `scripts/authzcheck.py` itself, plus
  `scripts/hookcheck.py`.

### NEW-2 — M4's value check broke `host:port` and custom proxy headers

**Status:** Fixed (introduced by the M4 repair and closed in the same batch)

- **Surface:** `core/helpers.php:240-278`, `docs/reverse-proxy.md`,
  `config.example.php`, `CHANGELOG.md`.
- **Impact:** a deployment using `board_url` with a non-default port and nginx
  `$http_host`, or a proxy-generated shared-secret header, fell into a redirect
  loop. The security fix was correct but its compatibility contract was not
  documented.
- **Fix:** `host:port` is accepted when it matches the Board URL's port, and the
  docs/config now state that the header carries the canonical host and must be
  set, not appended. Custom shared-secret headers are explicitly unsupported.
- **Regression test:** `scripts/hostcheck.py:203-215` — `host:port` succeeds
  when the Board URL names that port; a wrong port still redirects.

### L1 — Numeric public slugs returned 500 instead of 404

**Status:** Fixed

- **Surface:** `core/Router.php:40-100`; every pure-digit capture was cast to
  `int`, but the public handlers are typed `string` under `strict_types=1`.
- **Impact:** `GET /forum/123`, `/topic/123`, `/members/123` returned 500
  (availability/error hygiene, not an auth bypass).
- **Fix:** `core/Router.php:84-98` casts a digit capture only when the handler
  parameter's reflected type is `int`.
- **Regression test:** `scripts/smoke.py:58-64` — the three URLs return 404.

### L2 — No registration or search rate limit

**Status:** Accepted

- **Surface:** `controllers/AuthController.php:77-96`,
  `controllers/SearchController.php:11-31`.
- **Impact:** registration and search can be driven harder than login, PM and
  post actions, which all have throttles. The default CAPTCHA provider is a
  honeypot a bot can ignore.
- **Why accepted:** registration is CSRF-protected and CAPTCHA-gated; search is
  read-only and page-capped; registration creates an ordinary member account
  with no privilege. The cost is availability/spam, not authorization or data
  loss, so it is below the ticket's release-blocking bar. The missing per-IP
  buckets are carried with the abuse-control work; revisit if registration spam
  is observed.

### L3 — CSRF retry re-rendered the password-reset token

**Status:** Fixed

- **Surface:** `core/Guard.php:39` and `:119`; the retry page repeats submitted
  fields, and `token` was not in `SECRET_FIELDS`.
- **Impact:** a stale-token POST to `/reset-password` repeated the 64-hex bearer
  token in the hidden fields. Same-user echo of a token already in the page URL,
  but a reset token is a secret.
- **Fix:** `token` (and the existing password/captcha secrets) are never echoed
  back.
- **Regression test:** `scripts/sessiontest.py:178-181` — a stale reset POST
  must not contain the bearer token.

### L4 — `X-Powered-By` was not removed by the front controller

**Status:** Fixed

- **Surface:** `public/index.php:82`.
- **Impact:** low-value fingerprinting; the installer already removed it.
- **Fix:** `header_remove('X-Powered-By')` before output.
- **Regression test:** `scripts/smoke.py:17-18`.

### L5 — Root `.htaccess` did not block `views/` or `plugins/`

**Status:** Accepted

- **Surface:** `.htaccess:9-11` denies config/core/controllers/models/
  migrations/bin/docker/scripts/storage/lang but not `views/` or `plugins/`.
- **Impact:** if the repository root is the document root, a direct request to a
  view or plugin PHP file runs outside the front controller (fatal or partial
  output; no secret read was found). The shipped nginx snippet points at
  `public/`, which avoids the issue entirely.
- **Why accepted:** `public/` is the supported document root. The root-docroot
  arrangement is a shared-hosting convenience guarded by `.htaccess`, and a
  direct view/plugin request does not expose configuration or bypass
  authorization. Add `views|plugins` to the deny list when the root-docroot
  layout is next touched; until then the operator-facing docs point at `public/`.

### L6 — Example plugin does a global string replace over rendered HTML

**Status:** Accepted

- **Surface:** `plugins/hello-world/bootstrap.php:13` replaces every `RetroBB`
  in `post_body_html`, including inside `href` attributes.
- **Impact:** the replacement can break out of an attribute with fixed
  `<b style=…>` markup. Not script execution, and the example is excluded from
  release zips by `scripts/package-release.sh`.
- **Why accepted:** it is documentation/example debt, not a shipped runtime
  path, and the injected markup is fixed. The example should filter text nodes
  or stop post-processing HTML when the plugin API's display hooks are next
  revised; third-party plugins remain a documented trust boundary.

### L7 — Read-marker GETs are CSRF-triggerable

**Status:** Accepted

- **Surface:** `controllers/AlertController::index`, `PmController::show`,
  `TopicController::show` (view bump), and the admin update-check cache.
- **Impact:** a cross-site GET can clear unread badges or inflate a view count.
  No authorization, content or security state changes.
- **Why accepted:** the behaviour is intentional and already recorded; the
  `readonly` suite pins the accepted set so a future destructive GET fails the
  gate. Moving "mark read" to POST is a UI change with no security payoff that
  outweighs the churn.

### L8 — Session fixation hardening was host-default

**Status:** Fixed

- **Surface:** `core/Auth.php:52-56`.
- **Impact:** `session.use_strict_mode` and `session.use_only_cookies` are PHP
  defaults on hardened hosts, not every host. Login and remember-resume already
  regenerate the id, so this was defence-in-depth.
- **Fix:** both are set at session boot when the host allows it.
- **Regression test:** `scripts/sessiontest.py:429-431` asserts the ini values
  after boot.

### L9 — No CSP or HSTS

**Status:** Accepted

- **Surface:** response headers in `public/index.php:80-84`.
- **Impact:** no defence-in-depth against injected script or protocol
  downgrade. HSTS is deployment-specific, and a CSP would break the shipped
  skins, inline event handlers and third-party CAPTCHA scripts.
- **Why accepted:** a documented decision, not a bug. Start with
  `Content-Security-Policy-Report-Only` and prove the shipped skins/plugins
  before enforcing; add HSTS at the web server when HTTPS is mandatory.

### NEW-3 — Widened detector false-positives on innocent quoted values

**Status:** Accepted (display-only, introduced by the H1 repair)

- **Surface:** `core/HtmlRepair.php:50` — the widened attribute boundary
  (`[\s/"'=]`) matches `/on…=` inside a quoted attribute value.
- **Impact:** for a legacy row with **no BBCode source** containing text such as
  `<a href="https://example.com/one=2">` or `class="one=2"`, display escapes the
  markup instead of preserving it, and targeted repair skips the row (empty
  source). It escapes rather than executes, and there is no data loss; rows with
  BBCode source re-render to the same correct HTML.
- **Why accepted:** the failure is cosmetic, affects only legacy no-source rows,
  and the alternative (a parser-aware detector) is larger than the 1.0 fix.
  Revisit if legacy rich-HTML rows without a BBCode source turn out to matter.

---

## Independent challenge

The report was not signed off on self-review alone.

- The first fresh-context reviewer, at `813b4b18`, re-ran the M1–M4
  reproductions and confirmed them fixed, but found H1 **incomplete**: the
  exact reported payload was neutralised, yet `<img src="x"/onerror=…>` and
  `<img src="x"onerror=…>` still executed, and the targeted repair shared the
  same whitespace-only detector. The review also found NEW-2, an operational
  regression in the M4 fix. That reviewer returned **NO-GO**.
- H1 was re-fixed at `cfc86f4` (attribute-boundary detection shared by display
  and repair), and NEW-2 was closed by accepting `host:port` and documenting the
  proxy contract. A second fresh-context reviewer then retested at
  `f06a1427`: nine hostile legacy forms in posts and nine in PMs rendered clean
  (no marker, no live handler, no `javascript:`/`data:` URL), the no-source row
  was escaped, the targeted repair rewrote all nine forms in both tables, and
  stored rows were unchanged by display. M4 was retested on an isolated copy
  with `board_url=https://board.example:8443`; canonical host and `host:port`
  served, forged host/port redirected, first comma value won, path and query
  preserved.
- The second reviewer's verdict was **GO for 1.0**, with NEW-3 recorded as the
  only new item (Low, accepted above). The retest asserted on actual HTTP
  responses with an HTML5-style tokenizer; it did not run a hosted browser or
  the full suite, because the shared board's config is rewritten by `gate.sh`.

The findings were re-fixed and re-verified, not waived.

---

## Residual risk

- **Plugin code runs with full application privileges.** It is trusted once
  installed and enabled; the manifest check prevents a misnamed copy, not a
  malicious plugin. There is no plugin sandbox.
- **Plugin install and update add a trust boundary (#68).** A super
  administrator can put plugin code on disk from an uploaded zip or from an
  operator-added catalog (`docs/plugin-catalogs.md`). Catalog URLs and zip
  downloads must be HTTPS (redirects too), and a download is installed only if
  its SHA-256 equals the catalog entry's. That protects against transit
  tampering and corrupt or partial downloads. It does **not** protect against a
  malicious or compromised catalog operator, who publishes both the zip and its
  digest; this is why catalogs are added by the operator and none is
  preconfigured. An uploaded zip has no digest: its trust is the super
  administrator's own act. Mitigations that do hold: every new route is
  super-only behind CSRF (matrix rows 71a-71f, each POST probed by `authzcheck`);
  zips are unpacked to a staging folder under `storage/` with path-traversal,
  symlink, entry-count and size checks and validated like a hand-copied plugin
  before being moved in; install and update never enable, load or run the
  plugin's code, so a staged plugin stays inert until the super administrator
  enables it; installs, updates and refusals are mod-logged. Fetches are
  time- and size-limited, and the board sends no member data to a catalog. The
  remaining risk is the operator enabling code they have not read.
- **Catalog and zip fetches are not SSRF-filtered beyond the scheme (#68).**
  An `https://` catalog or zip URL that names localhost, a private range or a
  cloud metadata address is not blocked, and DNS rebinding (a public name that
  later resolves to a private address) is not defended against. A super
  administrator who adds such a catalog gets a blind status oracle (the page
  shows "reachable", an HTTP status or a parse error, never the response body).
  Accepted: catalogs are added only by a super administrator, none is
  preconfigured, and the same person can already run plugin code. The
  `catalog_allow_http_private` config key additionally permits plain `http://`
  to loopback and private literals; it is test-only, weakens this control, and
  must never be set on a real board (`plugincheck` proves it is refused when
  unset).
- **The board trusts its database.** A SQL write primitive is game over; the
  application's controls assume the database content is what earlier versions
  of the app wrote.
- **Shared-hosting file permissions are outside the application.** `config.php`
  is written with default permissions; the operator must harden the account,
  document root and backups. The shipped `.htaccess`/nginx snippet are the
  supported baseline, not a server audit.
- **The handler detector is a denylist, not an HTML5 parser.** The adjacency
  fix closes the known serialisations; a future parser-level evasion is
  possible. The full **Rebuild post/PM HTML** tool (not the targeted repair) is
  the remedy, because it re-renders from BBCode without trusting stored HTML.
- **Operators upgrading from pre-C1 betas should run Rebuild post/PM HTML
  once.** Display now neutralises hostile legacy rows automatically, but the
  rebuild removes the stored payload rather than escaping it on every view.
  See `docs/ops/upgrade.md`.
- **No CSP** because shipped skins and plugin hooks use inline styles/scripts,
  and **no HSTS** because HTTPS is deployment-specific. Both are documented
  decisions with a report-only CSP as the next step.
- **No rate limit on registration or search** (L2). Availability/spam risk,
  accepted for 1.0.

---

## Re-audit 2026-12-14 — `f06a142` → `064d99b`

**Delta:** 294 commits, 221 files (+18k/−2k), 27 new routes (130 total: 60 GET,
70 POST; the matrix is current and `authzcheck` probes every POST). New surface
the original audit never saw: TOTP/passkey MFA (`MfaController`, `Mfa`,
`Totp`, `WebAuthn`, `Cbor`, `Crypto`, `AppKey`, migrations 021–023), per-forum
permissions (`ForumAccess`, 025/027), email verification (026), soft deletion
(028), bulk moderation, `ImageStore`/`ImagePolicy`, the importer guard,
`ProxyTrust`, `Migrator`/`Bootstrap` and the theme/settings admin split.
**Method:** two fresh-context read-only reviews (standards axis against this
document and `CODING_STANDARDS.md`; spec axis against the audit claims, route
matrix, changelog and issues). Findings are from code reading; none were
reproduced against a running board. No Critical or High was found.

**Prior findings:** H1, M1–M5, NEW-2, L1, L3, L4, L8 still hold; L2 is
unchanged but costlier (registration now sends mail, see R-3); L5–L7, L9 and
NEW-3 remain accepted. Stale citations: headers and `X-Powered-By` moved to
`core/Bootstrap.php`, host trust to `core/ProxyTrust.php`, session options to
`Auth::configureSession()`, `authzcheck` is `runtests.py:46`. The route counts
quoted above (103 / 52) describe `f06a142` only; current counts are in the
matrix.

| ID | Severity | Status | Finding |
|----|----------|--------|---------|
| R-1 | Medium | **Fixed** | Remember-me cookie bypasses the second factor and survives MFA enrolment/reset (`Auth::rememberResume` → `login()`; `Mfa::resetForUser`/`activateTotp` never `RememberToken::revokeAll`). Makes the migration-023 claim in `docs/ops/mfa.md` false for remember-me cookies. |
| R-2 | Medium | **Fixed** | Changing the email keeps `email_verified`, needs no current password; with forgot-password a hijacked session can take over the account (`User::updateProfile`). |
| R-3 | Low–Medium | **Fixed** | Verification mail unthrottled (`EmailVerification::issue`, `resendVerification`); with R-2 it mails arbitrary addresses. |
| R-4 | Medium | **Fixed** | MFA gate fails open on a DB error (`Mfa::hasAnyCredential` returns false in `catch Throwable`); violates "security defaults fail closed". `ForumAccess::load` likewise falls back to defaults (opens every forum). |
| R-5 | Low | **Fixed** | `GET /settings/security` consumes the one-time recovery-code display; session-state GETs listed in the matrix. **Fixed** (#359). |
| R-6 | Low | **Fixed** | MFA code attempts throttled per IP+account only; no per-account counter. **Fixed** (#360). |
| R-7 | Low | **Fixed** | Staff powers reached through member routes (edit/delete others' posts, view hidden content) skip the MFA enrolment gate (`Moderation::postActionError`, `TopicController::show`). **Fixed** (#361). |
| R-8 | Low | **Fixed** | Forum permissions: reply/start do not imply view; breadcrumb ancestors of a hidden parent leak its name; `/viewtopic.php` and reactions distinguish missing from hidden (existence oracle); move/merge/bulk destinations check start/reply only. **Fixed** (#362). |
| R-9 | Low | **Fixed** | Soft-deleted posts/topics remain editable, reportable and reactable by non-staff; alerts show hidden titles; merging a hidden source un-hides its posts. **Fixed** (#363). |
| R-10 | Low | **Fixed** | First-factor enrolment needs no step-up or password (spec-level; a stolen session can enrol its own factor). **Fixed** (#364). |
| R-11 | Low | **Fixed** | Importer builds its DSN from an unvalidated host (DSN injection, port-scan oracle); source credentials kept in session until finished. Super-only. **Fixed** (#365). |
| R-12 | Low | Informational | `trust_legacy_proxy_header` and `AppKey::write` (web process rewrites `config.php`, super + step-up) are new trust decisions added after the audit; constant AAD in `Crypto`; `Csrf::anonToken` Secure flag uses raw `$_SERVER['HTTPS']`; uploaded images are stored as-is without `nosniff`; `upgrade.md` omits `public/logos/`. **Fixed** (#366): `nosniff`, the Secure flag and the upgrade guide; the rest is informational. |

R-1 to R-4 were fixed after this review: `Mfa::resetForUser`/`activateTotp`/
`addPasskey` revoke remember tokens and `Auth::rememberResume` refuses an
enrolled account; an email change requires the current password, unverifies
the address and mails a new link; `EmailVerification::issue` caps three per
account per hour; `Mfa::credentialState()` is tri-state (sign-in refuses,
enrolment is demanded, remember-me does not resume on an unknown answer) and
`ForumAccess` hides every forum when its table cannot be read. Regression
tests: `sessiontest` section 9 (R-1 verified to fail without the fix, R-2,
R-3); the R-4 paths are covered by review only. R-5 to R-12 were fixed later; each row names its issue.

Fixed after this review: issue #160 (stop consulting `HTTP_REFERER`) now reads
the header through one blessed `Guard::refererPath()` helper.

**Verified clean:** every new POST has CSRF and a matching tier; prepared
statements throughout; `Guard::localPath` covers every `next`/`return`
target; WebAuthn origin/RP ID come from `board_url`, challenges are
single-use, credential lookups are scoped by `user_id`; TOTP replay and
recovery-code claims are conditional updates; tokens are hashed and
single-use; theme values are validated; upload names are generated and types
come from `getimagesize`.

## Go / no-go

**GO for 1.0.**

- No open Critical or High finding. The one High (H1) is fixed on both the
  display and repair paths and was re-verified by an independent reviewer at
  the reviewed commit.
- Every fix has a regression test: H1 in `vulntest`/`postbodycheck`/
  `rebuildcheck`; M1/M2 in `modflow`; M3 and L3/L8 in `sessiontest`; M4 and
  NEW-2 in `hostcheck`; M5 in `authzcheck`/`hookcheck`; L1/L4 in
  `smoke`; L2, L5, L6, L7, L9 and NEW-3 are accepted with the reasons above.
- The exit-criteria suites are green at `f06a1427`: `vulntest`, `hostcheck`,
  `guardcheck`, `readonly`, `viewstrict`, `supertest`, `sessiontest` and
  `authzcheck`, run on a disposable namespace against the reviewed commit.
- #8's proxy-trust half shipped at the audit base (`6a37369`) and is part of
  this batch; M4 and NEW-2 finish the header-value and `host:port` contract,
  and `docs/reverse-proxy.md` states the trust model.
- The route matrix is the maintained artifact: 103 routes, 52/52 POSTs
  CSRF-protected, no destructive GET, no unguarded privileged handler, and
  `authzcheck` fails a new POST route without a probe.
