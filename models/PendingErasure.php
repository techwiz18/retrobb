<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\DeletedUser;
use RetroBB\Core\Erasure;
use RetroBB\Core\ErasureResult;

/**
 * Self-service erasure's 14-day Pending erasure (issue #189, spec #184).
 *
 * A request marks `users.erasure_requested_at`, revokes every session and
 * remember-me token and issues a single-use cancel token (only its SHA-256
 * touches the database, issued and throttled like a password reset). Once the
 * period ends, `processIfDue()` hands the member to Erasure::run(): it is
 * called on a sign-in attempt for that account and on loading the AdminCP
 * page, so a board with no scheduler still erases. A named MySQL lock makes
 * two concurrent triggers erase exactly once.
 */
final class PendingErasure
{
    public const DAYS = 14;
    /** Cancel links issued per member per hour, as with a password reset. */
    public const MAX_PER_HOUR = 3;
    /** Wrong or dead cancel tokens one address may try per window. */
    public const MAX_BAD_TOKENS = 10;

    public static function period(): int
    {
        return self::DAYS * 86400;
    }

    /** Self-service needs a link that can be mailed: the Board URL must be set. */
    public static function emailConfigured(): bool
    {
        return canonical_absolute_url('/') !== '';
    }

    public static function isPending(?array $user): bool
    {
        return $user !== null && !empty($user['erasure_requested_at']);
    }

    /** Unix time the period ends, or null when nothing is pending. */
    public static function dueAt(?array $user): ?int
    {
        if (!self::isPending($user)) {
            return null;
        }
        $at = strtotime((string) $user['erasure_requested_at']);
        return $at === false ? null : $at + self::period();
    }

    public static function isDue(?array $user): bool
    {
        $due = self::dueAt($user);
        return $due !== null && $due <= time();
    }

    /**
     * Start a Pending erasure for a member. Returns the raw cancel token to
     * email (it exists nowhere else), or the reason nothing changed.
     *
     * @return array{ok: true, token: string}|array{ok: false, error: string}
     */
    public static function request(int $userId): array
    {
        $pdo = Db::pdo();
        $sentinel = DeletedUser::id();
        try {
            return Db::transact(function () use ($pdo, $userId, $sentinel): array {
                $st = $pdo->prepare('SELECT * FROM users WHERE id=? FOR UPDATE');
                $st->execute([$userId]);
                $user = $st->fetch();
                if (!$user || $user['user_group'] === DeletedUser::GROUP || ($sentinel > 0 && $userId === $sentinel)) {
                    return ['ok' => false, 'error' => 'That account cannot be erased.'];
                }
                $why = self::refusalFor($pdo, $user);
                if ($why !== null) {
                    return ['ok' => false, 'error' => $why];
                }
                if (self::isPending($user)) {
                    return ['ok' => false, 'error' => 'Your account is already pending erasure.'];
                }
                $now = date('Y-m-d H:i:s');
                $cnt = $pdo->prepare('SELECT COUNT(*) FROM erasure_cancels WHERE user_id=? AND created_at > ?');
                $cnt->execute([$userId, date('Y-m-d H:i:s', time() - 3600)]);
                if ((int) $cnt->fetchColumn() >= self::MAX_PER_HOUR) {
                    return ['ok' => false, 'error' => 'Too many erasure requests. Try again in an hour.'];
                }
                // Used rows only matter to the hourly count: sweep older ones.
                $pdo->prepare('DELETE FROM erasure_cancels WHERE used_at IS NOT NULL AND created_at < ?')
                    ->execute([date('Y-m-d H:i:s', time() - 3600)]);
                $token = bin2hex(random_bytes(32));
                $pdo->prepare('INSERT INTO erasure_cancels (user_id, token_hash, expires_at, created_at) VALUES (?,?,?,?)')
                    ->execute([$userId, hash('sha256', $token), date('Y-m-d H:i:s', time() + self::period()), $now]);
                // The epoch bump evicts every session minted before it, the one
                // making this request included (see Auth::validateSession()).
                $pdo->prepare('UPDATE users SET erasure_requested_at=?, mfa_epoch=mfa_epoch+1 WHERE id=?')
                    ->execute([$now, $userId]);
                $pdo->prepare('DELETE FROM remember_tokens WHERE user_id=?')->execute([$userId]);
                return ['ok' => true, 'token' => $token];
            });
        } catch (\Throwable $t) {
            error_log('RetroBB erasure request for member ' . $userId . ' failed: ' . $t->getMessage());
            return ['ok' => false, 'error' => 'Could not start the erasure. Try again shortly.'];
        }
    }

