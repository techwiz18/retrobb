<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\Modlog;

class Moderation
{
    /** Warn a user. Refuses admin targets (any actor) and mod targets unless
     *  the actor is super. Returns false on refusal. */
    public static function warn(int $userId, int $modId, string $reason, int $postId = 0, int $topicId = 0): bool
    {
        $reason = mb_substr(trim($reason), 0, 500);
        [$target, $actorSuper] = self::staffContext($userId, $modId);
        if (self::staffTargetRefused($target, $actorSuper)) {
            return false;
        }
        try {
            Db::transact(function () use ($userId, $modId, $reason, $postId, $topicId): void {
                try {
                    Db::pdo()->prepare(
                        'INSERT INTO warnings (user_id, warned_by, reason, created_at, post_id, topic_id) VALUES (?,?,?,?,?,?)'
                    )->execute([$userId, $modId, $reason, date('Y-m-d H:i:s'), $postId, $topicId]);
                } catch (\Throwable) {
                    // Pre-010 tables lack post/topic columns — record it anyway.
                    Db::pdo()->prepare(
                        'INSERT INTO warnings (user_id, warned_by, reason, created_at) VALUES (?,?,?,?)'
                    )->execute([$userId, $modId, $reason, date('Y-m-d H:i:s')]);
                    $postId = 0;
                    $topicId = 0;
                }
                Modlog::log($modId, 'warn', 'user', $userId, mb_substr($reason, 0, 200));
                \RetroBB\Models\Notification::create($userId, $modId, 'warning', $topicId, $postId, $reason);
            });
        } catch (\Throwable) {
            return false;
        }
        return true;
    }

    /** @return array warnings newest first; $viewer scopes the topic link. */
    public static function warningsFor(?array $viewer, int $userId): array
    {
        $st = Db::pdo()->prepare(
            'SELECT w.*, u.username AS warned_by_name, t.slug AS topic_slug
             FROM warnings w JOIN users u ON u.id=w.warned_by
             LEFT JOIN topics t ON t.id=w.topic_id AND ' . ForumAccess::visibleSql($viewer, 't.forum_id') . '
             WHERE w.user_id=? ORDER BY w.id DESC'
        );
        $st->execute([$userId]);
        return $st->fetchAll();
    }

    public static function warningCount(int $userId): int
    {
        return Db::countQuery('SELECT COUNT(*) c FROM warnings WHERE user_id=?', [$userId]);
    }

    /** $days null = permanent. Returns ban id, or 0 on refusal (admin targets
     *  always; mod targets need a super actor). */
    public static function ban(int $userId, int $modId, string $reason, ?int $days): int
    {
        [$target, $actorSuper] = self::staffContext($userId, $modId);
        if (self::staffTargetRefused($target, $actorSuper)) {
            return 0;
        }
        $expires = $days === null ? null : date('Y-m-d H:i:s', time() + $days * 86400);
        $id = 0;
        Db::transact(function () use ($userId, $modId, $reason, $expires, $days, &$id): void {
            Db::pdo()->prepare(
                'INSERT INTO bans (user_id, banned_by, reason, expires_at, created_at) VALUES (?,?,?,?,?)'
            )->execute([$userId, $modId, mb_substr(trim($reason), 0, 500), $expires, date('Y-m-d H:i:s')]);
            $id = (int) Db::pdo()->lastInsertId();
            Modlog::log($modId, 'ban', 'user', $userId, ($days === null ? 'permanent' : $days . 'd') . ': ' . mb_substr(trim($reason), 0, 150));
        });
        return $id;
    }

    /** Lifts a ban by ban id, with an optional unban note for the modlog.
     *  Returns the unbanned user id, 0 when missing, or -1 when the target is
     *  staff and the actor is not super (the same shield ban() applies). */
    public static function unban(int $banId, int $modId, string $note = ''): int
    {
        $st = Db::pdo()->prepare('SELECT * FROM bans WHERE id=?');
        $st->execute([$banId]);
        $ban = $st->fetch();
        if (!$ban) {
            return 0;
        }
        [$target, $actorSuper] = self::staffContext((int) $ban['user_id'], $modId);
        // A ban kept after an erasure sits on the Deleted user: it must stay
        // liftable, or its email fingerprint would block that address for good.
        if ($target !== \RetroBB\Core\DeletedUser::GROUP && self::staffTargetRefused($target, $actorSuper)) {
            return -1;
        }
        Db::pdo()->prepare('UPDATE bans SET lifted_at=? WHERE id=?')->execute([date('Y-m-d H:i:s'), $banId]);
        $detail = 'ban #' . $banId;
        $note = mb_substr(trim($note), 0, 200);
        if ($note !== '') {
            $detail .= ': ' . $note;
        }
        Modlog::log($modId, 'unban', 'user', (int) $ban['user_id'], $detail);
        return (int) $ban['user_id'];
    }

