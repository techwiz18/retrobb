<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * The shipped skins' palette tokens and the one validated override document
 * (issue #15). Token names mirror the 35 custom properties that drive the
 * shipped skins in public/assets/style-retro.css (22 original, 13 added in
 * spec #125: masthead, accent, code and notice states); nothing else can ever be
 * stored or emitted, so admin colour choices can never reach the CSS as
 * anything but hex.
 */
final class Theme
{
    public const SHIPPED_LABELS = ['classic' => 'Classic', 'midnight' => 'Midnight', 'silver' => 'Silver'];
    public const TOKENS = [
        'bg', 'panel', 'border', 'title-a', 'title-b', 'cat', 'row', 'row2',
        'link', 'muted', 'text', 'bar-bg', 'sub-bg', 'sub-text', 'head-a',
        'head-b', 'quote-bg', 'input-bg', 'input-text', 'btn-a', 'btn-b', 'btn-text',
        'header-bg', 'header-text', 'accent', 'accent-text', 'strong-text',
        'code-bg', 'code-text', 'success-bg', 'success-text', 'danger-bg',
        'danger-text', 'warn-bg', 'warn-text',
    ];
    public const MODES = ['light', 'dark'];
    /**
     * Editor groups (issue #130): human label => the tokens it lists. Every
     * token appears in exactly one group; the raw token name stays the input name.
     */
    public const GROUPS = [
        'Header' => ['header-bg', 'header-text'],
        'Surfaces' => ['bg', 'panel', 'border', 'row', 'row2', 'quote-bg'],
        'Text and links' => ['text', 'muted', 'link', 'strong-text'],
        'Accent and chips' => ['accent', 'accent-text'],
        'Bars and buttons' => ['title-a', 'title-b', 'cat', 'bar-bg', 'sub-bg', 'sub-text', 'head-a', 'head-b', 'btn-a', 'btn-b', 'btn-text'],
        'Inputs' => ['input-bg', 'input-text'],
        'Notices' => ['success-bg', 'success-text', 'danger-bg', 'danger-text', 'warn-bg', 'warn-text'],
        'Code' => ['code-bg', 'code-text'],
    ];
    /** Text/background pairs that must reach 4.5:1: [label, text token, background token]. */
    public const CONTRAST_PAIRS = [
        ['Text on panel', 'text', 'panel'],
        ['Text on row', 'text', 'row'],
        ['Text on page background', 'text', 'bg'],
        ['Link on panel', 'link', 'panel'],
        ['Link on row', 'link', 'row'],
        ['Muted text on row', 'muted', 'row'],
        ['Muted text on page background', 'muted', 'bg'],
        ['Muted text on bar', 'muted', 'bar-bg'],
        ['Sub text on sub background', 'sub-text', 'sub-bg'],
        ['Input text on input background', 'input-text', 'input-bg'],
        ['Button text on button', 'btn-text', 'btn-b'],
        ['Header text on header', 'header-text', 'header-bg'],
        ['Accent text on accent', 'accent-text', 'accent'],
        ['Code text on code background', 'code-text', 'code-bg'],
        ['Success text on success background', 'success-text', 'success-bg'],
        ['Danger text on danger background', 'danger-text', 'danger-bg'],
        ['Warning text on warning background', 'warn-text', 'warn-bg'],
        ['Strong text on category top', 'strong-text', 'title-a'],
        ['Strong text on category bottom', 'strong-text', 'cat'],
    ];
    public const CONTRAST_FLOOR = 4.5;
    /** Masthead logo caps; oversized uploads shrink when GD exists, else reject. */
    public const LOGO_MAX_W = 600;
    public const LOGO_MAX_H = 150;

    /** @var array<string, array<string, array<string, string>>>|null parsed shipped palettes */
    private static ?array $shipped = null;
    private static int $shippedParses = 0;

    public static function skins(): array
    {
        return Settings::DEFS['default_skin']['enum'];
    }

    /** Strict colour grammar: #rgb or #rrggbb hex, case-insensitive. */
    public static function isColour(string $v): bool
    {
        return preg_match('/^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i', $v) === 1;
    }

    /**
     * Parse + normalize a stored or submitted document. Anything unknown —
     * skin, mode, token name, or a value outside the colour grammar — makes
     * the whole document invalid (null), so junk can never reach the CSS.
     * Empty string parses to [] so an unset board emits nothing.
     */
    public static function parse(string $raw): ?array
    {
        if (trim($raw) === '') {
            return [];
        }
        $d = json_decode($raw, true);
        if (!is_array($d)) {
            return null;
        }
        $skins = self::skins();
        $out = [];
        foreach ($d as $sk => $modes) {
            if (!in_array($sk, $skins, true) || !is_array($modes)) {
                return null;
            }
            foreach ($modes as $mode => $toks) {
                if (!in_array($mode, self::MODES, true) || !is_array($toks)) {
                    return null;
                }
                foreach ($toks as $tok => $val) {
                    if (!in_array($tok, self::TOKENS, true) || !is_string($val) || !self::isColour($val)) {
                        return null;
                    }
                    $out[$sk][$mode][$tok] = strtolower($val);
                }
            }
        }
        return $out;
    }

    /** Canonical storage form: shipped key order, lowercase hex, empty maps dropped. */
    public static function encode(array $doc): string
    {
        $out = [];
        foreach (self::skins() as $sk) {
            foreach (self::MODES as $mode) {
                $map = $doc[$sk][$mode] ?? [];
                if (!is_array($map)) {
                    continue;
                }
                $ordered = [];
                foreach (self::TOKENS as $tok) {
                    if (isset($map[$tok]) && is_string($map[$tok]) && self::isColour($map[$tok])) {
                        $ordered[$tok] = strtolower($map[$tok]);
                    }
                }
                if ($ordered !== []) {
                    $out[$sk][$mode] = $ordered;
                }
            }
        }
        return $out === [] ? '' : (string) json_encode($out);
    }

    /**
     * The inline override block for the shared layout, or '' when nothing is
     * overridden (the page then matches shipped output byte for byte).
     * Selectors mirror the shipped cascade in order: light rules first
     * (:root is the classic base, body.skin-* the others), then dark, then
     * the auto set inside the same prefers-color-scheme query as the shipped
     * sheet. Auto follows the dark map, exactly like the shipped values.
     */
    public static function overrideStyle(): string
    {
        $doc = self::parse(setting('theme_overrides', ''));
        if ($doc === null || $doc === []) {
            return '';
        }
        $decls = function (array $map): string {
            $out = '';
            foreach (self::TOKENS as $tok) {
                if (isset($map[$tok])) {
                    $out .= '--' . $tok . ':' . $map[$tok] . ';';
                }
            }
            return $out;
        };
        $light = $dark = $auto = '';
        foreach (self::skins() as $i => $sk) {
            $base = $i === 0 ? ':root' : 'body.skin-' . $sk;
            $map = $doc[$sk]['light'] ?? [];
            if (is_array($map) && $map !== []) {
                $light .= $base . ' { ' . $decls($map) . "}\n";
            }
            $map = $doc[$sk]['dark'] ?? [];
            if (is_array($map) && $map !== []) {
                $sel = $i === 0 ? 'body.theme-dark' : 'body.skin-' . $sk . '.theme-dark';
                $dark .= $sel . ' { ' . $decls($map) . "}\n";
                $auto .= str_replace('.theme-dark', '.theme-auto', $sel) . ' { ' . $decls($map) . "}\n";
            }
        }
        if ($light === '' && $dark === '') {
            return '';
        }
        $css = $light . $dark;
        if ($auto !== '') {
            $css .= "@media (prefers-color-scheme: dark) {\n" . $auto . "}\n";
        }
        return "<style>\n/* theme overrides — AdminCP */\n" . $css . "</style>\n";
    }

    /**
     * The shipped palette for a skin and mode: every token mapped to its
     * lowercase hex exactly as the stylesheet writes it (#rgb or #rrggbb),
     * in TOKENS order. Parsed once per request from the stylesheet's token
     * blocks and cached. The cascade is modelled as the browser resolves it:
     * classic light is :root; other light skins override it; dark starts from
     * the classic dark block and the skin's own dark block overrides that.
     *
     * @return array<string, string>
     * @throws \InvalidArgumentException for an unknown skin or mode
     */
    public static function shippedPalette(string $skin, string $mode): array
    {
        self::assertSkinMode($skin, $mode);
        return self::shippedPalettes()[$skin][$mode];
    }

    /**
     * The palette a visitor actually sees: the shipped palette with the
     * board's overrides for that skin and mode applied. `$doc` is a parsed
     * override document (see parse()); null reads the stored setting, and an
     * invalid stored document counts as no overrides, like the emitter.
     *
     * @param array<string, mixed>|null $doc
     * @return array<string, string>
     * @throws \InvalidArgumentException for an unknown skin or mode
     */
    public static function effectivePalette(string $skin, string $mode, ?array $doc = null): array
    {
        $palette = self::shippedPalette($skin, $mode);
        $doc ??= self::parse(setting('theme_overrides', '')) ?? [];
        $map = $doc[$skin][$mode] ?? [];
        if (is_array($map)) {
            foreach (self::TOKENS as $tok) {
                if (isset($map[$tok]) && is_string($map[$tok]) && self::isColour($map[$tok])) {
                    $palette[$tok] = strtolower($map[$tok]);
                }
            }
        }
        return $palette;
    }

    /** WCAG 2 contrast ratio (1.0 to 21.0) between two #rgb / #rrggbb colours; order-free. */
    public static function contrast(string $a, string $b): float
    {
        $la = self::luminance($a);
        $lb = self::luminance($b);
        return (max($la, $lb) + 0.05) / (min($la, $lb) + 0.05);
    }

    /**
     * The CONTRAST_PAIRS a palette fails (ratio under 4.5:1). A pair with a
     * missing or non-hex token is skipped, not failed.
     *
     * @param array<string, string> $palette
     * @return list<array{label: string, fg: string, bg: string, ratio: float}>
     */
    public static function failingPairs(array $palette): array
    {
        $out = [];
        foreach (self::CONTRAST_PAIRS as [$label, $fg, $bg]) {
            if (!isset($palette[$fg], $palette[$bg]) || !self::isColour($palette[$fg]) || !self::isColour($palette[$bg])) {
                continue;
            }
            $ratio = self::contrast($palette[$fg], $palette[$bg]);
            if ($ratio < self::CONTRAST_FLOOR) {
                $out[] = ['label' => $label, 'fg' => $fg, 'bg' => $bg, 'ratio' => round($ratio, 2)];
            }
        }
        return $out;
    }

    private static function luminance(string $hex): float
    {
        $h = ltrim($hex, '#');
        if (strlen($h) === 3) {
            $h = $h[0] . $h[0] . $h[1] . $h[1] . $h[2] . $h[2];
        }
        $rgb = array_map(static function (string $c): float {
            $v = hexdec($c) / 255;
            return $v <= 0.03928 ? $v / 12.92 : (($v + 0.055) / 1.055) ** 2.4;
        }, str_split($h, 2));
        return 0.2126 * $rgb[0] + 0.7152 * $rgb[1] + 0.0722 * $rgb[2];
    }

    /** How many times this request parsed the stylesheet (1 once warmed; for the cache test). */
    public static function shippedParseCount(): int
    {
        return self::$shippedParses;
    }

    private static function assertSkinMode(string $skin, string $mode): void
    {
        if (!in_array($skin, self::skins(), true)) {
            throw new \InvalidArgumentException('Unknown skin: ' . $skin);
        }
        if (!in_array($mode, self::MODES, true)) {
            throw new \InvalidArgumentException('Unknown mode: ' . $mode);
        }
    }

    /** @return array<string, array<string, array<string, string>>> */
    private static function shippedPalettes(): array
    {
        if (self::$shipped !== null) {
            return self::$shipped;
        }
        self::$shippedParses++;
        $css = (string) @file_get_contents(dirname(__DIR__) . '/public/assets/style-retro.css');
        // The auto blocks repeat the dark ones inside the media query; drop them.
        $css = (string) preg_replace('/@media \(prefers-color-scheme: dark\) \{.*?\n\}/s', '', $css);
        $blocks = [];
        if (preg_match_all('/^([^\n{]+?) \{([^}]*)\}/m', $css, $m, PREG_SET_ORDER)) {
            foreach ($m as $b) {
                if (strpos($b[2], '--bg:') === false) {
                    continue;
                }
                preg_match_all('/--([a-z0-9-]+):\s*([^;}]+?)\s*(?=;|\})/', $b[2], $d, PREG_SET_ORDER);
                $map = [];
                foreach ($d as $decl) {
                    if (in_array($decl[1], self::TOKENS, true) && self::isColour($decl[2])) {
                        $map[$decl[1]] = strtolower($decl[2]);
                    }
                }
                $blocks[trim($b[1])] = $map;
            }
        }
        $out = [];
        foreach (self::skins() as $i => $sk) {
            $light = $blocks[$i === 0 ? ':root' : 'body.skin-' . $sk] ?? [];
            $dark = $blocks[$i === 0 ? 'body.theme-dark' : 'body.skin-' . $sk . '.theme-dark'] ?? [];
            $base = $blocks[':root'] ?? [];
            $darkBase = $blocks['body.theme-dark'] ?? [];
            $resolve = static function (array ...$layers): array {
                $merged = array_merge(...$layers);
                $ordered = [];
                foreach (self::TOKENS as $tok) {
                    if (isset($merged[$tok])) {
                        $ordered[$tok] = $merged[$tok];
                    }
                }
                return $ordered;
            };
            $out[$sk]['light'] = $resolve($base, $light);
            $out[$sk]['dark'] = $resolve($base, $darkBase, $dark);
        }
        return self::$shipped = $out;
    }
}
