<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\DeletedUser;
use PDO;

class User
{
    private static ?bool $ciLookup = null;

    /**
     * Are username/email comparisons already case-insensitive under the
     * column collation? On every supported install they are (the schema is
     * utf8mb4_unicode_ci and migrate.php heals older tables to it), so
     * wrapping both sides in LOWER() is dead weight: MySQL cannot use the
     * UNIQUE index and each login becomes a full table scan.
     *
     * Detected once per request. A _bin/_cs collation falls back to the
     * LOWER() form, so a hand-built schema can never silently stop matching
     * "Admin" against "admin" — correctness first, speed second.
     */
    public static function lookupIsCaseInsensitive(): bool
    {
        if (self::$ciLookup !== null) {
            return self::$ciLookup;
        }
        try {
            $coll = (string) Db::pdo()->query(
                "SELECT COLLATION_NAME FROM information_schema.COLUMNS\n"
                . " WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='username' LIMIT 1"
            )->fetchColumn();
        } catch (\Throwable) {
            $coll = '';
        }
        return self::$ciLookup = $coll !== '' && (bool) preg_match('/_ci$/i', $coll);
    }

    public static function find(int $id): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM users WHERE id=?');
        $st->execute([$id]);
        $r = $st->fetch();
        return $r ?: null;
    }

    public static function findByLogin(string $login): ?array
    {
        // Case-insensitive so "Admin" and "admin" are the same account.
        // The collation already does that on supported installs, which keeps
        // this on the UNIQUE indexes; LOWER() is only the fallback.
        $sql = self::lookupIsCaseInsensitive()
            ? 'SELECT * FROM users WHERE (username=? OR email=?) AND ' . DeletedUser::excludeSql() . ' LIMIT 1'
            : 'SELECT * FROM users WHERE (LOWER(username)=LOWER(?) OR LOWER(email)=LOWER(?)) AND ' . DeletedUser::excludeSql() . ' LIMIT 1';
        $st = Db::pdo()->prepare($sql);
        $st->execute([$login, $login]);
        $r = $st->fetch();
        return $r ?: null;
    }

    public static function findByUsername(string $username): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM users WHERE username=? LIMIT 1');
        $st->execute([$username]);
        $r = $st->fetch();
        return $r ?: null;
    }

    /**
     * $verified is true only for accounts the board owner created (installer):
     * self-registration starts unverified and must activate by email (#60).
     */
    public static function create(string $username, string $email, string $password, bool $verified = false): array
    {
        $errors = [];
        if (!preg_match('/^[A-Za-z0-9_\- ]{3,30}$/', $username)) {
            $errors[] = 'Username must be 3–30 chars (letters, numbers, space, _ -).';
        }
        if (DeletedUser::isReservedName($username)) {
            $errors[] = 'That username is reserved.';
        }
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
            $errors[] = 'Invalid email address.';
        } elseif (DeletedUser::isReservedEmail($email)) {
            $errors[] = 'That email address is reserved.';
        }
        if (strlen($password) < 8) {
            $errors[] = 'Password must be at least 8 characters.';
        }
        if (!$errors && Moderation::emailBanned($email)) {
            $errors[] = 'That email address cannot be used to register.';
        }
        if ($errors) {
            return ['ok' => false, 'errors' => $errors];
        }
        // Case-insensitive uniqueness on top of the UNIQUE indexes.
        $chk = Db::pdo()->prepare(self::lookupIsCaseInsensitive()
            ? 'SELECT id FROM users WHERE username=? OR email=? LIMIT 1'
            : 'SELECT id FROM users WHERE LOWER(username)=LOWER(?) OR LOWER(email)=LOWER(?) LIMIT 1');
        $chk->execute([$username, $email]);
        if ($chk->fetch()) {
            return ['ok' => false, 'errors' => ['Username or email already taken.']];
        }
        $hash = password_hash_safe($password);
        $values = [$username, $email, $hash, 'member', date('Y-m-d H:i:s')];
        try {
            $st = Db::pdo()->prepare('INSERT INTO users (username, email, password_hash, user_group, email_verified, created_at) VALUES (?,?,?,?,?,?)');
            $st->execute([$username, $email, $hash, 'member', $verified ? 1 : 0, date('Y-m-d H:i:s')]);
        } catch (\Throwable $t) {
            // Pre-024 schema without the verified column: register, but the
            // account cannot be gated until the owner runs the migration.
            try {
                $st = Db::pdo()->prepare('INSERT INTO users (username, email, password_hash, user_group, created_at) VALUES (?,?,?,?,?)');
                $st->execute($values);
            } catch (\Throwable) {
                return ['ok' => false, 'errors' => ['Username or email already taken.']];
            }
        }
        return ['ok' => true, 'id' => (int) Db::pdo()->lastInsertId()];
    }

    /** Mark an account's address verified and retire its activation tokens. */
    public static function markVerified(int $id): bool
    {
        try {
            Db::pdo()->prepare('UPDATE users SET email_verified=1 WHERE id=?')->execute([$id]);
        } catch (\Throwable) {
            return false;
        }
        EmailVerification::retire($id);
        return true;
    }

    public static function all(int $limit = 100): array
    {
        $limit = max(1, min(1000, $limit));
        try {
            return Db::pdo()->query('SELECT id, username, user_group, is_super, email_verified, avatar_kind, avatar_url, avatar_file, posts_count, created_at FROM users WHERE ' . DeletedUser::excludeSql() . ' ORDER BY created_at ASC LIMIT ' . $limit)->fetchAll();
        } catch (\Throwable) {
            // Pre-tier schema without is_super / email_verified.
            return Db::pdo()->query('SELECT id, username, user_group, posts_count, created_at FROM users WHERE ' . DeletedUser::excludeSql() . ' ORDER BY created_at ASC LIMIT ' . $limit)->fetchAll();
        }
    }

    /** Total member count for pagination (cheap COUNT(*), no row payload). */
    public static function count(): int
    {
        try {
            return (int) Db::pdo()->query('SELECT COUNT(*) c FROM users WHERE ' . DeletedUser::excludeSql())->fetch()['c'];
        } catch (\Throwable) {
            return 0;
        }
    }

    /**
     * One page of the members index. ORDER BY id keeps the paging stable
     * (created_at ties on seeded rows would otherwise shuffle between pages).
     */
    public static function paginate(int $page = 1, int $perPage = 50): array
    {
        $page = max(1, $page);
        $perPage = max(1, min(200, $perPage));
        $offset = ($page - 1) * $perPage;
        try {
            $st = Db::pdo()->prepare('SELECT id, username, user_group, is_super, avatar_kind, avatar_url, avatar_file, posts_count, created_at FROM users WHERE ' . DeletedUser::excludeSql() . ' ORDER BY id ASC LIMIT ? OFFSET ?');
            $st->bindValue(1, $perPage, \PDO::PARAM_INT);
            $st->bindValue(2, $offset, \PDO::PARAM_INT);
            $st->execute();
            return $st->fetchAll();
        } catch (\Throwable) {
            // Pre-tier schema without is_super.
            $st = Db::pdo()->prepare('SELECT id, username, user_group, posts_count, created_at FROM users WHERE ' . DeletedUser::excludeSql() . ' ORDER BY id ASC LIMIT ? OFFSET ?');
            $st->bindValue(1, $perPage, \PDO::PARAM_INT);
            $st->bindValue(2, $offset, \PDO::PARAM_INT);
            $st->execute();
            return $st->fetchAll();
        }
    }

    /**
     * One page of the AdminCP Users list (issue #107). Carries email_verified,
     * which the public members page does not need. ORDER BY created_at, id keeps
     * the oldest-first order the list always had, with id as a stable tiebreak.
     */
    public static function adminPage(int $page = 1, int $perPage = 50): array
    {
        $perPage = max(1, min(200, $perPage));
        $offset = (max(1, $page) - 1) * $perPage;
        $run = static function (string $cols) use ($perPage, $offset): array {
            $st = Db::pdo()->prepare('SELECT ' . $cols . ' FROM users WHERE ' . DeletedUser::excludeSql() . ' ORDER BY created_at ASC, id ASC LIMIT ? OFFSET ?');
            $st->bindValue(1, $perPage, \PDO::PARAM_INT);
            $st->bindValue(2, $offset, \PDO::PARAM_INT);
            $st->execute();
            return $st->fetchAll();
        };
        try {
            return $run('id, username, user_group, is_super, email_verified, avatar_kind, avatar_url, avatar_file, posts_count, created_at');
        } catch (\Throwable) {
            // Pre-tier schema without is_super / email_verified.
            return $run('id, username, user_group, posts_count, created_at');
        }
    }

    public static function setGroup(int $id, string $group): void
    {
        if (DeletedUser::isId($id)) {
            return;
        }
        $group = in_array($group, ['admin', 'mod', 'member'], true) ? $group : 'member';
        // Leaving admin-hood drops the super tier with it: no silent
        // resurrection on a later re-promotion (superToggle re-grants).
        $dropSuper = $group === 'admin' ? '' : ', is_super=0';
        try {
            Db::pdo()->prepare('UPDATE users SET user_group=?' . $dropSuper . ' WHERE id=?')->execute([$group, $id]);
        } catch (\Throwable) {
            // Pre-tier schema without is_super.
            Db::pdo()->prepare('UPDATE users SET user_group=? WHERE id=?')->execute([$group, $id]);
        }
    }

    /** Grant/revoke the super-admin tier (super-only callers). Demotion keeps group. */
    public static function setSuper(int $id, bool $on): void
    {
        if (DeletedUser::isId($id)) {
            return;
        }
        Db::pdo()->prepare('UPDATE users SET is_super=? WHERE id=?')->execute([$on ? 1 : 0, $id]);
    }

    /** Update a member's own editable fields. Returns [ok, error?]. */
    public static function updateProfile(int $id, string $email, string $bio): array
    {
        if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
            return ['ok' => false, 'error' => 'Invalid email address.'];
        }
        $cur = self::find($id);
        $changed = $cur !== null && strcasecmp((string) $cur['email'], $email) !== 0;
        if ($changed && DeletedUser::isReservedEmail($email)) {
            return ['ok' => false, 'error' => 'That email address is reserved.'];
        }
        $chk = Db::pdo()->prepare(self::lookupIsCaseInsensitive()
            ? 'SELECT id FROM users WHERE email=? AND id != ? LIMIT 1'
            : 'SELECT id FROM users WHERE LOWER(email)=LOWER(?) AND id != ? LIMIT 1');
        $chk->execute([$email, $id]);
        if ($chk->fetch()) {
            return ['ok' => false, 'error' => 'That email is already in use.'];
        }
        if ($changed && Moderation::emailBanned($email)) {
            return ['ok' => false, 'error' => 'That email address cannot be used.'];
        }
        // Canonical empty: real NULL, never '' — one representation, no ambiguity.
        $bio = trim($bio) === '' ? null : mb_substr(trim($bio), 0, 1000);
        if ($changed) {
            // Old recovery and verification links must not survive a new address (audit M-2).
            PasswordReset::retire($id);
            EmailVerification::retire($id);
            // A new address proves nothing yet: unverify it (audit R-2).
            try {
                Db::pdo()->prepare('UPDATE users SET email=?, bio=?, email_verified=0 WHERE id=?')
                    ->execute([$email, $bio, $id]);
            } catch (\Throwable) {
                // Pre-026 schema without the column.
                Db::pdo()->prepare('UPDATE users SET email=?, bio=? WHERE id=?')
                    ->execute([$email, $bio, $id]);
            }
            return ['ok' => true, 'email_changed' => true];
        }
        Db::pdo()->prepare('UPDATE users SET email=?, bio=? WHERE id=?')
            ->execute([$email, $bio, $id]);
        return ['ok' => true];
    }

    /** Persist avatar choice. $kind: none|upload|link. Caller validates. */
    public static function updateAvatar(int $id, string $kind, string $url, string $file): void
    {
        $kind = in_array($kind, ['none', 'upload', 'link'], true) ? $kind : 'none';
        Db::pdo()->prepare('UPDATE users SET avatar_kind=?, avatar_url=?, avatar_file=? WHERE id=?')
            ->execute([$kind, mb_substr($url, 0, 500), mb_substr($file, 0, 64), $id]);
    }

    /** Change password after verifying the current one. Returns [ok, error?]. */
    public static function changePassword(int $id, string $current, string $new): array
    {
        if (strlen($new) < 8) {
            return ['ok' => false, 'error' => 'New password must be at least 8 characters.'];
        }
        $user = self::find($id);
        if (!$user || !\RetroBB\Core\Passwords::verify($current, $user)) {
            return ['ok' => false, 'error' => 'Current password is wrong.'];
        }
        try {
            Db::pdo()->prepare("UPDATE users SET password_hash=?, auth_scheme='modern', passwd_salt='' WHERE id=?")->execute([password_hash_safe($new), $id]);
        } catch (\Throwable) {
            // Pre-011 tables lack the scheme columns.
            Db::pdo()->prepare('UPDATE users SET password_hash=? WHERE id=?')->execute([password_hash_safe($new), $id]);
        }
        // A new password invalidates every browser that was remembered and
        // every outstanding password-reset link.
        RememberToken::revokeAll($id);
        PasswordReset::retire($id);
        return ['ok' => true];
    }
}
