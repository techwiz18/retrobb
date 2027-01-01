<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Which published release a board should be told about (#357, ADR 0006):
 * the newest on its own MAJOR.MINOR line and, separately, the newest of any
 * higher line. Versions decide, never the order releases were published in.
 */
final class Releases
{
    private const PER_PAGE = 100;
    private const MAX_PAGES = 10;

    /**
     * @param callable(int):?array $page one page of the GitHub releases list
     *        (1-based, PER_PAGE entries); null when it could not be fetched
     * @return array{latest:?string,newer:?string}|null null when any page
     *         failed, since a partial list can name the wrong release
     */
    public static function scan(callable $page, string $current): ?array
    {
        $current = ltrim($current, 'v');
        $line = self::line($current);
        $preOk = str_contains($current, '-');
        $best = ['latest' => null, 'newer' => null];
        for ($n = 1; $n <= self::MAX_PAGES; $n++) {
            $list = $page($n);
            if ($list === null) {
                return null;
            }
            foreach ($list as $rel) {
                $tag = (string) ($rel['tag_name'] ?? '');
                $version = ltrim($tag, 'v');
                if (!empty($rel['draft']) || !preg_match('/^\d+\.\d+\.\d+/', $version)
                    || (!$preOk && (!empty($rel['prerelease']) || str_contains($version, '-')))) {
                    continue;
                }
                $cmp = version_compare(self::line($version), $line);
                if ($cmp < 0) {
                    continue;
                }
                $slot = $cmp === 0 ? 'latest' : 'newer';
                if ($best[$slot] === null || version_compare($version, ltrim($best[$slot], 'v'), '>')) {
                    $best[$slot] = $tag;
                }
            }
            if (count($list) < self::PER_PAGE) {
                break;
            }
        }
        return $best;
    }

    private static function line(string $version): string
    {
        return implode('.', array_slice(explode('.', explode('-', $version)[0]), 0, 2));
    }
}
