<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Guard;
use RetroBB\Core\Slug;
use RetroBB\Core\View;
use RetroBB\Models\Board;

class ForumController
{
    public function show(string $segment): void
    {
        $parsed = Slug::parseSuffixed($segment, 'f');
        if (!$parsed) {
            Guard::notFound('/forum/' . $segment);
        }
        [$slug, $id] = $parsed;
        $forum = Board::forum($id);
        if (!$forum) {
            Guard::notFound('/forum/' . $segment);
        }
        $canonical = Slug::forumUrl($forum);
        if (!\is_canonical($canonical)) {
            redirect($canonical, 301);
        }
        $page = max(1, (int) ($_GET['page'] ?? 1));
        $perPage = \RetroBB\Core\Settings::int('topics_per_page');
        $data = Board::topics($id, $page, $perPage);
        $pages = (int) ceil($data['total'] / $perPage);
        $me = \RetroBB\Core\Auth::user();
        $unread = $me ? \RetroBB\Models\TopicRead::unreadMap((int) $me['id'], array_map(fn($t) => (int) $t['id'], $data['topics'])) : [];
        page_users('forum', array_merge(
            array_column($data['topics'], 'user_id'),
            array_column($data['topics'], 'last_user_id'),
        ));
        View::render('forum/show', [
            'forum' => $forum,
            'topics' => $data['topics'],
            'unread' => $unread,
            'total' => $data['total'],
            'page' => $page,
            'pages' => $pages,
            'pageTitle' => $forum['name'] . ' — ' . board_name(),
            'metaDesc' => $forum['description'] ?: ('Topics in ' . $forum['name']),
            'canonical' => canonical_url($canonical . ($page > 1 ? '?page=' . $page : '')),
        ]);
    }
}
