<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Strict unpadded base64url (RFC 4648 §5), shared by the MFA secret envelope
 * and the WebAuthn payloads: encode() emits no padding, decode() refuses an
 * empty string, foreign characters, or bytes PHP cannot decode.
 */
final class B64
{
    public static function encode(string $raw): string
    {
        return rtrim(strtr(base64_encode($raw), '+/', '-_'), '=');
    }

    public static function decode(string $encoded): ?string
    {
        if ($encoded === '' || preg_match('/[^A-Za-z0-9_-]/', $encoded)) {
            return null;
        }
        $padded = str_pad($encoded, strlen($encoded) + (4 - strlen($encoded) % 4) % 4, '=');
        $raw = base64_decode(strtr($padded, '-_', '+/'), true);
        return $raw === false ? null : $raw;
    }
}
