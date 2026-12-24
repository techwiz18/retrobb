<?php
declare(strict_types=1);

namespace RetroBB\Core\Import;

/**
 * The one list of import sources. The wizard's dropdown, whitelist, reader
 * class, required tables and labels all read from here; a new source is one
 * entry below plus its reader (and a Bootstrap require).
 */
final class Sources
{
    /** @return array<string, array{name: string, option: string, prefix: string, reader: class-string<Base>}> */
    private static function all(): array
    {
        return [
            'phpbb' => ['name' => 'phpBB', 'option' => 'phpBB 3.x', 'prefix' => 'phpbb_', 'reader' => Phpbb::class],
            'smf' => ['name' => 'SMF', 'option' => 'SMF 2.x', 'prefix' => 'smf_', 'reader' => Smf::class],
            'mybb' => ['name' => 'MyBB', 'option' => 'MyBB 1.8', 'prefix' => 'mybb_', 'reader' => Mybb::class],
        ];
    }

    public static function has(string $key): bool
    {
        return isset(self::all()[$key]);
    }

    /** @return list<string> */
    public static function keys(): array
    {
        return array_keys(self::all());
    }

    /** Short label for buttons and completion text. */
    public static function name(string $key): string
    {
        return self::all()[$key]['name'];
    }

    /** Dropdown label. */
    public static function option(string $key): string
    {
        return self::all()[$key]['option'];
    }

    /** Table prefix the wizard pre-fills for this source. */
    public static function prefix(string $key): string
    {
        return self::all()[$key]['prefix'];
    }

    /** @return class-string<Base> */
    public static function reader(string $key): string
    {
        return self::all()[$key]['reader'];
    }

    /** @return list<string> */
    public static function tables(string $key): array
    {
        return (self::reader($key))::TABLES;
    }

    /** "Pick phpBB, SMF or MyBB." */
    public static function pickPrompt(): string
    {
        return 'Pick ' . self::namesOr() . '.';
    }

    /** "phpBB, SMF or MyBB" */
    public static function namesOr(): string
    {
        $names = array_map(static fn (string $k): string => self::name($k), self::keys());
        $last = array_pop($names);
        return ($names ? implode(', ', $names) . ' or ' : '') . $last;
    }
}
