<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;

/**
 * Opt-in remember-me tokens (issue #27). The cookie carries selector:validator;
 * only the SHA-256 of the validator touches the database, matching the
 * password-reset convention. Each accepted use rotates the validator.
 */
class RememberToken
{
    public const COOKIE = 'retrobb_remember';
    public const TTL = 2592000;      // 30 days, sliding on each accepted use
    private const OVERLAP = 5;       // seconds a just-rotated validator still works

    /** Mint a token for a fully authenticated member and set the cookie. */
    public static function issue(int $userId): bool
    {
        if ($userId <= 0) {
            return false;
        }
        try {
            $selector = bin2hex(random_bytes(16));
            $validator = bin2hex(random_bytes(32));
            $now = time();
            $pdo = Db::pdo();
            self::prune();
            $pdo->prepare('INSERT INTO remember_tokens (user_id, selector, validator_hash, expires_at, created_at) VALUES (?,?,?,?,?)')
                ->execute([$userId, $selector, hash('sha256', $validator), self::stamp($now + self::TTL), self::stamp($now)]);
            self::setCookie($selector . ':' . $validator, $now + self::TTL);
            return true;
        } catch (\Throwable) {
            return false;
        }
    }

    /**
     * Resolve the presented cookie to its owner, rotating the validator.
     * Null means "continue as a guest": the cookie is cleared, and replaying
     * a superseded validator outside the overlap revokes the member's family.
     */
    public static function resume(): ?int
    {
        $raw = (string) ($_COOKIE[self::COOKIE] ?? '');
        if ($raw === '') {
            return null;
        }
        if (!preg_match('/^([0-9a-f]{32}):([0-9a-f]{64})$/', $raw, $m)) {
            self::clearCookie();
            return null;
        }
        $selector = $m[1];
        $hash = hash('sha256', $m[2]);
        try {
            $row = self::find($selector);
            if (!$row) {
                self::clearCookie();
                return null;
            }
            if (strtotime((string) $row['expires_at']) < time()) {
                self::delete($selector);
                self::clearCookie();
                return null;
            }
            if (hash_equals((string) $row['validator_hash'], $hash)) {
                $expires = time() + self::TTL;
                $now = self::stamp(time());
                $new = bin2hex(random_bytes(32));
                // All timestamps are PHP stamps: comparisons never depend on
                // the database session timezone matching PHP's.
                $upd = Db::pdo()->prepare(
                    'UPDATE remember_tokens SET prev_hash=validator_hash, prev_at=?, validator_hash=?, expires_at=?, last_used_at=? WHERE id=? AND validator_hash=?'
                );
                $upd->execute([$now, hash('sha256', $new), self::stamp($expires), $now, $row['id'], $row['validator_hash']]);
                if ($upd->rowCount() === 1) {
                    self::prune();
                    self::setCookie($selector . ':' . $new, $expires);
                    return (int) $row['user_id'];
                }
                // Lost a concurrent rotation: re-read so the overlap branch
                // below decides instead of two responses fighting.
                $row = self::find($selector);
                if (!$row) {
                    self::clearCookie();
                    return null;
                }
            }
            if (!empty($row['prev_hash']) && hash_equals((string) $row['prev_hash'], $hash)) {
                $prevAt = strtotime((string) ($row['prev_at'] ?? ''));
                // Concurrent double-submit: accept without rotating again,
                // so the first response's fresh cookie stays valid.
                if ($prevAt !== false && time() - $prevAt <= self::OVERLAP) {
                    return (int) $row['user_id'];
                }
                // A copied cookie replayed after rotation: fail closed.
                self::revokeAll((int) $row['user_id']);
                self::clearCookie();
                return null;
            }
        } catch (\Throwable) {
            // Pre-migration board or DB blip: stay a guest, keep the cookie
            // for the next attempt rather than locking the browser out.
            return null;
        }
        self::clearCookie();
        return null;
    }

    /** Delete the token the browser just presented (explicit sign-out). */
    public static function revokePresented(): void
    {
        $raw = (string) ($_COOKIE[self::COOKIE] ?? '');
        if (preg_match('/^([0-9a-f]{32}):/', $raw, $m)) {
            self::delete($m[1]);
        }
        self::clearCookie();
    }

    /**
     * A normal sign-in or registration as $userId: drop the remembered browser
     * when the presented cookie belongs to a different member. Same-member
     * tokens stay, so rememberResume() can rotate its own cookie and resume.
     */
    public static function revokePresentedForOther(int $userId): void
    {
        $raw = (string) ($_COOKIE[self::COOKIE] ?? '');
        if ($raw === '') {
            return;
        }
        if (preg_match('/^([0-9a-f]{32}):/', $raw, $m)) {
            try {
                $row = self::find($m[1]);
            } catch (\Throwable $t) {
                error_log('RetroBB remember-me: could not check the presented token on sign-in: ' . $t->getMessage());
                self::delete($m[1]);
                self::clearCookie();
                return;
            }
            if ($row !== null) {
                if ((int) $row['user_id'] === $userId) {
                    return;
                }
                self::delete($m[1]);
            }
        }
        self::clearCookie();
    }

    /** Drop every remembered browser for one member (password change, ban, factor reset). */
    public static function revokeAll(int $userId): void
    {
        try {
            self::revokeAllStrict($userId);
        } catch (\Throwable) {
        }
    }

    /** Delete every token for a member and throw if the database refuses (transactional callers). */
    public static function revokeAllStrict(int $userId): void
    {
        Db::pdo()->prepare('DELETE FROM remember_tokens WHERE user_id=?')->execute([$userId]);
    }

    private static function find(string $selector): ?array
    {
        $st = Db::pdo()->prepare('SELECT * FROM remember_tokens WHERE selector=? LIMIT 1');
        $st->execute([$selector]);
        $row = $st->fetch();
        return $row ?: null;
    }

    private static function delete(string $selector): void
    {
        try {
            Db::pdo()->prepare('DELETE FROM remember_tokens WHERE selector=?')->execute([$selector]);
        } catch (\Throwable) {
        }
    }

    /** Expired rows are swept on writes, bounded so a visit never blocks on a big table. */
    private static function prune(): void
    {
        try {
            Db::pdo()->prepare('DELETE FROM remember_tokens WHERE expires_at < ? LIMIT 100')
                ->execute([self::stamp(time())]);
        } catch (\Throwable) {
        }
    }

    private static function stamp(int $time): string
    {
        return date('Y-m-d H:i:s', $time);
    }

    private static function setCookie(string $value, int $expires): void
    {
        if (headers_sent()) {
            return;
        }
        setrawcookie(self::COOKIE, $value, [
            'expires' => $expires,
            'path' => \base_path() ?: '/',
            'secure' => \request_is_https(),
            'httponly' => true,
            'samesite' => 'Lax',
        ]);
    }

    public static function clearCookie(): void
    {
        if (headers_sent() || empty($_COOKIE[self::COOKIE])) {
            return;
        }
        setrawcookie(self::COOKIE, '', [
            'expires' => time() - 3600,
            'path' => \base_path() ?: '/',
            'secure' => \request_is_https(),
            'httponly' => true,
            'samesite' => 'Lax',
        ]);
        unset($_COOKIE[self::COOKIE]);
    }
}
