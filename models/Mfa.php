<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Auth;
use RetroBB\Core\Crypto;
use RetroBB\Core\Db;
use RetroBB\Core\Totp;

/**
 * MFA credential and recovery-code storage (spec #49, tickets #52/#54).
 *
 * A TOTP secret reaches this class only as a Crypto envelope; recovery codes
 * only as SHA-256 hashes. The plaintext code exists just long enough to be
 * shown to the member once. Changes to credentials or codes are made only
 * after the controller has seen a recent factor proof.
 */
final class Mfa
{
    public const RECOVERY_COUNT = 10;

    /** Failed factor proofs allowed per IP+account before a 15-minute pause. */
    public const MAX_SIGNIN_FAILURES = 5;

    /** Wrong authenticator codes allowed per account, from all addresses
     *  together, before a 15-minute pause (#360). Passkeys and recovery codes
     *  are not counted, so a guesser cannot lock the owner out. */
    public const MAX_ACCOUNT_TOTP_FAILURES = 20;
    public const ACCOUNT_THROTTLE_PREFIX = 'mfa-totp:';

    /** Throttle-key prefixes shared by the challenge, step-up and erasure cleanup. */
    public const VERIFY_THROTTLE_PREFIX = 'mfa-verify:';
    public const ENROLL_THROTTLE_PREFIX = 'mfa-enroll:';

    /** How long a proven factor counts for step-up; test seam in settings. */
    public static function stepUpWindow(): int
    {
        $seconds = (int) setting('mfa_stepup_seconds', '600');
        return $seconds > 0 ? $seconds : 600;
    }

    /** Whether this session proved a factor inside the step-up window. */
    public static function recentlyAuthenticated(): bool
    {
        $at = Auth::mfaRecentAt();
        return $at > 0 && time() - $at <= self::stepUpWindow();
    }

    public static function passwordRecentlyProven(): bool
    {
        $at = Auth::passwordProvenAt();
        return $at > 0 && time() - $at <= self::stepUpWindow();
    }

    /** Whether this account has any factor (TOTP or passkey). */
    public static function hasAnyCredential(int $userId): bool
    {
        return self::credentialState($userId) === true;
    }

    /**
     * Tri-state: true/false when the database answered, null when it could
     * not (audit R-4). Only a missing table (a board that has not run the
     * migration) reads as "no credential"; any other failure is unknown, and
     * a security gate must treat unknown as the safe answer for its own side:
     * sign-in refuses, enrollment is demanded, remember-me does not resume.
     */
    public static function credentialState(int $userId): ?bool
    {
        try {
            $st = Db::pdo()->prepare('SELECT 1 FROM mfa_credentials WHERE user_id=? LIMIT 1');
            $st->execute([$userId]);
            return $st->fetchColumn() !== false;
        } catch (\Throwable $t) {
            return $t instanceof \PDOException && (string) $t->getCode() === '42S02' ? false : null;
        }
    }

    /** The board's policy: off, admins, staff or everyone (tickets #55/#81). */
    public static function policy(): string
    {
        $p = setting('mfa_policy', 'off');
        return in_array($p, ['admins', 'staff', 'everyone'], true) ? $p : 'off';
    }

    /** Groups that owe enrollment under the current policy (tickets #55/#81). */
    private static function requiredGroups(): array
    {
        return match (self::policy()) {
            'staff' => ['mod', 'admin'],
            'admins' => ['admin'],
            // No group table exists: member, mod and admin are every real
            // user_group value, so the set form still holds under everyone.
            'everyone' => ['member', 'mod', 'admin'],
            default => [],
        };
    }

    /**
     * Whether this account owes enrollment before using gated surfaces (staff
     * pages; posting under the everyone policy): the policy names who it
     * applies to and the account holds no factor yet. Pass the signed-in
     * user from Auth::user(). A reset drops the credential, so the next
     * request is unenrolled again with no extra state to maintain.
     */
    public static function enrollmentRequired(?array $user): bool
    {
        if ($user === null) {
            return false;
        }
        $group = (string) ($user['user_group'] ?? '');
        return in_array($group, self::requiredGroups(), true)
            && self::credentialState((int) ($user['id'] ?? 0)) !== true;
    }

