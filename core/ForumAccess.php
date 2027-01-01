<?php
declare(strict_types=1);

namespace RetroBB\Core;

use RetroBB\Models\Board;

/**
 * The one place a per-forum permission is decided (issue #64).
 *
 * Every route, listing and picker asks this class; nothing else reads the
 * matrix. forum_permissions stores one row per (forum, group) with a boolean
 * per action; a missing row or NULL column means "inherit", which resolves up
 * the forum's ancestor chain and falls back to the group default when no
 * ancestor sets it (issue #67).
 *
 *   ForumAccess::allowed(Auth::user(), $forumId, ForumAccess::REPLY)
 *   ForumAccess::requireView(Auth::user(), $forumId, $path)  // 404, never 403
 */
final class ForumAccess
{
    public const VIEW = 'view';
    public const REPLY = 'reply';
    public const START = 'start';

    /** Built-in groups, weakest first; custom groups do not exist yet (#64). */
    public const GROUPS = ['guest', 'member', 'mod', 'admin'];
    public const ACTIONS = [self::VIEW, self::REPLY, self::START];

    /** @var array<int, array<string, array<string, bool|null>>> */
    private static array $rows = [];
    private static bool $loaded = false;
    /** True when the permission table could not be read: every forum is then hidden. */
    private static bool $broken = false;

    /**
     * Today's behaviour: every forum is public and members may post.
     *
     * @return array{view: bool, reply: bool, start: bool}
     */
    public static function defaults(string $group): array
    {
        return $group === 'guest'
            ? ['view' => true, 'reply' => false, 'start' => false]
            : ['view' => true, 'reply' => true, 'start' => true];
    }

    /** The group a viewer acts as. */
    public static function group(?array $user): string
    {
        $g = (string) ($user['user_group'] ?? '');
        // Staff an MFA policy names act as members until enrolled (#361).
        if (($g === 'mod' || $g === 'admin') && \RetroBB\Models\Mfa::enrollmentRequired($user)) {
            return 'member';
        }
        if (in_array($g, self::GROUPS, true)) {
            return $g;
        }
        return $user ? 'member' : 'guest';
    }

    /** Stored overrides: group => action => bool|null (null = inherit). */
    public static function overrides(int $forumId): array
    {
        self::load();
        return self::$rows[$forumId] ?? [];
    }

    /** Effective matrix for one forum: group => action => bool. */
    public static function matrix(int $forumId): array
    {
        self::load();
        $matrix = [];
        foreach (self::GROUPS as $g) {
            foreach (self::ACTIONS as $a) {
                $matrix[$g][$a] = self::resolve($forumId, $g, $a);
            }
        }
        return $matrix;
    }

    /** May this viewer do $action (view|reply|start) in $forumId? */
    public static function allowed(?array $user, int $forumId, string $action): bool
    {
        self::load();
        return self::may($forumId, self::group($user), $action);
    }

    /** Replying or starting where the forum cannot be viewed is not a thing (#362). */
    private static function may(int $forumId, string $group, string $action): bool
    {
        return self::resolve($forumId, $group, self::VIEW)
            && ($action === self::VIEW || self::resolve($forumId, $group, $action));
    }

    /**
     * Nearest explicit setting up the ancestor chain, else the group default.
     * A NULL column and an absent row both mean "ask the parent".
     */
    private static function resolve(int $forumId, string $group, string $action): bool
    {
        if (self::$broken) {
            return false;
        }
        $parents = Board::parentMap();
        $seen = [];
        for ($id = $forumId; $id > 0 && !isset($seen[$id]); $id = $parents[$id] ?? 0) {
            $seen[$id] = true;
            $value = self::$rows[$id][$group][$action] ?? null;
            if ($value !== null) {
                return $value;
            }
        }
        return (bool) (self::defaults($group)[$action] ?? false);
    }

    /** Breadcrumb ancestors without the ones this viewer may not see. */
    public static function visibleAncestors(?array $user, array $chain): array
    {
        return array_values(array_filter(
            $chain,
            fn(array $f): bool => self::allowed($user, (int) $f['id'], self::VIEW)
        ));
    }

    /** 404, not 403, so a hidden forum is indistinguishable from a missing one. */
    public static function requireView(?array $user, int $forumId, string $path): void
    {
        if (!self::allowed($user, $forumId, self::VIEW)) {
            Guard::notFound($path);
        }
    }

