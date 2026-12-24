<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * WebAuthn passkeys: second factor (spec #49, ticket #57) and passkey sign-in
 * (spec #250, ADR 0009).
 *
 * The relying party is the host of the board URL and the origin is its full
 * scheme://host[:port]; both come from the configured `board_url`, never from
 * the request Host (issue #13/H1). Passkeys are offered only when that URL is
 * HTTPS or a localhost address, so the feature fails closed on a plain-HTTP
 * board and TOTP keeps working (user story 35).
 *
 * Registration and assertion are verified server-side: the client data type,
 * the single-use session challenge and the exact origin are checked, then the
 * authenticator data's RP ID hash, user-present and user-verified flags and
 * signature counter, then the signature against the stored public key. Only
 * ES256 (-7) and RS256 (-257) are accepted; attestation statements are not
 * evaluated (any attestation is accepted): the board trusts the credential the
 * member registered, not the authenticator's make, so this holds for second
 * factor and passkey sign-in alike. Stored public keys are base64url DER SubjectPublicKeyInfo.
 *
 * The CBOR and COSE parsing lives in core/Cbor.php; TOTP does not depend on
 * either.
 */
final class WebAuthn
{
    public const TYPE_CREATE = 'webauthn.create';
    public const TYPE_GET = 'webauthn.get';

    /** A challenge may be spent once for this many seconds. */
    private const CHALLENGE_TTL = 300;

    /** Largest client data / attestation / authData worth parsing. */
    private const MAX_CLIENT_DATA = 8192;
    private const MAX_ATTESTATION = 65536;
    private const MAX_AUTH_DATA = 65536;

    /** Whether this board URL can use passkeys at all. */
    public static function available(): bool
    {
        $parts = self::boardParts();
        if ($parts === null) {
            return false;
        }
        if ($parts['scheme'] === 'https') {
            return true;
        }
        return $parts['scheme'] === 'http'
            && in_array($parts['host'], ['localhost', '127.0.0.1', '[::1]'], true);
    }

    /** Relying party ID: the board URL's host, without the port. */
    public static function rpId(): string
    {
        $parts = self::boardParts();
        return $parts['host'] ?? '';
    }

    /** Exact origin expected in clientDataJSON: scheme://host[:port]. */
    public static function origin(): string
    {
        $parts = self::boardParts();
        return $parts['origin'] ?? '';
    }

    /**
     * Mint a fresh 32-byte challenge, remembered in the session with its type
     * and expiry. One slot serves registration, sign-in and step-up because
     * only one of them can be in flight per session.
     */
    public static function newChallenge(string $type): string
    {
        Auth::startSession();
        $challenge = B64::encode(random_bytes(32));
        $_SESSION['webauthn_challenge'] = [
            'value' => $challenge,
            'type' => $type,
            'at' => time(),
        ];
        return $challenge;
    }

    /** Consume the stored challenge (right type, unexpired), or null. */
    public static function takeChallenge(string $type): ?string
    {
        if (!Auth::startSession(false)) {
            return null;
        }
        $challenge = $_SESSION['webauthn_challenge'] ?? null;
        unset($_SESSION['webauthn_challenge']);
        if (!is_array($challenge)
            || ($challenge['type'] ?? '') !== $type
            || !is_string($challenge['value'] ?? null)
            || $challenge['value'] === ''
            || time() - (int) ($challenge['at'] ?? 0) > self::CHALLENGE_TTL) {
            return null;
        }
        return $challenge['value'];
    }

    /** Prefix of the user handle this board issues at registration. */
    private const USER_HANDLE_PREFIX = 'retrobb-user-';

    /** The base64url user handle issued for a member at registration. */
    public static function userHandle(int $userId): string
    {
        return B64::encode(self::USER_HANDLE_PREFIX . $userId);
    }

    /** The member id inside a user handle this board issued, or null. */
    public static function userIdFromHandle(?string $handle): ?int
    {
        $raw = $handle !== null ? B64::decode($handle) : null;
        if ($raw === null || !preg_match('/^' . preg_quote(self::USER_HANDLE_PREFIX, '/')
                . '([1-9][0-9]{0,17})$/', $raw, $m)) {
            return null;
        }
        return (int) $m[1];
    }

    /** Options for navigator.credentials.create(), with a new challenge. */
    public static function registrationOptions(int $userId, string $username, array $excludeCredentialIds): array
    {
        $exclude = [];
        foreach ($excludeCredentialIds as $credentialId) {
            $exclude[] = ['type' => 'public-key', 'id' => (string) $credentialId];
        }
        return ['publicKey' => [
            'challenge' => self::newChallenge(self::TYPE_CREATE),
            'rp' => ['name' => \board_name(), 'id' => self::rpId()],
            'user' => [
                'id' => self::userHandle($userId),
                'name' => $username,
                'displayName' => $username,
            ],
            'pubKeyCredParams' => [
                ['type' => 'public-key', 'alg' => -7],
                ['type' => 'public-key', 'alg' => -257],
            ],
            'timeout' => 60000,
            'attestation' => 'none',
            'authenticatorSelection' => [
                'userVerification' => 'required',
                'residentKey' => 'required',
                'requireResidentKey' => true,
            ],
            // The browser reports whether the key is discoverable (rk). The
            // JS (views/partials/webauthn_js.php) forwards credProps.rk as
            // `discoverable`, and MfaController::addPasskey stores it as the
            // flag passkey sign-in requires: change the three together.
            'extensions' => ['credProps' => true],
            'excludeCredentials' => $exclude,
        ]];
    }

    /** Options for navigator.credentials.get(), with a new challenge. */
    public static function assertionOptions(array $credentialIds): array
    {
        $allow = [];
        foreach ($credentialIds as $credentialId) {
            $allow[] = ['type' => 'public-key', 'id' => (string) $credentialId];
        }
        return ['publicKey' => [
            'challenge' => self::newChallenge(self::TYPE_GET),
            'rpId' => self::rpId(),
            'allowCredentials' => $allow,
            'userVerification' => 'required',
            'timeout' => 60000,
        ]];
    }

    /**
     * Verify an attestation and return the credential to store, or null.
     *
     * @return array{credential_id:string,public_key:string,sign_count:int}|null
     */
    public static function verifyRegistration(string $clientDataJson, string $attestationObject, string $challenge): ?array
    {
        if (!self::clientDataOk($clientDataJson, self::TYPE_CREATE, $challenge)
            || $attestationObject === '' || strlen($attestationObject) > self::MAX_ATTESTATION) {
            return null;
        }
        try {
            $attestation = Cbor::decode($attestationObject);
        } catch (\Throwable) {
            return null;
        }
        if (!is_array($attestation) || !is_string($attestation['authData'] ?? null)) {
            return null;
        }
        $authData = $attestation['authData'];
        if (!self::authDataHeaderOk($authData, true)) {
            return null;
        }
        // 37-byte header + AAGUID (16) + credential id length (2)
        if (strlen($authData) < 55) {
            return null;
        }
        $flags = ord($authData[32]);
        $signCount = self::uint32($authData, 33);
        $offset = 53; // 32 rpIdHash + 1 flags + 4 counter + 16 aaguid
        $idLength = self::uint16($authData, $offset);
        $offset += 2;
        // A WebAuthn credential id is at least 16 bytes. The stored column is
        // VARCHAR(255) of base64url, so longer ids are refused (shortcut:
        // ~191 raw bytes covers every current platform authenticator).
        if ($idLength < 16 || $idLength > 191 || $idLength > strlen($authData) - $offset) {
            return null;
        }
        $credentialId = substr($authData, $offset, $idLength);
        $offset += $idLength;
        $credentialIdB64 = B64::encode($credentialId);
        if (strlen($credentialIdB64) > 255) {
            return null;
        }
        try {
            $coseOffset = $offset;
            $cose = Cbor::decodeFirst($authData, $coseOffset);
            // With the ED flag set, extension CBOR may follow the key.
            if (($flags & 0x80) === 0 && $coseOffset !== strlen($authData)) {
                return null;
            }
        } catch (\Throwable) {
            return null;
        }
        $spki = self::spkiFromCose($cose);
        if ($spki === null) {
            return null;
        }
        return [
            'credential_id' => $credentialIdB64,
            'public_key' => B64::encode($spki),
            'sign_count' => $signCount,
        ];
    }

    /**
     * Verify an assertion. Returns the new signature counter to store, or
     * null when anything (including a counter that went backwards) is wrong.
     *
     * @param string $publicKeyB64 stored base64url DER SubjectPublicKeyInfo
     */
    public static function verifyAssertion(
        string $clientDataJson,
        string $authData,
        string $signature,
        string $publicKeyB64,
        int $storedCount,
        string $challenge
    ): ?int {
        if (!self::clientDataOk($clientDataJson, self::TYPE_GET, $challenge)
            || $authData === '' || strlen($authData) > self::MAX_AUTH_DATA
            || $signature === '' || !self::authDataHeaderOk($authData, false)) {
            return null;
        }
        $der = B64::decode($publicKeyB64);
        if ($der === null || $der === '') {
            return null;
        }
        $key = @openssl_pkey_get_public(self::pem($der));
        if ($key === false) {
            return null;
        }
        $signed = $authData . hash('sha256', $clientDataJson, true);
        if (@openssl_verify($signed, $signature, $key, OPENSSL_ALGO_SHA256) !== 1) {
            return null;
        }
        $signCount = self::uint32($authData, 33);
        // A counter may stay at 0 for authenticators that do not count, but
        // it must never move backwards (potential clone).
        if ($signCount < $storedCount) {
            return null;
        }
        return $signCount;
    }

    // --- internals -------------------------------------------------------

    /** @return array{scheme:string,host:string,origin:string}|null */
    private static function boardParts(): ?array
    {
        static $parts = false;
        if ($parts !== false) {
            return $parts;
        }
        $raw = trim((string) \setting('board_url', ''));
        if ($raw === '' || preg_match('#^https?://#i', $raw) !== 1) {
            return $parts = null;
        }
        $parsed = parse_url($raw);
        if (!is_array($parsed) || empty($parsed['scheme']) || empty($parsed['host'])) {
            return $parts = null;
        }
        $scheme = strtolower((string) $parsed['scheme']);
        if ($scheme !== 'http' && $scheme !== 'https') {
            return $parts = null;
        }
        $host = strtolower((string) $parsed['host']);
        $origin = $scheme . '://' . $host;
        if (isset($parsed['port'])) {
            $origin .= ':' . (int) $parsed['port'];
        }
        return $parts = ['scheme' => $scheme, 'host' => $host, 'origin' => $origin];
    }

    private static function clientDataOk(string $json, string $type, string $challenge): bool
    {
        if ($json === '' || strlen($json) > self::MAX_CLIENT_DATA || $challenge === '') {
            return false;
        }
        $data = json_decode($json, true);
        if (!is_array($data) || ($data['type'] ?? null) !== $type) {
            return false;
        }
        $sent = $data['challenge'] ?? null;
        if (!is_string($sent) || !hash_equals($challenge, $sent)) {
            return false;
        }
        $origin = $data['origin'] ?? null;
        return is_string($origin) && $origin === self::origin();
    }

    /** RP ID hash + UP + UV, plus AT for registration. */
    private static function authDataHeaderOk(string $authData, bool $requireAttested): bool
    {
        if (strlen($authData) < 37) {
            return false;
        }
        $expected = hash('sha256', self::rpId(), true);
        if (!hash_equals($expected, substr($authData, 0, 32))) {
            return false;
        }
        $flags = ord($authData[32]);
        if (($flags & 0x01) !== 0x01 || ($flags & 0x04) !== 0x04) {
            return false;
        }
        return !$requireAttested || ($flags & 0x40) === 0x40;
    }

    /**
     * COSE_Key -> DER SubjectPublicKeyInfo, or null for anything but ES256 and
     * RS256.
     */
    private static function spkiFromCose(mixed $cose): ?string
    {
        if (!is_array($cose)) {
            return null;
        }
        $kty = $cose[1] ?? null; // 1: kty
        $alg = $cose[3] ?? null; // 3: alg
        if (!is_int($kty) || !is_int($alg)) {
            return null;
        }
        if ($kty === 2 && $alg === -7) { // EC2 / ES256
            $crv = $cose[-1] ?? null;
            $x = $cose[-2] ?? null;
            $y = $cose[-3] ?? null;
            if ($crv !== 1 || !is_string($x) || !is_string($y)
                || strlen($x) !== 32 || strlen($y) !== 32) {
                return null;
            }
            // AlgorithmIdentifier(ecPublicKey, prime256v1) + BIT STRING(04||x||y)
            return hex2bin('3059301306072a8648ce3d020106082a8648ce3d03010703420004') . $x . $y;
        }
        if ($kty === 3 && $alg === -257) { // RSA / RS256
            $n = $cose[-1] ?? null;
            $e = $cose[-2] ?? null;
            if (!is_string($n) || !is_string($e) || $n === '' || $e === '') {
                return null;
            }
            $rsa = self::derSequence(self::derInteger($n) . self::derInteger($e));
            $algId = hex2bin('300d06092a864886f70d0101010500');
            return self::derSequence($algId . self::derBitString($rsa));
        }
        return null;
    }

    private static function derLength(int $length): string
    {
        if ($length < 0x80) {
            return chr($length);
        }
        $bytes = ltrim(pack('N', $length), "\x00");
        return chr(0x80 | strlen($bytes)) . $bytes;
    }

    private static function derSequence(string $content): string
    {
        return "\x30" . self::derLength(strlen($content)) . $content;
    }

    /** Positive DER INTEGER from an unsigned big-endian magnitude. */
    private static function derInteger(string $magnitude): string
    {
        $magnitude = ltrim($magnitude, "\x00");
        if ($magnitude === '') {
            $magnitude = "\x00";
        }
        if ((ord($magnitude[0]) & 0x80) !== 0) {
            $magnitude = "\x00" . $magnitude;
        }
        return "\x02" . self::derLength(strlen($magnitude)) . $magnitude;
    }

    private static function derBitString(string $content): string
    {
        // Leading 0x00 = zero unused bits.
        return "\x03" . self::derLength(strlen($content) + 1) . "\x00" . $content;
    }

    private static function pem(string $der): string
    {
        return "-----BEGIN PUBLIC KEY-----\n"
            . chunk_split(base64_encode($der), 64, "\n")
            . "-----END PUBLIC KEY-----\n";
    }

    private static function uint16(string $data, int $offset): int
    {
        return (ord($data[$offset]) << 8) | ord($data[$offset + 1]);
    }

    private static function uint32(string $data, int $offset): int
    {
        $value = unpack('N', substr($data, $offset, 4));
        return (int) ($value[1] ?? 0);
    }
}
