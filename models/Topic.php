<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\PostBody;
use RetroBB\Core\Slug;

class Topic
{
    public static function find(int $id): ?array
    {
        $st = Db::pdo()->prepare('SELECT t.*, u.username AS author, u.user_group AS author_group, f.name AS forum_name FROM topics t JOIN users u ON u.id=t.user_id JOIN forums f ON f.id=t.forum_id WHERE t.id=?');
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    /** Staff pass $includeHidden to see soft-deleted posts in place (#65). */
    public static function posts(int $topicId, int $page, int $perPage, bool $includeHidden = false): array
    {
        $pdo = Db::pdo();
        $hidden = $includeHidden ? '' : ' AND deleted=0';
        $cnt = $pdo->prepare('SELECT COUNT(*) c FROM posts WHERE topic_id=?' . $hidden);
        $cnt->execute([$topicId]);
        $total = (int) $cnt->fetch()['c'];
        $offset = max(0, ($page - 1) * $perPage);
        try {
            $st = $pdo->prepare(
                'SELECT p.*, u.username, u.user_group, u.posts_count AS user_posts, u.created_at AS user_since,
                         u.avatar_kind, u.avatar_url, u.avatar_file
                 FROM posts p JOIN users u ON u.id=p.user_id
                 WHERE p.topic_id=? ' . $hidden . ' ORDER BY p.id ASC LIMIT ? OFFSET ?'
            );
            $st->bindValue(1, $topicId, \PDO::PARAM_INT);
            $st->bindValue(2, $perPage, \PDO::PARAM_INT);
            $st->bindValue(3, $offset, \PDO::PARAM_INT);
            $st->execute();
        } catch (\Throwable) {
            // Pre-avatar schema: same rows without avatar columns (helper falls back).
            $st = $pdo->prepare(
                'SELECT p.*, u.username, u.user_group, u.posts_count AS user_posts, u.created_at AS user_since
                 FROM posts p JOIN users u ON u.id=p.user_id
                 WHERE p.topic_id=? ' . $hidden . ' ORDER BY p.id ASC LIMIT ? OFFSET ?'
            );
            $st->bindValue(1, $topicId, \PDO::PARAM_INT);
            $st->bindValue(2, $perPage, \PDO::PARAM_INT);
            $st->bindValue(3, $offset, \PDO::PARAM_INT);
            $st->execute();
        }
        return ['posts' => $st->fetchAll(), 'total' => $total];
    }

    public static function create(int $forumId, int $userId, string $title, string $bbcode): array
    {
        $title = trim($title);
        $bbcode = trim($bbcode);
        if ($userId <= 0) {
            return ['ok' => false, 'error' => 'Not logged in.'];
        }
        if (mb_strlen($title) < 3 || mb_strlen($title) > 120) {
            return ['ok' => false, 'error' => 'Title must be 3–120 characters.'];
        }
        if (mb_strlen($bbcode) < 2 || mb_strlen($bbcode) > 20000) {
            return ['ok' => false, 'error' => 'Post body is too short or too long.'];
        }
        $wait = self::floodWait($userId, \RetroBB\Core\Auth::hasStaffPowers());
        if ($wait > 0) {
            return ['ok' => false, 'error' => "Slow down — please wait $wait more second(s)."];
        }
        $pdo = Db::pdo();
        return Db::transact(function () use ($pdo, $forumId, $userId, $title, $bbcode): array {
            $now = date('Y-m-d H:i:s');
            $st = $pdo->prepare('INSERT INTO topics (forum_id, user_id, title, slug, created_at, last_post_at, last_post_user_id, posts_count) VALUES (?,?,?,?,?,?,?,1)');
            $st->execute([$forumId, $userId, $title, Slug::make($title), $now, $now, $userId]);
            $tid = (int) $pdo->lastInsertId();
            $pid = PostBody::insert($tid, $userId, $bbcode, $now);
            $pdo->prepare('UPDATE forums SET topics_count=topics_count+1, posts_count=posts_count+1, last_topic_id=? WHERE id=?')->execute([$tid, $forumId]);
            self::bumpParentForums($pdo, $forumId, 1, 1, $tid);
            $pdo->prepare('UPDATE users SET posts_count=posts_count+1 WHERE id=?')->execute([$userId]);
            \RetroBB\Core\Hooks::do_action('topic_created', $tid);
            self::notifyMentions($bbcode, $userId, $tid, $pid);
            $row = self::find($tid);
            return ['ok' => true, 'topic' => $row];
        });
    }

    public static function reply(int $topicId, int $userId, string $bbcode): array
    {
        $topic = self::find($topicId);
        if (!$topic || (int) $topic['deleted'] === 1) {
            return ['ok' => false, 'error' => 'Topic not found.'];
        }
        if ($userId <= 0) {
            return ['ok' => false, 'error' => 'Not logged in.'];
        }
        if ((int) $topic['locked'] === 1 && !\RetroBB\Core\Auth::hasStaffPowers()) {
            return ['ok' => false, 'error' => 'This topic is locked.'];
        }
        $bbcode = trim($bbcode);
        if (mb_strlen($bbcode) < 2 || mb_strlen($bbcode) > 20000) {
            return ['ok' => false, 'error' => 'Reply is too short or too long.'];
        }
        $wait = self::floodWait($userId, \RetroBB\Core\Auth::hasStaffPowers());
        if ($wait > 0) {
            return ['ok' => false, 'error' => "Slow down — please wait $wait more second(s)."];
        }
        $pdo = Db::pdo();
        return Db::transact(function () use ($pdo, $topicId, $topic, $userId, $bbcode): array {
            $now = date('Y-m-d H:i:s');
            $pid = PostBody::insert($topicId, $userId, $bbcode, $now);
            $pdo->prepare('UPDATE topics SET posts_count=posts_count+1, last_post_at=?, last_post_user_id=? WHERE id=?')->execute([$now, $userId, $topicId]);
            $pdo->prepare('UPDATE forums SET posts_count=posts_count+1, last_topic_id=? WHERE id=?')->execute([$topicId, $topic['forum_id']]);
            self::bumpParentForums($pdo, (int) $topic['forum_id'], 0, 1, $topicId);
            $pdo->prepare('UPDATE users SET posts_count=posts_count+1 WHERE id=?')->execute([$userId]);
            \RetroBB\Core\Hooks::do_action('post_created', $topicId, $pid, $userId);
            // Reply alert for the topic starter + mention alerts for @names.
            if ((int) $topic['user_id'] !== $userId) {
                \RetroBB\Models\Notification::create((int) $topic['user_id'], $userId, 'reply', $topicId, $pid);
            }
            self::notifyMentions($bbcode, $userId, $topicId, $pid);
            return ['ok' => true];
        });
    }

    public static function bumpViews(int $id): void
    {
        Db::pdo()->prepare('UPDATE topics SET views=views+1 WHERE id=?')->execute([$id]);
    }

    public static function setFlags(int $id, string $flag, int $val): void
    {
        if (!in_array($flag, ['pinned', 'locked'], true)) {
            return;
        }
        Db::pdo()->prepare("UPDATE topics SET $flag=? WHERE id=?")->execute([$val ? 1 : 0, $id]);
    }

    /**
     * Soft-delete a topic (#65): the row stays for staff to restore or purge,
     * but every listing, search and counter ignores it. The counters are
     * recomputed from visible rows rather than decremented, so hiding and
     * restoring the same content is symmetric and purging cannot refund twice.
     */
    public static function hide(int $id, int $actorId): void
    {
        $t = self::find($id);
        if (!$t || (int) $t['deleted'] === 1) {
            return;
        }
        Db::transact(function () use ($id, $t, $actorId): void {
            Db::pdo()->prepare('UPDATE topics SET deleted=1, deleted_by=?, deleted_at=? WHERE id=?')
                ->execute([$actorId, date('Y-m-d H:i:s'), $id]);
            self::recountUsers(self::authors($id));
            self::recountForum((int) $t['forum_id']);
        });
    }

    /** Bring a hidden topic back; counts return exactly once. */
    public static function restore(int $id): void
    {
        $t = self::find($id);
        if (!$t || (int) $t['deleted'] === 0) {
            return;
        }
        Db::transact(function () use ($id, $t): void {
            Db::pdo()->prepare('UPDATE topics SET deleted=0, deleted_by=NULL, deleted_at=NULL WHERE id=?')
                ->execute([$id]);
            self::recountUsers(self::authors($id));
            self::recountTopic($id);
            self::recountForum((int) $t['forum_id']);
        });
    }

    /** Remove a hidden topic for good. Its counters were refunded at hide. */
    public static function purge(int $id): bool
    {
        $t = self::find($id);
        if (!$t || (int) $t['deleted'] !== 1) {
            return false;
        }
        $pdo = Db::pdo();
        Db::transact(function () use ($pdo, $id, $t): void {
            $authors = self::authors($id);
            $pdo->prepare('DELETE FROM posts WHERE topic_id=?')->execute([$id]);
            $pdo->prepare('DELETE FROM topics WHERE id=?')->execute([$id]);
            self::recountUsers($authors);
            self::recountForum((int) $t['forum_id']);
        });
        return true;
    }

    /** @return int[] users who posted in the topic (hidden posts included). */
    private static function authors(int $topicId): array
    {
        $st = Db::pdo()->prepare('SELECT DISTINCT user_id FROM posts WHERE topic_id=?');
        $st->execute([$topicId]);
        return array_map('intval', array_column($st->fetchAll(), 'user_id'));
    }

    /** Recompute users' post counts from visible posts, so hide/restore/purge
        always leave the same number instead of drifting by increments. */
    public static function recountUsers(array $userIds): void
    {
        $userIds = array_values(array_unique(array_map('intval', $userIds)));
        if (!$userIds) {
            return;
        }
        Db::pdo()->exec(
            'UPDATE users u SET posts_count = (SELECT COUNT(*) FROM posts p JOIN topics t ON t.id=p.topic_id
             WHERE p.user_id=u.id AND p.deleted=0 AND t.deleted=0)
             WHERE u.id IN (' . implode(',', $userIds) . ')'
        );
    }