    /**
     * The viewer's forum scope as a SQL predicate: "<column> IN (2,3)", or
     * "0=1" when no forum is visible. Never an empty string (ADR 0003).
     * $column is a developer literal, never request data.
     */
    public static function visibleSql(?array $viewer, string $column = 'forum_id', string $action = self::VIEW): string
    {
        if (!preg_match('/^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?$/', $column)) {
            throw new \InvalidArgumentException('ForumAccess::visibleSql column is not an identifier: ' . $column);
        }
        $ids = self::forumIds($viewer, $action);
        return $ids ? $column . ' IN (' . implode(',', $ids) . ')' : '0=1';
    }

    /** Ids of every forum where the viewer may $action. */
    private static function forumIds(?array $user, string $action = self::VIEW): array
    {
        $ids = [];
        self::load();
        $group = self::group($user);
        foreach (Db::pdo()->query('SELECT id FROM forums')->fetchAll() as $row) {
            if (self::may((int) $row['id'], $group, $action)) {
                $ids[] = (int) $row['id'];
            }
        }
        return $ids;
    }

    /**
     * Board::index() filtered to what the viewer may $action, dropping a
     * category left with no forums (an empty heading would leak its name).
     */
    public static function visibleIndex(?array $user, string $action = self::VIEW): array
    {
        $cats = [];
        $shown = $total = 0;
        foreach (Board::index() as $cat) {
            $kept = self::filterTree($user, $cat['forums'], $action);
            $shown += count(Board::flatten($kept));
            $total += count(Board::flatten($cat['forums']));
            if ($kept) {
                $cat['forums'] = $kept;
                $cats[] = $cat;
            }
        }
        if ($shown < $total) {
            foreach ($cats as &$cat) {
                $cat['forums'] = self::pruneLastPosts($cat['forums']);
            }
            unset($cat);
        }
        return $cats;
    }

    /** filterTree for a forum page's child list, with viewer-safe last posts. */
    public static function visibleChildren(?array $user, array $forums, string $action = self::VIEW): array
    {
        $kept = self::filterTree($user, $forums, $action);
        return count(Board::flatten($kept)) < count(Board::flatten($forums))
            ? self::pruneLastPosts($kept) : $kept;
    }

    /**
     * A parent's last-post cell rolls up from its whole subtree (issue #67),
     * so a topic in a hidden child would leak its title and author on the
     * index. Keep the stored cell only when its topic still sits in a visible
     * forum of that subtree; otherwise fall back to a visible child's cell.
     */
    private static function pruneLastPosts(array $forums): array
    {
        $pointerForum = [];
        $pointers = [];
        foreach (Board::flatten($forums) as $f) {
            if (!empty($f['last_topic_id'])) {
                $pointers[(int) $f['last_topic_id']] = true;
            }
        }
        if ($pointers) {
            $st = Db::pdo()->query(
                'SELECT id, forum_id FROM topics WHERE id IN (' . implode(',', array_keys($pointers)) . ')'
            );
            foreach ($st->fetchAll() as $t) {
                $pointerForum[(int) $t['id']] = (int) $t['forum_id'];
            }
        }
        $walk = function (array $forums) use (&$walk, $pointerForum): array {
            $out = [];
            $visible = [];
            foreach ($forums as $f) {
                $child = $walk($f['children'] ?? []);
                $f['children'] = $child['nodes'];
                $subtree = [(int) $f['id'] => true] + $child['ids'];
                $topicId = (int) ($f['last_topic_id'] ?? 0);
                if ($topicId > 0 && !isset($subtree[$pointerForum[$topicId] ?? 0])) {
                    $best = null;
                    foreach ($child['nodes'] as $c) {
                        if (!empty($c['last_topic_id'])
                            && ($best === null || self::newerLastPost($c, $best))) {
                            $best = $c;
                        }
                    }
                    foreach (['last_topic_id', 'last_title', 'last_slug', 'last_user', 'last_user_id', 'last_at'] as $key) {
                        $f[$key] = $best[$key] ?? null;
                    }
                }
                $out[] = $f;
                $visible += $subtree;
            }
            return ['nodes' => $out, 'ids' => $visible];
        };
        return $walk($forums)['nodes'];
    }

    /** Newest rolled-up cell: last post time, then topic id (see recountForum). */
    private static function newerLastPost(array $a, array $b): bool
    {
        $at = (string) ($a['last_at'] ?? '');
        $bt = (string) ($b['last_at'] ?? '');
        return $at !== $bt ? $at > $bt : (int) $a['last_topic_id'] > (int) $b['last_topic_id'];
    }

