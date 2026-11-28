<?php
declare(strict_types=1);

namespace RetroBB\Models;

use RetroBB\Core\Crypto;
use RetroBB\Core\Db;
use RetroBB\Core\Totp;

/**
 * MFA credential and recovery-code storage (spec #49, ticket #52).
 *
 * A TOTP secret reaches this class only as a Crypto envelope; recovery codes
 * only as SHA-256 hashes. The plaintext code exists just long enough to be
 * shown to the member once.
 */
final class Mfa
{
    public const RECOVERY_COUNT = 10;

    /** Failed factor proofs allowed per IP+account before a 15-minute pause. */
    public const MAX_SIGNIN_FAILURES = 5;

    /** Whether a password sign-in must go through the factor gate. */
    public static function hasTotp(int $userId): bool
    {
        try {
            $st = Db::pdo()->prepare(
                "SELECT 1 FROM mfa_credentials WHERE user_id=? AND factor_type='totp' LIMIT 1"
            );
            $st->execute([$userId]);
            return $st->fetchColumn() !== false;
        } catch (\Throwable) {
            return false; // Pre-migration board: password-only sign-in.
        }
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
        } catch (\Throwable) {
            return false;
        }
    }

    /** Credentials shown on the security page: label, created, last used. */
    public static function credentials(int $userId): array
    {
        try {
            $st = Db::pdo()->prepare(
                'SELECT id, label, created_at, last_used_at FROM mfa_credentials WHERE user_id=? ORDER BY id'
            );
            $st->execute([$userId]);
            return $st->fetchAll();
        } catch (\Throwable) {
            return []; // Pre-migration board: nothing enrolled yet.
        }
    }

    /**
     * Store a confirmed TOTP credential. Returns the plaintext recovery codes
     * to show once, or [] when the member already has a code set.
     *
     * Codes belong to the account, not the credential: a second authenticator
     * app must not mint a second set. Regeneration is ticket #5.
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
            $count = $pdo->prepare('SELECT COUNT(*) FROM mfa_recovery_codes WHERE user_id=?');
            $count->execute([$userId]);
            if ((int) $count->fetchColumn() === 0) {
                $codes = self::generateRecoveryCodes();
                $ins = $pdo->prepare('INSERT INTO mfa_recovery_codes (user_id, code_hash, created_at) VALUES (?,?,?)');
                foreach ($codes as $code) {
                    $ins->execute([$userId, self::hashCode($code), date('Y-m-d H:i:s')]);
                }
            }
            $pdo->commit();
        } catch (\Throwable $t) {
            if ($pdo->inTransaction()) {
                $pdo->rollBack();
            }
            throw $t;
        }
        return $codes;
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
