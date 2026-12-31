<?php
declare(strict_types=1);

namespace RetroBB\Core;

require_once __DIR__ . '/Db.php';
require_once __DIR__ . '/Settings.php';
require_once __DIR__ . '/Plugins.php';
require_once __DIR__ . '/DeletedUser.php';

/** The migration runner (issue #104). CLI, installer and AdminCP "Database
 *  updates" all call this one method; none of them includes a CLI script. */
final class Migrator
{
    /** Settings key holding the newest core migration this database has had. */
    public const LEVEL_KEY = 'schema_level';

    /** Newest core migration file shipped with these application files. */
    public static function shippedLevel(): string
    {
        $files = glob(dirname(__DIR__) . '/migrations/*.sql') ?: [];
        sort($files);
        return $files ? basename((string) end($files)) : '';
    }

    /**
     * InnoDB cannot reference a MyISAM table (errno 150). Hosts whose default
     * engine is MyISAM created every early table that way, so before a
     * migration declares a foreign key, convert the existing tables it points
     * at. Only referenced parents move; the rest keep their engine.
     */
    private static function innodbParents(\PDO $pdo, string $sql): void
    {
        if (!preg_match_all('/REFERENCES\s+`?([A-Za-z0-9_]+)`?/i', $sql, $m)) {
            return;
        }
        foreach (array_unique($m[1]) as $table) {
            $st = $pdo->prepare('SELECT ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=?');
            $st->execute([$table]);
            $engine = $st->fetchColumn();
            if ($engine !== false && strcasecmp((string) $engine, 'InnoDB') !== 0) {
                echo 'Converting ' . $table . ' from ' . $engine . " to InnoDB (needed for foreign keys)...\n";
                $pdo->exec('ALTER TABLE `' . $table . '` ENGINE=InnoDB');
            }
        }
    }

    /**
     * True when the files on disk carry a migration this database has not run
     * (a file-only deploy). Boards from before the marker existed read as
     * pending until the migrator runs once; that run is harmless.
     */
    public static function pending(): bool
    {
        return self::coreBehind() || self::pluginPending();
    }

    /**
     * Migration files for plugins eligible to migrate: valid plugin
     * directories that are enabled. run() and pluginPending() share this so
     * pending detection and application cannot drift; disabled or staged
     * plugins stay unapplied until enabled, and invalid dirs are skipped.
     * @return list<string>
     */
    private static function pluginMigrationFiles(): array
    {
        $files = glob(dirname(__DIR__) . '/plugins/*/migrations/*.sql') ?: [];
        sort($files);
        if ($files === []) {
            return [];
        }
        $states = Plugins::states();
        $backfilled = Plugins::backfilled();
        $out = [];
        foreach ($files as $file) {
            $info = Plugins::inspect(dirname($file, 2));
            if ($info['valid'] && Plugins::isEnabled($info['name'], $states, $backfilled)) {
                $out[] = $file;
            }
        }
        return $out;
    }

    /**
     * True when an enabled valid plugin directory holds a migration file with
     * no plugin_migrations row. Globs the plugin directories and queries a
     * table, so only the admin banner calls it. Fails open when the table is
     * unreadable.
     */
    private static function pluginPending(): bool
    {
        try {
            $files = self::pluginMigrationFiles();
            if ($files === []) {
                return false;
            }
            $applied = [];
            foreach (Db::pdo()->query('SELECT `plugin`, `file` FROM plugin_migrations')->fetchAll(\PDO::FETCH_ASSOC) as $r) {
                $applied[$r['plugin'] . '/' . $r['file']] = true;
            }
        } catch (\Throwable) {
            return false;
        }
        foreach ($files as $file) {
            $key = basename(dirname($file, 2)) . '/' . basename($file);
            if (!isset($applied[$key])) {
                return true;
            }
        }
        return false;
    }

    /**
     * Cheap core-only check for the update closure: one settings read, no
     * plugin globbing. True when the stored schema level is older than the
     * newest shipped core migration. Fails open (false) if the read fails.
     */
    public static function coreBehind(): bool
    {
        try {
            $st = Db::pdo()->prepare('SELECT `value` FROM settings WHERE `key`=?');
            $st->execute([self::LEVEL_KEY]);
            $have = (string) ($st->fetchColumn() ?: '');
        } catch (\Throwable) {
            return false;
        }
        return strcmp($have, self::shippedLevel()) < 0;
    }