    public static function recountTopic(int $topicId): void
    {
        $pdo = Db::pdo();
        $n = (int) $pdo->query('SELECT COUNT(*) c FROM posts WHERE topic_id=' . $topicId . ' AND deleted=0')->fetch()['c'];
        $last = $pdo->query('SELECT user_id, created_at FROM posts WHERE topic_id=' . $topicId . ' AND deleted=0 ORDER BY id DESC LIMIT 1')->fetch();
        if ($last) {
            $pdo->prepare('UPDATE topics SET posts_count=?, last_post_at=?, last_post_user_id=? WHERE id=?')
                ->execute([$n, $last['created_at'], $last['user_id'], $topicId]);
        } else {
            $pdo->prepare('UPDATE topics SET posts_count=0 WHERE id=?')->execute([$topicId]);
        }
    }

    public static function recountForum(int $forumId): void
    {
        $pdo = Db::pdo();
        // A parent's cells are its whole subtree (issue #67), so a change in a
        // child recounts the child and every ancestor.
        // hygiene-exempt(viewer-counters): recountForum tallies stored subtree
        // totals, not a viewer's rows — counters keep their meaning (spec #97).
        foreach (array_merge([$forumId], Board::ancestorsOf($forumId)) as $id) {
            $in = implode(',', array_merge([$id], Board::descendantIds($id)));
            $tc = (int) $pdo->query("SELECT COUNT(*) c FROM topics WHERE forum_id IN ($in) AND deleted=0")->fetch()['c'];
            $pc = (int) $pdo->query("SELECT COUNT(*) c FROM posts p JOIN topics t ON t.id=p.topic_id WHERE t.forum_id IN ($in) AND p.deleted=0 AND t.deleted=0")->fetch()['c'];
            $last = $pdo->query("SELECT id FROM topics WHERE forum_id IN ($in) AND deleted=0 ORDER BY last_post_at DESC, id DESC LIMIT 1")->fetch();
            $pdo->prepare('UPDATE forums SET topics_count=?, posts_count=?, last_topic_id=? WHERE id=?')
                ->execute([$tc, $pc, $last['id'] ?? null, $id]);
        }
    }

