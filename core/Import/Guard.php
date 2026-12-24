<?php
declare(strict_types=1);

namespace RetroBB\Core\Import;

use RetroBB\Core\Db;

/**
 * Re-run guard shared by every board importer (issue #62).
 *
 * Contract for a new importer: before inserting, ask local(); insert only when
 * it answers 0, then hand the new id to put(). Then a retried or interrupted
 * run skips what it already created instead of duplicating it, and the board
 * counts only ever move forward by rows genuinely imported.
 */
final class Guard
{
    /** Identity of one source board: importer type, database, table prefix. */
    public static function sourceKey(array $cfg): string
    {
        return mb_substr(
            (string) ($cfg['source'] ?? 'board') . ':' . (string) ($cfg['db'] ?? '') . ':' . (string) ($cfg['prefix'] ?? ''),
            0,
            64
        );
    }

    public function __construct(private string $source)
    {
    }

    /** The local id this source row already maps to, or 0 when it is new. */
    public function local(string $entity, int $sourceId): int
    {
        $st = Db::pdo()->prepare('SELECT local_id FROM import_links WHERE source=? AND entity=? AND source_id=?');
        $st->execute([$this->source, $entity, $sourceId]);
        return (int) $st->fetchColumn();
    }

    /** @return int[] every local id this source has mapped for an entity. */
    public function localIds(string $entity): array
    {
        $st = Db::pdo()->prepare('SELECT local_id FROM import_links WHERE source=? AND entity=?');
        $st->execute([$this->source, $entity]);
        return array_map('intval', $st->fetchAll(\PDO::FETCH_COLUMN));
    }

    /** Remember that a source row is now this local row. */
    public function put(string $entity, int $sourceId, int $localId, ?int $parentLocalId = null): void
    {
        Db::pdo()->prepare(
            'INSERT INTO import_links (source, entity, source_id, local_id, parent_local_id) VALUES (?,?,?,?,?)
             ON DUPLICATE KEY UPDATE local_id=VALUES(local_id), parent_local_id=VALUES(parent_local_id)'
        )->execute([$this->source, $entity, $sourceId, $localId, $parentLocalId]);
    }
}
