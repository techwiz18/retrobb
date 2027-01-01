<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\View;
use RetroBB\Models\Board;

class HomeController
{
    public function index(): void
    {
        $me = \RetroBB\Core\Auth::user();
        $cats = \RetroBB\Core\ForumAccess::visibleIndex($me);
        $stats = Board::stats($me);
        $lastPosters = [];
        foreach ($cats as $c) {
            foreach ($c['forums'] as $f) {
                $lastPosters[] = $f['last_user_id'] ?? null;
            }
        }
        page_users('home', $lastPosters);
        View::render('home/index', [
            'cats' => $cats,
            'stats' => $stats,
            'unreadForums' => $me ? \RetroBB\Models\TopicRead::forumsUnread((int) $me['id']) : [],
            'pageTitle' => board_name() . ' — ' . setting('board_tagline', ''),
            'metaDesc' => setting('board_tagline', 'the old-school forum, reborn'),
        ]);
    }
}
