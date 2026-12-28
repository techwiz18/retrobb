# RetroBB — agent workspace notes (read this first)

Pure-PHP forum (no framework). MIT. Production code + tests must stay green.

## Where things live

- **Working a ticket: read `docs/agents/ticket-worker.md` first.** It is the single source for worktree creation (`scripts/ticket-worktree.sh`), changelog fragments, commit trailers, gate cadence, the UI pass and done criteria.
- **Repo root is the directory containing this file.** Never use the old nested
  path inside RandomProjects.
- **Start from `origin/main`.** Fetch first, before reading workflow docs or
  scripts; the workspace can open detached at `live`, behind `origin/main`,
  or on a stale branch (check `git branch --show-current` and
  `git rev-list --count HEAD..origin/main`). When it lags, read docs/scripts
  from `origin/main` (`git show origin/main:<path>`) or use a fresh worktree
  cut from it; never "resume from HEAD".
- **The main checkout lives on the `workspace` branch** (a local branch cut from
  `origin/main`, never given a PR, so nothing deletes it). Keep it current with
  `git merge --ff-only origin/main`. Do ticket work in a worktree cut from
  `origin/main`, never by checking a PR branch out in the main checkout: PR
  branches are deleted when their PR closes and strand the checkout on a dead
  branch. `workspace` stays commit-free; ticket work belongs in a worktree (see
  `docs/agents/ticket-worker.md`). Local `main` cannot be used here; another
  worktree holds it.
- Confirm with `pwd` and `git remote -v` (must be techwiz18/retrobb) before any
  git operation. The parent RandomProjects dir is a different repo: never
  stage or commit outside this one.
- **Security artifacts:** `docs/security/audit-1.0.md` (audit method, findings,
  residual risk) and `docs/security/route-matrix.md` (every route; a new route
  adds a row, a new POST adds an `authzcheck` probe). What the board keeps and
  erases about members: `docs/privacy.md`.
- **Project website:** `site/` (static pages, see `site/README.md`) is built and
  checked by `sh scripts/sitecheck.sh` (python3 only, no board, not in
  `gate.sh`); CI runs it as its own step. Run it after touching `site/`, the
  published docs or `core/helpers.php`'s version.
- **AdminCP layout guard:** `scripts/admincheck.py` enforces one module per
  area and the exact route-to-action map. It checks controller source for
  `Settings::forPage` usage and recognized `theme_overrides` upsert patterns;
  these checks do not verify what actually persists.

## Running commands

- Run everything from the repo root. Dev scripts live in `scripts/`
  (`sh scripts/serve.sh`, `python3 scripts/smoke.py`); suites accept
  `RETROBB_TEST_BASE`.
- **Run the regression suite deterministically.** One namespace
  derives every name, so parallel worktrees cannot collide:
  `sh scripts/gate.sh <ns 0-99|auto> [suite…]` builds the throwaway board
  (`retrobb_<ns>`, `:81<ns>`, `retrobb-test-<ns>`) and runs the suites against
  the same values. `sh scripts/testenv.sh` alone
  only rebuilds the board; it takes no namespace argument (only
  `RETROBB_TEST_NS` or `--down`) and rejects anything else. Adding a migration?
  Read `docs/ops/migrations.md` first. HTTP suites: import `scripts/_webtest.py` (`session`, `get`, `post`,
  `csrf`, `login`, `sql`) instead of hand-rolling helpers.
  Defaults (no NS) are `retrobb_test` on :8081. Suites use `scripts/_harness.py`
  for PASS/FAIL + exit codes. This never touches the dev board (:8080) or
  `retrobb_live`.
- **Searching:** `storage/` holds throwaway boards and the upgrade cache; use
  the ripgrep-backed grep tool or exclude `storage/` in shell searches (`.ignore`
  covers ripgrep).
- **Start MySQL first:** `sh scripts/mysql-up.sh` (idempotent). Without it
  `gate.sh` and `testenv.sh` fail confusingly.
- **Gate lifecycle.** `gate.sh` removes its container and databases when it ends
  (`RETROBB_TEST_KEEP=1` keeps them), and the full
  run takes about four minutes: run it in the background. To poke a board by
  hand (browser, curl), run `sh scripts/testenv.sh`, then `. storage/test.env`
  (exported; written only for hand-run boards, each with its own config, so a
  gate can run beside one)
  and use the port it names (a bare `testenv.sh` is :8081, not the gate's
  `:81<ns>`); finish with `sh scripts/testenv.sh --down`.
