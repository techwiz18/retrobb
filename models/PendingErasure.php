<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Db;
use RetroBB\Core\DeletedUser;
use RetroBB\Core\Erasure;
use RetroBB\Core\ErasureResult;
use RetroBB\Core\Migrator;

/**
 * Self-service erasure's 14-day Pending erasure (issue #189, spec #184).
 *
 * A request marks `users.erasure_requested_at`, revokes every session and
 * remember-me token and issues two single-use tokens, one that cancels and one
 * that erases at once (only their SHA-256 touches the database, issued and
 * throttled like a password reset). Both live on one `erasure_cancels` row, so
 * cancelling retires both, and erasing removes the row with the member.
 *
 * Once the period ends, `processIfDue()` hands the member to Erasure::run().
 * There is no scheduler: ordinary page views call `sweep()`, which checks at
 * most once an hour for the whole board; a sign-in attempt for that account
 * and the AdminCP page trigger it too. A named MySQL lock makes concurrent
 * triggers erase exactly once.
 */
final class PendingErasure
{
    public const DAYS = 14;
    /** Cancel links issued per member per hour, as with a password reset. */
    public const MAX_PER_HOUR = 3;
    /** Seconds between two page-view checks for overdue erasures, board-wide. */
    public const SWEEP_EVERY = 3600;
    /** Runtime settings row: Unix time of the last page-view check. */
    public const SWEEP_KEY = 'erasure_sweep_at';
    /** Seconds one page view may spend before leaving the rest to the next check. */
    private const SWEEP_BUDGET = 2.0;
    /** Wrong or dead emailed tokens (per link kind) one address may try per window. */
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
     * Start a Pending erasure for a member. Returns the raw tokens to
     * email (they exist nowhere else): `token` cancels, `eraseToken` erases at
     * once. Or the reason nothing changed.
     *
     * @return array{ok: true, token: string, eraseToken: string}|array{ok: false, error: string}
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
                // No link from an earlier request may act on this one.
                $pdo->prepare('UPDATE erasure_cancels SET used_at=? WHERE user_id=? AND used_at IS NULL')
                    ->execute([$now, $userId]);
                $token = bin2hex(random_bytes(32));
                $eraseToken = bin2hex(random_bytes(32));
                $pdo->prepare('INSERT INTO erasure_cancels (user_id, token_hash, erase_hash, expires_at, created_at) VALUES (?,?,?,?,?)')
                    ->execute([$userId, hash('sha256', $token), hash('sha256', $eraseToken), date('Y-m-d H:i:s', time() + self::period()), $now]);
                // The epoch bump evicts every session minted before it, the one
                // making this request included (see Auth::validateSession()).
                $pdo->prepare('UPDATE users SET erasure_requested_at=?, mfa_epoch=mfa_epoch+1 WHERE id=?')
                    ->execute([$now, $userId]);
                $pdo->prepare('DELETE FROM remember_tokens WHERE user_id=?')->execute([$userId]);
                return ['ok' => true, 'token' => $token, 'eraseToken' => $eraseToken];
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
        $ban = $pdo->prepare('SELECT COUNT(*) FROM bans WHERE user_id=? AND ' . Moderation::IN_FORCE);
        $ban->execute([(int) $user['id'], date('Y-m-d H:i:s')]);
        if ((int) $ban->fetchColumn() > 0 && Erasure::banFingerprint((string) $user['email']) === null) {
            return 'This board cannot erase an account under a ban yet. Ask an admin.';
        }
        return null;
    }

    /**
     * A user's live (unused, unexpired) token row, or null. $column says which
     * link it must belong to: token_hash (cancel) or erase_hash (erase now).
     */
    private static function liveToken(string $token, string $column = 'token_hash'): ?array
    {
        if (!preg_match('/^[0-9a-f]{64}$/', $token)) {
            return null;
        }
        try {
            $st = Db::pdo()->prepare(
                'SELECT c.id, c.user_id, u.username FROM erasure_cancels c JOIN users u ON u.id=c.user_id
                 WHERE c.' . $column . '=? AND c.used_at IS NULL AND c.expires_at > ? AND u.erasure_requested_at IS NOT NULL'
            );
            $st->execute([hash('sha256', $token), date('Y-m-d H:i:s')]);
            $row = $st->fetch();
            return $row ?: null;
        } catch (\Throwable $t) {
            self::logFailure(($column === 'erase_hash' ? 'erase-now' : 'cancel') . ' token lookup', $t);
            return null;
        }
    }

    /** Is this a live cancel token (for showing the confirm button)? */
    public static function checkToken(string $token): bool
    {
        return self::liveToken($token) !== null;
    }

    /** The username a live erase-now token would erase, or null for a dead token. */
    public static function eraseTokenUsername(string $token): ?string
    {
        $row = self::liveToken($token, 'erase_hash');
        return $row === null ? null : (string) $row['username'];
    }

    /**
     * Erase at once with the emailed erase-now token. Returns 'erased', 'dead'
     * (no such live token), 'refused' (nothing changed, the link still works)
     * or 'busy' (another trigger holds the member's lock).
     */
    public static function eraseWithToken(string $token): string
    {
        $row = self::liveToken($token, 'erase_hash');
        if ($row === null) {
            return 'dead';
        }
        $id = (int) $row['user_id'];
        // Checked again under the lock: a cancel may have landed meanwhile.
        $res = self::process($id, $id, static fn(array $user): bool => self::liveToken($token, 'erase_hash') !== null);
        return match (true) {
            $res === null => 'busy',
            $res->ran, $res->refusal === ErasureResult::NOT_FOUND => 'erased',
            $res->refusal === ErasureResult::NOT_DUE => 'dead',
            default => 'refused',
        };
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
        $userId = 0;
        $locked = false;
        try {
            // The lock is taken before any row lock, in the same order as
            // process(), so cancellation and an erasure trigger serialise.
            $look = $pdo->prepare('SELECT user_id FROM erasure_cancels WHERE token_hash=? AND used_at IS NULL AND expires_at > ?');
            $look->execute([hash('sha256', $token), date('Y-m-d H:i:s')]);
            $owner = $look->fetchColumn();
            if ($owner === false) {
                return null;
            }
            $userId = (int) $owner;
            if (!self::acquireLock($userId)) {
                return null;
            }
            $locked = true;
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
        } finally {
            if ($locked) {
                self::releaseLock($userId);
            }
        }
    }

    /** Cancel after a full sign-in (password and any second factor). */
    public static function cancelSignedIn(int $userId): bool
    {
        $pdo = Db::pdo();
        $locked = false;
        try {
            if (!self::acquireLock($userId)) {
                return false;
            }
            $locked = true;
            return (bool) Db::transact(function () use ($pdo, $userId): bool {
                $pdo->prepare('UPDATE erasure_cancels SET used_at=? WHERE user_id=? AND used_at IS NULL')
                    ->execute([date('Y-m-d H:i:s'), $userId]);
                return self::clear($pdo, $userId);
            });
        } catch (\Throwable $t) {
            self::logFailure('cancel after sign-in', $t);
            return false;
        } finally {
            if ($locked) {
                self::releaseLock($userId);
            }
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
    public static function processIfDue(int $userId, int $wait = 10): bool
    {
        return self::process($userId, $userId, self::isDue(...), $wait)?->ran === true || User::find($userId) === null;
    }

    /** Erase now, ignoring the remaining period. Null when someone else holds the lock. */
    public static function runNow(int $userId, int $actorId): ?ErasureResult
    {
        return self::process($userId, $actorId, static fn(array $user): bool => true);
    }

    /**
     * Admin-initiated instant erasure. Takes the same per-member lock as
     * cancellation and the pending-erasure triggers so they never overlap;
     * it deliberately neither requires nor clears a pending request. Null when
     * another trigger holds the lock.
     */
    public static function eraseDirect(int $userId, int $actorId): ?ErasureResult
    {
        try {
            if (!self::acquireLock($userId)) {
                return null;
            }
        } catch (\Throwable $t) {
            self::logFailure('direct erase lock', $t);
            return null;
        }
        try {
            return Erasure::run($userId, $actorId);
        } finally {
            self::releaseLock($userId);
        }
    }

    /**
     * @param callable(array): bool $allowed asked under the lock, with the fresh pending member
     * @param int $wait seconds to wait for another trigger's lock
     */
    private static function process(int $userId, int $actorId, callable $allowed, int $wait = 10): ?ErasureResult
    {
        try {
            if (!self::acquireLock($userId, $wait)) {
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
            if (!self::isPending($user) || !$allowed($user)) {
                return new ErasureResult(false, ErasureResult::NOT_DUE);
            }
            // The pending mark is re-checked under Erasure::run()'s locked
            // user read: a cancellation that committed after the decision
            // above (for example from another trigger holding the same lock
            // on this connection) must win.
            $result = Erasure::run($userId, $actorId, static fn(array $user): bool => self::isPending($user));
            if (!$result->ran && $result->refusal !== ErasureResult::NOT_DUE) {
                error_log('RetroBB pending erasure of member ' . $userId . ' not run: '
                    . ($result->refusal ?? $result->error ?? 'unknown'));
            }
            return $result;
        } finally {
            self::releaseLock($userId);
        }
    }

    /** Take the per-member named lock shared by erasure triggers and cancellation. */
    private static function acquireLock(int $userId, int $wait = 10): bool
    {
        $got = Db::pdo()->prepare('SELECT GET_LOCK(?, ?)');
        $got->execute(['retrobb_erase_' . $userId, $wait]);
        return (int) $got->fetchColumn() === 1;
    }

    private static function releaseLock(int $userId): void
    {
        try {
            Db::pdo()->prepare('SELECT RELEASE_LOCK(?)')->execute(['retrobb_erase_' . $userId]);
        } catch (\Throwable) {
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

    /**
     * The page-view trigger: at most once per SWEEP_EVERY for the whole board,
     * erase members whose period has ended. Runs after the response (see
     * public/index.php). Never throws. Between checks it costs one array
     * lookup, as setting() is already loaded; the stamp is claimed before any
     * work, so a member the routine refuses waits for the next check too.
     */
    public static function sweep(): void
    {
        try {
            $now = time();
            $last = setting(self::SWEEP_KEY, '');
            // A stamp in the future (a clock put back) must not stop the checks.
            if ($last !== '' && (int) $last > $now - self::SWEEP_EVERY && (int) $last <= $now) {
                return;
            }
            $pdo = Db::pdo();
            // A page that died mid-transaction, or files newer than the schema.
            if ($pdo->inTransaction() || Migrator::coreBehind()) {
                return;
            }
            // Of several concurrent visits, only the one that moves the stamp goes on.
            $claim = $last === ''
                ? $pdo->prepare('INSERT IGNORE INTO settings (`value`, `key`) VALUES (?,?)')
                : $pdo->prepare('UPDATE settings SET `value`=? WHERE `key`=? AND `value`=?');
            $claim->execute($last === '' ? [(string) $now, self::SWEEP_KEY] : [(string) $now, self::SWEEP_KEY, $last]);
            if ($claim->rowCount() !== 1) {
                return;
            }
            finish_response();
            self::processAllDue(self::SWEEP_BUDGET, 0);
        } catch (\Throwable $t) {
            self::logFailure('page-view check', $t);
        }
    }

    /**
     * Process every pending member whose period has ended (AdminCP page load,
     * and sweep()). With a $budget, start no further erasure after that many
     * seconds; $wait is how long to wait for a member another trigger holds.
     */
    public static function processAllDue(?float $budget = null, int $wait = 10): void
    {
        $cut = date('Y-m-d H:i:s', time() - self::period());
        try {
            $st = Db::pdo()->prepare('SELECT id FROM users WHERE erasure_requested_at IS NOT NULL AND erasure_requested_at <= ? ORDER BY erasure_requested_at, id');
            $st->execute([$cut]);
            $ids = $st->fetchAll(\PDO::FETCH_COLUMN);
        } catch (\Throwable $t) {
            self::logFailure('due-erasure scan (due erasures skipped)', $t);
            return;
        }
        $start = microtime(true);
        foreach ($ids as $id) {
            if ($budget !== null && microtime(true) - $start > $budget) {
                return;
            }
            self::processIfDue((int) $id, $wait);
        }
    }

    private static function logFailure(string $what, \Throwable $t): void
    {
        error_log('RetroBB pending erasure: ' . $what . ' failed: ' . $t->getMessage());
    }

    /**
     * Throttle key for wrong emailed tokens: per address, in login_attempts.
     * The two links count apart, so junk sent to one cannot block the other.
     */
    public static function tokenThrottleKey(string $link = 'erasure-cancel'): string
    {
        return \RetroBB\Controllers\AuthController::throttleKey((string) ($_SERVER['REMOTE_ADDR'] ?? ''), $link);
    }
}
