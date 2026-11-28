<?php
declare(strict_types=1);

namespace RetroBB\Models;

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
