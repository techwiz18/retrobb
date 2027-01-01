<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\Slug;

class Board
{
    /** Nesting limit: a forum, its child and its grandchild. */
    public const MAX_DEPTH = 3;

    /** @var array<int, int>|null id => parent id (0 when top level) */
    private static ?array $parents = null;

    /** @return array<int, int> id => parent id (0 when top level) */
    public static function parentMap(): array
    {
        if (self::$parents !== null) {
            return self::$parents;
        }
        self::$parents = [];
        try {
            foreach (Db::pdo()->query('SELECT id, parent_id FROM forums')->fetchAll() as $r) {
                self::$parents[(int) $r['id']] = (int) ($r['parent_id'] ?? 0);
            }
        } catch (\Throwable) {
            // Pre-migration schema: every forum is top level.
            self::$parents = [];
        }
        return self::$parents;
    }

    /** Forget the cached parent links after a structure write. */
    public static function resetParents(): void
    {
        self::$parents = null;
    }

    /** Root-first ancestors, ending with the forum itself; [] when unknown. */
    public static function ancestry(int $forumId): array
    {
        $map = self::parentMap();
        $chain = [];
        $seen = [];
        $id = $forumId;
        while ($id > 0 && !isset($seen[$id])) {
            $seen[$id] = true;
            $forum = self::forum($id);
            if (!$forum) {
                break;
            }
            array_unshift($chain, $forum);
            $id = $map[$id] ?? 0;
        }
        return $chain;
    }

    /** Ancestor ids root-first, excluding the forum itself. */
    public static function ancestorsOf(int $forumId): array
    {
        $chain = self::ancestry($forumId);
        array_pop($chain);
        return array_map(fn(array $f): int => (int) $f['id'], $chain);
    }

    /** Forum levels in the chain (top level = 1). */
    public static function depth(int $forumId): int
    {
        return count(self::ancestry($forumId));
    }

    /** Every descendant id, breadth first (cycles guarded). */
    public static function descendantIds(int $forumId): array
    {
        $map = self::parentMap();
        $out = [];
        $seen = [$forumId => true];
        $queue = [$forumId];
        while ($queue) {
            $id = array_shift($queue);
            foreach ($map as $child => $parent) {
                if ($parent === $id && !isset($seen[$child])) {
                    $seen[$child] = true;
                    $out[] = $child;
                    $queue[] = $child;
                }
            }
        }
        return $out;
    }

    /** Levels below a forum (0 for a leaf), for bounding a moved subtree. */
    public static function subtreeHeight(int $forumId): int
    {
        $map = self::parentMap();
        $height = 0;
        $level = [$forumId => 0];
        $queue = [$forumId];
        while ($queue) {
            $id = array_shift($queue);
            foreach ($map as $child => $parent) {
                if ($parent === $id && !isset($level[$child])) {
                    $level[$child] = $level[$id] + 1;
                    $height = max($height, $level[$child]);
                    $queue[] = $child;
                }
            }
        }
        return $height;
    }

    /** @return array categories each with a tree of forums (children keyed) */
    public static function index(): array
    {
        $pdo = Db::pdo();
        $cats = $pdo->query('SELECT * FROM categories ORDER BY sort, id')->fetchAll();
        foreach ($cats as &$c) {
            $c['forums'] = self::nest(self::forumRows('f.category_id=?', [(int) $c['id']]), 0, 1);
        }
        unset($c);
        return $cats;
    }

    /** A forum's descendants as a tree, with the index's last-post info. */
    public static function children(int $forumId): array
    {
        $forum = self::forum($forumId);
        if (!$forum) {
            return [];
        }
        $rows = self::forumRows('f.category_id=?', [(int) $forum['category_id']]);
        return self::nest($rows, $forumId, 2);
    }

    /**
     * Assemble flat rows into a tree under $parent. A row whose parent is not
     * in $rows (another category, or deleted) renders at top level.
     */
    private static function nest(array $rows, int $parent, int $depth): array
    {
        $parents = self::parentMap();
        $ids = array_flip(array_map(fn(array $r): int => (int) $r['id'], $rows));
        $byParent = [];
        foreach ($rows as $r) {
            $p = $parents[(int) $r['id']] ?? 0;
            $byParent[isset($ids[$p]) ? $p : 0][] = $r;
        }
        $build = function (int $pid, int $level) use (&$build, &$byParent): array {
            $out = [];
            foreach ($byParent[$pid] ?? [] as $row) {
                $row['depth'] = $level;
                $row['children'] = $build((int) $row['id'], $level + 1);
                $out[] = $row;
            }
            return $out;
        };
        return $build($parent, $depth);
    }

