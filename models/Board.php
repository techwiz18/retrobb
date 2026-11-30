<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\Slug;

class Board
{
    /** @return array categories each with forums + last post info */
    public static function index(): array
    {
        $pdo = Db::pdo();
        $cats = $pdo->query('SELECT * FROM categories ORDER BY sort, id')->fetchAll();
        foreach ($cats as &$c) {
            $st = $pdo->prepare(
                'SELECT f.*, (SELECT u.username FROM posts p JOIN users u ON u.id=p.user_id WHERE p.topic_id=f.last_topic_id AND p.deleted=0 ORDER BY p.id DESC LIMIT 1) AS last_user,
                 (SELECT p.user_id FROM posts p WHERE p.topic_id=f.last_topic_id AND p.deleted=0 ORDER BY p.id DESC LIMIT 1) AS last_user_id,
                 (SELECT t.title FROM topics t WHERE t.id=f.last_topic_id AND t.deleted=0) AS last_title,
                 (SELECT t.slug FROM topics t WHERE t.id=f.last_topic_id AND t.deleted=0) AS last_slug,
                 (SELECT t.last_post_at FROM topics t WHERE t.id=f.last_topic_id AND t.deleted=0) AS last_at
                 FROM forums f WHERE f.category_id=? ORDER BY sort, id'
            );
            $st->execute([$c['id']]);
            $c['forums'] = $st->fetchAll();
        }
        return $cats;
    }

    public static function forum(int $id): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM forums WHERE id=?');
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    public static function topics(int $forumId, int $page, int $perPage): array
    {
        $pdo = Db::pdo();
        $cnt = $pdo->prepare('SELECT COUNT(*) c FROM topics WHERE forum_id=? AND deleted=0');
        $cnt->execute([$forumId]);
        $total = (int) $cnt->fetch()['c'];
        $offset = max(0, ($page - 1) * $perPage);
        $st = $pdo->prepare(
            'SELECT t.*, u.username AS author, lu.username AS last_user, lu.id AS last_user_id
             FROM topics t JOIN users u ON u.id=t.user_id
             LEFT JOIN users lu ON lu.id=t.last_post_user_id
             WHERE t.forum_id=? AND t.deleted=0 ORDER BY t.pinned DESC, t.last_post_at DESC LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $forumId, \PDO::PARAM_INT);
        $st->bindValue(2, $perPage, \PDO::PARAM_INT);
        $st->bindValue(3, $offset, \PDO::PARAM_INT);
        $st->execute();
        return ['topics' => $st->fetchAll(), 'total' => $total];
    }

    public static function stats(): array
    {
        $pdo = Db::pdo();
        try {
            return [
                'users' => (int) $pdo->query('SELECT COUNT(*) c FROM users')->fetch()['c'],
                'posts' => (int) $pdo->query('SELECT COUNT(*) c FROM posts WHERE deleted=0')->fetch()['c'],
                'topics' => (int) $pdo->query('SELECT COUNT(*) c FROM topics WHERE deleted=0')->fetch()['c'],
                'newest' => $pdo->query('SELECT username FROM users ORDER BY id DESC LIMIT 1')->fetch()['username'] ?? '—',
                'newest_id' => (int) ($pdo->query('SELECT id FROM users ORDER BY id DESC LIMIT 1')->fetch()['id'] ?? 0),
            ];
        } catch (\Throwable) {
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

    /** Move a forum up/down within its category. $dir = -1|+1. */
    public static function moveForum(int $id, int $dir): void
    {
        $pdo = Db::pdo();
        $st = $pdo->prepare('SELECT category_id FROM forums WHERE id=?');
        $st->execute([$id]);
        $row = $st->fetch();
        if (!$row) {
            return;
        }
        $st = $pdo->prepare('SELECT id, sort FROM forums WHERE category_id=? ORDER BY sort, id');
        $st->execute([$row['category_id']]);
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

    /** Rename a forum (and optionally move it to another category). Returns [ok, error?]. */
    public static function renameForum(int $id, string $name, string $desc, int $categoryId): array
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
        if (!self::category($categoryId)) {
            return ['ok' => false, 'error' => 'Target category not found.'];
        }
        Db::pdo()->prepare('UPDATE forums SET name=?, slug=?, description=?, category_id=? WHERE id=?')
            ->execute([$name, Slug::make($name), mb_substr($desc, 0, 500), $categoryId, $id]);
        return ['ok' => true];
    }

    /** Delete an empty forum (one holding topics is refused — topics would cascade). */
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
        Db::pdo()->prepare('DELETE FROM forums WHERE id=?')->execute([$id]);
        return ['ok' => true];
    }
}