    /** Staff-post rule, shared by every post edit/delete path: anyone may
        touch their own posts, but another staffer's post needs a super
        admin. Returns the error or null. */
    public static function staffPostError(array $post, int $actorId, bool $actorSuper, string $verb): ?string
    {
        if ((int) ($post['user_id'] ?? 0) !== $actorId
            && ($post['user_group'] ?? 'member') !== 'member'
            && !$actorSuper) {
            return 'Only super admins can ' . $verb . ' staff posts.';
        }
        return null;
    }

    /** The same shield for topics (#35); single and bulk deletes both ask it. */
    public static function staffTopicError(array $topic, int $actorId, bool $actorSuper, string $verb): ?string
    {
        if ((int) ($topic['user_id'] ?? 0) !== $actorId
            && ($topic['author_group'] ?? 'member') !== 'member'
            && !$actorSuper) {
            return 'Only super admins can ' . $verb . ' staff topics.';
        }
        return null;
    }

    /** Shared post edit/delete policy (#34): the topic page buttons and the
        endpoints consume the same rule. Null = allowed, else the refusal
        message the endpoint flashes. $topicLocked is required, never read off
        $post, so a caller cannot forget it and read as "unlocked";
        $firstPostId/$postCount let a listing pass the values it already has
        instead of re-querying per post. */
    public static function postActionError(array $post, string $action, bool $topicLocked, ?int $firstPostId = null, ?int $postCount = null): ?string
    {
        $me = \RetroBB\Core\Auth::user();
        if (!$me) {
            return 'You must be logged in to ' . $action . ' posts.';
        }
        if ($err = self::staffPostError($post, (int) $me['id'], \RetroBB\Core\Auth::isSuper(), $action)) {
            return $err;
        }
        if (\RetroBB\Core\Auth::isMod()) {
            return null;
        }
        if ((int) $post['user_id'] !== (int) $me['id']) {
            return $action === 'edit' ? 'You can only edit your own posts.' : 'You can only delete your own posts.';
        }
        if ($action === 'edit') {
            $mins = \RetroBB\Core\Settings::int('edit_window_mins');
            if ($mins > 0 && (time() - strtotime((string) $post['created_at'])) > $mins * 60) {
                return 'The edit window (' . $mins . ' min) has expired.';
            }
            return null;
        }
        if ($topicLocked) {
            return 'This topic is locked.';
        }
        $mins = \RetroBB\Core\Settings::int('delete_window_mins');
        if ($mins > 0 && (time() - strtotime((string) $post['created_at'])) > $mins * 60) {
            return 'The delete window (' . $mins . ' min) has expired.';
        }
        // First posts anchor their threads: only removable while they're the
        // only post (which removes the whole topic) — otherwise mods only.
        $firstPostId ??= Topic::firstPostId((int) $post['topic_id']);
        if ((int) $post['id'] === $firstPostId) {
            $postCount ??= Db::countQuery('SELECT COUNT(*) c FROM posts WHERE topic_id=? AND deleted=0', [(int) $post['topic_id']]);
            if ($postCount > 1) {
                return 'The opening post can only be removed by a moderator.';
            }
        }
        return null;
    }

    /** Whether the viewer may warn or ban this member: the target shield
        warn() and ban() enforce, exposed so the profile buttons agree. */
    public static function canPunish(int $userId): bool
    {
        $me = \RetroBB\Core\Auth::user();
        [$target, $actorSuper] = self::staffContext($userId, (int) ($me['id'] ?? 0));
        return !self::staffTargetRefused($target, $actorSuper);
    }

    /** Never admins; staff targets need a super actor. */
    private static function staffTargetRefused(string $target, bool $actorSuper): bool
    {
        return $target === 'admin' || $target === \RetroBB\Core\DeletedUser::GROUP || ($target === 'mod' && !$actorSuper);
    }