    /** Apply core and plugin migrations, seed setting defaults and normalize
     *  charsets. $seed also loads the demo seeder (CLI --seed only). */
    public static function run(bool $seed = false): void
    {
        $root = dirname(__DIR__);
        $pdo = Db::pdo();
        // Our migration files are plain DDL with one statement per chunk and no
        // semicolons inside statements: strip full-line comments, split on ";".
        $applySqlFile = function (string $file) use ($pdo): void {
            $lines = explode("\n", (string) file_get_contents($file));
            $lines = array_filter($lines, fn($l) => !str_starts_with(trim($l), '--'));
            foreach (explode(';', implode("\n", $lines)) as $stmt) {
                $stmt = trim($stmt);
                if ($stmt === '') {
                    continue;
                }
                try {
                    $pdo->exec($stmt);
                } catch (\Throwable $t) {
                    // Ignore idempotent re-run noise.
                    $msg = $t->getMessage();
                    if (!str_contains($msg, 'already exists') && !str_contains($msg, 'duplicate column') && !str_contains($msg, 'Duplicate key name') && !str_contains($msg, 'Duplicate column')) {
                        throw $t;
                    }
                }
            }
        };
        $migrations = glob($root . '/migrations/*.sql');
        sort($migrations);
        foreach ($migrations as $file) {
            self::innodbParents($pdo, (string) file_get_contents($file));
            echo 'Applying ' . basename($file) . "...\n";
            $applySqlFile($file);
        }

        // One-time plugin default flip (issue #28): run the backfill before
        // anything seeds or reads the marker, so an upgraded board keeps every
        // currently installed plugin enabled. Directories added after this run
        // stage disabled.
        Plugins::backfill();

        // Plugin migrations (issue #20, #296): plugins/<name>/migrations/*.sql,
        // tracked per-plugin in plugin_migrations so each file runs once.
        // Only valid ENABLED plugins migrate: a staged/disabled plugin's SQL
        // stays unapplied until it is enabled. Invalid dirs are skipped
        // entirely (issue #28). Runs inside the same migrator, so AdminCP
        // database updates and the installer pick plugin tables up with no
        // extra step.
        $pfiles = self::pluginMigrationFiles();
        if ($pfiles !== []) {
            $applied = [];
            foreach ($pdo->query('SELECT `plugin`, `file` FROM plugin_migrations')->fetchAll(\PDO::FETCH_ASSOC) as $r) {
                $applied[$r['plugin'] . '/' . $r['file']] = true;
            }
            $mark = $pdo->prepare('INSERT IGNORE INTO plugin_migrations (`plugin`, `file`) VALUES (?, ?)');
            foreach ($pfiles as $file) {
                $key = basename(dirname(dirname($file))) . '/' . basename($file);
                if (isset($applied[$key])) {
                    continue;
                }
                echo 'Applying plugin ' . $key . "...\n";
                $applySqlFile($file);
                [$pname, $pfile] = explode('/', $key, 2);
                $mark->execute([$pname, $pfile]);
            }
        }

        // default settings: definitions live in core/Settings.php (issue #44).
        // The migrator seeds only their defaults.
        $defaults = Settings::defaults();
        // Super-admin bootstrap for pre-tier boards: the first admin becomes
        // super, but only when nobody holds it yet (never clobber an existing
        // choice). Wrapped in a closure because the demo seed at the end of
        // this method creates the first admin: on a fresh `--seed` database
        // there is no admin to promote until after seeding, so it is called
        // again below.
        $bootstrapSuper = function () use ($pdo): void {
            try {
                $supers = (int) $pdo->query('SELECT COUNT(*) c FROM users WHERE is_super=1')->fetch()['c'];
                if ($supers === 0) {
                    $first = $pdo->query("SELECT id FROM users WHERE user_group='admin' ORDER BY id LIMIT 1")->fetch();
                    if ($first) {
                        $pdo->prepare('UPDATE users SET is_super=1 WHERE id=?')->execute([(int) $first['id']]);
                        echo 'Super admin bootstrapped (user #' . (int) $first['id'] . ").\n";
                    }
                }
            } catch (\Throwable $t) {
                echo 'Super bootstrap skipped (' . $t->getMessage() . ").\n";
            }
        };
        $bootstrapSuper();

        // default settings: seed-only (INSERT IGNORE) so upgrades never
        // clobber an admin's existing values — new keys arrive, old ones stay
        // untouched.
        $seedUpsert = $pdo->prepare('INSERT IGNORE INTO settings (`key`, `value`) VALUES (?, ?)');
        foreach ($defaults as $k => $v) {
            $seedUpsert->execute([$k, $v]);
        }

        // charset healing: only utf8mb4 stores 4-byte emoji. Anything else
        // degrades them to "?" (or fatals under strict mode), so normalize our
        // tables:
        // - utf8mb3 tables convert directly (lossless, same character set family).
        // - latin1 tables take the two-step dance per text column (bytes shuttle
        //   through a BLOB so UTF-8 content is reinterpreted, never re-encoded).
        //   The app has always spoken utf8mb4 on the wire, so stored bytes
        //   already are UTF-8 and survive the trip byte-identical.
        $ours = ['users', 'categories', 'forums', 'topics', 'posts', 'settings', 'plugins', 'reports', 'warnings', 'bans', 'modlog', 'notifications', 'post_reactions', 'pms', 'pm_drafts', 'topic_reads', 'password_resets', 'mfa_credentials', 'mfa_recovery_codes', 'import_links', 'forum_permissions', 'email_verifications', 'login_attempts', 'plugin_migrations', 'remember_tokens', 'erasure_cancels', 'release_hook_announcements'];
        try {
            $dbName = (string) $pdo->query('SELECT DATABASE()')->fetchColumn();
            $nonMb4 = $pdo->query(
                "SELECT TABLE_NAME, TABLE_COLLATION FROM information_schema.TABLES WHERE TABLE_SCHEMA=" . $pdo->quote($dbName)
            )->fetchAll(\PDO::FETCH_ASSOC);
            foreach ($nonMb4 as $row) {
                $t = (string) $row['TABLE_NAME'];
                $coll = (string) $row['TABLE_COLLATION'];
                if (!in_array($t, $ours, true) || str_starts_with($coll, 'utf8mb4')) {
                    continue;
                }
                $safe = str_replace('`', '', $t);
                if (str_starts_with($coll, 'latin1')) {
                    $cols = $pdo->query(
                        'SELECT COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH, IS_NULLABLE, COLUMN_DEFAULT, EXTRA FROM information_schema.COLUMNS WHERE TABLE_SCHEMA='
                        . $pdo->quote($dbName) . ' AND TABLE_NAME=' . $pdo->quote($t) . " AND DATA_TYPE IN ('char','varchar','text','mediumtext')"
                    )->fetchAll(\PDO::FETCH_ASSOC);
                    foreach ($cols as $c) {
                        $cn = str_replace('`', '', (string) $c['COLUMN_NAME']);
                        $nullDef = ($c['IS_NULLABLE'] === 'YES') ? ' NULL' : ' NOT NULL';
                        $def = self::columnDefault($pdo, $c['COLUMN_DEFAULT']);
                        $def = $def === null ? '' : ' DEFAULT ' . $pdo->quote($def);
                        $extra = trim((string) $c['EXTRA']) !== '' ? ' ' . $c['EXTRA'] : '';
                        $blobType = match ((string) $c['DATA_TYPE']) {
                            'char' => 'BINARY(' . (int) $c['CHARACTER_MAXIMUM_LENGTH'] . ')',
                            'varchar' => 'VARBINARY(' . (int) $c['CHARACTER_MAXIMUM_LENGTH'] . ')',
                            'text' => 'BLOB',
                            default => 'MEDIUMBLOB',
                        };
                        $origType = strtoupper((string) $c['DATA_TYPE']) . ($c['DATA_TYPE'] === 'char' || $c['DATA_TYPE'] === 'varchar' ? '(' . (int) $c['CHARACTER_MAXIMUM_LENGTH'] . ')' : '');
                        echo "Converting $safe.$cn to utf8mb4...\n";
                        $pdo->exec("ALTER TABLE `$safe` MODIFY `$cn` $blobType$nullDef$extra");
                        $pdo->exec("ALTER TABLE `$safe` MODIFY `$cn` $origType CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci$nullDef$def$extra");
                    }
                    $pdo->exec("ALTER TABLE `$safe` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci");
                } elseif (str_starts_with($coll, 'utf8')) {
                    echo 'Converting ' . $safe . " to utf8mb4...\n";
                    $pdo->exec('ALTER TABLE `' . $safe . '` CONVERT TO CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci');
                }
            }
        } catch (\Throwable $t) {
            echo 'Charset check skipped (' . $t->getMessage() . ")\n";
        }
        self::repairTextDefaults($pdo, $ours);

        $pdo->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)')
            ->execute([self::LEVEL_KEY, self::shippedLevel()]);