- No host PHP: lint and test in Docker via `sh scripts/lint.sh` and
  `sh scripts/gate.sh <ns|auto> [suite…]`. Gate namespaces are shared across
  concurrent checkouts. **Use `auto` by default for concurrent work**: it
  reserves the lowest free namespace and prints it. A hand-picked one must be
  one no other worktree or running `retrobb-test-<ns>` container holds (a foreign container is refused, not
  adopted).

## Infrastructure (Docker)

- `retrobb` container → live board on :8080 (`scripts/serve.sh`, image
  `retrobb-php`, network `retrobb-net`).
- `retrobb-mailpit` → dev SMTP sink + inbox UI on :8025 (started by
  `serve.sh`; PHP `mail()` relays via msmtp — nothing leaves the machine).
- `retrobb-mysql` → MySQL 8, persistent via the `retrobb-mysql-data` volume
  (survives reboots/recreates). Databases: `retrobb_live` (USER DATA, never
  drop), `retrobb` (scratch for backend tests), `retrobb_wipe` (empty
  staging for installer tests).
- **cPanel parity:** `sh scripts/cpanel-bench.sh auto` runs Apache + the real `.htaccess` + the `deploy/cpanel.yml` copy (`docs/ops/cpanel-bench.md`). Run it after touching `.htaccess`, `deploy/`, the runtime set or `bin/migrate.php`.
- **UI changes:** run `sh scripts/gate.sh auto uipass` (the automated pass in `docs/ops/ui-pass.md`; CI also runs it).
- Test creds: admin/admin123; seeded members use password123.
- MySQL dev creds: host `retrobb-mysql`, user/pass `retrobb`/`retrobb`.
- `sh scripts/testenv.sh --down` removes the board in `storage/test.env` (container,
  databases, config, env file); prefix `RETROBB_TEST_NS=<ns>` for another one,
  such as a gate kept with `RETROBB_TEST_KEEP=1`. It refuses
  any database that is not a test one, so it cannot reach `retrobb_live`.

## Test discipline (learned the hard way)

- Write-tests mutate the DB: back up first, restore after, then re-verify.
  The user's live data is sacred. (For the regression suite, `scripts/testenv.sh`
  sidesteps this by using the disposable `retrobb_test` DB.)
- Suites must be **self-contained**: discover or create the ids they need, and
  clean up shared state (reports, bans) so they pass in any order. Hardcoding a
  fixture id or depending on another suite's leftovers fails against drifted
  databases.
- The test board runs with `opcache.enable=0` (`scripts/testenv.sh`), so config
  rewrites are visible on the next request. Do not add opcache revalidation
  sleeps; keep only waits that exercise real time.
- CLI suites run `php -r` snippets that mutate `$_SERVER` between calls in one
  process (`sessiontest` sets HTTPS on, then off, and expects both answers).
  Anything caching request state must key on the array, or those suites fail.
- The user tests concurrently in their browser — page-text counts race; assert
  on DB truth instead.
- `install.php` deletes itself on success (`unlink`, fallback to
  `storage/install.disabled.php.bak` outside `public/`); restore the
  name to re-test the wizard.
- **Check the branch before every commit** (`git branch --show-current`, not
  just before pushing), with `git status`. A deploy merge leaves you on
  `live`, and a feature commit there never reaches `main`.
- **Integrate ticket branches with `sh scripts/merge-ticket.sh <branch>`.** It
  refuses a dirty tree, a non-integration branch or an already-contained branch
  (error on stderr, exit 2), merges `--no-ff`, asserts the old tip is still an
  ancestor, and prints the new SHA. Treat a merge report's SHA as untrusted
  until `git rev-parse` agrees.
- **Clean up merged branches and worktrees** with `sh scripts/prune-merged.sh --help`
  (dry run by default; never `git branch -D` by hand).
- **Never leave a clone shallow** (`ls .git/shallow`; fix with
  `git fetch --unshallow`, never `--allow-unrelated-histories`). See
  `docs/ops/shallow-clone.md`.

## Current state

Pointers, not snapshots — these change every release:

