<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Server-rendered preview of a skin's palette (issue #130, spec #125): a small
 * board slice (masthead, category band, two forum rows with a folder, a link,
 * a status chip and a button). One renderer serves the AdminCP theme editor
 * and the installer, so what an owner sees is what the board draws.
 *
 * The strip is self-contained: every token is set as an inline custom property
 * on the container, only after passing Theme::isColour(), so the visitor's
 * operating-system theme cannot bleed into the wrong half and no stored value
 * can reach the markup as anything but hex. No emoji, no sprite, no script.
 */
final class ThemePreview
{
    /**
     * One preview strip.
     *
     * @param array<string, string>|null $palette null = the effective palette
     *                                            (shipped plus the board's overrides)
     */
    public static function render(string $skin, string $mode, ?array $palette = null, string $caption = ''): string
    {
        $palette ??= Theme::effectivePalette($skin, $mode);
        $vars = '';
        foreach (Theme::TOKENS as $tok) {
            if (isset($palette[$tok]) && is_string($palette[$tok]) && Theme::isColour($palette[$tok])) {
                $vars .= '--' . $tok . ':' . strtolower($palette[$tok]) . ';';
            }
        }
        $label = ($caption !== '' ? $caption . ' ' : '') . ucfirst($mode);
        $h = static fn (string $s): string => htmlspecialchars($s, ENT_QUOTES, 'UTF-8');
        $folder = '<svg class="tp-folder" viewBox="0 0 24 20" width="22" height="18" aria-hidden="true" focusable="false"><path d="M1.5 3.5h7l2 2.5h12v11.5h-21z"/></svg>';
        $row = static fn (string $cls, string $title, string $chip) => '<div class="tp-row ' . $cls . '">' . $folder
            . '<span class="tp-link">' . $title . '</span> <span class="tp-chip">' . $chip . '</span></div>';
        return '<div class="theme-preview" role="group" aria-label="Preview: ' . $h($label) . '" style="' . $vars . '">'
            . '<div class="tp-head"><b>RetroBB</b> <span>' . $h(ucfirst($mode)) . ' preview</span></div>'
            . '<div class="tp-body">'
            . '<div class="tp-cat">General</div>'
            . $row('', 'Welcome and rules', 'New')
            . $row('tp-alt', 'Off-topic lounge', 'Pinned')
            . '<div class="tp-foot"><span class="tp-text">Body text sits on the panel.</span> <span class="tp-btn">Post reply</span></div>'
            . '</div></div>';
    }

    /**
     * One installer card: the skin's shipped light and dark halves with an
     * honest description of the chrome. Always the shipped values; a board that
     * is not installed yet has no overrides.
     */
    public static function skinCard(string $skin, string $label, string $description): string
    {
        $h = static fn (string $s): string => htmlspecialchars($s, ENT_QUOTES, 'UTF-8');
        $out = '<div class="tp-card"><div class="tp-card-title"><b>' . $h($label) . '</b> <span>' . $h($description) . '</span></div><div class="tp-halves">';
        foreach (Theme::MODES as $mode) {
            $out .= self::render($skin, $mode, Theme::shippedPalette($skin, $mode), $label);
        }
        return $out . '</div></div>';
    }
}
