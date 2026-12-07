<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * What one image caller accepts (issue #94): storage dir, filename prefix,
 * getimagesize allowlist, removable extensions, caps, and the message set —
 * so the wording stays with the policy and nothing changes for users.
 */
final class ImagePolicy
{
    /**
     * @param array<int,string> $types getimagesize type => stored extension
     * @param list<string> $removable extensions remove() may delete
     * @param array<string,string> $messages sprintf templates (see message())
     */
    public function __construct(
        public readonly string $dir,
        public readonly string $prefix,
        public readonly array $types,
        public readonly array $removable,
        public readonly int $maxWidth,
        public readonly int $maxHeight,
        public readonly int $byteCap,
        public readonly array $messages,
    ) {
    }

    /** Avatar uploads: JPEG/PNG/GIF, caps from avatar_limits(), u<id>_ names. */
    public static function avatar(int $userId): self
    {
        $limits = \avatar_limits();
        return new self(
            dirname(__DIR__) . '/public/avatars',
            'u' . $userId . '_',
            [IMAGETYPE_JPEG => 'jpg', IMAGETYPE_PNG => 'png', IMAGETYPE_GIF => 'gif'],
            ['jpg', 'jpeg', 'png', 'gif'],
            (int) $limits['width'],
            (int) $limits['height'],
            (int) $limits['bytes'],
            [
                'byte' => 'That file is over the %d KB limit.',
                'byte_resized' => 'That file is over the %d KB limit.',
                'type' => 'Only JPG, PNG and GIF uploads are accepted.',
                'storage' => 'Avatar storage is unavailable — tell the site owner.',
                'store' => 'Could not store that file — try again.',
                'shrink' => 'That image is %1$d×%2$d — max is %3$d×%4$dpx. Please shrink it and try again.',
                'huge' => 'That image is too large to process.',
                'read' => 'Could not read that image.',
                'process' => 'Could not process that image.',
            ],
        );
    }

    /** Logo uploads: JPEG/PNG/WebP, 600×150 caps, logo_ names, avatar byte cap (#95). */
    public static function logo(): self
    {
        $bytes = (int) \avatar_limits()['bytes'];
        return new self(
            dirname(__DIR__) . '/public/logos',
            'logo_',
            [IMAGETYPE_JPEG => 'jpg', IMAGETYPE_PNG => 'png', IMAGETYPE_WEBP => 'webp'],
            ['png', 'jpg', 'jpeg', 'webp'],
            (int) Theme::LOGO_MAX_W,
            (int) Theme::LOGO_MAX_H,
            $bytes,
            [
                'byte' => 'That logo is over the %d KB limit — shrink it and try again.',
                'byte_resized' => 'That logo is over the %d KB limit after resizing — shrink it and try again.',
                'type' => 'Only PNG, JPEG or WebP logos are accepted — SVG and animated formats are not.',
                'storage' => 'Logo storage is unavailable — tell the site owner.',
                'store' => 'Could not store that logo — try again.',
                'shrink' => 'That image is %1$d×%2$d — max is %3$d×%4$dpx. Please shrink it and try again.',
                'huge' => 'That image is too large to process.',
                'read' => 'Could not read that image.',
                'process' => 'Could not process that image.',
            ],
        );
    }

    public function message(string $key, int ...$args): string
    {
        return sprintf($this->messages[$key], ...$args);
    }
}
