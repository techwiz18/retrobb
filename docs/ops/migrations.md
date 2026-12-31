# Writing a migration

`Migrator::run()` in `core/Migrator.php` applies every file in `migrations/` in
lexicographic order on every run. There is no ledger for core migrations, so
each file must be safe to re-run.

- **Idempotent DDL.** Use `CREATE TABLE IF NOT EXISTS`; `ALTER TABLE … ADD
  COLUMN` and `CREATE INDEX` are re-run, and the runner swallows errors
  containing `already exists`, `duplicate column`, `Duplicate key name` or
  `Duplicate column` (`core/Migrator.php`). A changed column needs `MODIFY
  COLUMN`.
- **One statement per `;`.** The runner strips full-line `--` comments and
  splits the file on `;`. Keep semicolons out of statements, and avoid stored
  procedures, triggers and `DELIMITER`.
- **Charset healing.** A new table must be added to the `$ours` whitelist in
  `core/Migrator.php`, or the utf8mb4 repair pass skips it.
- **Reading `COLUMN_DEFAULT`.** MariaDB reports it as an SQL expression (`NULL`,
  `'open'`), MySQL as the bare value. Go through `Migrator::columnDefault()`;
  `scripts/mariadbdefaultstest.py` checks the result on a real MariaDB.
- **Numbering.** The next file is the next free `NNN_name.sql`; check the
  branch (and open PRs) before picking a number, because `020`/`021` land
  together.
- **Plugin migrations.** `plugins/<name>/migrations/*.sql` run only for valid
  enabled plugins, tracked per plugin in `plugin_migrations`. A disabled or
  staged plugin's files stay unapplied (and do not show as pending) until it
  is enabled and `Migrator::run()` runs again.
