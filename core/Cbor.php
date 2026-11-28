<?php
declare(strict_types=1);

namespace RetroBB\Core;

use InvalidArgumentException;

/**
 * Minimal, strict CBOR decoder for the WebAuthn shapes (spec #49, ticket
 * #57). The project takes no Composer dependencies, so this lives here.
 *
 * Supported: definite-length unsigned/negative integers, byte strings, UTF-8
 * text strings, arrays, maps (int or text keys), tags (ignored) and the simple
 * values false/true/null/undefined. Refused: indefinite lengths, floats,
 * reserved additional-info values, truncated input, trailing bytes, duplicate
 * map keys, non-scalar map keys and nesting beyond MAX_DEPTH. Attestation
 * statements are never evaluated, so this only has to understand the shapes a
 * WebAuthn attestation and a COSE key actually use.
 */
final class Cbor
{
    private const MAX_DEPTH = 16;

    /** Decode exactly one item; anything left over is an error. */
    public static function decode(string $data): mixed
    {
        $offset = 0;
        $value = self::item($data, $offset, 0);
        if ($offset !== strlen($data)) {
            throw new InvalidArgumentException('CBOR: trailing bytes');
        }
        return $value;
    }

    /**
     * Decode the first item starting at $offset and leave $offset just past
     * it. Used where a payload may be followed by extensions (the ED flag).
     */
    public static function decodeFirst(string $data, int &$offset = 0): mixed
    {
        return self::item($data, $offset, 0);
    }

    private static function item(string $data, int &$offset, int $depth): mixed
    {
        if ($depth > self::MAX_DEPTH) {
            throw new InvalidArgumentException('CBOR: nesting too deep');
        }
        if ($offset < 0 || $offset >= strlen($data)) {
            throw new InvalidArgumentException('CBOR: truncated input');
        }
        $initial = ord($data[$offset]);
        $offset++;
        $major = $initial >> 5;
        $info = $initial & 0x1F;

        if ($major === 7) {
            return self::simple($data, $offset, $info);
        }
        $argument = self::argument($data, $offset, $info);

        switch ($major) {
            case 0: // unsigned integer
                return $argument;
            case 1: // negative integer: -1 - n
                return -1 - $argument;
            case 2: // byte string
                return self::bytes($data, $offset, $argument);
            case 3: // UTF-8 text string
                $text = self::bytes($data, $offset, $argument);
                if ($text !== '' && preg_match('//u', $text) !== 1) {
                    throw new InvalidArgumentException('CBOR: invalid UTF-8');
                }
                return $text;
            case 4: // array
                if ($argument > strlen($data) - $offset) {
                    throw new InvalidArgumentException('CBOR: array length exceeds input');
                }
                $items = [];
                for ($i = 0; $i < $argument; $i++) {
                    $items[] = self::item($data, $offset, $depth + 1);
                }
                return $items;
            case 5: // map
                if ($argument > intdiv(strlen($data) - $offset, 2) + 1) {
                    throw new InvalidArgumentException('CBOR: map length exceeds input');
                }
                $map = [];
                for ($i = 0; $i < $argument; $i++) {
                    $key = self::item($data, $offset, $depth + 1);
                    if (!is_int($key) && !is_string($key)) {
                        throw new InvalidArgumentException('CBOR: unsupported map key');
                    }
                    if (array_key_exists($key, $map)) {
                        throw new InvalidArgumentException('CBOR: duplicate map key');
                    }
                    $map[$key] = self::item($data, $offset, $depth + 1);
                }
                return $map;
            case 6: // tag: the value that matters is the tagged item
                return self::item($data, $offset, $depth + 1);
        }
        throw new InvalidArgumentException('CBOR: unsupported major type');
    }

    /** Length/argument for additional-info 0..27. 28-31 are refused. */
    private static function argument(string $data, int &$offset, int $info): int
    {
        if ($info <= 23) {
            return $info;
        }
        $width = match ($info) {
            24 => 1,
            25 => 2,
            26 => 4,
            27 => 8,
            default => 0,
        };
        if ($width === 0) {
            // 28-30 reserved, 31 indefinite (unsupported by design).
            throw new InvalidArgumentException('CBOR: unsupported length encoding');
        }
        if ($width > strlen($data) - $offset) {
            throw new InvalidArgumentException('CBOR: truncated argument');
        }
        $chunk = substr($data, $offset, $width);
        $offset += $width;
        $value = match ($width) {
            1 => ord($chunk),
            2 => unpack('n', $chunk)[1],
            4 => unpack('N', $chunk)[1],
            8 => unpack('J', $chunk)[1],
        };
        if (!is_int($value) || $value < 0) {
            throw new InvalidArgumentException('CBOR: argument out of range');
        }
        return $value;
    }

    private static function bytes(string $data, int &$offset, int $length): string
    {
        if ($length < 0 || $length > strlen($data) - $offset) {
            throw new InvalidArgumentException('CBOR: truncated string');
        }
        $out = substr($data, $offset, $length);
        $offset += $length;
        return $out;
    }

    /** Major type 7: simple values, booleans and null. Floats are not needed. */
    private static function simple(string $data, int &$offset, int $info): mixed
    {
        if ($info === 20) {
            return false;
        }
        if ($info === 21) {
            return true;
        }
        if ($info === 22 || $info === 23) {
            return null; // null and undefined are both "absent" to callers
        }
        if ($info < 20) {
            return $info; // simple value 0..19
        }
        if ($info === 24) {
            if ($offset >= strlen($data)) {
                throw new InvalidArgumentException('CBOR: truncated simple value');
            }
            return ord($data[$offset++]);
        }
        // 25/26/27 are floats; 28-30 reserved; 31 is "break".
        throw new InvalidArgumentException('CBOR: unsupported simple value');
    }
}
