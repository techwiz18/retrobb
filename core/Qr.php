<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Minimal QR encoder (ticket #79): byte mode, error-correction level M,
 * automatic version 1-10, 4-module quiet zone, inline SVG.
 *
 * Pure PHP, like Totp: no GD, no JavaScript, no Composer — and no image
 * endpoint, so the TOTP provisioning URI it encodes never appears in a URL
 * or an access log. The enrollment page is its only caller; the 32-char
 * TOTP secret keeps every realistic board name and username inside v6-v10,
 * and longer text returns null so the page falls back to manual entry.
 *
 * Follows ISO/IEC 18004 with the standard tables: level-M block structure,
 * alignment centres, BCH-protected format (0x537, masked 0x5412) and version
 * (0x1F25) information, Reed-Solomon over GF(256) (x^8+x^4+x^3+x^2+1),
 * codeword interleaving, the two-module zig-zag, and mask choice by the four
 * penalty rules. Modules the data does not reach (v2-v6 remainder bits) take
 * the mask of a light module, as the reference encoders do.
 */
final class Qr
{
    /** Level-M symbol capacity stops here (213 bytes); beyond is null. */
    private const MAX_VERSION = 10;

    /** Level-M block structure per version: groups of
     *  [blocks, data codewords, EC codewords] (ISO 18004 Appendix A). */
    private const BLOCKS = [
        1 => [[1, 16, 10]],
        2 => [[1, 28, 16]],
        3 => [[1, 44, 26]],
        4 => [[2, 32, 18]],
        5 => [[2, 43, 24]],
        6 => [[4, 27, 16]],
        7 => [[4, 31, 18]],
        8 => [[2, 38, 22], [2, 39, 22]],
        9 => [[3, 36, 22], [2, 37, 22]],
        10 => [[4, 43, 26], [1, 44, 26]],
    ];

    /** Alignment-pattern centre coordinates per version (ISO 18004 Annex E);
     *  combos overlapping a finder are skipped when the symbol is drawn. */
    private const ALIGN = [
        2 => [6, 18],
        3 => [6, 22],
        4 => [6, 26],
        5 => [6, 30],
        6 => [6, 34],
        7 => [6, 22, 38],
        8 => [6, 24, 42],
        9 => [6, 26, 46],
        10 => [6, 28, 50],
    ];

    /** Inline SVG for $text, or null when it does not fit. */
    public static function svg(string $text): ?string
    {
        $version = self::versionFor(strlen($text));
        if ($version === null) {
            return null;
        }
        $size = 17 + 4 * $version;
        $codewords = self::interleave(self::codewords($text, $version), $version);
        $best = null;
        $bestScore = PHP_INT_MAX;
        for ($mask = 0; $mask < 8; $mask++) {
            $matrix = self::symbol($codewords, $version, $mask);
            $score = self::penalty($matrix, $size);
            if ($score < $bestScore) {
                $bestScore = $score;
                $best = $matrix;
            }
        }
        return self::toSvg($best, $size);
    }

    // --- bitstream ---------------------------------------------------------

    /** Smallest version whose level-M capacity fits the payload. */
    private static function versionFor(int $len): ?int
    {
        for ($v = 1; $v <= self::MAX_VERSION; $v++) {
            $lenBits = $v < 10 ? 8 : 16; // byte-mode count bits
            if (4 + $lenBits + 8 * $len <= self::dataCodewords($v) * 8) {
                return $v;
            }
        }
        return null;
    }

    private static function dataCodewords(int $version): int
    {
        $total = 0;
        foreach (self::BLOCKS[$version] as [$blocks, $data, $ec]) {
            $total += $blocks * $data;
        }
        return $total;
    }

    /** Mode, length, data, terminator, 0xEC/0x11 padding: the data codewords. */
    private static function codewords(string $text, int $version): array
    {
        $capacity = self::dataCodewords($version) * 8;
        $lenBits = $version < 10 ? 8 : 16;
        $bits = '0100' . str_pad(decbin(strlen($text)), $lenBits, '0', STR_PAD_LEFT);
        foreach (unpack('C*', $text) as $byte) {
            $bits .= str_pad(decbin($byte), 8, '0', STR_PAD_LEFT);
        }
        $bits = str_pad($bits, min(strlen($bits) + 4, $capacity), '0'); // terminator
        $bits = str_pad($bits, intdiv(strlen($bits) + 7, 8) * 8, '0'); // byte align
        $fill = intdiv($capacity - strlen($bits), 8);
        for ($i = 0; $i < $fill; $i++) {
            $bits .= $i % 2 === 0 ? '11101100' : '00010001'; // 0xEC, 0x11
        }
        $out = [];
        foreach (str_split($bits, 8) as $byte) {
            $out[] = bindec($byte);
        }
        return $out;
    }

    // --- error correction ---------------------------------------------------

    /** Split the data codewords into blocks, append Reed-Solomon parity and
     *  interleave data then parity across the blocks (ISO 18004 8.6). */
    private static function interleave(array $data, int $version): array
    {
        $blocks = [];
        $offset = 0;
        foreach (self::BLOCKS[$version] as [$count, $dataCw, $ecCw]) {
            for ($b = 0; $b < $count; $b++) {
                $chunk = array_slice($data, $offset, $dataCw);
                $offset += $dataCw;
                $blocks[] = [$chunk, self::reedSolomon($chunk, $ecCw)];
            }
        }
        $out = [];
        foreach ([0, 1] as $which) { // 0 = data, 1 = parity
            $max = 0;
            foreach ($blocks as $block) {
                $max = max($max, count($block[$which]));
            }
            for ($i = 0; $i < $max; $i++) {
                foreach ($blocks as $block) {
                    if (isset($block[$which][$i])) {
                        $out[] = $block[$which][$i];
                    }
                }
            }
        }
        return $out;
    }

    /** GF(256) parity for one block: remainder of data·x^ec mod the generator. */
    private static function reedSolomon(array $data, int $ecCount): array
    {
        // Generator (x + α^0)…(x + α^{ec-1}), highest degree first.
        $gen = [1];
        for ($i = 0; $i < $ecCount; $i++) {
            $next = array_fill(0, count($gen) + 1, 0);
            for ($j = 0; $j < count($gen); $j++) {
                $next[$j] ^= $gen[$j]; // × x
                $next[$j + 1] ^= self::gmul($gen[$j], self::gexp($i)); // × α^i
            }
            $gen = $next;
        }
        $poly = [...$data, ...array_fill(0, $ecCount, 0)];
        while (count($poly) >= count($gen)) { // long division by the monic gen
            $lead = $poly[0];
            if ($lead !== 0) {
                for ($i = 0; $i < count($gen); $i++) {
                    $poly[$i] ^= self::gmul($gen[$i], $lead);
                }
            }
            array_shift($poly);
        }
        return array_pad($poly, -$ecCount, 0); // highest degree first
    }

    /** @var int[]|null GF(256) log table, built once */
    private static ?array $log = null;

    /** @var int[] GF(256) antilog table */
    private static array $exp = [];

    private static function tables(): void
    {
        if (self::$log !== null) {
            return;
        }
        self::$exp = [];
        $x = 1;
        for ($i = 0; $i < 255; $i++) {
            self::$exp[$i] = $x;
            self::$log[$x] = $i;
            $x <<= 1;
            if ($x & 0x100) {
                $x ^= 0x11D; // x^8 = x^4 + x^3 + x^2 + 1
            }
        }
    }

    private static function gmul(int $a, int $b): int
    {
        self::tables();
        if ($a === 0 || $b === 0) {
            return 0;
        }
        return self::$exp[(self::$log[$a] + self::$log[$b]) % 255];
    }

    private static function gexp(int $n): int
    {
        self::tables();
        return self::$exp[$n % 255];
    }

    // --- symbol ----------------------------------------------------------

    /** The full module matrix for one mask: function patterns, format and
     *  version information, then the masked data zig-zag. */
    private static function symbol(array $codewords, int $version, int $mask): array
    {
        $size = 17 + 4 * $version;
        $m = [];
        for ($r = 0; $r < $size; $r++) {
            $m[] = array_fill(0, $size, null);
        }
        foreach ([[0, 0], [0, $size - 7], [$size - 7, 0]] as [$row, $col]) {
            self::finder($m, $size, $row, $col);
        }
        foreach (self::ALIGN[$version] ?? [] as $row) {
            foreach (self::ALIGN[$version] ?? [] as $col) {
                if ($m[$row][$col] !== null) {
                    continue; // overlaps a finder pattern
                }
                for ($r = -2; $r <= 2; $r++) {
                    for ($c = -2; $c <= 2; $c++) {
                        $m[$row + $r][$col + $c] = $r === 0 && $c === 0
                            || abs($r) === 2 || abs($c) === 2;
                    }
                }
            }
        }
        for ($i = 8; $i < $size - 8; $i++) { // timing, skipping set modules
            if ($m[$i][6] === null) {
                $m[$i][6] = $i % 2 === 0;
            }
            if ($m[6][$i] === null) {
                $m[6][$i] = $i % 2 === 0;
            }
        }
        self::format($m, $size, $mask);
        if ($version >= 7) {
            self::versionInfo($m, $version, $size);
        }
        // Two-module zig-zag from the bottom right; unset modules the data
        // does not reach take the mask of a light module.
        $inc = -1;
        $row = $size - 1;
        $bit = 7;
        $index = 0;
        $count = count($codewords);
        $col = $size - 1;
        while ($col > 0) {
            $pair = $col <= 6 ? $col - 1 : $col; // skip the timing column
            while (true) {
                foreach ([$pair, $pair - 1] as $c) {
                    if ($m[$row][$c] !== null) {
                        continue;
                    }
                    $dark = $index < $count
                        && (($codewords[$index] >> $bit) & 1) === 1;
                    if (self::masked($mask, $row, $c)) {
                        $dark = !$dark;
                    }
                    $m[$row][$c] = $dark;
                    if ($bit === 0) {
                        $bit = 7;
                        $index++;
                    } else {
                        $bit--;
                    }
                }
                $row += $inc;
                if ($row < 0 || $row >= $size) {
                    $row -= $inc;
                    $inc = -$inc;
                    break;
                }
            }
            $col -= 2;
        }
        return $m;
    }

    /** One finder pattern with its separator ring, clipped to the symbol. */
    private static function finder(array &$m, int $size, int $row, int $col): void
    {
        for ($r = -1; $r <= 7; $r++) {
            if ($row + $r < 0 || $size <= $row + $r) {
                continue;
            }
            for ($c = -1; $c <= 7; $c++) {
                if ($col + $c < 0 || $size <= $col + $c) {
                    continue;
                }
                $m[$row + $r][$col + $c] = ($r >= 0 && $r <= 6 && ($c === 0 || $c === 6))
                    || ($c >= 0 && $c <= 6 && ($r === 0 || $r === 6))
                    || ($r >= 2 && $r <= 4 && $c >= 2 && $c <= 4);
            }
        }
    }

    /** Format information twice, plus the always-dark module. */
    private static function format(array &$m, int $size, int $mask): void
    {
        $data = $mask; // level-M format bits are 00
        $rem = $data << 10;
        while (self::bitLen($rem) >= self::bitLen(0x537)) {
            $rem ^= 0x537 << (self::bitLen($rem) - self::bitLen(0x537));
        }
        $bits = (($data << 10) | $rem) ^ 0x5412;
        for ($i = 0; $i < 15; $i++) {
            $dark = (($bits >> $i) & 1) === 1;
            if ($i < 6) {
                $m[$i][8] = $dark;
            } elseif ($i < 8) {
                $m[$i + 1][8] = $dark;
            } else {
                $m[$size - 15 + $i][8] = $dark;
            }
            if ($i < 8) {
                $m[8][$size - $i - 1] = $dark;
            } elseif ($i === 8) {
                $m[8][7] = $dark;
            } else {
                $m[8][14 - $i] = $dark;
            }
        }
        $m[$size - 8][8] = true;
    }

    private static function versionInfo(array &$m, int $version, int $size): void
    {
        $rem = $version << 12;
        while (self::bitLen($rem) >= self::bitLen(0x1F25)) {
            $rem ^= 0x1F25 << (self::bitLen($rem) - self::bitLen(0x1F25));
        }
        $bits = ($version << 12) | $rem;
        for ($i = 0; $i < 18; $i++) {
            $dark = (($bits >> $i) & 1) === 1;
            $m[intdiv($i, 3)][$i % 3 + $size - 11] = $dark;
            $m[$i % 3 + $size - 11][intdiv($i, 3)] = $dark;
        }
    }

    private static function bitLen(int $n): int
    {
        return strlen(decbin($n));
    }

    /** Mask condition for (row, col) (ISO 18004 Table 7). */
    private static function masked(int $mask, int $i, int $j): bool
    {
        switch ($mask) {
            case 0: return ($i + $j) % 2 === 0;
            case 1: return $i % 2 === 0;
            case 2: return $j % 3 === 0;
            case 3: return ($i + $j) % 3 === 0;
            case 4: return (intdiv($i, 2) + intdiv($j, 3)) % 2 === 0;
            case 5: return ($i * $j) % 2 + ($i * $j) % 3 === 0;
            case 6: return (($i * $j) % 2 + ($i * $j) % 3) % 2 === 0;
            default: return (($i * $j) % 3 + ($i + $j) % 2) % 2 === 0;
        }
    }

    // --- mask selection ----------------------------------------------------

    /** The four penalty rules of ISO 18004 8.8.2. */
    private static function penalty(array $m, int $size): int
    {
        $score = 0;
        for ($i = 0; $i < $size; $i++) {
            $score += self::runPenalty($m[$i]);
            $score += self::runPenalty(array_column($m, $i));
        }
        for ($r = 0; $r < $size - 1; $r++) {
            for ($c = 0; $c < $size - 1; $c++) {
                $v = $m[$r][$c];
                if ($v === $m[$r][$c + 1] && $v === $m[$r + 1][$c]
                    && $v === $m[$r + 1][$c + 1]) {
                    $score += 3;
                }
            }
        }
        $patterns = [[1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0],
                     [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]];
        for ($i = 0; $i < $size; $i++) {
            $lines = [$m[$i], array_column($m, $i)];
            foreach ($lines as $line) {
                for ($j = 0; $j <= $size - 11; $j++) {
                    foreach ($patterns as $pattern) {
                        $match = true;
                        for ($k = 0; $k < 11; $k++) {
                            if ((int) $line[$j + $k] !== $pattern[$k]) {
                                $match = false;
                                break;
                            }
                        }
                        if ($match) {
                            $score += 40;
                        }
                    }
                }
            }
        }
        $dark = 0;
        foreach ($m as $row) {
            foreach ($row as $v) {
                $dark += $v ? 1 : 0;
            }
        }
        $total = $size * $size;
        return $score + intdiv(abs($dark * 100 - 50 * $total), 5 * $total) * 10;
    }

    private static function runPenalty(array $line): int
    {
        $penalty = 0;
        $run = 1;
        for ($i = 1; $i <= count($line); $i++) {
            if ($i < count($line) && $line[$i] === $line[$i - 1]) {
                $run++;
                continue;
            }
            if ($run >= 5) {
                $penalty += $run - 2;
            }
            $run = 1;
        }
        return $penalty;
    }

    // --- output -----------------------------------------------------------

    /** Inline SVG: 240 px cap, 4-module quiet zone, one path of run-length
     *  rectangles, role=img with a label for screen readers. */
    private static function toSvg(array $m, int $size): string
    {
        $dim = $size + 8;
        $d = '';
        for ($row = 0; $row < $size; $row++) {
            $col = 0;
            while ($col < $size) {
                if (!$m[$row][$col]) {
                    $col++;
                    continue;
                }
                $run = 1;
                while ($col + $run < $size && $m[$row][$col + $run]) {
                    $run++;
                }
                // Closed 1-unit-tall rectangle: a bare run would fill no area.
                $d .= 'M' . ($col + 4) . ' ' . ($row + 4) . 'h' . $run
                    . 'v1h-' . $run . 'z';
                $col += $run;
            }
        }
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' . $dim . ' ' . $dim
            . '" width="240" height="240" style="max-width:100%;height:auto"'
            . ' role="img" aria-label="Scan this code with your authenticator app">'
            . '<title>Add this account to your authenticator app</title>'
            . '<rect width="' . $dim . '" height="' . $dim . '" fill="#fff"/>'
            . '<path fill="#000" shape-rendering="crispEdges" d="' . $d . '"/></svg>';
    }
}
