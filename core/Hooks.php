<?php
declare(strict_types=1);

namespace RetroBB\Core;

/** WordPress/XenForo-style hook system. Actions do things, filters transform values. */
class Hooks
{
    /** @var array<string, array<int, callable[]>> */
    private static array $actions = [];
    /** @var array<string, array<int, callable[]>> */
    private static array $filters = [];
    /** @var array<string, string[]> template hook => view partial paths */
    private static array $templateHooks = [];

    public static function reset(): void
    {
        self::$actions = [];
        self::$filters = [];
        self::$templateHooks = [];
    }

    public static function add_action(string $hook, callable $cb, int $priority = 10): void
    {
        self::$actions[$hook][$priority][] = $cb;
    }

    /** @param mixed ...$args */
    public static function do_action(string $hook, ...$args): void
    {
        if (empty(self::$actions[$hook])) {
            return;
        }
        ksort(self::$actions[$hook]);
        foreach (self::$actions[$hook] as $list) {
            foreach ($list as $cb) {
                $cb(...$args);
            }
        }
    }

    /**
     * Like do_action(), but one throwing callback cannot stop the rest or the
     * caller. Returns one entry per failure, [callback, error], so the caller
     * can report them; each is also logged (core/Erasure.php uses this).
     *
     * @param mixed ...$args
     * @return list<array{callback: string, error: string}>
     */
    public static function do_action_isolated(string $hook, ...$args): array
    {
        $failures = [];
        if (empty(self::$actions[$hook])) {
            return $failures;
        }
        ksort(self::$actions[$hook]);
        foreach (self::$actions[$hook] as $list) {
            foreach ($list as $cb) {
                try {
                    $cb(...$args);
                } catch (\Throwable $t) {
                    $name = self::describe($cb);
                    error_log('RetroBB hook ' . $hook . ' callback ' . $name . ' failed: ' . $t->getMessage());
                    $failures[] = ['callback' => $name, 'error' => $t->getMessage()];
                }
            }
        }
        return $failures;
    }

    private static function describe(callable $cb): string
    {
        if (is_string($cb)) {
            return $cb;
        }
        if (is_array($cb)) {
            return (is_object($cb[0]) ? get_class($cb[0]) : (string) $cb[0]) . '::' . $cb[1];
        }
        if ($cb instanceof \Closure) {
            $r = new \ReflectionFunction($cb);
            return 'closure@' . basename((string) $r->getFileName()) . ':' . $r->getStartLine();
        }
        return get_class($cb);
    }

    public static function add_filter(string $hook, callable $cb, int $priority = 10): void
    {
        self::$filters[$hook][$priority][] = $cb;
    }

    public static function apply_filters(string $hook, mixed $value, mixed ...$args): mixed
    {
        if (empty(self::$filters[$hook])) {
            return $value;
        }
        ksort(self::$filters[$hook]);
        foreach (self::$filters[$hook] as $list) {
            foreach ($list as $cb) {
                $value = $cb($value, ...$args);
            }
        }
        return $value;
    }

    /**
     * Like apply_filters(), but one throwing callback cannot stop the rest or
     * the caller: it is logged, skipped (the value it was handed carries on to
     * the next callback) and listed. The filter equivalent of
     * do_action_isolated(); core/DataExport.php uses it.
     *
     * @param mixed ...$args
     * @return array{value: mixed, failures: list<array{callback: string, error: string}>}
     */
    public static function apply_filters_isolated(string $hook, mixed $value, mixed ...$args): array
    {
        $failures = [];
        if (empty(self::$filters[$hook])) {
            return ['value' => $value, 'failures' => $failures];
        }
        ksort(self::$filters[$hook]);
        foreach (self::$filters[$hook] as $list) {
            foreach ($list as $cb) {
                try {
                    $value = $cb($value, ...$args);
                } catch (\Throwable $t) {
                    $name = self::describe($cb);
                    error_log('RetroBB filter ' . $hook . ' callback ' . $name . ' failed: ' . $t->getMessage());
                    $failures[] = ['callback' => $name, 'error' => $t->getMessage()];
                }
            }
        }
        return ['value' => $value, 'failures' => $failures];
    }

    public static function add_template_hook(string $location, string $viewFile): void
    {
        self::$templateHooks[$location][] = $viewFile;
    }

    public static function render_template_hook(string $location, array $vars = []): void
    {
        foreach (self::$templateHooks[$location] ?? [] as $file) {
            if (is_file($file)) {
                extract($vars, EXTR_SKIP);
                require $file;
            }
        }
    }
}
