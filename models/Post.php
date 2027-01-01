<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;

class Post
{
    // hygiene-exempt(single-row): one post by id; the controller guards its
    // forum before rendering (ForumAccess::requireView).
    public static function find(int $id): ?array
    {
        $st = Db::pdo()->prepare(
            'SELECT p.*, u.username, u.user_group, t.forum_id, t.title AS topic_title, t.slug AS topic_slug, t.locked,
                    t.deleted AS topic_deleted
             FROM posts p JOIN users u ON u.id=p.user_id JOIN topics t ON t.id=p.topic_id WHERE p.id=?'
        );
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    /**
     * Deleted content (the post, or the topic holding it) does not exist for
     * anyone without staff powers (#363). $post comes from find().
     */
    public static function isHiddenFromViewer(array $post): bool
    {
        return ((int) $post['deleted'] === 1 || (int) $post['topic_deleted'] === 1)
            && !\RetroBB\Core\Auth::hasStaffPowers();
    }

    /**
     * Soft-delete a post (#65). The opening post anchors its topic, so hiding
     * it hides the whole topic; returns the topic id, or null when the topic
     * went with it (the caller redirects to the forum, as the hard delete did).
     */
    public static function hide(int $id, int $actorId): ?int
    {
        $post = self::find($id);
        if (!$post) {
            return null;
        }
        $topicId = (int) $post['topic_id'];
        if ((int) $post['deleted'] === 1) {
            return $topicId;
        }
        if ($id === Topic::firstPostId($topicId)) {
            Topic::hide($topicId, $actorId);
            return null;
        }
        Db::transact(function () use ($post, $id, $topicId, $actorId): void {
            Db::pdo()->prepare('UPDATE posts SET deleted=1, deleted_by=?, deleted_at=? WHERE id=?')
                ->execute([$actorId, date('Y-m-d H:i:s'), $id]);
            Topic::recountUsers([(int) $post['user_id']]);
            Topic::recountTopic($topicId);
            Topic::recountForum((int) $post['forum_id']);
        });
        return $topicId;
    }

    /** Un-hide a post. Its counters were refunded at hide, so restore just
        recounts; a post whose topic is hidden comes back with the topic. */
    public static function restore(int $id): bool
    {
        $post = self::find($id);
        if (!$post || (int) $post['deleted'] !== 1 || (int) ($post['topic_deleted'] ?? 0) === 1) {
            return false;
        }
        $topicId = (int) $post['topic_id'];
        Db::transact(function () use ($post, $id, $topicId): void {
            Db::pdo()->prepare('UPDATE posts SET deleted=0, deleted_by=NULL, deleted_at=NULL WHERE id=?')
                ->execute([$id]);
            Topic::recountUsers([(int) $post['user_id']]);
            Topic::recountTopic($topicId);
            Topic::recountForum((int) $post['forum_id']);
        });
        return true;
    }

    /** Remove a hidden post for good. The opening post goes with its topic. */
    public static function purge(int $id): bool
    {
        $post = self::find($id);
        if (!$post || (int) $post['deleted'] !== 1
            || (int) ($post['topic_deleted'] ?? 0) === 1
            || $id === Topic::firstPostId((int) $post['topic_id'])) {
            return false;
        }
        $topicId = (int) $post['topic_id'];
        Db::transact(function () use ($post, $id, $topicId): void {
            Db::pdo()->prepare('DELETE FROM posts WHERE id=?')->execute([$id]);
            Topic::recountUsers([(int) $post['user_id']]);
            Topic::recountTopic($topicId);
            Topic::recountForum((int) $post['forum_id']);
        });
        return true;
    }

    /** Seconds since this user last posted (anywhere), or null if never. */
    public static function secondsSinceLastPost(int $userId): ?int
    {
        $st = Db::pdo()->prepare('SELECT created_at FROM posts WHERE user_id=? AND deleted=0 ORDER BY id DESC LIMIT 1');
        $st->execute([$userId]);
        $row = $st->fetch();
        if (!$row) {
            return null;
        }
        try {
            return max(0, time() - (new \DateTime($row['created_at']))->getTimestamp());
        } catch (\Throwable) {
            return null;
        }
    }
}
