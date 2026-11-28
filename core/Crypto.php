<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Secret-at-rest crypto for MFA (spec #49, ticket #51): AES-256-GCM with a
 * fresh 12-byte nonce and an authenticated, versioned envelope
 * "v1.<nonce>.<tag>.<ciphertext>" (base64url parts).
 *
 * The key lives in config.php (app_key) or the RETROBB_APP_KEY env var, as
 * 64 hex characters = 32 bytes. Absent or malformed keys make encrypt()/
 * decrypt() return null; callers surface that as "MFA is unavailable here".
 * Nothing here throws past its own boundary, so a bad key never breaks the
 * board for users without credentials.
 */
final class Crypto
{
    private const CIPHER = 'aes-256-gcm';
    private const VERSION = 'v1';
    private const NONCE_BYTES = 12;
    private const TAG_BYTES = 16;
    private const AAD = 'retrobb-mfa-v1';

    /** Encrypt a secret, or null when no usable key is configured. */
    public static function encrypt(string $plaintext): ?string
    {
        $key = self::key();
        if ($key === null) {
            return null;
        }
        try {
            $nonce = random_bytes(self::NONCE_BYTES);
        } catch (\Throwable) {
            return null;
        }
        $tag = '';
        $ct = openssl_encrypt($plaintext, self::CIPHER, $key, OPENSSL_RAW_DATA, $nonce, $tag, self::AAD, self::TAG_BYTES);
        if ($ct === false || strlen($tag) !== self::TAG_BYTES) {
            return null;
        }
        return self::VERSION . '.' . self::b64($nonce) . '.' . self::b64($tag) . '.' . self::b64($ct);
    }

    /** Open an envelope produced by encrypt(); null when it is bad, tampered or unreadable. */
    public static function decrypt(string $envelope): ?string
    {
        $key = self::key();
        if ($key === null) {
            return null;
        }
        $parts = explode('.', $envelope);
        if (count($parts) !== 4 || $parts[0] !== self::VERSION) {
            return null;
        }
        $nonce = self::unb64($parts[1]);
        $tag = self::unb64($parts[2]);
        $ct = self::unb64($parts[3]);
        if ($nonce === null || $tag === null || $ct === null
            || strlen($nonce) !== self::NONCE_BYTES || strlen($tag) !== self::TAG_BYTES || $ct === '') {
            return null;
        }
        $plain = openssl_decrypt($ct, self::CIPHER, $key, OPENSSL_RAW_DATA, $nonce, $tag, self::AAD);
        return $plain === false ? null : $plain;
    }

    /** Raw 32-byte key from the environment or config, or null when absent/malformed. */
    public static function key(): ?string
    {
        $raw = getenv('RETROBB_APP_KEY');
        if ($raw === false || trim($raw) === '') {
            $raw = (string) (function_exists('config_value') ? config_value('app_key', '') : '');
        }
        $hex = trim((string) $raw);
        if (!preg_match('/^[0-9a-fA-F]{64}$/', $hex)) {
            return null;
        }
        return (string) hex2bin($hex);
    }

    private static function b64(string $raw): string
    {
        return rtrim(strtr(base64_encode($raw), '+/', '-_'), '=');
    }

    private static function unb64(string $encoded): ?string
    {
        if ($encoded === '' || preg_match('/[^A-Za-z0-9_-]/', $encoded)) {
            return null;
        }
        $padded = str_pad($encoded, strlen($encoded) + (4 - strlen($encoded) % 4) % 4, '=');
        $raw = base64_decode(strtr($padded, '-_', '+/'), true);
        return $raw === false ? null : $raw;
    }
}
