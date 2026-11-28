<?php
declare(strict_types=1);

namespace RetroBB\Core;

class Router
{
    /** @var array<int, array{method:string, pattern:string, handler:callable|array}> */
    private array $routes = [];

    public function add(string $method, string $pattern, callable|array $handler): void
    {
        $this->routes[] = [strtoupper($method), $pattern, $handler];
    }

    public function get(string $pattern, callable|array $handler): void
    {
        $this->add('GET', $pattern, $handler);
    }

    public function post(string $pattern, callable|array $handler): void
    {
        $this->add('POST', $pattern, $handler);
    }

    /**
     * The one place that decides whether a request path sits under the
     * subpath prefix and what it is without it. Returns null when the path is
     * outside the prefix (or there is no prefix); '/' for the prefix root.
     */
    public static function stripBase(string $path): ?string
    {
        $base = \base_path();
        if ($base === '' || ($path !== $base && !str_starts_with($path, $base . '/'))) {
            return null;
        }
        return substr($path, strlen($base)) ?: '/';
    }

    public function dispatch(string $method, string $path): void
    {
        $method = strtoupper($method);
        // Subpath fallback: try the base-stripped path FIRST so app segments
        // under the prefix (/forum/members, /forum/search, ...) reach their
        // real handlers instead of the greedy /forum/<slug> route; genuine
        // forum URLs still win because their stripped form (/<slug>.fN)
        // matches no route and we fall through to the raw path. Last resort:
        // re-attach the base — a reverse proxy that strips /forum uniformly
        // forwards /forum/<slug>.fN as /<slug>.fN, which matches nothing bare
        // but is a real forum URL once re-prefixed. It runs last so bare app
        // routes (/members, /topic/x, ...) always win over it.
        $candidates = [];
        $stripped = self::stripBase($path);
        if ($stripped !== null) {
            $candidates[] = $stripped;
        }
        $candidates[] = $path;
        if ($stripped === null && $path !== '/' && \base_path() !== '') {
            $candidates[] = \base_path() . $path;
        }
        foreach ($candidates as $try) {
            foreach ($this->routes as [$m, $pattern, $handler]) {
                if ($m !== $method && !($m === 'GET' && $method === 'HEAD')) {
                    continue;
                }
                if (preg_match($pattern, $try, $matches)) {
                    array_shift($matches);
                    // Route captures are strings; give int-typed handler
                    // parameters an int (strict_types=1 signatures need it).
                    $matches = self::captureArgs($handler, $matches);
                    if (is_array($handler)) {
                        [$class, $fn] = $handler;
                        (new $class)->$fn(...array_values($matches));
                    } else {
                        $handler(...array_values($matches));
                    }
                    return;
                }
            }
        }
        Guard::notFound($path);
    }

    /** Cast pure-digit captures only where the handler parameter is int. */
    private static function captureArgs(callable|array $handler, array $matches): array
    {
        $matches = array_values($matches);
        $ref = is_array($handler)
            ? new \ReflectionMethod($handler[0], $handler[1])
            : new \ReflectionFunction($handler);
        $params = $ref->getParameters();
        foreach ($matches as $i => $m) {
            $type = isset($params[$i]) ? $params[$i]->getType() : null;
            if (is_string($m) && preg_match('/^\d+$/', $m)
                && $type instanceof \ReflectionNamedType && $type->getName() === 'int') {
                $matches[$i] = (int) $m;
            }
        }
        return $matches;
    }

    public static function currentPath(): string
    {
        $uri = $_SERVER['REQUEST_URI'] ?? '/';
        $path = parse_url($uri, PHP_URL_PATH) ?? '/';
        // support ?/forum/... fallback for hosts without mod_rewrite
        if (isset($_GET['/'])) {
            $path = '/' . ltrim((string) $_GET['/'], '/');
        } elseif (str_starts_with($path . '', '/index.php')) {
            $path = substr($path, strlen('/index.php')) ?: '/';
        }
        if ($path === '') {
            $path = '/';
        }
        // NOTE: do NOT strip base_path() here. App routes like /forum/<slug>.fN
        // legitimately start with the base prefix (/forum), so stripping would
        // break them (currentPath '/forum/x.f1' -> '/x.f1' matches nothing).
        // dispatch() tries raw first, then the stripped fallback — that is the
        // only place base-stripping belongs.
        return $path;
    }
}
