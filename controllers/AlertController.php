<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\Guard;
use RetroBB\Core\Page;
use RetroBB\Core\View;
use RetroBB\Models\Notification;

class AlertController
{
    public function index(): void
    {
        Guard::requireLogin('/alerts');
        Guard::requireFeature('alerts', '/alerts');
        $me = (int) Auth::user()['id'];
        $data = Notification::list($me, Page::requestedPage(), 25,
            \RetroBB\Core\ForumAccess::forumIds(Auth::user()));
        $page = Page::fromRequest($data['total'], 25);
        $page->redirectIfOutOfRange();
        // Visiting alerts clears the bell badge.
        Notification::markAllRead($me);
        View::render('alerts/index', [
            'items' => $data['items'], 'total' => $data['total'],
            'page' => $page,
            'pageTitle' => 'Alerts — ' . board_name(),
        ]);
    }
}