    /** Depth-first flat copy of a forum tree (children key removed). */
    public static function flatten(array $forums): array
    {
        $out = [];
        foreach ($forums as $f) {
            $children = $f['children'] ?? [];
            unset($f['children']);
            $out[] = $f;
            array_push($out, ...self::flatten($children));
        }
        return $out;
    }

    /** Forums with the index's row cells, filtered by $where. */
    private static function forumRows(string $where, array $params): array
    {
        try {
            $st = Db::pdo()->prepare(
                'SELECT f.*, (SELECT u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.topic_id=f.last_topic_id AND p.deleted=0 ORDER BY p.id DESC LIMIT 1) AS last_user,
                 (SELECT p.user_id FROM posts p WHERE p.topic_id=f.last_topic_id AND p.deleted=0 ORDER BY p.id DESC LIMIT 1) AS last_user_id,
                 (SELECT t.title FROM topics t WHERE t.id=f.last_topic_id AND t.deleted=0) AS last_title,
                 (SELECT t.slug FROM topics t WHERE t.id=f.last_topic_id AND t.deleted=0) AS last_slug,
                 (SELECT t.last_post_at FROM topics t WHERE t.id=f.last_topic_id AND t.deleted=0) AS last_at
                 FROM forums f WHERE ' . $where . ' ORDER BY f.sort, f.id'
            );
            $st->execute($params);
            return $st->fetchAll();
        } catch (\Throwable $t) {
            // An un-migrated schema (files deployed, "Database updates" not
            // run) lands here; say so rather than showing a silently empty board.
            error_log('RetroBB forum list failed (run Maintenance > Database updates?): ' . $t->getMessage());
            return [];
        }
    }

    public static function forum(int $id): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM forums WHERE id=?');
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    public static function topics(int $forumId, ?array $viewer, int $page, int $perPage): array
    {
        $pdo = Db::pdo();
        $scope = ForumAccess::visibleSql($viewer, 'forum_id');
        $cnt = $pdo->prepare('SELECT COUNT(*) c FROM topics WHERE forum_id=? AND deleted=0 AND ' . $scope);
        $cnt->execute([$forumId]);
        $total = (int) $cnt->fetch()['c'];
        $offset = max(0, ($page - 1) * $perPage);
        $st = $pdo->prepare(
            'SELECT t.*, u.username AS author, lu.username AS last_user, lu.id AS last_user_id
             FROM topics t JOIN users u ON u.id=t.user_id
             LEFT JOIN users lu ON lu.id=t.last_post_user_id
             WHERE t.forum_id=? AND t.deleted=0 AND ' . $scope . ' ORDER BY t.pinned DESC, t.last_post_at DESC LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $forumId, \PDO::PARAM_INT);
        $st->bindValue(2, $perPage, \PDO::PARAM_INT);
        $st->bindValue(3, $offset, \PDO::PARAM_INT);
        $st->execute();
        return ['topics' => $st->fetchAll(), 'total' => $total];
    }

    /**
     * Board totals. The public home page passes its viewer (null for a guest)
     * and gets only posts/topics in forums that viewer may see. A caller that
     * wants the whole board asks for it explicitly with $allForums = true; a
     * default call is scoped to what a guest may see.
     */
    public static function stats(?array $viewer = null, bool $allForums = false): array
    {
        $pdo = Db::pdo();
        try {
            $topicScope = $allForums ? null : ForumAccess::visibleSql($viewer, 'forum_id');
            $postScope = $allForums ? null : ForumAccess::visibleSql($viewer, 't.forum_id');
            return [
                'users' => (int) $pdo->query('SELECT COUNT(*) c FROM users WHERE ' . \RetroBB\Core\DeletedUser::excludeSql())->fetch()['c'],
                'posts' => (int) $pdo->query(
                    $postScope === null
                        ? 'SELECT COUNT(*) c FROM posts WHERE deleted=0'
                        : 'SELECT COUNT(*) c FROM posts p JOIN topics t ON t.id=p.topic_id WHERE p.deleted=0 AND ' . $postScope
                )->fetch()['c'],
                'topics' => (int) $pdo->query(
                    $topicScope === null
                        ? 'SELECT COUNT(*) c FROM topics WHERE deleted=0'
                        : 'SELECT COUNT(*) c FROM topics WHERE deleted=0 AND ' . $topicScope
                )->fetch()['c'],
                'newest' => $pdo->query('SELECT username FROM users WHERE ' . \RetroBB\Core\DeletedUser::excludeSql() . ' ORDER BY id DESC LIMIT 1')->fetch()['username'] ?? '—',
                'newest_id' => (int) ($pdo->query('SELECT id FROM users WHERE ' . \RetroBB\Core\DeletedUser::excludeSql() . ' ORDER BY id DESC LIMIT 1')->fetch()['id'] ?? 0),
            ];
        } catch (\Throwable $t) {
            error_log('RetroBB board statistics failed: ' . $t->getMessage());
            return ['users' => 0, 'posts' => 0, 'topics' => 0, 'newest' => '—'];
        }
    }

