# 💾 RetroBB — the old-school forum, reborn

**RetroBB** is free, open-source forum software with the soul of the early-2000s
internet — gradient title bars, postbit profiles, BBCode, the works — rebuilt
from scratch with modern code underneath. No accounts to create, no cloud to
join, no monthly bill: you host it, you own it.

MIT licensed. Made with nostalgia by [techwiz.dad](https://techwiz.dad).

---

## 🚦 Status

RetroBB **1.0 is in release-candidate soak**: the v1.0 feature set is built
and security-audited, and is being tried on a real board before the 1.0.0 tag.
The [v1.0 readiness checklist](https://github.com/techwiz18/retrobb/milestone/1)
tracks what's left. Known gaps:

- **Open audit findings:** the low-severity items R-5 to R-12 in the
  [1.0 security audit](docs/security/audit-1.0.md) are still open, as is
  `HTTP_REFERER` handling ([#160](https://github.com/techwiz18/retrobb/issues/160)).
- **Importers** handle phpBB 3.x, SMF 2.x and MyBB 1.8. They flatten
  sub-forums deeper than the board allows and skip polls, attachments, PMs,
  bans, avatars, and permissions (the same for all three sources).
  Retries are safe: an import remembers what it already created, so re-running
  a stopped or finished import skips those rows.
- **Avatars** need the GD extension to resize; without it, uploads that exceed
  the size caps are rejected, not scaled.
- **Back up first.** Upgrades are drop-in (migrations only add and never
  overwrite your settings), but dump the database and copy `config.php` anyway.

---

## ✨ What's inside

**The retro stuff**
- Classic board index → forums → topics → posts, just like you remember
- Three built-in skins: **Classic**, **Midnight**, and **Silver**
- Light / Dark / Auto theme that follows your device
- BBCode (`[b]`, `[quote]`, `[code]`, `[url]`, …), postbit mini-profiles, member list

**The modern comforts**
- SEO-friendly URLs (`/topic/welcome-to-retrobb.t1`) that survive renames
- Quiet by default: fast pages, no tracking, no ads, mobile-friendly basics
  (a 760px layout — still improving, see [#1](https://github.com/techwiz18/retrobb/issues/1))
- Alerts, mentions, reactions, and private messages (with drafts, trash,
  and reply threading) — every one toggleable board-wide in AdminCP → Features
- Opt-in **Remember me** (30 days, sliding) for your own device; ordinary
  sessions keep their configured idle and absolute limits
- Real "new post" markers: per-user read tracking, not just recent activity
- Search across titles and bodies; importers from phpBB and SMF
- Forgot-password flow, user post deletes (configurable window), bare URLs link themselves
- Two-step verification (MFA): authenticator apps (enrollment shows a QR
  code) with recovery codes, optional passkeys, and an opt-in enforcement
  policy for staff or the whole board — see
  [docs/ops/mfa.md](docs/ops/mfa.md)
- Registration spam protection: invisible honeypot, built-in human check,
  or plug in Cloudflare Turnstile / hCaptcha / reCAPTCHA
- Moderation done right: reports + mod queue, warnings, temp/perm bans,
  move/split/merge topics, full mod log
- Community plugins via a simple hooks system (see `plugins/hello-world/` in
  the repo — the example is not included in release zips)

---

## 🚀 Install it (5 minutes)

**You need:** any shared host or VPS with **PHP 8.1+** and **MySQL 8+**
(or MariaDB 10.6+), with **InnoDB required** — it is the only engine
RetroBB supports, because the schema needs foreign keys and transactions.

**Option A — shared hosting (e.g. cPanel):**
1. Download the latest zip from the
   [releases page](https://github.com/techwiz18/retrobb/releases).
2. In cPanel → File Manager, open `public_html` and upload the zip there, then
   **Extract** it. Browse to your domain: the installer starts itself. (If
   your host lets you point the domain at a subfolder instead, aim it at the
   inner `public` folder — stricter, since forum code and data then live
   above the web root. Either layout works.)
3. Click through the installer: database details → board + look → features →
   owner account. It creates a starter category, forum, and welcome thread,
   then disables itself when done — no cleanup needed. Go make some boards!

**Option B — local test drive:**
```bash
git clone https://github.com/techwiz18/retrobb.git
cd retrobb
cp config.example.php config.php   # then edit it with your MySQL details
php bin/migrate.php --seed
php -S localhost:8000 -t public public/router.php
# open http://localhost:8000
```
The trailing `public/router.php` matters: without it the built-in server
404s pretty URLs like `/topic/...`. Migrations need `config.php` to exist,
so copy it first.

**Prefer the command line?** Copy `config.example.php` to `config.php` and fill
in your MySQL details (or set the `RETROBB_MYSQL_*` environment variables),
then run `php bin/migrate.php --seed` (a git clone only: release zips leave out
the demo seeder, `bin/seed.php`, so run `php bin/migrate.php` there).

**Behind nginx or another reverse proxy?** See
[docs/reverse-proxy.md](docs/reverse-proxy.md) for the trust model, the
`trusted_proxy_ips` and proxy-credential settings, and a worked nginx example.

---

## 🧭 First steps after installing

1. **Confirm your admin account.** The installer asks for the owner username,
   email, and password on the last page — that's the account you log in with,
   and it's already a super admin. (The command-line test drive in Option B is
   the exception: it seeds `admin` / `admin123`, which you should change
   immediately.) Either way, if you want a different password later: click your
   name in the top bar → *Edit profile* → Change password.
2. **Make your boards.** AdminCP → **Structure**: add categories and forums,
   then order them with the ↑ ↓ buttons.
   - **Staff-only posting** (an announcements forum everyone can read): in
     Structure, edit the forum, choose **Permissions**, then press
     **Staff-only posting**. It sets Member “Start topics” to Block and, where a
     parent forum blocks Mod or Admin, sets theirs to Allow. Nothing else
     changes, so a Block already set on this forum for Mod or Admin stays; the
     page warns you, and you set theirs to Allow and save.
     Members can still read and reply.
   - That is different from a hidden forum, which a viewer may not view at
     all: to hide one from guests and members, set View to Block for Guest and
     Member.
3. **Set your Board URL.** AdminCP → **Settings** → Board URL. Optional, but
   leave it blank and the dashboard nags you: it drives canonical links, the
   sitemap, and the fallback mail sender.
4. **Set a mail sender.** AdminCP → **Settings** → Mail sender. Password resets
   need it. RetroBB sends with PHP's plain `mail()`, so some hosts want it set
   explicitly.
5. **Pick your look.** The switcher in the top bar changes your own skin
   instantly; set the board default in AdminCP → **Features** (Classic,
   Midnight, Silver — plus Light/Dark/Auto themes).
6. **Turn on spam protection.** AdminCP → **Spam protection**. Start with the
   built-in human check; add Turnstile / hCaptcha / reCAPTCHA keys when you go
   public.
7. **Appoint moderators.** AdminCP → **Users** → set someone's group to `mod`.
8. **Back up.** Dump MySQL regularly (`mysqldump retrobb > backup.sql`) and keep
   a copy of `config.php` somewhere safe.

---

## 🔐 Two-step verification (MFA)

MFA is optional per member and off board-wide until you change the policy. An
account can enroll an authenticator-app (TOTP) credential, keep ten single-use
recovery codes, and optionally add passkeys. Password sign-in is password plus
a factor; a passkey can also sign you in on its own (see *Sign in with a
passkey* below), and every account keeps its password.

- **Enroll:** click your name → *Edit profile* → *Authenticator apps and
  recovery codes* → **Add authenticator app**. Scan the shown QR code with
  your app — or open *Can't scan? Enter this key* for the text key and
  `otpauth://` link — and confirm a live code. Ten recovery codes appear
  once — store them.
- **Sign in with a passkey:** on a secure Board URL the login page has a
  **Sign in with a passkey** button. Pick a passkey on your device; no
  username, password or code follows, and it satisfies the two-step policy for
  everyone, staff included. Only passkeys added after this feature can sign
  in; older ones stay second-factor only until you add them again. Lost your
  device? Your password plus a recovery code still works.
- **Sign in:** enter your password, then a code from your app, a recovery code,
  or an enrolled passkey. Five bad proofs in fifteen minutes pause the
  challenge for fifteen minutes.
- **Passkeys** need HTTPS or localhost as the **Board URL** (AdminCP →
  Settings). On a plain-HTTP board the Security page says so and authenticator
  apps keep working.
- **Enforcement** is off by default. AdminCP → **Security** (super
  admins) can require MFA for administrators, for all staff, or for every
  account. An unenrolled account the policy names is sent to its security
  page, kept off staff pages (staff policies) or unable to post
  (`everyone`) until it enrolls, and sees a reminder banner everywhere.
- **Lost device?** Use a recovery code. With none left, a super admin uses
  **Reset MFA** in AdminCP → Users — logged in the mod log and never against
  their own account. A password reset never clears MFA.
- **Upgrading?** A fresh install gets an `app_key` automatically. An existing
  board can have a super admin generate one in **AdminCP → Security** (it is
  written into `config.php`; an unwritable file shows the line to paste), or add
  it to `config.php` (or set `RETROBB_APP_KEY`) by hand. Without a key, members
  see only "Two-step verification isn't available on this board yet" and the
  rest of the board, including password-only sign-in, is unaffected.
- **Sole super admin?** Keep your recovery codes off the board: nobody can
  reset your MFA for you.

Setup, recovery and policy details: **[docs/ops/mfa.md](docs/ops/mfa.md)**.

---

## ❓ FAQ

**Is it really free?** Yes — MIT license. Use it, modify it, sell hosting for
it. No catch.

**Do I need to know code?** No. If you can unzip a file and use cPanel, you can
run RetroBB. The code part is only for people who want to build plugins.

**Can I move my old phpBB/SMF/MyBB board over?** Yes —
AdminCP → Import handles phpBB 3.x, SMF 2.x and MyBB 1.8, and walks you
through a test run before anything is written. Polls, attachments, PMs, bans,
avatars and permissions are not carried over.

**Does it work on phones?** Partly. A mobile layout kicks in at 760px and
covers the basics, but responsiveness is still being worked on — topic titles
can run too wide on narrow screens
([#1](https://github.com/techwiz18/retrobb/issues/1)).

**Will members stay signed in?** Ordinary sessions last the configured idle
window (30 minutes by default) and never longer than the absolute limit
(7 days). Ticking **Remember me** keeps that one browser signed in for 30 days
of activity, reissuing the cookie on each visit; the box is unchecked by
default, so a shared computer is never remembered by accident. Signing out,
changing the password, resetting it by email, or being banned revokes the
remembered browsers. Reuse of a rotated cookie revokes them all. Sessions live
in `storage/sessions`, so keep `storage/` writable by the web server.

**How do I update?** Back up first (database dump + a copy of `config.php`),
then delete everything **except** `config.php`, `storage/`, `plugins/`, and
`public/avatars/` — your plugins, uploaded avatars, and stored data live in
those. Upload the new release over what remains, then update the database:
one click in AdminCP → Maintenance (“Database updates”), or `php bin/migrate.php`
over SSH. Your posts, users, and settings stay put: migrations only ever add,
and the settings seeder never overwrites. The full backup, verification and
rollback sequence is in [Upgrading an existing board](docs/ops/upgrade.md).

**Something broke?** Check that `storage/` is writable by the web server, and
look at the PHP error log. Still stuck?
[Open an issue](https://github.com/techwiz18/retrobb/issues).

---

## 🧩 For developers

```
retrobb/
  core/        Router, DB, Auth, BBCode, Hooks, Captcha…
  controllers/ One per area (Forum, Topic, Admin, …)
  models/      Board, Topic, Post, User, Report, Moderation
  views/       Plain PHP templates, no build step
  public/      Web root (index.php, .htaccess, assets)
  migrations/  Plain SQL, one dialect (MySQL 8 / MariaDB)
  plugins/     Drop-in extensions
```

**Plugins in 30 seconds** — add a folder in `plugins/` with a `plugin.json`
and a `bootstrap.php`. The manifest declares an `id` equal to the folder
name:

```json
{
  "id": "my-plugin",
  "version": "0.1",
  "description": "What it does",
  "author": "you"
}
```

```php
use RetroBB\Core\Hooks;
Hooks::add_action('footer', fn() => print('Hello from my plugin!'));
Hooks::add_filter('post_body_html', fn($html) => $html); // transform post HTML
// Batch-preload per-user data once per page (contexts: home, forum, topic,
// members, search, messages) before the rows render:
Hooks::add_action('page_users', function (string $context, array $userIds) { /* one query */ });
// A member was erased (their account is already gone; $oldUserId is their former
// id): purge whatever your plugin stored about them. Runs after the erasure has
// committed; a callback that throws is logged and reported but cannot undo it
// or stop other plugins' callbacks.
Hooks::add_action('member_erased', function (int $oldUserId) { /* delete your rows */ });
// A member downloads their data: add your own named section. $sections holds the
// plugin sections so far (core's own are not editable here); return it with yours
// added, as plain arrays/strings/numbers (it is written as JSON). A callback that
// throws is skipped and listed under "skipped_plugins" in the file, by callback
// name only.
Hooks::add_filter('member_export', function (array $sections, int $userId): array {
    $sections['my-plugin'] = ['favourites' => []]; // read your rows for $userId
    return $sections;
});
```

`id` must match the folder name exactly; a renamed copy fails validation
instead of loading twice. A manifest without `id` is accepted for one release
only, uses the folder name and is flagged as legacy in AdminCP — add the field
before the next release. New folders stay disabled until a super administrator
enables them in AdminCP, and a valid plugin's migrations still run while it is
disabled, so enabling takes effect immediately. Existing plugins stay enabled
after the one-time database backfill.

A super administrator can also upload a plugin zip, or install and update from
a catalog they add under AdminCP, Plugins; either way the plugin arrives
disabled. Authors: see [docs/plugin-catalogs.md](docs/plugin-catalogs.md) for
the zip layout, catalog format and how to compute the digest.

**Contributing:** bug reports and pull requests welcome. PHP 8.1+ (tested on
8.1 and 8.3). The `scripts/` folder has the regression suites; `vulntest.py` covers 48 security checks.
Run them all against a fresh, seeded board (needs Docker — the dev stack in
`scripts/`):

```sh
sh scripts/testenv.sh        # fresh canonical DB + board on :8081
python3 scripts/runtests.py  # every suite, in any order; exit 1 on failure
```

`testenv.sh` rebuilds a throwaway `retrobb_test` database (migrate + seed) and
leaves your real boards alone; point the suites elsewhere with
`RETROBB_TEST_BASE` (and `RETROBB_TEST_DB` for the DB-truth checks). CI
(`.github/workflows/ci.yml`) runs the same suite plus PHP lint, the docs check,
and the main/live branch invariant on every push and pull request.

Every route is classified by who may reach it in the
[route and authorization matrix](docs/security/route-matrix.md). A new route
adds a row there and, when it changes state, a probe to
`scripts/authzcheck.py` — the suite fails if a POST route has no probe. The
1.0 surface was reviewed in the [1.0 security audit](docs/security/audit-1.0.md):
scope, findings with status, residual risk and the go/no-go decision.

---

## 🗺 What's next

**Shipped**

- **v0.4** — search across titles and bodies, phpBB 3.x / SMF 2.x importers,
  forgot-password account recovery
- **v0.5** — moderation & admin: ModCP bans page, staff shields, super-admin
  tier, unban notes, ban expiry states; avatars (upload or link, admin caps,
  auto-resize); subpath deployment behind a reverse proxy; security pass
  (installer hardening, login throttle, secure session cookies, single redirect
  choke point); version stamp + update check; mobile wrapping fixes
- **v0.6** — plugin API (hooks, routes, lifecycle, uninstall), AdminCP-kept mod
  queue, mobile finish (360px, last-post cells), and the audit hardening

**Current pre-release — `1.0.0-rc.2`**

The 1.0 release candidate. It adds a security re-audit with fixes (remember-me
and second factor, email changes, verification-mail limits, fail-closed
permission checks), an upgrade fix for MyISAM-default hosts (common on cPanel),
and a leaner release zip that leaves out dev-only files.

It carries everything from the 0.7 betas. Two-step verification, complete:
authenticator apps, recovery codes, optional passkeys, step-up on sensitive
changes, scan-to-enrol QR codes, an AdminCP enrolment overview, `app_key`
provisioning for existing boards, and the `off` / `admins` / `staff` /
`everyone` policy.

The v1.0 feature floor: email verification that gates posting, per-forum
permissions by group, recoverable soft deletions, bulk moderation, maintenance
mode, sub-forums with inherited permissions, an optional homepage nav link, and
imports that are safe to re-run. Drop-in upgrade — run the database updates
from AdminCP after uploading.

**Next**

- **1.0.0** — the final tag, once the candidate has soaked and the UI pass
  is clean 🎉
- **After 1.0** — platform: plugin directory (zip upload and catalog install,
  update and removal from AdminCP are built; an official hosted catalog is
  not), API, translations, post signatures; appearance customization beyond the shipped skins

Vote on features in [issues](https://github.com/techwiz18/retrobb/issues).

## 📄 License

MIT — see [LICENSE](LICENSE).

## 🙏 Acknowledgments

RetroBB is human-directed and human-reviewed: the design calls, the scope, and
every merge decision are mine. Most of the code, docs, and test coverage were
pair-programmed with AI assistants through [OpenCode](https://opencode.ai) —
primarily **Muse Spark**, with other models used for audit and review passes.

That makes it a young project, so treat it like one: review what changes before
you trust it, keep backups, and report what breaks.