    /**
     * One page of the AdminCP enrollment overview (ticket #80) and the counts
     * behind each filter. At most two statements: the LEFT JOIN is the
     * set form of hasAnyCredential(), never a query per member.
     * Returns rows, the counts, the normalised filter and the filter's total;
     * the caller owns the page value (ADR 0004).
     *
     * @return array{rows: array, counts: array<string,int>, filter: string, total: int}
     */
    public static function enrollmentOverview(string $filter, int $page, int $perPage = 100): array
    {
        $filters = ['all', 'enrolled', 'not-enrolled', 'required-missing'];
        $filter = in_array($filter, $filters, true) ? $filter : 'all';
        $perPage = max(1, min(200, $perPage));
        $required = self::requiredGroups();

        $counts = ['all' => 0, 'enrolled' => 0, 'not-enrolled' => 0, 'required-missing' => 0];
        $sql = 'SELECT COUNT(DISTINCT u.id) AS total,'
            . ' COUNT(DISTINCT CASE WHEN c.user_id IS NOT NULL THEN u.id END) AS enrolled,'
            . ' COUNT(DISTINCT CASE WHEN c.user_id IS NULL THEN u.id END) AS unenrolled,';
        if ($required) {
            $sql .= ' COUNT(DISTINCT CASE WHEN c.user_id IS NULL'
                . " AND u.user_group IN ('" . implode("','", $required) . "')"
                . ' THEN u.id END) AS required_missing';
        } else {
            $sql .= ' 0 AS required_missing';
        }
        $sql .= ' FROM users u LEFT JOIN mfa_credentials c ON c.user_id = u.id WHERE ' . \RetroBB\Core\DeletedUser::excludeSql('u');
        $row = Db::pdo()->query($sql)->fetch() ?: [];
        $counts['all'] = (int) ($row['total'] ?? 0);
        $counts['enrolled'] = (int) ($row['enrolled'] ?? 0);
        $counts['not-enrolled'] = $counts['all'] - $counts['enrolled'];
        $counts['required-missing'] = (int) ($row['required_missing'] ?? 0);

        $page = max(1, $page);
        $total = $counts[$filter];
        $offset = ($page - 1) * $perPage;
        $rows = [];
        if ($offset < max(1, $total) && ($filter !== 'required-missing' || $required)) {
            $where = ' WHERE ' . \RetroBB\Core\DeletedUser::excludeSql('u');
            $having = '';
            if ($filter === 'required-missing') {
                $where .= " AND u.user_group IN ('" . implode("','", $required) . "')";
                $having = ' HAVING COUNT(c.id) = 0';
            } elseif ($filter === 'enrolled') {
                $having = ' HAVING COUNT(c.id) > 0';
            } elseif ($filter === 'not-enrolled') {
                $having = ' HAVING COUNT(c.id) = 0';
            }
            $rows = Db::pdo()->query(
                'SELECT u.id, u.username, u.user_group,'
                . ' MAX(c.last_used_at) AS last_used_at, COUNT(c.id) AS credential_count'
                . ' FROM users u LEFT JOIN mfa_credentials c ON c.user_id = u.id'
                . $where
                . ' GROUP BY u.id, u.username, u.user_group'
                . $having
                . ' ORDER BY u.id ASC LIMIT ' . $perPage . ' OFFSET ' . $offset
            )->fetchAll();
        }

        return [
            'rows' => $rows,
            'counts' => $counts,
            'filter' => $filter,
            'total' => $total,
        ];
    }