    /** Move a category up/down by swapping sort with its neighbour. $dir = -1|+1. */
    public static function moveCategory(int $id, int $dir): void
    {
        $pdo = Db::pdo();
        $cats = $pdo->query('SELECT id, sort FROM categories ORDER BY sort, id')->fetchAll();
        self::swapSort($pdo, 'categories', $cats, $id, $dir);
    }

    /** Move a forum up/down among its siblings (same category and parent). */
    public static function moveForum(int $id, int $dir): void
    {
        $pdo = Db::pdo();
        $st = $pdo->prepare('SELECT category_id, parent_id FROM forums WHERE id=?');
        $st->execute([$id]);
        $row = $st->fetch();
        if (!$row) {
            return;
        }
        $st = $pdo->prepare('SELECT id, sort FROM forums WHERE category_id=? AND parent_id <=> ? ORDER BY sort, id');
        $st->execute([(int) $row['category_id'], $row['parent_id']]);
        self::swapSort($pdo, 'forums', $st->fetchAll(), $id, $dir);
    }

    private static function swapSort(\PDO $pdo, string $table, array $rows, int $id, int $dir): void
    {
        $i = null;
        foreach ($rows as $k => $r) {
            if ((int) $r['id'] === $id) {
                $i = $k;
                break;
            }
        }
        if ($i === null) {
            return;
        }
        $j = $i + ($dir < 0 ? -1 : 1);
        if (!isset($rows[$j])) {
            return;
        }
        $a = $rows[$i];
        $b = $rows[$j];
        $upd = $pdo->prepare("UPDATE $table SET sort=? WHERE id=?");
        $upd->execute([$b['sort'], $a['id']]);
        $upd->execute([$a['sort'], $b['id']]);
        // Identical sorts would no-op the swap; nudge instead.
        if ((int) $a['sort'] === (int) $b['sort']) {
            $upd->execute([(int) $a['sort'] + ($dir < 0 ? -1 : 1), $a['id']]);
        }
    }

    public static function category(int $id): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM categories WHERE id=?');
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    /** Trimmed board name valid for a rename, or the ['ok'=>false] answer. */
    private static function checkBoardName(string $title, string $label): array
    {
        $title = trim($title);
        if (mb_strlen($title) < 2 || mb_strlen($title) > 190) {
            return ['ok' => false, 'error' => "$label must be 2–190 characters.", 'title' => $title];
        }
        return ['ok' => true, 'title' => $title];
    }

    /** Rename a category. Returns [ok, error?]. */
    public static function renameCategory(int $id, string $title): array
    {
        $checked = self::checkBoardName($title, 'Category title');
        if (!$checked['ok']) {
            return $checked;
        }
        $title = $checked['title'];
        if (!self::category($id)) {
            return ['ok' => false, 'error' => 'Category not found.'];
        }
        Db::pdo()->prepare('UPDATE categories SET title=? WHERE id=?')->execute([$title, $id]);
        return ['ok' => true];
    }

    /** Delete an empty category (one holding forums is refused — move them first). */
    public static function deleteCategory(int $id): array
    {
        if (!self::category($id)) {
            return ['ok' => false, 'error' => 'Category not found.'];
        }
        $n = Db::pdo()->prepare('SELECT COUNT(*) c FROM forums WHERE category_id=?');
        $n->execute([$id]);
        if ((int) $n->fetch()['c'] > 0) {
            return ['ok' => false, 'error' => 'Move or delete its forums first.'];
        }
        Db::pdo()->prepare('DELETE FROM categories WHERE id=?')->execute([$id]);
        return ['ok' => true];
    }