    /** Target group + whether the actor is super. Pre-tier schemas lack the
     *  column: then every admin counts as super (old behavior preserved). */
    private static function staffContext(int $userId, int $modId): array
    {
        try {
            $st = Db::pdo()->prepare('SELECT id, user_group, is_super FROM users WHERE id IN (?,?)');
            $st->execute([$userId, $modId]);
            $rows = [];
            foreach ($st->fetchAll() as $row) {
                $rows[(int) $row['id']] = $row;
            }
            $tGroup = $rows[$userId]['user_group'] ?? 'member';
            $aGroup = $rows[$modId]['user_group'] ?? 'member';
            $aSuper = $aGroup === 'admin' && (int) ($rows[$modId]['is_super'] ?? 0) === 1;
            return [$tGroup, $aSuper];
        } catch (\Throwable) {
            $st = Db::pdo()->prepare('SELECT id, user_group FROM users WHERE id IN (?,?)');
            $st->execute([$userId, $modId]);
            $groups = [];
            foreach ($st->fetchAll() as $row) {
                $groups[(int) $row['id']] = $row['user_group'] ?? 'member';
            }
            $tGroup = $groups[$userId] ?? 'member';
            $aGroup = $groups[$modId] ?? 'member';
            return [$tGroup, $aGroup === 'admin'];
        }
    }

    /** Active (non-lifted, non-expired) ban for a user, or null. */

    /** SQL: this bans row still binds. One `?` = now. Only a real stamp lifts or
     *  expires a ban, so stray text (a literal 'NULL' from a hand edit or an
     *  import) can never switch a ban off. */
    public const IN_FORCE = "NOT COALESCE(lifted_at REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$', 0) "
        . "AND NOT COALESCE(expires_at REGEXP '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$' AND expires_at <= ?, 0)";

    /** Same rule for a fetched row (ban list pages). */
    public static function banState(array $b, ?int $now = null): string
    {
        $stamp = static fn ($v): bool => is_string($v) && preg_match('/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/', $v) === 1;
        if ($stamp($b['lifted_at'] ?? null)) {
            return 'lifted';
        }
        if ($stamp($b['expires_at'] ?? null) && strtotime($b['expires_at']) <= ($now ?? time())) {
            return 'expired';
        }
        return 'active';
    }

    public static function activeBan(int $userId): ?array
    {
        $st = Db::pdo()->prepare(
            "SELECT * FROM bans WHERE user_id=? AND " . self::IN_FORCE . " ORDER BY id DESC LIMIT 1"
        );
        $st->execute([$userId, date('Y-m-d H:i:s')]);
        $r = $st->fetch();
        return $r ?: null;
    }

    /** Does an active ban hold this email's fingerprint (an erased, banned member's address)? */
    public static function emailBanned(string $email): bool
    {
        $fp = \RetroBB\Core\Erasure::banFingerprint($email);
        if ($fp === null) {
            return false;
        }
        try {
            $st = Db::pdo()->prepare('SELECT 1 FROM bans WHERE email_fingerprint=? AND ' . self::IN_FORCE . ' LIMIT 1');
            $st->execute([$fp, date('Y-m-d H:i:s')]);
            return (bool) $st->fetchColumn();
        } catch (\Throwable $t) {
            // Pre-029 schema: no fingerprints can exist yet.
            return false;
        }
    }

    /** Total ban rows (for paging the mod/admin ban history). */
    public static function banCount(): int
    {
        return Db::countQuery('SELECT COUNT(*) c FROM bans');
    }

    /** How many bans are in force right now (counts every row, no window). */
    public static function activeBanCount(): int
    {
        return Db::countQuery(
            'SELECT COUNT(*) c FROM bans WHERE ' . self::IN_FORCE,
            [date('Y-m-d H:i:s')]
        );
    }

