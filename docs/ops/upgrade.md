# Upgrading an existing board

RetroBB upgrades are **drop-in**: you replace the application files, keep
`config.php`, `storage/`, `plugins/`, `public/avatars/` and `public/logos/`, then run the
database updates. Posts, members and settings are kept — migrations only add,
and the settings seeder never overwrites a value you already have.

The automated upgrade check (`scripts/upgradetest.py`) performs this exact
sequence against every release in `scripts/upgrade-tags.txt` on a scratch
database; CI runs it as the `upgrade` job. If a step below ever stops matching
what the test does, the test is the source of truth — tell us.

## 1. Back up first

Run these from the board root. Two things must be saved: the database and the
files the release does not ship.

```sh
# Database (InnoDB; consistent without locking the board for long).
mysqldump -u DBUSER -p --single-transaction --routines --triggers DBNAME \
  > retrobb-db-$(date +%F).sql

# Config, storage, operator plugins, uploaded avatars and logos.
tar czf retrobb-files-$(date +%F).tar.gz \
  config.php storage/ plugins/ public/avatars/ public/logos/
```

On cPanel without shell access, use phpMyAdmin → Export for the database and
File Manager → Compress for the files. Keep both copies **off the server**.
Take the dump immediately before upgrading: anything posted after it is lost
if you have to roll back.

## 2. Upload the new release

1. Download the release zip and unpack it locally.
2. On the server, delete the old application files — but **keep**
   `config.php`, `storage/`, `plugins/`, `public/avatars/` and `public/logos/`.
3. Upload the contents of the new zip over what remains.

The release zip contains no `config.php` and no stored data, so it can never
overwrite your configuration or uploads. Do not copy the new release's
`config.example.php` over your `config.php`.

## 3. Update the database

Between step 2 and this step the files are ahead of the database. The board
guards itself: it never migrates from a web request (see
`docs/adr/0007-web-app-never-migrates.md`). Until Database updates run:

- **Visitors and members** get a 503 "Board updating" page. Sign-in and
  logout stay reachable.
- **Staff** (moderators and up) can sign in and use the board normally.
  **Admins** also see a banner, "The database is behind these files", linking
  to Database updates.
- **Plugin migrations** for enabled plugins only raise that admin banner; they
  never close the board. A disabled plugin's migrations stay unapplied until
  it is enabled and Database updates runs again.

Run Database updates, any one of:

- **Deploy task:** the cPanel deploy task (`deploy/cpanel.yml`) only copies
  files today. It can run `php bin/migrate.php` after the copy once you add
  that line and your host's PHP path. If such a step fails the files stay
  deployed, the board stays closed to visitors, and the admin banner remains
  until you run it by hand.
- **AdminCP:** sign in as a super admin, then **Maintenance → Database updates**.
- **SSH:** from the board root:

  ```sh
  php bin/migrate.php
  ```

When it ends with `Migrations done.` the closure lifts and the banner goes
away; no restart is needed.

Do **not** pass `--seed` on an existing board: the demo seed is for a fresh
install. The upgrade path is migrate-only.

The migrator is safe to run again if an update is interrupted — it applies
missing changes and ignores the ones already there. Running it twice in a row
must end with `Migrations done.` both times (the upgrade test asserts this).

AdminCP → **Maintenance → Rebuild post/PM HTML** re-renders stored post and PM
HTML from its BBCode source. It is on demand only: run it after a renderer or
formatter change, never as routine maintenance. **Preview** scans and reports
what would change without writing anything; **Run** writes in bounded batches
and asks you to run again until the scan is complete.

## 4. Verify

- Sign in as a staff account. If sign-in fails, stop and roll back.
- Open an existing topic — the old posts must render.
- AdminCP → **Settings** / **Features**: your board name, tagline and tuned
  limits are unchanged; settings added by the new release are present.
- Run `php bin/migrate.php` a second time; it must finish cleanly.
- Visit `install.php`: it must say **Already installed**, never show the
  wizard.

## Rollback

Migrations are **additive and forward-only**: there are no down-migrations,
and the new schema may contain columns or tables the old code does not know.
Restoring the old files alone is **not** a downgrade. A rollback restores the
database dump **and** the file backup, in that order:

1. Put the board offline (or close it) so nobody posts mid-restore.
2. Restore the files:

   ```sh
   tar xzf retrobb-files-<date>.tar.gz
   ```

3. Restore the database:

   ```sh
   mysql -u DBUSER -p DBNAME < retrobb-db-<date>.sql
   ```

4. Verify sign-in and a topic page again.

The restore returns the board to the moment of the dump. If the upgrade added
new tables, the old code simply ignores them; the dumped tables are dropped
and recreated from the backup.

## How this is tested

`scripts/upgradetest.py` (not part of the default regression suite — it needs
the published release zips) does, for every tag in `scripts/upgrade-tags.txt`:

1. unpack the published `retrobb-<tag>.zip` into `storage/upgrade-cache/`,
2. create a scratch database and run that release's own migrator + seed,
3. add a fixture member, topic and post, and customize a setting,
4. replace the application files with the current tree, keeping config/data,
5. serve the board before any Database updates and check the update closure:
   an anonymous request gets 503, staff sign in and get the page plus the
   banner (if a release adds no core migration, the test lowers the schema
   marker to simulate the window),
6. run the current migrator twice (upgrade, then idempotence; both runs must
   end in `Migrations done.`),
7. check on the same server that the banner is gone and the front page, the
   fixture topic, staff sign-in, the customized setting, every current
   default setting, and the installer refusal all behave.

Run it locally with `python3 scripts/upgradetest.py`. Zips are fetched from
the GitHub pre-releases and cached; if a zip is missing and the network is
unavailable the tag is SKIPped and the suite exits 0. CI sets
`RETROBB_UPGRADE_STRICT=1`, which makes a missing zip a hard failure.

## For maintainers: the matrix

`scripts/upgrade-tags.txt` is the checked-in, ordered matrix — oldest first,
the two most recent tags. After publishing a new pre-release, append its tag
and drop the oldest (see `docs/ops/release.md`). Only list tags whose GitHub
release has the `retrobb-<tag>.zip` asset; the test fetches that exact file.