    /** Keep each ancestor's cells and last-topic pointer in step with a post. */
    private static function bumpParentForums(\PDO $pdo, int $forumId, int $topics, int $posts, int $lastTopicId): void
    {
        foreach (Board::ancestorsOf($forumId) as $ancestor) {
            $pdo->prepare(
                'UPDATE forums SET topics_count=topics_count+?, posts_count=posts_count+?, last_topic_id=? WHERE id=?'
            )->execute([$topics, $posts, $lastTopicId, $ancestor]);
        }
    }

    /** Seconds a member must still wait before posting (0 = ok). Mods bypass. */
    public static function floodWait(int $userId, bool $isMod): int
    {
        if ($isMod) {
            return 0;
        }
        $secs = \RetroBB\Core\Settings::int('flood_seconds');
        if ($secs === 0) {
            return 0;
        }
        $since = \RetroBB\Models\Post::secondsSinceLastPost($userId);
        if ($since === null) {
            return 0;
        }
        return max(0, $secs - $since);
    }

    /** Search topics by title for the merge picker, within the viewer's
        reply scope (the forums where the actor may reply; "0=1" finds none). */
    public static function search(string $q, int $excludeId, ?array $viewer, int $limit = 20): array
    {
        $pdo = Db::pdo();
        $visibleSql = ForumAccess::visibleSql($viewer, 't.forum_id', ForumAccess::REPLY);
        $q = trim(mb_substr($q, 0, 100));
        if ($q === '') {
            $st = $pdo->prepare(
                'SELECT t.id, t.title, t.slug, f.name AS forum_name FROM topics t JOIN forums f ON f.id=t.forum_id WHERE t.id != ? AND t.deleted=0 AND ' . $visibleSql . ' ORDER BY t.last_post_at DESC LIMIT ?'
            );
            $st->bindValue(1, $excludeId, \PDO::PARAM_INT);
            $st->bindValue(2, $limit, \PDO::PARAM_INT);
            $st->execute();
            return $st->fetchAll();
        }
        $st = $pdo->prepare(
            'SELECT t.id, t.title, t.slug, f.name AS forum_name FROM topics t JOIN forums f ON f.id=t.forum_id WHERE t.id != ? AND t.deleted=0 AND ' . $visibleSql . ' AND t.title LIKE ? ORDER BY t.last_post_at DESC LIMIT ?'
        );
        $st->bindValue(1, $excludeId, \PDO::PARAM_INT);
        $st->bindValue(2, \RetroBB\Models\Search::like($q), \PDO::PARAM_STR);
        $st->bindValue(3, $limit, \PDO::PARAM_INT);
        $st->execute();
        return $st->fetchAll();
    }