    /** @return array active + recent bans */
    public static function banPage(int $page = 1, int $perPage = 50): array    {
        $page = max(1, $page);
        $perPage = max(1, min(200, $perPage));
        $offset = ($page - 1) * $perPage;
        $st = Db::pdo()->prepare(
            'SELECT b.*, u.username, a.username AS banned_by_name FROM bans b JOIN users u ON u.id=b.user_id JOIN users a ON a.id=b.banned_by ORDER BY b.id DESC LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $perPage, \PDO::PARAM_INT);
        $st->bindValue(2, $offset, \PDO::PARAM_INT);
        $st->execute();
        return $st->fetchAll();
    }

    /** Actions a bulk run may apply (#66). */
    public const BULK_ACTIONS = ['move', 'delete', 'lock', 'unlock', 'pin', 'unpin'];

    /**
     * Apply one action to many topics in a single transaction (#66).
     *
     * Each topic goes through its single-topic write path — Topic::hide(),
     * Topic::move(), Topic::setFlags() — so counters, ghosts and modlog rows
     * come out exactly as they would one at a time. A refusal on any topic
     * throws: the transaction rolls the whole batch back, modlog included.
     * The caller has already checked ForumAccess for a move destination.
     *
     * @param int[] $ids topics in the order they should be applied
     * @return array{ok: bool, error: string|null, results: array<int, array{id: int, title: string, ok: bool, message: string}>}
     */
    public static function bulkTopics(array $ids, string $action, int $destForumId = 0): array
    {
        $me = \RetroBB\Core\Auth::user();
        $actor = (int) ($me['id'] ?? 0);
        if (!in_array($action, self::BULK_ACTIONS, true)) {
            // Never fall through to a write: the delete branch is the default.
            return ['ok' => false, 'error' => 'Unknown bulk action.', 'results' => []];
        }
        $topics = [];
        foreach (array_values(array_unique(array_map('intval', $ids))) as $id) {
            $topic = Topic::find($id);
            if (!$topic) {
                return self::bulkRolledBack($topics, $id, 'That topic no longer exists.');
            }
            $topics[$id] = $topic;
        }
        $results = [];
        $failure = null;
        try {
            Db::transact(function () use ($topics, $action, $destForumId, $actor, &$results, &$failure): void {
                $flag = in_array($action, ['lock', 'unlock'], true) ? 'locked'
                    : (in_array($action, ['pin', 'unpin'], true) ? 'pinned' : '');
                foreach ($topics as $id => $topic) {
                    $title = (string) $topic['title'];
                    if ($flag !== '') {
                        // Same shield as the single-topic pin/lock toggle.
                        if ($err = self::staffTopicError($topic, $actor, \RetroBB\Core\Auth::isSuper(), $action)) {
                            $failure = [$id, $err];
                            throw new \RuntimeException($err);
                        }
                        $want = ($action === 'lock' || $action === 'pin') ? 1 : 0;
                        if ((int) $topic[$flag] === $want) {
                            $results[$id] = ['ok' => true, 'message' => 'unchanged'];
                            continue;
                        }
                        Topic::setFlags($id, $flag, $want);
                        Modlog::log($actor, $action, 'topic', $id, mb_substr($title, 0, 150));
                        $results[$id] = ['ok' => true, 'message' => $action === 'lock' ? 'locked'
                            : ($action === 'unlock' ? 'unlocked' : ($action === 'pin' ? 'pinned' : 'unpinned'))];
                        continue;
                    }
                    if ($action === 'move') {
                        if ($err = self::staffTopicError($topic, $actor, \RetroBB\Core\Auth::isSuper(), 'move')) {
                            $failure = [$id, $err];
                            throw new \RuntimeException($err);
                        }
                        if ((int) $topic['forum_id'] === $destForumId) {
                            $results[$id] = ['ok' => true, 'message' => 'already there'];
                            continue;
                        }
                        // Topic::move writes its own modlog row and recounts both forums.
                        $res = Topic::move($id, $destForumId, false, $actor);
                        if (!$res['ok']) {
                            $failure = [$id, (string) $res['error']];
                            throw new \RuntimeException((string) $res['error']);
                        }
                        $results[$id] = ['ok' => true, 'message' => 'moved'];
                        continue;
                    }
                    if ((int) $topic['deleted'] === 1) {
                        $results[$id] = ['ok' => true, 'message' => 'already deleted'];
                        continue;
                    }
                    // Same shield as the single-topic delete.
                    if ($err = self::staffTopicError($topic, $actor, \RetroBB\Core\Auth::isSuper(), 'delete')) {
                        $failure = [$id, $err];
                        throw new \RuntimeException($err);
                    }
                    Topic::hide($id, $actor);
                    Modlog::log($actor, 'delete', 'topic', $id, mb_substr($title, 0, 150));
                    $results[$id] = ['ok' => true, 'message' => 'deleted'];
                }
            });
        } catch (\Throwable $t) {
            [$failId, $message] = $failure ?? [0, 'The batch was rolled back.'];
            return self::bulkRolledBack($topics, $failId, $message);
        }
        $out = [];
        foreach ($topics as $id => $topic) {
            $out[] = [
                'id' => $id,
                'title' => (string) $topic['title'],
                'ok' => true,
                'message' => $results[$id]['message'] ?? 'unchanged',
            ];
        }
        return ['ok' => true, 'error' => null, 'results' => $out];
    }

    /**
     * Per-topic outcome after a rollback: the failing topic carries the reason,
     * everything else says plainly that it was not applied.
     *
     * @param array<int, array> $topics
     * @return array{ok: bool, error: string, results: array<int, array{id: int, title: string, ok: bool, message: string}>}
     */
    private static function bulkRolledBack(array $topics, int $failId, string $message): array
    {
        $out = [];
        foreach ($topics as $id => $topic) {
            $out[] = [
                'id' => $id,
                'title' => (string) $topic['title'],
                'ok' => false,
                'message' => $id === $failId ? $message : 'not applied (batch rolled back)',
            ];
        }
        return ['ok' => false, 'error' => $message, 'results' => $out];
    }
}