    /**
     * Consume a TOTP code: true only when it matches a credential at a step
     * newer than that credential's last accepted one. The conditional UPDATE
     * is the replay guard — two simultaneous attempts cannot both win.
     */
    public static function verifyTotp(int $userId, string $code): bool
    {
        try {
            $st = Db::pdo()->prepare(
                "SELECT id, secret_ciphertext, last_accepted_step FROM mfa_credentials"
                . " WHERE user_id=? AND factor_type='totp'"
            );
            $st->execute([$userId]);
            $rows = $st->fetchAll();
            $claim = Db::pdo()->prepare(
                'UPDATE mfa_credentials SET last_accepted_step=?, last_used_at=?'
                . ' WHERE id=? AND last_accepted_step < ?'
            );
            foreach ($rows as $row) {
                $secret = Crypto::decrypt((string) ($row['secret_ciphertext'] ?? ''));
                if ($secret === null) {
                    continue;
                }
                $step = Totp::verify($secret, $code);
                if ($step === null) {
                    continue;
                }
                $claim->execute([$step, date('Y-m-d H:i:s'), (int) $row['id'], $step]);
                if ($claim->rowCount() === 1) {
                    return true;
                }
            }
        } catch (\Throwable) {
            // Encryption key gone or table missing: fail closed.
        }
        return false;
    }

    /**
     * Claim a recovery code: true only for the single UPDATE that marks an
     * unused row used. A second simultaneous or later attempt changes no row.
     */
    public static function useRecoveryCode(int $userId, string $code): bool
    {
        if (preg_replace('/[^a-z0-9]/', '', strtolower($code)) === '') {
            return false;
        }
        try {
            $st = Db::pdo()->prepare(
                'UPDATE mfa_recovery_codes SET used_at=?'
                . ' WHERE user_id=? AND code_hash=? AND used_at IS NULL'
            );
            $st->execute([date('Y-m-d H:i:s'), $userId, self::hashCode($code)]);
            return $st->rowCount() === 1;
        } catch (\Throwable $t) {
            // Same refusal as a wrong code to the member, but the operator
            // must be able to tell a database fault from a typo. Never log
            // the code or its hash.
            error_log('RetroBB: recovery code check failed for user ' . $userId . ': ' . $t->getMessage());
            return false;
        }
    }

    /** Authenticator-app credentials shown on the security page. */
    public static function credentials(int $userId): array
    {
        try {
            $st = Db::pdo()->prepare(
                "SELECT id, label, created_at, last_used_at FROM mfa_credentials"
                . " WHERE user_id=? AND factor_type='totp' ORDER BY id"
            );
            $st->execute([$userId]);
            return $st->fetchAll();
        } catch (\Throwable) {
            return []; // Pre-migration board: nothing enrolled yet.
        }
    }

    /** Passkey credentials shown on the security page. */
    public static function passkeys(int $userId): array
    {
        try {
            $st = Db::pdo()->prepare(
                "SELECT id, label, credential_id, discoverable, created_at, last_used_at FROM mfa_credentials"
                . " WHERE user_id=? AND factor_type='passkey' ORDER BY id"
            );
            $st->execute([$userId]);
            return $st->fetchAll();
        } catch (\Throwable) {
            return [];
        }
    }

    /**
     * One passkey belonging to this user, for assertion verification. The
     * public key is public by design; this table is not encrypted.
     */
    public static function passkey(string $credentialId, int $userId): ?array
    {
        try {
            $st = Db::pdo()->prepare(
                "SELECT id, user_id, public_key, sign_count, discoverable FROM mfa_credentials"
                . " WHERE credential_id=? AND user_id=? AND factor_type='passkey' LIMIT 1"
            );
            $st->execute([$credentialId, $userId]);
            $row = $st->fetch();
            return is_array($row) ? $row : null;
        } catch (\Throwable) {
            return null;
        }
    }

    /**
     * Store a verified passkey. The unique index on credential_id is the
     * duplicate guard, so two registrations cannot race into the table.
     */
    public static function addPasskey(
        int $userId,
        string $label,
        string $credentialId,
        string $publicKey,
        int $signCount,
        bool $discoverable = false
    ): bool {
        try {
            $st = Db::pdo()->prepare(
                "INSERT INTO mfa_credentials"
                . " (user_id, factor_type, label, credential_id, public_key, sign_count, discoverable, created_at)"
                . " VALUES (?,'passkey',?,?,?,?,?,?)"
            );
            $st->execute([$userId, $label, $credentialId, $publicKey,
                min(max($signCount, 0), 2147483647), $discoverable ? 1 : 0, date('Y-m-d H:i:s')]);
            RememberToken::revokeAll($userId);
            return true;
        } catch (\Throwable) {
            return false;
        }
    }

