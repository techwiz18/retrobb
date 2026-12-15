<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * One page value for every paged list (ADR 0004). Built from the request plus
 * a list's total and per-page size; reads the page parameter itself so no
 * controller parses pages or counts them. Exposes the clamped page, the page
 * count (never less than one) and the address of any page.
 */
final class Page
{
    /** @var int Request page number, minimum one. */
    private int $requested;
    private int $perPage;
    private int $total;
    /** @var int Never less than one: an empty list is one page. */
    private int $pageCount;

    private function __construct(int $requested, int $perPage, int $total, int $pageCount)
    {
        $this->requested = $requested;
        $this->perPage = $perPage;
        $this->total = $total;
        $this->pageCount = $pageCount;
    }

    /**
     * The request's page number, minimum one: zero, negative and non-numeric
     * values are page one. For the listing query — models keep their page
     * signature; the full value is built with fromRequest() once the total
     * is known.
     */
    public static function requestedPage(): int
    {
        $n = filter_var($_GET['page'] ?? '1', FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        return $n === false ? 1 : $n;
    }

    /** Build the value from the request plus a list's total and per-page size. */
    public static function fromRequest(int $total, int $perPage, ?int $cap = null): self
    {
        $pageCount = max(1, (int) ceil($total / max(1, $perPage)));
        if ($cap !== null && $cap >= 1) {
            $pageCount = min($pageCount, $cap);
        }
        return new self(self::requestedPage(), $perPage, $total, $pageCount);
    }

    /** Current page: the request's number clamped into 1..pageCount. */
    public function page(): int
    {
        return max(1, min($this->requested, $this->pageCount));
    }

    public function requested(): int
    {
        return $this->requested;
    }

    public function pageCount(): int
    {
        return $this->pageCount;
    }

    public function perPage(): int
    {
        return $this->perPage;
    }

    public function total(): int
    {
        return $this->total;
    }

    /** Temporarily redirect to the last page when the request is past the end. */
    public function redirectIfOutOfRange(): void
    {
        if ($this->requested > $this->pageCount) {
            header('Cache-Control: no-store');
            \redirect($this->urlFor($this->pageCount()), 302);
        }
    }

    /**
     * Address of any page: the current list path, its query parameters (minus
     * the page parameter), then ?page=N. Page one's address is the bare list
     * URL, so it is never advertised at a second URL.
     */
    public function urlFor(int $page): string
    {
        $path = (string) strtok(Router::currentPath(), '?');
        $path = (string) preg_replace('#/page-\d+$#', '', $path);
        $params = $_GET;
        // The '?/path' fallback parameter is routing, not a list filter; the
        // dead modpage parameter is stripped so no anchor advertises it.
        unset($params['page'], $params['modpage'], $params['/']);
        $qs = http_build_query($params);
        $url = $path . ($qs !== '' ? '?' . $qs : '');
        if ($page > 1) {
            $url .= ($qs !== '' ? '&' : '?') . 'page=' . $page;
        }
        return \url($url);
    }
}