    /**
     * Create a forum, optionally under a parent. A child belongs to its
     * parent's category and the chain stops at MAX_DEPTH.
     * Returns [ok, error?, id?].
     */
    public static function addForum(int $categoryId, string $name, string $desc, int $parentId = 0): array
    {
        $checked = self::checkBoardName($name, 'Forum name');
        if (!$checked['ok']) {
            return $checked;
        }
        $name = $checked['title'];
        $desc = trim($desc);
        if (mb_strlen($desc) > 500) {
            return ['ok' => false, 'error' => 'Description must be under 500 characters.'];
        }
        if ($parentId > 0) {
            $parent = self::forum($parentId);
            if (!$parent) {
                return ['ok' => false, 'error' => 'Parent forum not found.'];
            }
            if (self::depth($parentId) >= self::MAX_DEPTH) {
                return ['ok' => false, 'error' => 'Sub-forums may nest at most ' . self::MAX_DEPTH . ' levels deep.'];
            }
            $categoryId = (int) $parent['category_id'];
        }
        if (!self::category($categoryId)) {
            return ['ok' => false, 'error' => 'Target category not found.'];
        }
        Db::pdo()->prepare('INSERT INTO forums (category_id, parent_id, name, slug, description, sort) VALUES (?,?,?,?,?,0)')
            ->execute([$categoryId, $parentId > 0 ? $parentId : null, $name, Slug::make($name), mb_substr($desc, 0, 500)]);
        self::resetParents();
        return ['ok' => true, 'id' => (int) Db::pdo()->lastInsertId()];
    }

    /**
     * Rename a forum and optionally re-parent it. A cycle (itself or one of its
     * descendants as parent) and a chain past MAX_DEPTH are refused. Returns
     * [ok, error?].
     */
    public static function renameForum(int $id, string $name, string $desc, int $categoryId, int $parentId = 0): array
    {
        $checked = self::checkBoardName($name, 'Forum name');
        if (!$checked['ok']) {
            return $checked;
        }
        $name = $checked['title'];
        $desc = trim($desc);
        if (mb_strlen($desc) > 500) {
            return ['ok' => false, 'error' => 'Description must be under 500 characters.'];
        }
        if (!self::forum($id)) {
            return ['ok' => false, 'error' => 'Forum not found.'];
        }
        if ($parentId > 0) {
            if ($parentId === $id || in_array($parentId, self::descendantIds($id), true)) {
                return ['ok' => false, 'error' => 'A forum cannot be moved under itself.'];
            }
            $parent = self::forum($parentId);
            if (!$parent) {
                return ['ok' => false, 'error' => 'Parent forum not found.'];
            }
            if (self::depth($parentId) + 1 + self::subtreeHeight($id) > self::MAX_DEPTH) {
                return ['ok' => false, 'error' => 'Sub-forums may nest at most ' . self::MAX_DEPTH . ' levels deep.'];
            }
            // A sub-forum lives in its parent's category; adopt it.
            $categoryId = (int) $parent['category_id'];
        }
        if (!self::category($categoryId)) {
            return ['ok' => false, 'error' => 'Target category not found.'];
        }
        $pdo = Db::pdo();
        $descendants = self::descendantIds($id);
        $pdo->prepare('UPDATE forums SET name=?, slug=?, description=?, category_id=?, parent_id=? WHERE id=?')
            ->execute([$name, Slug::make($name), mb_substr($desc, 0, 500), $categoryId, $parentId > 0 ? $parentId : null, $id]);
        if ($descendants) {
            // A moved forum carries its whole subtree into the new category.
            $pdo->prepare('UPDATE forums SET category_id=? WHERE id IN (' . implode(',', $descendants) . ')')
                ->execute([$categoryId]);
        }
        self::resetParents();
        return ['ok' => true];
    }

    /** Delete an empty forum (topics or sub-forums refuse — both would cascade). */
    public static function deleteForum(int $id): array
    {
        $forum = self::forum($id);
        if (!$forum) {
            return ['ok' => false, 'error' => 'Forum not found.'];
        }
        $n = Db::pdo()->prepare('SELECT COUNT(*) c FROM topics WHERE forum_id=?');
        $n->execute([$id]);
        if ((int) $n->fetch()['c'] > 0) {
            return ['ok' => false, 'error' => 'Move or delete its topics first.'];
        }
        $n = Db::pdo()->prepare('SELECT COUNT(*) c FROM forums WHERE parent_id=?');
        $n->execute([$id]);
        if ((int) $n->fetch()['c'] > 0) {
            return ['ok' => false, 'error' => 'Move or delete its sub-forums first.'];
        }
        Db::pdo()->prepare('DELETE FROM forums WHERE id=?')->execute([$id]);
        self::resetParents();
        return ['ok' => true];
    }
}