    /**
     * Record a successful assertion. The conditional update also makes two
     * simultaneous assertions with the same counter harmless; verification
     * has already refused one that went backwards.
     */
    public static function recordPasskeyUse(int $credentialRowId, int $signCount): bool
    {
        $count = min(max($signCount, 0), 2147483647);
        try {
            $st = Db::pdo()->prepare(
                "UPDATE mfa_credentials SET sign_count=?, last_used_at=?"
                . " WHERE id=? AND factor_type='passkey' AND sign_count<=?"
            );
            $st->execute([$count, date('Y-m-d H:i:s'), $credentialRowId, $count]);
            if ($st->rowCount() === 1) {
                return true;
            }
            // An authenticator that does not count sends the same value and
            // can land in the same second, so MySQL reports 0 changed rows.
            // Verification already checked the counter; confirm the row.
            $check = Db::pdo()->prepare(
                "SELECT 1 FROM mfa_credentials WHERE id=? AND factor_type='passkey'"
                . " AND sign_count<=? LIMIT 1"
            );
            $check->execute([$credentialRowId, $count]);
            return $check->fetchColumn() !== false;
        } catch (\Throwable) {
            return false;
        }
    }

    /**
     * Label a passkey as able to sign in, once a passkey sign-in proved it.
     * Best effort: the sign-in stands without the label.
     */
    public static function markDiscoverable(int $credentialRowId): void
    {
        try {
            Db::pdo()->prepare(
                "UPDATE mfa_credentials SET discoverable=1 WHERE id=? AND factor_type='passkey'"
            )->execute([$credentialRowId]);
        } catch (\Throwable $t) {
            error_log('RetroBB: could not flag passkey ' . $credentialRowId
                . ' as discoverable: ' . $t->getMessage());
        }
    }

