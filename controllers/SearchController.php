<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Page;
use RetroBB\Core\View;
use RetroBB\Models\Search;

class SearchController
{
    public function index(): void
    {
        $q = trim((string) ($_GET['q'] ?? ''));
        $terms = Search::terms($q);
        $data = ['topics' => [], 'total' => 0];
        $error = null;
        if ($q !== '' && !$terms) {
            $error = 'Search for 2 or more characters.';
        } elseif ($terms) {
            // The model keeps its defensive deep-page clamp; the value below
            // enforces the same cap for the pager and the last-page redirect.
            $data = Search::query($terms, Page::requestedPage(), 15, \RetroBB\Core\ForumAccess::forumIds(
                \RetroBB\Core\Auth::user(), \RetroBB\Core\ForumAccess::VIEW
            ));
        }
        $page = Page::fromRequest($data['total'], 15, Search::MAX_PAGE);
        $page->redirectIfOutOfRange();
        page_users('search', array_column($data['topics'], 'user_id'));
        View::render('search/index', [
            'q' => mb_substr($q, 0, 100), 'terms' => $terms,
            'topics' => $data['topics'], 'total' => $data['total'],
            'page' => $page, 'error' => $error,
            'pageTitle' => ($q !== '' ? 'Search: ' . mb_substr($q, 0, 40) . ' — ' : 'Search — ') . board_name(),
        ]);
    }
}
