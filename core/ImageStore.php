<?php
declare(strict_types=1);

namespace RetroBB\Core;

require_once __DIR__ . '/ImagePolicy.php';
require_once __DIR__ . '/ImageResult.php';

/**
 * Shared image upload pipeline (issue #94): byte cap, type allowlist,
 * generated names, move or downscale, and deletion. Touches only the
 * filesystem — never the database, settings, or permissions; the caller
 * keeps its feature checks and its own writes.
 */
final class ImageStore
{
    private const MAX_PIXELS = 25000000;

    /**
     * Validate + stage one $_FILES entry under the policy's dir with a
     * generated name. Oversized images shrink when GD can resize that
     * format, else fail with the policy's shrink wording. Animated GIFs
     * collapse to their first frame on resize.
     */
    public static function stage(array $file, ImagePolicy $policy): ImageResult
    {
        $tmp = (string) ($file['tmp_name'] ?? '');
        if ((int) ($file['size'] ?? 0) > $policy->byteCap) {
            return ImageResult::fail($policy->message('byte', (int) round($policy->byteCap / 1024)));
        }
        $info = @getimagesize($tmp);
        if ($info === false || !isset($policy->types[$info[2]])) {
            return ImageResult::fail($policy->message('type'));
        }
        $ext = $policy->types[$info[2]];
        [$w, $h] = [(int) $info[0], (int) $info[1]];
        if ($w <= 0 || $h <= 0) {
            return ImageResult::fail($policy->message('read'));
        }
        if (!is_dir($policy->dir) && !@mkdir($policy->dir, 0755, true)) {
            return ImageResult::fail($policy->message('storage'));
        }
        try {
            $name = $policy->prefix . bin2hex(random_bytes(8)) . '.' . $ext;
        } catch (\Throwable) {
            return ImageResult::fail($policy->message('store'));
        }
        $dest = $policy->dir . '/' . $name;
        if ($w <= $policy->maxWidth && $h <= $policy->maxHeight) {
            if (!@move_uploaded_file($tmp, $dest)) {
                return ImageResult::fail($policy->message('store'));
            }
        } elseif (($err = self::resize($tmp, $ext, $w, $h, $policy, $dest)) !== null) {
            return ImageResult::fail($err);
        }
        if (@filesize($dest) > $policy->byteCap) {
            @unlink($dest);
            return ImageResult::fail($policy->message('byte_resized', (int) round($policy->byteCap / 1024)));
        }
        return ImageResult::ok($name);
    }

    /** Delete one stored file. Basename-guarded: never touches anything else. */
    public static function remove(ImagePolicy $policy, string $name): void
    {
        $exts = implode('|', array_map(fn(string $e): string => preg_quote($e, '#'), $policy->removable));
        if (preg_match('#^' . preg_quote($policy->prefix, '#') . '[A-Za-z0-9_-]+\.(?:' . $exts . ')$#', $name) !== 1) {
            return;
        }
        $path = $policy->dir . '/' . $name;
        if (is_file($path)) {
            @unlink($path);
        }
    }

    /** Downscale into place. Returns an error string or null. */
    private static function resize(string $tmp, string $ext, int $w, int $h, ImagePolicy $policy, string $dest): ?string
    {
        // A format this host's GD cannot resize is an oversize image, not a
        // corrupt one — hence the shrink wording, never the read failure.
        if (!\avatar_resize_available() || !self::canResize($ext)) {
            return $policy->message('shrink', $w, $h, $policy->maxWidth, $policy->maxHeight);
        }
        if ($w * $h > self::MAX_PIXELS) {
            return $policy->message('huge');
        }
        $scale = min($policy->maxWidth / $w, $policy->maxHeight / $h);
        $nw = max(1, (int) floor($w * $scale));
        $nh = max(1, (int) floor($h * $scale));
        $src = match ($ext) {
            'jpg' => @imagecreatefromjpeg($tmp),
            'png' => @imagecreatefrompng($tmp),
            'gif' => @imagecreatefromgif($tmp),
            default => function_exists('imagecreatefromwebp') ? @imagecreatefromwebp($tmp) : false,
        };
        if ($src === false) {
            return $policy->message('read');
        }
        $dst = @imagecreatetruecolor($nw, $nh);
        if ($dst === false) {
            imagedestroy($src);
            return $policy->message('process');
        }
        if ($ext === 'png' || $ext === 'webp') {
            imagealphablending($dst, false);
            imagesavealpha($dst, true);
        } elseif ($ext === 'gif') {
            $tr = imagecolortransparent($src);
            if ($tr >= 0) {
                $tc = imagecolorsforindex($src, $tr);
                $fill = imagecolorallocate($dst, $tc['red'], $tc['green'], $tc['blue']);
                imagefill($dst, 0, 0, (int) $fill);
                imagecolortransparent($dst, (int) $fill);
            }
        }
        imagecopyresampled($dst, $src, 0, 0, 0, 0, $nw, $nh, $w, $h);
        $ok = match ($ext) {
            'jpg' => @imagejpeg($dst, $dest, 85),
            'png' => @imagepng($dst, $dest, 6),
            'gif' => @imagegif($dst, $dest),
            default => function_exists('imagewebp') ? @imagewebp($dst, $dest, 85) : false,
        };
        imagedestroy($src);
        imagedestroy($dst);
        if (!$ok) {
            return $policy->message('store');
        }
        return null;
    }

    /** Whether this host's GD can resize one stored format (WebP varies). */
    private static function canResize(string $ext): bool
    {
        $load = ['jpg' => 'imagecreatefromjpeg', 'png' => 'imagecreatefrompng', 'gif' => 'imagecreatefromgif', 'webp' => 'imagecreatefromwebp'];
        $save = ['jpg' => 'imagejpeg', 'png' => 'imagepng', 'gif' => 'imagegif', 'webp' => 'imagewebp'];
        return isset($load[$ext], $save[$ext])
            && function_exists($load[$ext]) && function_exists($save[$ext]);
    }
}
