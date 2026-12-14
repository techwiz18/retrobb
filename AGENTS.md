# RetroBB — agent workspace notes (read this first)

Pure-PHP forum (no framework). MIT. Production code + tests must stay green.

## Where things live

- **Repo root is the directory containing this file** (dedicated workspace; moved
  here from inside RandomProjects on 2026-10-08). NEVER use the old nested path.
- **Start from `origin/main`.** Fetch first and branch from `origin/main`; the
  workspace can open detached at `live` or on a stale local branch.
- **The main checkout lives on the `workspace` branch** (a local branch cut from
  `origin/main`, never given a PR, so nothing deletes it). Keep it current with
  `git merge --ff-only origin/main`. Do ticket work in a worktree cut from
  `origin/main`, never by checking a PR branch out in the main checkout: PR
  branches are deleted when their PR closes and strand the checkout on a dead
  branch. A skill that says "commit to the current branch" still gets a
  worktree: `workspace` stays commit-free. Local `main` cannot be used here;
  another worktree holds it.
- Always confirm with `pwd` and `git remote -v` (must be techwiz18/retrobb)
  before any git operation.
- The parent RandomProjects dir is a DIFFERENT repo. A past `git add -A` there
  caused a bad push — never stage/commit outside this repo.
- **Security artifacts:** `docs/security/audit-1.0.md` (audit method, findings,
  residual risk) and `docs/security/route-matrix.md` (every route; a new route
  adds a row, a new POST adds an `authzcheck` probe).
- **AdminCP layout guard:** `scripts/admincheck.py` enforces one module per
  area and the exact route-to-action map. It checks controller source for
  `Settings::forPage` usage and recognized `theme_overrides` upsert patterns;
  these checks do not verify what actually persists.

## Running commands

- Run the shell with working directory set to the repo root.
- Dev scripts live in `scripts/` and run from the repo root: `sh scripts/serve.sh`,
  `python3 scripts/smoke.py`, etc. Test suites accept `RETROBB_TEST_BASE` env.
- **Run the regression suite deterministically** (issue #9). One namespace
  derives every name, so parallel worktrees cannot collide:
  `sh scripts/gate.sh <ns 0-99|auto> [suite…]` builds the throwaway board
  (`retrobb_<ns>`, `:81<ns>`, `retrobb-test-<ns>`) and runs the suites against
  the same values, which it writes to `storage/test.env` (exported, so
  `. storage/test.env` gives the matching env). `sh scripts/testenv.sh` alone
  only rebuilds the board; it takes no namespace argument (only
  `RETROBB_TEST_NS` or `--down`) and rejects anything else. Adding a migration? Read `docs/ops/migrations.md`
  first. HTTP suites: import `scripts/_webtest.py` (`session`, `get`, `post`,
  `csrf`, `login`, `sql`) instead of hand-rolling helpers.
  Defaults (no NS) are `retrobb_test` on :8081. Suites use `scripts/_harness.py`
  for PASS/FAIL + exit codes. This never touches the dev board (:8080) or
  `retrobb_live`.
- No host PHP: lint and test in Docker via `sh scripts/lint.sh` and
  `sh scripts/gate.sh <ns|auto> [suite…]`. Gate namespaces are shared across
  concurrent checkouts. **Use `auto` by default for concurrent work**: it
  reserves the lowest free namespace and prints it. A hand-picked one must be
  one no other worktree or running `retrobb-test-<ns>` container holds (a foreign container is refused, not
  adopted, and `storage/test.env` names only the latest run).
- If file tools fail on paths, use the shell from the repo root instead.

## Infrastructure (Docker)

- `retrobb` container → live board on :8080 (`scripts/serve.sh`, image
  `retrobb-php`, network `retrobb-net`).
- `retrobb-mailpit` → dev SMTP sink + inbox UI on :8025 (started by
  `serve.sh`; PHP `mail()` relays via msmtp — nothing leaves the machine).
- `retrobb-mysql` → MySQL 8, persistent via the `retrobb-mysql-data` volume
  (survives reboots/recreates — verified 2026-10-10 after a wipe scare). Databases: `retrobb_live` (USER DATA,
  never drop), `retrobb` (scratch for backend tests), `retrobb_wipe` (empty
  staging for installer tests).
- **UI changes:** run the browser pass in `docs/ops/ui-pass.md` ("run the UI pass").
- Test creds: admin/admin123; seeded members use password123.
- MySQL dev creds: host `retrobb-mysql`, user/pass `retrobb`/`retrobb`.
- `sh scripts/testenv.sh --down` tears down what `testenv`/`gate` left behind:
  the container named in `storage/test.env`, that file's
  `RETROBB_TEST_DB`/`RETROBB_INSTALL_DB`, and the env file itself. It refuses
  any database that is not a test one, so it cannot reach `retrobb_live`.

## Test discipline (learned the hard way)

- Write-tests mutate the DB: back up first, restore after, then re-verify.
  The user's live data is sacred. (For the regression suite, `scripts/testenv.sh`
  sidesteps this by using the disposable `retrobb_test` DB.)
