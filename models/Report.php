<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\ForumAccess;

class Report
{
    public static function create(int $postId, int $topicId, int $reporterId, string $reason): array
    {
        $reason = trim($reason);
        if (mb_strlen($reason) < 3 || mb_strlen($reason) > 500) {
            return ['ok' => false, 'error' => 'Please give a short reason (3–500 chars).'];
        }
        $pdo = Db::pdo();
        $dup = $pdo->prepare("SELECT id FROM reports WHERE post_id=? AND reporter_id=? AND status='open' LIMIT 1");
        $dup->execute([$postId, $reporterId]);
        if ($dup->fetch()) {
            return ['ok' => false, 'error' => 'You already reported this post.'];
        }
        try {
            $pdo->prepare(
                'INSERT INTO reports (post_id, topic_id, reporter_id, reason, status, created_at) VALUES (?,?,?,?,?,?)'
            )->execute([$postId, $topicId, $reporterId, $reason, 'open', date('Y-m-d H:i:s')]);
        } catch (\Throwable $t) {
            // Lost the race with an identical report (unique key): same answer.
            if (str_contains($t->getMessage(), 'Duplicate entry')) {
                return ['ok' => false, 'error' => 'You already reported this post.'];
            }
            throw $t;
        }
        \RetroBB\Core\Hooks::do_action('report_created', (int) $pdo->lastInsertId());
        return ['ok' => true];
    }

    /** @return array{reports: array, total: int} */
    public static function openList(?array $viewer, int $page = 1, int $perPage = 25): array
    {
        $pdo = Db::pdo();
        $scope = ForumAccess::visibleSql($viewer, 't.forum_id');
        $total = self::openCountScoped($viewer);
        $offset = max(0, ($page - 1) * $perPage);
        $st = $pdo->prepare(
            "SELECT r.*, ru.username AS reporter, ru.id AS reporter_id, pu.username AS post_author, pu.id AS author_id, t.title AS topic_title, t.slug AS topic_slug
             FROM reports r
             JOIN users ru ON ru.id=r.reporter_id
             JOIN posts p ON p.id=r.post_id
             JOIN users pu ON pu.id=p.user_id
             JOIN topics t ON t.id=r.topic_id
             WHERE r.status='open' AND $scope ORDER BY r.id ASC LIMIT ? OFFSET ?"
        );
        $st->bindValue(1, $perPage, \PDO::PARAM_INT);
        $st->bindValue(2, $offset, \PDO::PARAM_INT);
        $st->execute();
        return ['reports' => $st->fetchAll(), 'total' => $total];
    }

    /** Open reports the viewer may see: the list total and the badge count
        come from here so they cannot drift. */
    private static function openCountScoped(?array $viewer): int
    {
        $scope = ForumAccess::visibleSql($viewer, 't.forum_id');
        return (int) Db::pdo()->query(
            "SELECT COUNT(*) c FROM reports r JOIN topics t ON t.id=r.topic_id WHERE r.status='open' AND $scope"
        )->fetch()['c'];
    }

    public static function openCount(?array $viewer): int
    {
        try {
            return self::openCountScoped($viewer);
        } catch (\Throwable) {
            return 0;
        }
    }

    /** The forum of a report's topic, or 0 when the report or topic is gone. */
    public static function topicForumId(int $id): int
    {
        $st = Db::pdo()->prepare('SELECT t.forum_id FROM reports r JOIN topics t ON t.id=r.topic_id WHERE r.id=?');
        $st->execute([$id]);
        return (int) (($st->fetch() ?: [])['forum_id'] ?? 0);
    }

    public static function find(int $id): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM reports WHERE id=?');
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    public static function handle(int $id, int $modId, string $status, string $note = ''): void
    {
        $status = $status === 'resolved' ? 'resolved' : 'dismissed';
        // Belt-and-braces: callers hold the row lock (see ReportController),
        // but a stray call must never flip an already-handled report.
        Db::pdo()->prepare(
            "UPDATE reports SET status=?, handled_by=?, handled_at=?, handle_note=? WHERE id=? AND status='open'"
        )->execute([$status, $modId, date('Y-m-d H:i:s'), mb_substr($note, 0, 500), $id]);
    }
}