        echo "Migrations done.\n";

        if ($seed) {
            // Release packages omit bin/seed.php (demo content is dev-only).
            if (!is_file($root . '/bin/seed.php')) {
                fwrite(STDERR, "--seed needs bin/seed.php, which release packages do not include.\n");
                exit(1);
            }
            // seed.php reads $argv for --force, so keep the CLI args in scope
            // now that the seeder is included from a method rather than a script.
            $argv = $GLOBALS['argv'] ?? [];
            require_once $root . '/bin/seed.php';
            // The seed above may have just created the first admin account;
            // give the new owner the super tier so AdminCP →
            // Settings/Features/Spam work on a brand-new board instead of
            // returning 403.
            $bootstrapSuper();
        }

        // Last, so a fresh board's demo seed and owner keep the first ids.
        DeletedUser::ensure($pdo);
    }

    /**
     * A string column's default as its plain value, null when it has none.
     * MySQL's information_schema reports the bare value; MariaDB reports an
     * SQL expression, so "no default" is the word NULL and a string comes
     * quoted. Reading one as the other turns NULL into text.
     */
    private static function columnDefault(\PDO $pdo, ?string $reported): ?string
    {
        if ($reported === null) {
            return null;
        }
        if (!str_contains((string) $pdo->getAttribute(\PDO::ATTR_SERVER_VERSION), 'MariaDB')) {
            return $reported;
        }
        if (preg_match("/^'(.*)'$/s", $reported, $m)) {
            return str_replace("''", "'", $m[1]);
        }
        return strcasecmp($reported, 'NULL') === 0 ? null : $reported;
    }

    /**
     * Undo what the charset healing did to MariaDB boards before it read
     * defaults through columnDefault(): a nullable column defaulting to the
     * text 'NULL', or a string default wrapped in literal quote marks. No
     * shipped default looks like either. Rows holding exactly the damaged
     * default are corrected with it. Only damaged columns are touched, so a
     * re-run is a no-op.
     *
     * @param list<string> $tables
     */
    private static function repairTextDefaults(\PDO $pdo, array $tables): void
    {
        $cols = $pdo->query(
            'SELECT TABLE_NAME AS t, COLUMN_NAME AS c, IS_NULLABLE AS n, COLUMN_DEFAULT AS d FROM information_schema.COLUMNS'
            . " WHERE TABLE_SCHEMA=DATABASE() AND COLUMN_DEFAULT IS NOT NULL AND DATA_TYPE IN ('char','varchar','text','mediumtext')"
        )->fetchAll(\PDO::FETCH_ASSOC);
        foreach ($cols as $col) {
            $bad = self::columnDefault($pdo, (string) $col['d']);
            if ($bad === null || !in_array($col['t'], $tables, true)) {
                continue;
            }
            if ($bad === 'NULL' && $col['n'] === 'YES') {
                $good = null;
            } elseif (preg_match("/^'(.*)'$/s", $bad, $m)) {
                $good = $m[1];
            } else {
                continue;
            }
            $name = $col['t'] . '.' . $col['c'];
            try {
                $pdo->exec("ALTER TABLE `{$col['t']}` ALTER COLUMN `{$col['c']}` SET DEFAULT "
                    . ($good === null ? 'NULL' : $pdo->quote($good)));
                $pdo->prepare("UPDATE `{$col['t']}` SET `{$col['c']}`=? WHERE `{$col['c']}`=?")->execute([$good, $bad]);
                echo "Repaired default of $name.\n";
            } catch (\Throwable $t) {
                echo "Could not repair the default of $name (" . $t->getMessage() . ")\n";
                error_log("RetroBB: could not repair the default of $name: " . $t->getMessage());
            }
        }
    }
}