- Suites must be **self-contained**: discover or create the ids they need, and
  clean up shared state (reports, bans) so they pass in any order. Hardcoding a
  fixture id or depending on another suite's leftovers is the bug that made the
  old suites fail against drifted databases (issue #9).
- The test board runs with `opcache.enable=0` (`scripts/testenv.sh`), so config
  rewrites are visible on the next request. Do not add opcache revalidation
  sleeps; keep only waits that exercise real time.
- CLI suites run `php -r` snippets that mutate `$_SERVER` between calls in one
  process (`sessiontest` sets HTTPS on, then off, and expects both answers).
  Anything caching request state must key on the array, or those suites fail.
- The user tests concurrently in their browser — page-text counts race; assert
  on DB truth instead.
- `require_once` is for class files ONLY. `config.php` returns a value, so it
  needs plain `require` (require_once hands back `true` on second inclusion
  and 500s logged-in users).
- `install.php` deletes itself on success (`unlink`, fallback to
  `storage/install.disabled.php.bak` outside `public/`); restore the
  name to re-test the wizard.
- Never commit/push without `git status` plus a remote check inside THIS repo.
- **Check the branch before every commit.** `git checkout live` for a deploy
  merge leaves you on `live`; a follow-up `git add`/`commit` then lands the
  feature commit on the deploy branch and `main` silently misses it. Run
  `git branch --show-current` immediately before committing, not just before
  pushing.
- **Integrate ticket branches with `sh scripts/merge-ticket.sh <branch>`.** It
  refuses a dirty tree, a non-integration branch or a branch already contained
  (a no-op merge prints an error to stderr and exits 2 rather than reporting
  a merge SHA), merges `--no-ff`,
  asserts the old tip is still an ancestor (a merge only adds history), and
  prints the real new SHA. A merge report's SHA is untrusted until
  `git rev-parse` agrees.
- `avatartest`'s "valid upload ok: False" is normal in the dev container: it
  uploads 100×100 while the test DB caps at 90×90, and the image has no GD, so
  the code correctly rejects instead of resizing. Only treat it as a failure
  if the caps are larger than the fixture.
- **Clean up merged branches with `sh scripts/prune-merged.sh`** (dry run by
  default; `--delete` removes branches that are ancestors of `origin/main` plus
  their clean worktrees, `--remote` also the merged `origin/<branch>`). It skips
  unmerged branches, dirty worktrees, `main`, `live` and the current branch.
  Don't hand-delete with `-D`.
- **Never leave a clone shallow.** The deploy checkout at
  `/media/dan/data/ai/RetroBB-Live` was a shallow clone (`.git/shallow` grafted
  at its tip), which made `live` look like an orphan branch: `git merge origin/main`
  failed with "refusing to merge unrelated histories" and the tempting fix,
  `--allow-unrelated-histories`, would have given `live` a second root. Run
  `git fetch --unshallow` on any fresh clone; check with `ls .git/shallow`.

## Current state

Pointers, not snapshots — these change every release:

- **Release:** `CHANGELOG.md` (Unreleased) and `git tag --sort=-v:refname | head -1`;
  the running version is `RETROBB_VERSION` in `core/helpers.php`.
- **Open work:** `gh issue list --state open` — the v1.0 milestone is the gate.
- **Suites:** the authoritative list is `SUITES` in `scripts/runtests.py`, which
  `gate.sh` runs. Deliberately not default: `avatartest`, `v2test`.
- Remaining roadmap work is in README (v0.4→v0.7); changelog Ideas is the raw
  backlog.

Durable facts:

- `live` = `main` + site-only files (`.cpanel.yml`, `DEPLOY.md`,
  `plugins/hub-shell/`). Deploy = push `live`, then cPanel **Update from
  Remote → Deploy**; the operator clicks that, not the agent.
- **Live proxy:** `docs/ops/proxy-cutover.md` is the runbook; the Worker lives
  in `techwiz18/techwiz-dad-hub`. After a deploy, run
  `sh scripts/livecheck.sh`.
- **`scripts/branchcheck.py` enforces the main/live invariant** (see
  *Branch discipline* below). Run `--remote` after any push; a pre-push hook
  is installed with `--install-hook`.

## Branch discipline

`main` is protected — pushes need a branch + PR + approval + a green `suite`
check, so a direct `git push origin main` is rejected (`GH013`).

`live` is `main` plus site-only files. Two rules, both checked by
`python3 scripts/branchcheck.py`:

1. **deploy completeness** — `git rev-list live..main` is empty. Every fix on
   `main` reached the deploy branch.
2. **nothing stranded** — every non-merge commit in `main..live` touches only
   the site-only whitelist (`.cpanel.yml`, `DEPLOY.md`,
   `plugins/hub-shell/`). Catches a product change committed on `live` that
   `main` never received.

These are commit-reachability rules, deliberately not a file diff: a diff
cannot tell "main is one commit ahead, merge pending" (normal) from "live has
work main never got" (drift).

Integrate in a dedicated worktree (the `retrobb-integration` precedent), never
the main checkout: the user edits the main checkout concurrently, and
`merge-ticket.sh` refuses a dirty tree for exactly that reason. A spec ships
as one `integration/<spec>` branch and PR; a spec's "N pull requests" note is
advisory. After a feature-branch push, a rule-1 `branchcheck --remote` failure
means the `live` deploy is pending — report it, don't block the push.

The pre-push hook blocks a dirty `live` push on either rule and a `main` push
on rule 2 only — checking rule 1 when pushing `main` would block the normal
flow. Bypass one push with `--no-verify`. New site-only files under
`plugins/hub-shell/` need no script edit; adding one elsewhere means adding it
to `SITE_ONLY`.

### If `live` is stranded

See `docs/ops/branch-recovery.md`. The offending commit must leave `live`'s
history; never fix it with another `--no-verify` push.

## Release packaging

See `docs/ops/release.md` before zipping or publishing anything. Build only
with `sh scripts/package-release.sh <version>` from a clean tree.

## Agent skills

### Skills

The `mattpocock-skills` plugin is enabled in `.claude/settings.json` (user
scope too). Invoke its skills via the Skill tool instead of improvising:
`tdd` for features/fixes test-first, `diagnosing-bugs` for anything broken or
slow, `code-review` before integrating, `domain-modeling` for `GLOSSARY.md` /
ADR edits, `resolving-merge-conflicts` mid-merge. If a skill you expect isn't
listed, load `ListSkills`/`SearchSkills` via ToolSearch before assuming it is
missing.

### Issue tracker

Issues live in this repo's GitHub Issues (`techwiz18/retrobb`). See `docs/agents/issue-tracker.md`.

### Triage labels

Five canonical labels, names unchanged. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

### Coding standards

Reviewers read `CODING_STANDARDS.md` for judgement rules that automated checks cannot cover.
