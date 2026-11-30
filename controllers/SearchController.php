<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\View;
use RetroBB\Models\Search;

class SearchController
{
    public function index(): void
    {
        $q = trim((string) ($_GET['q'] ?? ''));
        $terms = Search::terms($q);
        $page = max(1, min(Search::MAX_PAGE, (int) ($_GET['page'] ?? 1)));
        $data = ['topics' => [], 'total' => 0];
        $error = null;
        if ($q !== '' && !$terms) {
            $error = 'Search for 2 or more characters.';
        } elseif ($terms) {
            $data = Search::query($terms, $page, 15, \RetroBB\Core\ForumAccess::forumIds(
                \RetroBB\Core\Auth::user(), \RetroBB\Core\ForumAccess::VIEW
            ));
        }
        $pages = Search::pageCount($data['total']);
        page_users('search', array_column($data['topics'], 'user_id'));
        View::render('search/index', [
            'q' => mb_substr($q, 0, 100), 'terms' => $terms,
            'topics' => $data['topics'], 'total' => $data['total'],
            'page' => $page, 'pages' => $pages, 'error' => $error,
            'pageTitle' => ($q !== '' ? 'Search: ' . mb_substr($q, 0, 40) . ' — ' : 'Search — ') . board_name(),
        ]);
    }
}