    /** Id of the topic's first post (its title lives here). */
    public static function firstPostId(int $topicId): int
    {
        $row = Db::pdo()->query('SELECT MIN(id) m FROM posts WHERE topic_id=' . $topicId)->fetch();
        return (int) ($row['m'] ?? 0);
    }

    /** Retitle a topic (slug follows; old URLs still 301 via the id). */
    public static function retitle(int $id, string $title): array
    {
        $title = trim($title);
        if (mb_strlen($title) < 3 || mb_strlen($title) > 120) {
            return ['ok' => false, 'error' => 'Title must be 3–120 characters.'];
        }
        Db::pdo()->prepare('UPDATE topics SET title=?, slug=? WHERE id=?')->execute([$title, Slug::make($title), $id]);
        return ['ok' => true];
    }

    public static function move(int $id, int $destForumId, bool $ghost, int $modId): array
    {
        $topic = self::find($id);
        $dest = Board::forum($destForumId);
        if (!$topic || !$dest) {
            return ['ok' => false, 'error' => 'Topic or forum not found.'];
        }
        if ((int) $topic['forum_id'] === $destForumId) {
            return ['ok' => false, 'error' => 'Already in that forum.'];
        }
        $pdo = Db::pdo();
        $srcForumId = (int) $topic['forum_id'];
        return Db::transact(function () use ($pdo, $id, $topic, $destForumId, $ghost, $modId, $srcForumId): array {
            $pdo->prepare('UPDATE topics SET forum_id=? WHERE id=?')->execute([$destForumId, $id]);
            if ($ghost) {
                $now = date('Y-m-d H:i:s');
                $newUrl = Slug::topicUrl(array_merge($topic, ['id' => $id]));
                // A ghost stub is board furniture, not user content: the sentinel
                // body_bbcode is the marker views/HtmlRepair drop, so it is
                // written raw instead of going through the normal post writer.
                $pdo->prepare('INSERT INTO topics (forum_id, user_id, title, slug, pinned, locked, views, posts_count, created_at, last_post_at, last_post_user_id, moved_to_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)')
                    ->execute([$srcForumId, $modId, 'Moved: ' . $topic['title'], Slug::make('moved-' . $topic['title']), 0, 1, 0, 1, $now, $now, $modId, $id]);
                $gid = (int) $pdo->lastInsertId();
                $html = PostBody::render('This topic has moved here: [url=' . $newUrl . ']' . $topic['title'] . '[/url]');
                $pdo->prepare('INSERT INTO posts (topic_id, user_id, body_bbcode, body_html, created_at) VALUES (?,?,?,?,?)')
                    ->execute([$gid, $modId, 'moved-stub', $html, $now]);
            }
            self::recountForum($srcForumId);
            self::recountForum($destForumId);
            \RetroBB\Core\Modlog::log($modId, 'move', 'topic', $id, "forum $srcForumId -> $destForumId" . ($ghost ? ' (ghost)' : ''));
            return ['ok' => true];
        });
    }