    /**
     * Why this member could not be erased (the protections Erasure::run()
     * would refuse on), as a message, or null. Refusing here keeps a member
     * from entering a pending period that could never finish.
     *
     * @param array<string, mixed> $user a users row
     */
    private static function refusalFor(\PDO $pdo, array $user): ?string
    {
        if ((int) ($user['is_super'] ?? 0) === 1) {
            return 'A super admin account cannot be erased. Ask another super admin to change your role first.';
        }
        if ($user['user_group'] === 'admin') {
            $others = $pdo->prepare("SELECT COUNT(*) FROM (SELECT id FROM users WHERE user_group='admin' AND id<>? FOR UPDATE) a");
            $others->execute([(int) $user['id']]);
            if ((int) $others->fetchColumn() === 0) {
                return 'The last administrator cannot be erased. Promote another administrator first.';
            }
        }
        $ban = $pdo->prepare('SELECT COUNT(*) FROM bans WHERE user_id=? AND lifted_at IS NULL AND (expires_at IS NULL OR expires_at > ?)');
        $ban->execute([(int) $user['id'], date('Y-m-d H:i:s')]);
        if ((int) $ban->fetchColumn() > 0 && Erasure::banFingerprint((string) $user['email']) === null) {
            return 'This board cannot erase an account under a ban yet. Ask an admin.';
        }
        return null;
    }

    /** A user's live (unused, unexpired) cancel token row, or null. */
    private static function liveToken(string $token): ?array
    {
        if (!preg_match('/^[0-9a-f]{64}$/', $token)) {
            return null;
        }
        try {
            $st = Db::pdo()->prepare(
                'SELECT c.id, c.user_id FROM erasure_cancels c JOIN users u ON u.id=c.user_id
                 WHERE c.token_hash=? AND c.used_at IS NULL AND c.expires_at > ? AND u.erasure_requested_at IS NOT NULL'
            );
            $st->execute([hash('sha256', $token), date('Y-m-d H:i:s')]);
            $row = $st->fetch();
            return $row ?: null;
        } catch (\Throwable $t) {
            self::logFailure('cancel token lookup', $t);
            return null;
        }
    }

    /** Is this a live cancel token (for showing the confirm button)? */
    public static function checkToken(string $token): bool
    {
        return self::liveToken($token) !== null;
    }

    /**
     * Cancel with the emailed token: single use, refused once the period has
     * ended. Returns the member's id, or null for a dead token.
     */
    public static function cancelWithToken(string $token): ?int
    {
        if (!preg_match('/^[0-9a-f]{64}$/', $token)) {
            return null;
        }
        $pdo = Db::pdo();
        try {
            return Db::transact(function () use ($pdo, $token): ?int {
                $st = $pdo->prepare('SELECT id, user_id FROM erasure_cancels WHERE token_hash=? AND used_at IS NULL AND expires_at > ? FOR UPDATE');
                $st->execute([hash('sha256', $token), date('Y-m-d H:i:s')]);
                $row = $st->fetch();
                if (!$row) {
                    return null;
                }
                $pdo->prepare('UPDATE erasure_cancels SET used_at=? WHERE id=?')
                    ->execute([date('Y-m-d H:i:s'), $row['id']]);
                return self::clear($pdo, (int) $row['user_id']) ? (int) $row['user_id'] : null;
            });
        } catch (\Throwable $t) {
            self::logFailure('cancel with token', $t);
            return null;
        }
    }

    /** Cancel after a full sign-in (password and any second factor). */
    public static function cancelSignedIn(int $userId): bool
    {
        $pdo = Db::pdo();
        try {
            return (bool) Db::transact(function () use ($pdo, $userId): bool {
                $pdo->prepare('UPDATE erasure_cancels SET used_at=? WHERE user_id=? AND used_at IS NULL')
                    ->execute([date('Y-m-d H:i:s'), $userId]);
                return self::clear($pdo, $userId);
            });
        } catch (\Throwable $t) {
            self::logFailure('cancel after sign-in', $t);
            return false;
        }
    }

