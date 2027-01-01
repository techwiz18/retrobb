# Release packaging

Read this before zipping or publishing anything.

- NEVER `zip -r .` from the worktree — it grabs any `node_modules/` or agent tooling dir,
  `.git/`, local `config.php`, and mail logs (16 MB leak vs ~150 KB clean).
  A stray root `*.zip` is the tell; delete it, don't commit it (`dist/` is
  gitignored for a reason).

## Choosing the version

See `docs/adr/0006-versioning.md`.

- Until 1.0: `0.MINOR.0-beta.N`. A MINOR is a feature set; `N` is fixes within
  that same set and resets when the MINOR bumps. Never reuse a shipped MINOR for
  a new feature set.
- 1.0 (released 2026-12-27): `1.0.0-rc.1`, then `1.0.0`.
- After 1.0: `MAJOR.MINOR.PATCH`. MINOR = features + additive migrations,
  PATCH = fixes only, MAJOR = the only release that may break plugin hooks or
  the schema, or need an upgrade runbook. `-rc.N` only on a major.
  A MINOR may raise the minimum PHP version, only past end-of-life versions and
  announced one release earlier; a PATCH never does (ADR 0006).
- **Until 1.1.0 ships**, every 1.0.x release repeats this under `### Upgrading`.
  Each release consumes its fragment, so add a new one every time:
  "RetroBB 1.1 will require PHP 8.3 or newer. RetroBB 1.0.x continues to run on
  8.1. Check your host's PHP version before upgrading. 1.0.x gets security and
  serious bug fixes for 6 months after 1.1.0, then security fixes only for
  another 6."
- **Two release lines** (support window in ADR 0006). Before 1.1 work lands on
  `main`, cut a protected `release/1.0` branch with CI on it, still testing PHP
  8.1. Fix once, then cherry-pick to the other line. Publish 1.0.x releases made
  after 1.1.0 with `gh release create --latest=false`.
- `RETROBB_VERSION` is the single pin; `doccheck` keeps the README and
  CHANGELOG honest against it.
- `--prerelease` on the GitHub release only while `RETROBB_VERSION` carries a
  suffix. A stable version publishes as a normal release.

## README and CHANGELOG gate

There are two changelogs: `CHANGELOG.md` for board administrators and
`DEVELOPER_CHANGELOG.md` for internal developer changes. Run
`python3 scripts/changelog.py assemble` first: it folds `changelog.d/`
fragments into each file's `[Unreleased]` section (`internal` fragments go to
the developer changelog, everything else to the admin changelog). Then cut both
files: move the admin `[Unreleased]` body under `## [<version>] - <date>`, and
do the same for the developer file when its `[Unreleased]` has entries (leave
its `[Unreleased]` empty when a release has no developer changes).

`python3 scripts/doccheck.py --release` must pass before a tagged release
ships. It runs automatically in `package-release.sh` and when a `live` build
of a `v*` tag is pushed (pre-push hook). An untagged build deployed between
releases only needs the plain `doccheck`, because its changelog is not cut yet;
the hook decides from the source commit `build-live.sh` records. It fails
when:

- `changelog.d/` still holds fragments, or `[Unreleased]` in either changelog
  is not empty, or the admin changelog's newest section is not
  `RETROBB_VERSION`;
- the README "Current release" (or "Current pre-release") version differs from `RETROBB_VERSION`;
- the README Status section describes an earlier stage (still "beta software",
  "has not reached 1.0", or still "release candidate" after a stable tag);
- the README lists a feature as "Not built yet" that is also listed as shipped;
- the README roadmap "Planned" lists a version that is already out.

It cannot judge prose. When cutting a release also reread by hand: the Status
section's known-gaps list, the "Current release" blurb (describe what this
version adds), and the roadmap.

## Release notes

Write the GitHub release body from a notes file (`--notes-file`), not a single
line. Keep the sections in this order, omitting any that do not apply:

```markdown
RetroBB <version> is <one sentence: what this release is>.

## Highlights
- two to five bullets aimed at board administrators

## Added
- the admin-facing changelog bullets for this release

## Changed
- ...

## Fixed
- ...

## Security
- ...

## Upgrading
- upgrade steps, migrations, and anything that needs a backup; say so when the
  upgrade is drop-in with no database update

## Install
- upload the zip to a document root, extract, open `/install.php`

## Known issues
- open audit findings or notable gaps; omit when none

## Requirements
PHP 8.1+ and MySQL 8+ (or MariaDB 10.6+), with InnoDB.

Full details: [Admin changelog](https://github.com/techwiz18/retrobb/blob/v<version>/CHANGELOG.md) · [Developer changelog](https://github.com/techwiz18/retrobb/blob/v<version>/DEVELOPER_CHANGELOG.md)
```

## Announcing the release

The RetroBB session announces published releases through the site-only
`release-hook` plugin; the copy rules, hook request and retry matrix, failure
reporting, recovery and off-switch runbook are in
[docs/ops/release-announcements.md](release-announcements.md). Publishing the
GitHub release is the only step here; the announcement follows it.

## Packaging rules

- ONLY build with `sh scripts/package-release.sh v<version>` (with the `v`: the
  asset must be named `retrobb-v<version>.zip`, which the `upgrade` job downloads)
  from a clean tree
  (it refuses dirty worktrees unless passed `--worktree`). It allowlists
  the runtime set in `scripts/runtime-set.txt` via `git archive` (the same list
  `scripts/build-live.sh` uses for `live`), strips `plugins/hub-shell`,
  `plugins/release-hook`, `plugins/hello-world`, `bin/seed.php`,
  `bin/import-sqlite.php`, `public/router.php` and `storage/*`, writes to
  `/tmp/retrobb-release/retrobb-v<ver>.zip`, and fails on MISSING front door or LEAK
  (`config.php`, hub-shell, release-hook, hello-world, the dev-only bin/public files).
- Order: bump `RETROBB_VERSION` in `core/helpers.php` on `main`, commit,
  push `main` via PR, tag `v<version>` on the merged commit and push the tag,
  `sh scripts/build-live.sh v<version>`, review `git diff --stat origin/live
  live-build`, push `live-build:live`, then run the packager. `live` is
  generated; never merge `main` into it. GitHub pre-release = that tag, not a hand zip.
- Publish the pre-release with `gh` (tag + zip already exist — this only
  creates the Release object, no rebuild/re-tag/re-push):
  1. Verify: `git rev-parse v<ver>` equals `git rev-parse main`;
     `ls -lh /tmp/retrobb-release/retrobb-v<ver>.zip` (~170K);
     `python3 scripts/branchcheck.py --remote` holds;
     `gh release list | head` does NOT show the version yet.
  2. `gh release create v<ver> --title "v<ver>" --notes-file <notes file>
     /tmp/retrobb-release/retrobb-v<ver>.zip` (add `--prerelease` only while
     `RETROBB_VERSION` carries a suffix). Follow the release-notes template above.
  3. Verify: `gh release view v<ver>` shows the expected pre-release flag + the zip asset.
  4. Extend the upgrade matrix: append `v<ver>` to `scripts/upgrade-tags.txt`
     (oldest first, keep the two most recent tags — only tags whose release
     zip exists), drop the oldest, commit and push. The `upgrade` CI job must
     pass on the updated matrix.
  If `create` says already exists, stop — run `view` only, never
  delete/recreate or move the tag to fix it.
