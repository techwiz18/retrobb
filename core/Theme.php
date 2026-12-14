<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * The shipped skins' palette tokens and the one validated override document
 * (issue #15). Token names mirror the custom properties that drive the
 * shipped skins in public/assets/style-retro.css; nothing else can ever be
 * stored or emitted, so admin colour choices can never reach the CSS as
 * anything but hex.
 */
final class Theme
{
    public const SHIPPED_LABELS = ['classic' => 'Classic', 'midnight' => 'Midnight', 'silver' => 'Silver'];
    /**
     * The single token list (issue #125): the stylesheet, the AdminCP editor,
     * the previews and the hygiene guard all obey it. The first 22 names are
     * the original contract; the last 13 (issue #126) cover masthead, accent,
     * code and notice states and are additive, so overrides saved before they
     * existed still parse.
     */
    public const TOKENS = [
        'bg', 'panel', 'border', 'title-a', 'title-b', 'cat', 'row', 'row2',
        'link', 'muted', 'text', 'bar-bg', 'sub-bg', 'sub-text', 'head-a',
        'head-b', 'quote-bg', 'input-bg', 'input-text', 'btn-a', 'btn-b', 'btn-text',
        'header-bg', 'header-text', 'accent', 'accent-text', 'strong-text',
        'code-bg', 'code-text', 'success-bg', 'success-text', 'danger-bg',
        'danger-text', 'warn-bg', 'warn-text',
    ];
    /** Editor sections: purpose => [token => human label]. Covers TOKENS exactly. */
    public const GROUPS = [
        'Header' => ['header-bg' => 'Header background', 'header-text' => 'Header text'],
        'Surfaces' => ['bg' => 'Page background', 'panel' => 'Board panel', 'border' => 'Borders', 'row' => 'Row', 'row2' => 'Alternate row', 'quote-bg' => 'Quote background'],
        'Text and links' => ['text' => 'Body text', 'muted' => 'Muted text', 'link' => 'Links'],
        'Accent and chips' => ['accent' => 'Accent (folders, chips)', 'accent-text' => 'Text on accent', 'strong-text' => 'Text on dark bars'],
        'Bars and buttons' => ['title-a' => 'Category bar, top', 'title-b' => 'Highlight', 'cat' => 'Category bar, bottom', 'bar-bg' => 'Toolbar background', 'sub-bg' => 'Sub-heading background', 'sub-text' => 'Sub-heading text', 'head-a' => 'Column header, top', 'head-b' => 'Column header, bottom', 'btn-a' => 'Button, top', 'btn-b' => 'Button, bottom', 'btn-text' => 'Button text'],
        'Inputs' => ['input-bg' => 'Input background', 'input-text' => 'Input text'],
        'Notices' => ['success-bg' => 'Success background', 'success-text' => 'Success text', 'danger-bg' => 'Error background', 'danger-text' => 'Error text', 'warn-bg' => 'Warning background', 'warn-text' => 'Warning text'],
        'Code' => ['code-bg' => 'Code background', 'code-text' => 'Code text'],
    ];
    /**
     * The fixed text/background pairs the editor warns about (4.5:1) and the
     * guard enforces on the shipped palettes. [label, foreground, background].
     */
    public const PAIRS = [
        ['Text on panel', 'text', 'panel'], ['Text on row', 'text', 'row'], ['Text on page background', 'text', 'bg'],
        ['Link on panel', 'link', 'panel'], ['Link on row', 'link', 'row'],
        ['Muted text on row', 'muted', 'row'], ['Muted text on toolbar', 'muted', 'bar-bg'],
        ['Sub-heading text on sub-heading background', 'sub-text', 'sub-bg'],
        ['Input text on input background', 'input-text', 'input-bg'],
        ['Button text on button (bottom)', 'btn-text', 'btn-b'],
        ['Header text on header background', 'header-text', 'header-bg'],
        ['Accent text on accent', 'accent-text', 'accent'],
        ['Code text on code background', 'code-text', 'code-bg'],
        ['Success text on success background', 'success-text', 'success-bg'],
        ['Error text on error background', 'danger-text', 'danger-bg'],
        ['Warning text on warning background', 'warn-text', 'warn-bg'],
        ['Bar text on category bar (top)', 'strong-text', 'title-a'], ['Bar text on category bar (bottom)', 'strong-text', 'cat'],
    ];
    public const MODES = ['light', 'dark'];
    /** Masthead logo caps; oversized uploads shrink when GD exists, else reject. */
    public const LOGO_MAX_W = 600;
    public const LOGO_MAX_H = 150;

    /** WCAG relative luminance of a #rgb/#rrggbb colour. */
    private static function luminance(string $hex): float
    {
        $h = ltrim($hex, '#');
        if (strlen($h) === 3) {
            $h = $h[0] . $h[0] . $h[1] . $h[1] . $h[2] . $h[2];
        }
        $lin = static function (int $c): float {
            $v = $c / 255;
            return $v <= 0.03928 ? $v / 12.92 : (($v + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * $lin((int) hexdec(substr($h, 0, 2))) + 0.7152 * $lin((int) hexdec(substr($h, 2, 2))) + 0.0722 * $lin((int) hexdec(substr($h, 4, 2)));
    }

    /** WCAG contrast ratio (1.0–21.0) between two hex colours. */
    public static function contrast(string $a, string $b): float
    {
        $la = self::luminance($a);
        $lb = self::luminance($b);
        return (max($la, $lb) + 0.05) / (min($la, $lb) + 0.05);
    }

    /** PAIRS whose contrast in $palette falls below $floor: [label, ratio] each. */
    public static function lowContrast(array $palette, float $floor = 4.5): array
    {
        $out = [];
        foreach (self::PAIRS as [$label, $fg, $bg]) {
            if (!isset($palette[$fg], $palette[$bg])) {
                continue;
            }
            $r = self::contrast($palette[$fg], $palette[$bg]);
            if ($r < $floor) {
                $out[] = [$label, $r];
            }
        }
        return $out;
    }

    /**
     * Shipped palettes parsed once from the stylesheet and cached for the
     * request: skin => mode => token => lowercase hex. The stylesheet is the
     * source of truth, so a palette change can never leave a preview behind.
     */
    public static function shippedPalettes(): array
    {
        static $cache = null;
        if ($cache !== null) {
            return $cache;
        }
        $css = (string) @file_get_contents(dirname(__DIR__) . '/public/assets/style-retro.css');
        $css = (string) preg_replace('~/\*.*?\*/~s', '', $css);
        $skins = self::skins();
        $cache = [];
        // Auto blocks live inside @media and mirror the dark maps; the plain
        // selectors below only ever match the top-level light/dark rules.
        $sel = [':root' => [$skins[0], 'light'], 'body.theme-dark' => [$skins[0], 'dark']];
        foreach (array_slice($skins, 1) as $sk) {
            $sel['body.skin-' . $sk] = [$sk, 'light'];
            $sel['body.skin-' . $sk . '.theme-dark'] = [$sk, 'dark'];
        }
        if (preg_match_all('~([^{}]+)\{([^{}]*)\}~', $css, $m, PREG_SET_ORDER)) {
            foreach ($m as $rule) {
                $selector = trim($rule[1]);
                if (!isset($sel[$selector])) {
                    continue;
                }
                [$sk, $mode] = $sel[$selector];
                if (preg_match_all('~--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\s*;~', $rule[2], $d, PREG_SET_ORDER)) {
                    foreach ($d as $decl) {
                        if (in_array($decl[1], self::TOKENS, true)) {
                            $cache[$sk][$mode][$decl[1]] = strtolower($decl[2]);
                        }
                    }
                }
            }
        }
        return $cache;
    }

    /** Shipped palette for one skin and mode (token => hex), or [] if unknown. */
    public static function shippedPalette(string $skin, string $mode): array
    {
        return self::shippedPalettes()[$skin][$mode] ?? [];
    }

    /** Shipped palette with the board's saved overrides applied on top. */
    public static function effectivePalette(string $skin, string $mode): array
    {
        $doc = self::parse(setting('theme_overrides', ''));
        $over = is_array($doc) ? ($doc[$skin][$mode] ?? []) : [];
        return array_merge(self::shippedPalette($skin, $mode), is_array($over) ? $over : []);
    }

    /**
     * One server-rendered slice of the board for a palette (issue #130): the
     * AdminCP editor and the installer share it. Every token is set inline on
     * the container, so the page's own skin or the operating-system theme can
     * never bleed into it; values are re-validated as hex before emission.
     * $full adds the notice and code rows (the editor shows every token);
     * $name stands in for the board name where no board exists yet (installer).
     */
    public static function previewStrip(array $palette, string $label, bool $full = true, string $name = ''): string
    {
        $vars = '';
        foreach (self::TOKENS as $tok) {
            if (isset($palette[$tok]) && is_string($palette[$tok]) && self::isColour($palette[$tok])) {
                $vars .= '--' . $tok . ':' . strtolower($palette[$tok]) . ';';
            }
        }
        $h = '<div class="tp" role="group" aria-label="' . e('Preview: ' . $label) . '" style="' . e($vars) . '">'
            . '<div class="tp-mast">' . e($name !== '' ? $name : board_name()) . '<small>tagline</small></div>'
            . '<div class="tp-cat">General</div>'
            . '<div class="tp-row">' . icon('folder-new') . '<span class="tp-link">Welcome to the board</span><span class="tp-muted">12 posts</span><span class="pill">New</span></div>'
            . '<div class="tp-row alt">' . icon('lock') . '<span class="tp-link">Read this first</span><span class="tp-muted">3 posts</span><span class="tp-btn">Reply</span></div>';
        if ($full) {
            $h .= '<div class="tp-note ok">Saved.</div><div class="tp-note bad">Something went wrong.</div><div class="tp-note warn">This topic is locked.</div>'
                . '<div class="tp-code">echo "hello";</div>';
        }
        return $h . '</div>';
    }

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
}
