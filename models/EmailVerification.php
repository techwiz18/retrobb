<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;

/**
 * Single-use email-activation tokens (ticket #60). Only SHA-256 hashes touch
 * the database; the raw token travels by email alone. A new link retires every
 * older unused one, so exactly one is live per account.
 */
class EmailVerification
{
    public const TTL = 86400;
    public const MAX_PER_HOUR = 3;

    /** Issue a token; returns the raw token (to email) or '' on failure. */
    public static function issue(int $userId): string
    {
        if ($userId <= 0) {
            return '';
        }
        try {
            $pdo = Db::pdo();
            $now = date('Y-m-d H:i:s');
            // At most MAX_PER_HOUR mails per account per hour (audit R-3);
            // retired rows still count, so a resend loop cannot reset it.
            $recent = $pdo->prepare('SELECT COUNT(*) FROM email_verifications WHERE user_id=? AND created_at > ?');
            $recent->execute([$userId, date('Y-m-d H:i:s', time() - 3600)]);
            if ((int) $recent->fetchColumn() >= self::MAX_PER_HOUR) {
                return '';
            }
            self::retire($userId);
            $pdo->prepare('DELETE FROM email_verifications WHERE expires_at < ?')->execute([$now]);
            $token = bin2hex(random_bytes(32));
            $pdo->prepare('INSERT INTO email_verifications (user_id, token_hash, expires_at, created_at) VALUES (?,?,?,?)')
                ->execute([$userId, hash('sha256', $token), date('Y-m-d H:i:s', time() + self::TTL), $now]);
            return $token;
        } catch (\Throwable) {
            return '';
        }
    }

    /** The row behind a live token, or null (unknown, expired, or used). */
    public static function check(string $token): ?array
    {
        if (!preg_match('/^[0-9a-f]{64}$/', $token)) {
            return null;
        }
        try {
            $st = Db::pdo()->prepare(
                'SELECT * FROM email_verifications WHERE token_hash=? AND used_at IS NULL LIMIT 1'
            );
            $st->execute([hash('sha256', $token)]);
            $row = $st->fetch();
            if (!$row || strtotime($row['expires_at']) < time()) {
                return null;
            }
            return $row;
        } catch (\Throwable) {
            return null;
        }
    }

    /**
     * Mark the token's account verified and burn the token. A used, expired or
     * unknown token returns ok=false; the caller shows the same neutral
     * message either way.
     *
     * @return array{ok: bool, user_id?: int}
     */
    public static function consume(string $token): array
    {
        $row = self::check($token);
        if (!$row) {
            return ['ok' => false];
        }
        try {
            $pdo = Db::pdo();
            // Claim first, atomically: two requests racing one link both pass
            // check(), but only one UPDATE lands.
            $claim = $pdo->prepare('UPDATE email_verifications SET used_at=? WHERE token_hash=? AND used_at IS NULL');
            $claim->execute([date('Y-m-d H:i:s'), hash('sha256', $token)]);
            if ($claim->rowCount() !== 1) {
                return ['ok' => false];
            }
            $userId = (int) $row['user_id'];
            $pdo->prepare('UPDATE users SET email_verified=1 WHERE id=?')->execute([$userId]);
            self::retire($userId);
        } catch (\Throwable) {
            return ['ok' => false];
        }
        return ['ok' => true, 'user_id' => $userId];
    }

    /** Retire every unused token for an account (best effort). */
    public static function retire(int $userId): void
    {
        try {
            Db::pdo()->prepare('UPDATE email_verifications SET used_at=? WHERE user_id=? AND used_at IS NULL')
                ->execute([date('Y-m-d H:i:s'), $userId]);
        } catch (\Throwable) {
        }
    }
}