    /** Clear the pending mark, only while the period is still running. */
    private static function clear(\PDO $pdo, int $userId): bool
    {
        $st = $pdo->prepare('SELECT erasure_requested_at FROM users WHERE id=? FOR UPDATE');
        $st->execute([$userId]);
        $user = $st->fetch();
        if (!$user || !self::isPending($user) || self::isDue($user)) {
            return false;
        }
        $pdo->prepare('UPDATE users SET erasure_requested_at=NULL WHERE id=?')->execute([$userId]);
        return true;
    }

    /**
     * Erase this member if their period has ended. Returns true when the
     * member is gone afterwards (erased here or by a concurrent trigger),
     * false when they remain (not pending, not due, or the erasure refused).
     * Safe to call on every trigger: a named lock serialises the work, and the
     * state is re-read inside it.
     */
    public static function processIfDue(int $userId): bool
    {
        return self::process($userId, $userId, false)?->ran === true || User::find($userId) === null;
    }

    /** Erase now, ignoring the remaining period. Null when someone else holds the lock. */
    public static function runNow(int $userId, int $actorId): ?ErasureResult
    {
        return self::process($userId, $actorId, true);
    }

    private static function process(int $userId, int $actorId, bool $early): ?ErasureResult
    {
        $pdo = Db::pdo();
        $lock = 'retrobb_erase_' . $userId;
        try {
            $got = $pdo->prepare('SELECT GET_LOCK(?, 10)');
            $got->execute([$lock]);
            if ((int) $got->fetchColumn() !== 1) {
                return null;
            }
        } catch (\Throwable $t) {
            self::logFailure('erase lock', $t);
            return null;
        }
        try {
            // Re-read under the lock: a concurrent trigger may have finished.
            $user = User::find($userId);
            if ($user === null) {
                return new ErasureResult(false, ErasureResult::NOT_FOUND);
            }
            if (!self::isPending($user) || (!$early && !self::isDue($user))) {
                return new ErasureResult(false, 'not_due');
            }
            $result = Erasure::run($userId, $actorId);
            if (!$result->ran) {
                error_log('RetroBB pending erasure of member ' . $userId . ' not run: '
                    . ($result->refusal ?? $result->error ?? 'unknown'));
            }
            return $result;
        } finally {
            try {
                $pdo->prepare('SELECT RELEASE_LOCK(?)')->execute([$lock]);
            } catch (\Throwable) {
            }
        }
    }

    /** Members whose erasure is pending, soonest first. */
    public static function listPending(): array
    {
        try {
            return Db::pdo()->query(
                'SELECT id, username, user_group, is_super, erasure_requested_at FROM users
                 WHERE erasure_requested_at IS NOT NULL AND ' . DeletedUser::excludeSql() . '
                 ORDER BY erasure_requested_at, id'
            )->fetchAll();
        } catch (\Throwable $t) {
            self::logFailure('pending list', $t);
            return [];
        }
    }

    /** Process every pending member whose period has ended (AdminCP page load). */
    public static function processAllDue(): void
    {
        $cut = date('Y-m-d H:i:s', time() - self::period());
        try {
            $st = Db::pdo()->prepare('SELECT id FROM users WHERE erasure_requested_at IS NOT NULL AND erasure_requested_at <= ?');
            $st->execute([$cut]);
            $ids = $st->fetchAll(\PDO::FETCH_COLUMN);
        } catch (\Throwable $t) {
            self::logFailure('due-erasure scan (due erasures skipped)', $t);
            return;
        }
        foreach ($ids as $id) {
            self::processIfDue((int) $id);
        }
    }

    private static function logFailure(string $what, \Throwable $t): void
    {
        error_log('RetroBB pending erasure: ' . $what . ' failed: ' . $t->getMessage());
    }

    /** Throttle key for wrong cancel tokens: per address, in login_attempts. */
    public static function tokenThrottleKey(): string
    {
        return \RetroBB\Controllers\AuthController::throttleKey((string) ($_SERVER['REMOTE_ADDR'] ?? ''), 'erasure-cancel');
    }
}