- **Release:** `CHANGELOG.md` plus unassembled `changelog.d/` fragments and `git tag --sort=-v:refname | head -1`;
  the running version is `RETROBB_VERSION` in `core/helpers.php`.
- **Open work:** `gh issue list --state open` — the v1.0 milestone is the gate.
- **Suites:** discovered, not listed: `scripts/_suites.py` picks every
  `scripts/*.py` that imports `_harness` (exceptions named there); `runtests.py`
  runs them and `gate.sh` runs that. Deliberately not default: `avatartest`, `v2test`.
- **Roadmap:** README (v0.4→v0.7); changelog Ideas is the raw backlog.

Durable facts:

- `live` is GENERATED, never merged into: `sh scripts/build-live.sh [ref]`
  builds the next commit from the runtime set (`scripts/runtime-set.txt`,
  shared with the release zip) plus site-only files (`.cpanel.yml` from
  `deploy/cpanel.yml`, `DEPLOY.md`, `plugins/hub-shell/`,
  `plugins/release-hook/`), so cPanel never
  pulls agent notes, docs, scripts or tests. Deploy = push `live-build:live`,
  then cPanel **Update from Remote → Deploy**; the operator clicks that, not
  the agent.
- **Live proxy:** `docs/ops/proxy-cutover.md` is the runbook; the Worker lives
  in `techwiz18/techwiz-dad-hub`. After a deploy, run
  `sh scripts/livecheck.sh`.
- **`scripts/branchcheck.py` enforces the main/live invariant** (see
  *Branch discipline* below). Run `--remote` after any push. `--install-hook`
  installs thin wrappers around `scripts/pre-push.sh` and `scripts/pre-commit.sh`
  (edit those, no reinstall needed; `branchcheck` warns when an installed hook
  is not the current wrapper). The pre-commit one refuses commits on
  `workspace`.

## Branch discipline

`main` is protected — pushes need a branch + PR + approval + a green `suite`
check, so a direct `git push origin main` is rejected (`GH013`).

`live` is the generated deploy branch (see *Durable facts*). Never merge `main`
into it and never commit product code on it. Two rules, both checked by
`python3 scripts/branchcheck.py`:

1. **deploy** — live's runtime files equal `origin/main`'s. Advisory between
   releases: main is legitimately ahead until the next build.
2. **lean** — every file on live is in the runtime set or the site-only list
   (`.cpanel.yml`, `DEPLOY.md`, `plugins/hub-shell/`, `plugins/release-hook/`).
   Catches agent files or
   dev tooling reaching what cPanel pulls.

Integrate in a dedicated worktree (the `retrobb-integration` precedent), never
the main checkout: the user edits the main checkout concurrently, and
`merge-ticket.sh` refuses a dirty tree for exactly that reason. A spec ships
as one `integration/<spec>` branch and PR; a spec's "N pull requests" note is
advisory. After a feature-branch push, a `deploy` failure from
`branchcheck --remote` means the `live` build is pending — report it, don't
block the push.

The pre-push hook checks the pushed commit on a `live` push against both rules;
a `main` push only runs doccheck. Bypass one push with `--no-verify`. New
site-only files under `plugins/hub-shell/` or `plugins/release-hook/` need no
script edit; adding one elsewhere means adding it to `SITE_ONLY` and teaching
`build-live.sh` to carry it. A new runtime directory goes in
`scripts/runtime-set.txt` only.

### If `live` has extra files or has drifted

See `docs/ops/branch-recovery.md`. Rebuild with `scripts/build-live.sh`; never
fix it with another `--no-verify` push.

## Release packaging

See `docs/ops/release.md` before zipping or publishing anything. Build only
with `sh scripts/package-release.sh v<version>` from a clean tree.

## Agent skills

### Skills

Use the matching skill instead of improvising: `tdd` for features/fixes
test-first, `diagnosing-bugs` for anything broken or slow, `code-review`
before integrating, `domain-modeling` for `GLOSSARY.md`/ADR edits,
`resolving-merge-conflicts` mid-merge. If a skill you expect isn't listed,
search for it before assuming it is missing.

### Issue tracker

Issues live in this repo's GitHub Issues (`techwiz18/retrobb`). See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical labels, names unchanged. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Coding standards

Reviewers read `CODING_STANDARDS.md` for judgement rules that automated checks cannot cover.