    public static function split(int $id, array $postIds, string $title, int $modId): array
    {
        $topic = self::find($id);
        $title = trim($title);
        $postIds = array_values(array_unique(array_map('intval', $postIds)));
        if (!$topic) {
            return ['ok' => false, 'error' => 'Topic not found.'];
        }
        // The new topic would be visible, and so would the posts (#363).
        if ((int) $topic['deleted'] === 1) {
            return ['ok' => false, 'error' => 'Restore this topic before splitting it.'];
        }
        if (mb_strlen($title) < 3 || mb_strlen($title) > 120) {
            return ['ok' => false, 'error' => 'New title must be 3–120 characters.'];
        }
        if (count($postIds) < 1) {
            return ['ok' => false, 'error' => 'Select at least one post to split.'];
        }
        $pdo = Db::pdo();
        // Only posts actually in this topic, never ALL of them.
        $all = $pdo->query('SELECT id FROM posts WHERE topic_id=' . (int) $id . ' ORDER BY id')->fetchAll();
        $allIds = array_map(fn($r) => (int) $r['id'], $all);
        $postIds = array_values(array_intersect($postIds, $allIds));
        if (count($postIds) < 1 || count($postIds) >= count($allIds)) {
            return ['ok' => false, 'error' => 'Cannot split zero or all posts.'];
        }
        $now = date('Y-m-d H:i:s');
        $firstMover = $pdo->query('SELECT user_id, created_at FROM posts WHERE id=' . $postIds[0])->fetch();
        return Db::transact(function () use ($pdo, $topic, $title, $postIds, $now, $firstMover, $modId, $id): array {
            $pdo->prepare('INSERT INTO topics (forum_id, user_id, title, slug, created_at, last_post_at, last_post_user_id, posts_count) VALUES (?,?,?,?,?,?,?,0)')
                ->execute([(int) $topic['forum_id'], (int) $firstMover['user_id'], $title, Slug::make($title), $firstMover['created_at'], $now, $modId]);
            $newId = (int) $pdo->lastInsertId();
            $in = implode(',', $postIds);
            $pdo->exec("UPDATE posts SET topic_id=$newId WHERE id IN ($in)");
            self::recountTopic($id);
            self::recountTopic($newId);
            self::recountForum((int) $topic['forum_id']);
            \RetroBB\Core\Modlog::log($modId, 'split', 'topic', $id, count($postIds) . " posts -> t$newId");
            return ['ok' => true, 'new_id' => $newId];
        });
    }

    public static function merge(int $sourceId, int $targetId, int $modId): array
    {
        if ($sourceId === $targetId) {
            return ['ok' => false, 'error' => 'Cannot merge a topic into itself.'];
        }
        $src = self::find($sourceId);
        $dst = self::find($targetId);
        if (!$src || !$dst) {
            return ['ok' => false, 'error' => 'Topic not found.'];
        }
        // Moved posts take the target's visibility (#363).
        if ((int) $src['deleted'] === 1 && (int) $dst['deleted'] === 0) {
            return ['ok' => false, 'error' => 'Restore this topic before merging it into a visible one.'];
        }
        $pdo = Db::pdo();
        return Db::transact(function () use ($pdo, $sourceId, $targetId, $src, $dst, $modId): array {
            $pdo->exec("UPDATE posts SET topic_id=$targetId WHERE topic_id=$sourceId");
            $pdo->prepare('DELETE FROM topics WHERE id=?')->execute([$sourceId]);
            self::recountTopic($targetId);
            self::recountForum((int) $src['forum_id']);
            if ((int) $dst['forum_id'] !== (int) $src['forum_id']) {
                self::recountForum((int) $dst['forum_id']);
            }
            \RetroBB\Core\Modlog::log($modId, 'merge', 'topic', $sourceId, "merged into t$targetId");
            return ['ok' => true];
        });
    }

    /** Mention alerts for @names in a post (skips the author; no-ops when disabled). */
    private static function notifyMentions(string $bbcode, int $actorId, int $topicId, int $postId): void
    {
        if (!feature('mentions')) {
            return;
        }        try {
            $names = \RetroBB\Core\Mentions::extract($bbcode);
            foreach (\RetroBB\Core\Mentions::resolveIds($names, $actorId) as $uid) {
                \RetroBB\Models\Notification::create($uid, $actorId, 'mention', $topicId, $postId);
            }
        } catch (\Throwable) {
        }
    }
}
