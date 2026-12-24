<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * The Deleted user: one shared, locked account that content is attributed to
 * after an erasure (ADR 0008). It is a real `users` row so every existing join
 * keeps working; nothing may hard-code its id, ask this class instead.
 */
final class DeletedUser
{
    public const NAME = 'Deleted user';
    /** A group no sign-in, staff or permission check recognises. */
    public const GROUP = 'deleted';
    private const EMAIL = 'deleted-user@retrobb.invalid';
    /** Never a valid password hash, so no password can verify against it. */
    private const LOCKED_HASH = '!';

    private static ?int $id = null;

    /** The sentinel's user id, or 0 when the Database update has not run yet. */
    public static function id(): int
    {
        if (self::$id !== null) {
            return self::$id;
        }
        try {
            $st = Db::pdo()->prepare('SELECT id FROM users WHERE user_group=? ORDER BY id LIMIT 1');
            $st->execute([self::GROUP]);
            $id = (int) $st->fetchColumn();
        } catch (\Throwable $t) {
            error_log('RetroBB deleted-user lookup failed: ' . $t->getMessage());
            return 0;
        }
        // Only a found id is cached: a board that has not migrated yet must
        // see the row the moment the update creates it.
        return $id > 0 ? self::$id = $id : 0;
    }

    public static function isId(int $userId): bool
    {
        return $userId > 0 && $userId === self::id();
    }

    /** Is this a name nobody may register (any letter case, outer space ignored)? */
    public static function isReservedName(string $username): bool
    {
        return mb_strtolower(trim($username)) === mb_strtolower(self::NAME);
    }

    /** SQL fragment keeping the sentinel out of a member listing on alias $alias. */
    public static function excludeSql(string $alias = ''): string
    {
        $col = ($alias === '' ? '' : $alias . '.') . 'user_group';
        return $col . "<>'" . self::GROUP . "'";
    }

    /**
     * Create the sentinel if absent (Database update; safe to re-run). A real
     * member already holding the name, in any letter case, is renamed to a name
     * with a random number first. Returns the sentinel's id.
     */
    public static function ensure(\PDO $pdo): int
    {
        $st = $pdo->prepare('SELECT id FROM users WHERE user_group=? ORDER BY id LIMIT 1');
        $st->execute([self::GROUP]);
        $id = (int) $st->fetchColumn();
        if ($id > 0) {
            return self::$id = $id;
        }
        $st = $pdo->prepare('SELECT id, username FROM users WHERE LOWER(username)=LOWER(?)');
        $st->execute([self::NAME]);
        foreach ($st->fetchAll() as $squatter) {
            $taken = $pdo->prepare('SELECT 1 FROM users WHERE username=?');
            do {
                $new = $squatter['username'] . ' ' . random_int(1000, 999999);
                $taken->execute([$new]);
            } while ($taken->fetchColumn());
            $pdo->prepare('UPDATE users SET username=? WHERE id=?')->execute([$new, (int) $squatter['id']]);
            echo 'Renamed member "' . $squatter['username'] . '" to "' . $new . '" (the name is reserved for the Deleted user).' . "\n";
        }
        $pdo->prepare('INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) VALUES (?,?,?,?,1,?)')
            ->execute([self::NAME, self::EMAIL, self::LOCKED_HASH, self::GROUP, date('Y-m-d H:i:s')]);
        echo "Created the Deleted user account.\n";
        return self::$id = (int) $pdo->lastInsertId();
    }
}
