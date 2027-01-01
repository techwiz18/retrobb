<?php
declare(strict_types=1);

namespace RetroBB\Core\Import;

use PDO;

/**
 * Shared source-database plumbing for board importers. A reader only reads:
 * the controller inserts, through the re-run guard (see Guard), so every
 * importer — present or future — gets idempotent retries for free.
 */
abstract class Base
{
    /**
     * True when members' post counts are recounted from the imported posts at
     * the end of a run, instead of the source tally plus one per post.
     */
    public const RECOUNT_MEMBER_POSTS = false;

    protected PDO $src;
    protected string $pre;
    protected string $db;

    /** Connect to the source board. Throws with a human-readable message. */
    public static function connect(array $cfg): PDO
    {
        foreach (['host', 'db', 'user'] as $k) {
            if (trim((string) ($cfg[$k] ?? '')) === '' && $k !== 'user') {
                throw new \RuntimeException('Source host, database and user are required.');
            }
        }
        // The host goes into the connection string, where ";" would start
        // another parameter: a host name, an IPv4 or an IPv6 address only.
        if (!preg_match('/^(?:[A-Za-z0-9_.-]{1,253}|\\[?[0-9A-Fa-f:.]{2,45}\\]?)$/D', (string) $cfg['host'])) {
            throw new \RuntimeException('Source host looks invalid.');
        }
        if (!preg_match('/^[A-Za-z0-9_]+$/D', (string) ($cfg['db'] ?? ''))) {
            throw new \RuntimeException('Source database name looks invalid.');
        }
        if (!preg_match('/^[A-Za-z0-9_]*$/', (string) ($cfg['prefix'] ?? ''))) {
            throw new \RuntimeException('Table prefix may only contain letters, numbers and underscores.');
        }
        try {
            return new PDO(
                'mysql:host=' . $cfg['host'] . ';port=' . ((int) ($cfg['port'] ?? 3306) ?: 3306) . ';dbname=' . $cfg['db'] . ';charset=utf8mb4',
                (string) ($cfg['user'] ?? ''),
                (string) ($cfg['pass'] ?? ''),
                [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
                    PDO::ATTR_TIMEOUT => 5]
            );
        } catch (\PDOException $e) {
            // One message for every cause: the driver's text would tell a
            // closed port from a listening one.
            error_log('RetroBB import: could not connect to the source database: ' . $e->getMessage());
            throw new \RuntimeException('Could not connect to the source database. Check the host, port,'
                . ' database name, user and password; the PHP error log has the details.');
        }
    }

    public function __construct(PDO $src, string $prefix, string $db)
    {
        $this->src = $src;
        $this->pre = $prefix;
        $this->db = $db;
    }

    protected function table(string $name): string
    {
        return '`' . str_replace('`', '', $this->db) . '`.' . $this->pre . $name;
    }

    /** Required source tables missing from that database. */
    public function missingTables(array $names): array
    {
        $missing = [];
        foreach ($names as $n) {
            try {
                $this->src->query('SELECT 1 FROM ' . $this->table($n) . ' LIMIT 1');
            } catch (\Throwable) {
                $missing[] = $this->pre . $n;
            }
        }
        return $missing;
    }

    /**
     * Run a prepared `... LIMIT ? OFFSET ?` query and return its rows. The
     * query's last two placeholders are the page size and offset.
     */
    protected function page(string $sql, int $off, int $lim): array
    {
        $st = $this->src->prepare($sql);
        $st->bindValue(1, $lim, PDO::PARAM_INT);
        $st->bindValue(2, $off, PDO::PARAM_INT);
        $st->execute();
        return $st->fetchAll();
    }

    /** A source unix timestamp as a board datetime; junk or negatives become the epoch. */
    protected static function stamp(mixed $unix): string
    {
        return date('Y-m-d H:i:s', max(0, (int) $unix));
    }

    protected function count(string $sql, array $params = []): int
    {
        $st = $this->src->prepare($sql);
        $st->execute($params);
        return (int) $st->fetchColumn();
    }

    /** username → group for imported staff (ids vary by board, mapped per source). */
    public static function groupFor(bool $isAdmin, bool $isMod): string
    {
        if ($isAdmin) {
            return 'admin';
        }
        return $isMod ? 'mod' : 'member';
    }

    /** Display name fallback for guest-authored content. */
    public static function guestLabel(string $name): string
    {
        $name = trim($name);
        return $name !== '' ? mb_substr($name, 0, 50) : 'Guest';
    }
}