    /**
     * A forum tree (children keyed) pruned to what the viewer may $action.
     * A hidden parent hides its subtree: a child's name is content too.
     */
    public static function filterTree(?array $user, array $forums, string $action = self::VIEW): array
    {
        $out = [];
        foreach ($forums as $forum) {
            if (!self::allowed($user, (int) $forum['id'], $action)) {
                continue;
            }
            $forum['children'] = self::filterTree($user, $forum['children'] ?? [], $action);
            $out[] = $forum;
        }
        return $out;
    }

    /**
     * Apply a matrix form: perm_<group>_<action> of '1' (allow), '0' (block)
     * or '' (inherit). A group with every action inheriting loses its row.
     * Returns "group.action=value" for the explicit settings, for the modlog.
     */
    public static function save(int $forumId, array $post): array
    {
        $cells = [];
        foreach (self::GROUPS as $group) {
            foreach (self::ACTIONS as $action) {
                $raw = (string) ($post['perm_' . $group . '_' . $action] ?? '');
                $cells[$group][$action] = $raw === '1' ? true : ($raw === '0' ? false : null);
            }
        }
        return self::saveCells($forumId, $cells);
    }

    /**
     * Store a forum's overrides, shaped as overrides() returns them: a cell
     * that is null or absent inherits. Returns what save() does.
     */
    private static function saveCells(int $forumId, array $cells): array
    {
        $pdo = Db::pdo();
        $kept = [];
        foreach (self::GROUPS as $group) {
            $cols = [];
            foreach (self::ACTIONS as $action) {
                $value = $cells[$group][$action] ?? null;
                $cols[$action] = $value === null ? null : (int) $value;
                if ($cols[$action] !== null) {
                    $kept[] = $group . '.' . $action . '=' . $cols[$action];
                }
            }
            if ($cols[self::VIEW] === null && $cols[self::REPLY] === null && $cols[self::START] === null) {
                $pdo->prepare('DELETE FROM forum_permissions WHERE forum_id=? AND group_name=?')
                    ->execute([$forumId, $group]);
                continue;
            }
            $pdo->prepare(
                'INSERT INTO forum_permissions (forum_id, group_name, can_view, can_reply, can_start) VALUES (?,?,?,?,?)
                 ON DUPLICATE KEY UPDATE can_view=VALUES(can_view), can_reply=VALUES(can_reply), can_start=VALUES(can_start)'
            )->execute([$forumId, $group, $cols[self::VIEW], $cols[self::REPLY], $cols[self::START]]);
        }
        self::$rows = [];
        self::$loaded = false;
        self::$broken = false;
        return $kept;
    }

    /**
     * "Staff-only posting" (issue #260): Member start = Block. Mod and Admin
     * get an explicit Allow only where they inherit a block from a parent
     * forum; every other cell keeps its stored setting. Returns what save() does.
     */
    public static function saveStaffOnlyPosting(int $forumId): array
    {
        $cells = self::overrides($forumId);
        $effective = self::matrix($forumId);
        $cells['member'][self::START] = false;
        foreach (['mod', 'admin'] as $group) {
            if (($cells[$group][self::START] ?? null) === null && !$effective[$group][self::START]) {
                $cells[$group][self::START] = true;
            }
        }
        return self::saveCells($forumId, $cells);
    }

    /**
     * One query for the whole board. A board that has not run the migration
     * has no overrides, so the defaults above stand.
     */
    private static function load(): void
    {
        if (self::$loaded) {
            return;
        }
        self::$loaded = true;
        try {
            $st = Db::pdo()->query(
                'SELECT forum_id, group_name, can_view, can_reply, can_start FROM forum_permissions'
            );
            foreach ($st->fetchAll() as $row) {
                self::$rows[(int) $row['forum_id']][(string) $row['group_name']] = [
                    self::VIEW => $row['can_view'] === null ? null : (bool) (int) $row['can_view'],
                    self::REPLY => $row['can_reply'] === null ? null : (bool) (int) $row['can_reply'],
                    self::START => $row['can_start'] === null ? null : (bool) (int) $row['can_start'],
                ];
            }
        } catch (\Throwable $t) {
            // Pre-migration schema (no table): nothing to override. Any other
            // failure hides every forum rather than opening them (audit R-4).
            if (!($t instanceof \PDOException && (string) $t->getCode() === '42S02')) {
                self::$broken = true;
            }
        }
    }
}
