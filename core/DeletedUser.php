<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * The Deleted user: one shared, locked account that content is attributed to
 * after an erasure (ADR 0008). It is a real `users` row so every existing join
 * keeps working; nothing may hard-code its id, ask this class instead.
 *
 * Also owns the reservation rule for both placeholder identities (ADR 0010):
 * the Deleted user and the Import placeholder. Registration, profile email
 * changes and the importer's own user creation ask this class before claiming
 * either the canonical or an in-use placeholder name or address.
 */
final class DeletedUser
{
    public const NAME = 'Deleted user';
    /** A group no sign-in, staff or permission check recognises. */
    public const GROUP = 'deleted';
    /** The canonical address; reserved from members even when unused. */
    public const EMAIL = 'deleted-user@retrobb.invalid';
    /** The Import placeholder's canonical display name and reserved address. */
    public const IMPORT_NAME = 'Guest';
    public const IMPORT_EMAIL = 'guest@example.invalid';
    /** Internal setting recording the Import placeholder's user id. */
    public const IMPORT_ID_SETTING = 'import_placeholder_user_id';
    /** Never a valid password hash, so no password can verify against it. */
    public const LOCKED_HASH = '!';

    private static ?int $id = null;
    /** Cached (username, email) rows of in-use placeholder identities. */
    private static ?array $placeholders = null;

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

    /** Is this a name nobody may register or import (any letter case, outer space ignored)? */
    public static function isReservedName(string $username): bool
    {
        return self::isReservedValue($username, [self::NAME, self::IMPORT_NAME], 'username');
    }

    /** Is this an email nobody may claim (any letter case, outer space ignored)? */
    public static function isReservedEmail(string $email): bool
    {
        return self::isReservedValue($email, [self::EMAIL, self::IMPORT_EMAIL], 'email');
    }

    /** A canonical placeholder value or one in use by a placeholder account. */
    private static function isReservedValue(string $value, array $canonical, string $field): bool
    {
        $value = mb_strtolower(trim($value));
        foreach ($canonical as $candidate) {
            if ($value === mb_strtolower($candidate)) {
                return true;
            }
        }
        foreach (self::placeholderIdentities() as $row) {
            if (mb_strtolower(trim((string) ($row[$field] ?? ''))) === $value) {
                return true;
            }
        }
        return false;
    }

    /** @return list<array{username:string,email:string}> */
    private static function placeholderIdentities(): array
    {
        if (self::$placeholders !== null) {
            return self::$placeholders;
        }
        $rows = [];
        try {
            $pdo = Db::pdo();
            $st = $pdo->prepare('SELECT username, email FROM users WHERE user_group=?');
            $st->execute([self::GROUP]);
            $rows = $st->fetchAll();
            $id = self::importPlaceholderId();
            if ($id > 0) {
                $st = $pdo->prepare('SELECT username, email FROM users WHERE id=?');
                $st->execute([$id]);
                $row = $st->fetch();
                if ($row) {
                    $rows[] = $row;
                }
            }
        } catch (\Throwable $t) {
            // Pre-migration board: the canonical values are still reserved.
            error_log('RetroBB placeholder identity lookup failed: ' . $t->getMessage());
        }
        return self::$placeholders = $rows;
    }

    /**
     * The Import placeholder's user id, or 0 when no placeholder exists (or
     * its row was removed). Never locates a member by the name `Guest`.
     */
    public static function importPlaceholderId(): int
    {
        try {
            $pdo = Db::pdo();
            $st = $pdo->prepare('SELECT `value` FROM settings WHERE `key`=?');
            $st->execute([self::IMPORT_ID_SETTING]);
            $id = (int) (string) $st->fetchColumn();
            if ($id <= 0) {
                return 0;
            }
            $st = $pdo->prepare('SELECT 1 FROM users WHERE id=?');
            $st->execute([$id]);
            return $st->fetchColumn() ? $id : 0;
        } catch (\Throwable $t) {
            error_log('RetroBB import placeholder lookup failed: ' . $t->getMessage());
            return 0;
        }
    }

    /** Record a new Import placeholder id, for later import runs and this request. */
    public static function setImportPlaceholderId(int $id): void
    {
        Db::pdo()->prepare('INSERT INTO settings (`key`, `value`) VALUES (?, ?) ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)')
            ->execute([self::IMPORT_ID_SETTING, (string) $id]);
        self::$placeholders = null;
    }

    /** A generated address under the reserved .invalid TLD, unique in users. */
    public static function generateEmail(\PDO $pdo, string $prefix): string
    {
        $taken = $pdo->prepare('SELECT 1 FROM users WHERE LOWER(email)=LOWER(?) LIMIT 1');
        do {
            $email = $prefix . '-' . bin2hex(random_bytes(8)) . '@retrobb.invalid';
            $taken->execute([$email]);
        } while ($taken->fetchColumn());
        return $email;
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
     * with a random number first. Its email is generated as a non-deliverable
     * address, so a member who already holds the canonical address is left
     * alone and the insert never rewrites their row. Returns the sentinel's id.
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
            ->execute([self::NAME, self::generateEmail($pdo, 'deleted-user'), self::LOCKED_HASH, self::GROUP, date('Y-m-d H:i:s')]);
        echo "Created the Deleted user account.\n";
        self::$placeholders = null;
        return self::$id = (int) $pdo->lastInsertId();
    }
}
