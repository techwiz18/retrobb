<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\ForumAccess;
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
        $me = \RetroBB\Core\Auth::user();
        // Before the canonical redirect: a hidden forum must not leak its slug.
        ForumAccess::requireView($me, $id, '/forum/' . $segment);
        $canonical = Slug::forumUrl($forum);
        if (!\is_canonical($canonical)) {
            redirect($canonical, 301);
        }
        $perPage = \RetroBB\Core\Settings::int('topics_per_page');
        $data = Board::topics($id, $me, \RetroBB\Core\Page::requestedPage(), $perPage);
        $page = \RetroBB\Core\Page::fromRequest($data['total'], $perPage);
        $page->redirectIfOutOfRange();
        $unread = $me ? \RetroBB\Models\TopicRead::unreadMap((int) $me['id'], array_map(fn($t) => (int) $t['id'], $data['topics'])) : [];
        page_users('forum', array_merge(
            array_column($data['topics'], 'user_id'),
            array_column($data['topics'], 'last_user_id'),
        ));
        $ancestors = Board::ancestry($id);
        array_pop($ancestors);
        $ancestors = ForumAccess::visibleAncestors($me, $ancestors);
        $children = ForumAccess::visibleChildren($me, Board::children($id));
        View::render('forum/show', [
            'forum' => $forum,
            'ancestors' => $ancestors,
            'children' => $children,
            'unreadForums' => $me ? \RetroBB\Models\TopicRead::forumsUnread((int) $me['id']) : [],
            'canStart' => ForumAccess::allowed($me, $id, ForumAccess::START),
            'canModerate' => \RetroBB\Core\Auth::hasStaffPowers(),
            'topics' => $data['topics'],
            'unread' => $unread,
            'total' => $data['total'],
            'page' => $page,
            'pageTitle' => $forum['name'] . ' — ' . board_name(),
            'metaDesc' => $forum['description'] ?: ('Topics in ' . $forum['name']),
            'canonical' => canonical_url($page->urlFor($page->page())),
        ]);
    }
}
