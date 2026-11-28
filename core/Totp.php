<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * RFC 6238 TOTP (spec #49): 6 digits, 30-second steps, SHA-1, one step of
 * clock skew either way. Pure PHP: Base32 is hand-written because the image
 * has no extensions for it and the project takes no Composer dependencies.
 *
 * verify() returns the accepted time step so the caller can refuse a replay
 * inside the same window; null means the code did not match.
 */
final class Totp
{
    private const ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
    public const PERIOD = 30;
    public const DIGITS = 6;

    /** New Base32 secret: 20 random bytes = 160 bits, 32 characters. */
    public static function generateSecret(): string
    {
        return self::base32Encode(random_bytes(20));
    }

    /** The step whose code is valid right now. */
    public static function stepAt(?int $now = null): int
    {
        return intdiv($now ?? time(), self::PERIOD);
    }

    /** Accepted time step, or null for a wrong/malformed code or secret. */
    public static function verify(string $secret, string $code, ?int $now = null): ?int
    {
        $code = preg_replace('/\D+/', '', $code) ?? '';
        if (strlen($code) !== self::DIGITS) {
            return null;
        }
        $key = self::base32Decode($secret);
        if ($key === null || $key === '') {
            return null;
        }
        $step = self::stepAt($now);
        foreach ([-1, 0, 1] as $offset) {
            if (hash_equals(self::hotp($key, $step + $offset), $code)) {
                return $step + $offset;
            }
        }
        return null;
    }

    public static function base32Encode(string $raw): string
    {
        $bits = '';
        foreach (str_split($raw) as $byte) {
            $bits .= str_pad(decbin(ord($byte)), 8, '0', STR_PAD_LEFT);
        }
        $out = '';
        foreach (str_split($bits, 5) as $chunk) {
            $out .= self::ALPHABET[bindec(str_pad($chunk, 5, '0'))];
        }
        return $out;
    }

    private static function base32Decode(string $encoded): ?string
    {
        $clean = strtoupper((string) preg_replace('/[\s=]+/', '', $encoded));
        if ($clean === '' || preg_match('/[^A-Z2-7]/', $clean) === 1) {
            return null;
        }
        $bits = '';
        foreach (str_split($clean) as $char) {
            $bits .= str_pad(decbin((int) strpos(self::ALPHABET, $char)), 5, '0', STR_PAD_LEFT);
        }
        $out = '';
        foreach (str_split($bits, 8) as $byte) {
            if (strlen($byte) === 8) {
                $out .= chr((int) bindec($byte));
            }
        }
        return $out;
    }

    /** RFC 4226 dynamic truncation over an HMAC-SHA1 counter. */
    private static function hotp(string $key, int $counter): string
    {
        $digest = hash_hmac('sha1', pack('J', $counter), $key, true);
        $offset = ord($digest[19]) & 0x0F;
        $value = ((ord($digest[$offset]) & 0x7F) << 24)
            | (ord($digest[$offset + 1]) << 16)
            | (ord($digest[$offset + 2]) << 8)
            | ord($digest[$offset + 3]);
        return str_pad((string) ($value % (10 ** self::DIGITS)), self::DIGITS, '0', STR_PAD_LEFT);
    }
}