    /**
     * Remove one credential. The last one to go also drops the recovery
     * codes: they are the other half of the same factor, and an account with
     * no factor must not keep dead codes behind. It also revokes remember-me
     * tokens: a token minted at a passkey sign-in must not resume the member
     * once every factor is gone (audit L-2).
     */
    public static function removeCredential(int $userId, int $credentialId): bool
    {
        $pdo = Db::pdo();
        $pdo->beginTransaction();
        try {
            // Serialise removals for this account: each removal's last-credential
            // check must see the other removal's result.
            $pdo->prepare('SELECT id FROM users WHERE id=? FOR UPDATE')->execute([$userId]);
            $del = $pdo->prepare('DELETE FROM mfa_credentials WHERE id=? AND user_id=?');
            $del->execute([$credentialId, $userId]);
            if ($del->rowCount() !== 1) {
                $pdo->rollBack();
                return false;
            }
            $left = $pdo->prepare('SELECT COUNT(*) FROM mfa_credentials WHERE user_id=?');
            $left->execute([$userId]);
            if ((int) $left->fetchColumn() === 0) {
                $pdo->prepare('DELETE FROM mfa_recovery_codes WHERE user_id=?')->execute([$userId]);
                // In the same transaction: a failure rolls the removal back
                // instead of leaving a remembered browser behind (audit L-2).
                RememberToken::revokeAllStrict($userId);
            }
            $pdo->commit();
        } catch (\Throwable) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            return false;
        }
        return true;
    }

    /**
     * Super-admin MFA reset: drop every credential and recovery code in one
     * transaction with an epoch bump, so the account lands in the unenrolled
     * state and every session minted before the reset is evicted. The caller
     * owns the authorisation and the modlog.
     */
    public static function resetForUser(int $userId): bool
    {
        $pdo = Db::pdo();
        $pdo->beginTransaction();
        try {
            $pdo->prepare('DELETE FROM mfa_credentials WHERE user_id=?')->execute([$userId]);
            $pdo->prepare('DELETE FROM mfa_recovery_codes WHERE user_id=?')->execute([$userId]);
            $pdo->prepare('UPDATE users SET mfa_epoch=mfa_epoch+1 WHERE id=?')->execute([$userId]);
            $pdo->commit();
        } catch (\Throwable) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            return false;
        }
        // A remembered browser must not outlive the reset (audit R-1).
        RememberToken::revokeAll($userId);
        return true;
    }

    /**
     * Replace every unused recovery code in one transaction. Used rows stay
     * behind as audit; nothing they hold can sign in. Returns the new
     * plaintext codes to show once, or [] when the write failed.
     */
    public static function regenerateRecoveryCodes(int $userId): array
    {
        $codes = self::generateRecoveryCodes();
        $pdo = Db::pdo();
        $pdo->beginTransaction();
        try {
            $pdo->prepare('DELETE FROM mfa_recovery_codes WHERE user_id=? AND used_at IS NULL')
                ->execute([$userId]);
            $ins = $pdo->prepare(
                'INSERT INTO mfa_recovery_codes (user_id, code_hash, created_at) VALUES (?,?,?)'
            );
            foreach ($codes as $code) {
                $ins->execute([$userId, self::hashCode($code), date('Y-m-d H:i:s')]);
            }
            $pdo->commit();
            return $codes;
        } catch (\Throwable) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            return [];
        }
    }

    /**
     * Store a confirmed TOTP credential. Returns the plaintext recovery codes
     * to show once (none when the member already has an unused code set).
     */
    public static function activateTotp(int $userId, string $label, string $ciphertext, int $step): array
    {
        $pdo = Db::pdo();
        $codes = [];
        $pdo->beginTransaction();
        try {
            $pdo->prepare(
                'INSERT INTO mfa_credentials (user_id, factor_type, label, secret_ciphertext, last_accepted_step, created_at)'
                . " VALUES (?,'totp',?,?,?,?)"
            )->execute([$userId, $label, $ciphertext, $step, date('Y-m-d H:i:s')]);
            $codes = self::ensureRecoveryCodes($userId);
            $pdo->commit();
        } catch (\Throwable $t) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            throw $t;
        }
        // Remember-me tokens predate the factor: drop them (audit R-1).
        RememberToken::revokeAll($userId);
        return $codes;
    }

    /**
     * Mint a set of recovery codes only when the account has none unused.
     * Codes belong to the account, not the credential: a second authenticator
     * or a first passkey must not mint a second set. Returns the plaintext
     * codes to show once, or [] when a set already exists.
     */
    public static function ensureRecoveryCodes(int $userId): array
    {
        return Db::transact(function () use ($userId): array {
            $pdo = Db::pdo();
            $count = $pdo->prepare(
                'SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=? AND used_at IS NULL'
            );
            $count->execute([$userId]);
            if ((int) $count->fetchColumn() > 0) {
                return [];
            }
            $codes = self::generateRecoveryCodes();
            $ins = $pdo->prepare(
                'INSERT INTO mfa_recovery_codes (user_id, code_hash, created_at) VALUES (?,?,?)'
            );
            foreach ($codes as $code) {
                $ins->execute([$userId, self::hashCode($code), date('Y-m-d H:i:s')]);
            }
            return $codes;
        });
    }

    /** Ten transcribable codes, 80 bits each from random_bytes. */
    public static function generateRecoveryCodes(): array
    {
        $codes = [];
        for ($i = 0; $i < self::RECOVERY_COUNT; $i++) {
            // 10 bytes = 80 bits = 16 Base32 chars, grouped 4-4-4-4.
            $codes[] = strtolower(implode('-', str_split(Totp::base32Encode(random_bytes(10)), 4)));
        }
        return $codes;
    }

    /** Hash of the transcription-insensitive form (case and dashes ignored). */
    public static function hashCode(string $code): string
    {
        return hash('sha256', (string) preg_replace('/[^a-z0-9]/', '', strtolower($code)));
    }
}
