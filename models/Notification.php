<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\ForumAccess;

class Notification
{
    public static function create(int $userId, int $actorId, string $type, int $topicId = 0, int $postId = 0, string $detail = ''): void
    {
        if ($userId <= 0 || $userId === $actorId) {
            return;
        }
        // Alerts are the master switch: mention/reply/reaction notifications
        // are all suppressed when the owner disables them. Rendering (mention
        // links) and reactions themselves keep working.
        if (!feature('alerts')) {
            return;
        }
        if (!in_array($type, ['mention', 'reply', 'reaction', 'warning'], true)) {
            $type = 'mention';
        }
        try {
            Db::pdo()->prepare(
                'INSERT INTO notifications (user_id, actor_id, type, topic_id, post_id, created_at, detail) VALUES (?,?,?,?,?,?,?)'
            )->execute([$userId, $actorId, $type, $topicId, $postId, date('Y-m-d H:i:s'), mb_substr($detail, 0, 500)]);
        } catch (\Throwable) {
            try {
                // Pre-009 tables lack `detail` — degrade, don't lose the alert.
                Db::pdo()->prepare(
                    'INSERT INTO notifications (user_id, actor_id, type, topic_id, post_id, created_at) VALUES (?,?,?,?,?,?)'
                )->execute([$userId, $actorId, $type, $topicId, $postId, date('Y-m-d H:i:s')]);
            } catch (\Throwable) {
                // Table may not exist pre-migration — alerts are best-effort.
            }
        }
    }

    /** The alerts list and its bell badge share this one filter so the badge
        and the page cannot drift (issue #100): an alert with no topic (for
        example a warning) and one whose topic row is gone stay visible, and
        the rest follow the viewer's forum scope. The topics alias is "t" in
        every query that applies it. */
    private static function viewerFilter(?array $viewer): string
    {
        return ' AND (n.topic_id=0 OR t.id IS NULL OR ' . ForumAccess::visibleSql($viewer, 't.forum_id') . ')';
    }

    public static function unreadCount(int $userId, ?array $viewer): int
    {
        try {
            $st = Db::pdo()->prepare(
                'SELECT COUNT(*) c FROM notifications n LEFT JOIN topics t ON t.id=n.topic_id WHERE n.user_id=? AND read_at IS NULL' . self::viewerFilter($viewer)
            );
            $st->execute([$userId]);
            return (int) $st->fetch()['c'];
        } catch (\Throwable) {
            return 0;
        }
    }

    /** @return array{items: array, total: int} */
    public static function list(int $userId, ?array $viewer, int $page = 1, int $perPage = 25): array
    {
        $pdo = Db::pdo();
        $filter = self::viewerFilter($viewer);
        $cnt = $pdo->prepare('SELECT COUNT(*) c FROM notifications n LEFT JOIN topics t ON t.id=n.topic_id WHERE n.user_id=?' . $filter);
        $cnt->execute([$userId]);
        $total = (int) $cnt->fetch()['c'];
        $offset = max(0, ($page - 1) * $perPage);
        // A deleted topic's title is staff-only (#363); the view says "a
        // deleted topic" when there is none.
        $title = \RetroBB\Core\Auth::hasStaffPowers() ? 't.title' : 'IF(t.deleted=1, NULL, t.title)';
        $st = $pdo->prepare(
            'SELECT n.*, a.username AS actor_name, ' . $title . ' AS topic_title FROM notifications n LEFT JOIN users a ON a.id=n.actor_id LEFT JOIN topics t ON t.id=n.topic_id WHERE n.user_id=?' . $filter . ' ORDER BY n.id DESC LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $userId, \PDO::PARAM_INT);
        $st->bindValue(2, $perPage, \PDO::PARAM_INT);
        $st->bindValue(3, $offset, \PDO::PARAM_INT);
        $st->execute();
        return ['items' => $st->fetchAll(), 'total' => $total];
    }

    public static function markAllRead(int $userId): void
    {
        try {
            Db::pdo()->prepare('UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL')
                ->execute([date('Y-m-d H:i:s'), $userId]);
        } catch (\Throwable) {
        }
    }
}
