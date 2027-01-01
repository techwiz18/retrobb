<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\Guard;
use RetroBB\Core\Page;
use RetroBB\Core\Slug;
use RetroBB\Core\View;
use RetroBB\Models\Board;
use RetroBB\Models\Moderation;
use RetroBB\Models\Topic;

class TopicController
{
    public function show(string $segment): void
    {
        $path = '/topic/' . $segment;
        $parsed = Slug::parseSuffixed($segment, 't');
        if (!$parsed) {
            Guard::notFound($path);
        }
        [$slug, $id] = $parsed;
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound($path);
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], $path);
        if ((int) $topic['deleted'] === 1 && !Auth::hasStaffPowers()) {
            Guard::notFound($path);
        }
        // "Moved" ghosts redirect straight to the topic's new home — unless
        // that home is hidden from this viewer, which answers like no record.
        if (!empty($topic['moved_to_id'])) {
            $target = Topic::find((int) $topic['moved_to_id']);
            if ($target && ForumAccess::allowed($me, (int) $target['forum_id'], ForumAccess::VIEW)) {
                redirect(Slug::topicUrl($target), 301);
            }
            if ($target) {
                Guard::notFound($path);
            }
        }
        $canonical = Slug::topicUrl($topic);
        $path = \RetroBB\Core\Router::currentPath();
        $base = explode('?', $path)[0];
        if (!\is_canonical($canonical)) {
            redirect($canonical, 301);
        }
        // Views count once per session: refreshes and post-action redirects don't inflate.
        // NOTE: topic pages deliberately still mint a session for first-time
        // guests — view-dedup needs somewhere to remember. Everywhere else
        // stays lazy (see Auth::startSession).
        \RetroBB\Core\Auth::startSession();
        $_SESSION['viewed_topics'] = $_SESSION['viewed_topics'] ?? [];
        if (!in_array($id, $_SESSION['viewed_topics'], true)) {
            Topic::bumpViews($id);
            $topic['views'] = (int) $topic['views'] + 1;
            $_SESSION['viewed_topics'][] = $id;
            $_SESSION['viewed_topics'] = array_slice($_SESSION['viewed_topics'], -200);
        }

        // The pretty /page-N form is only a redirect to the query form (ADR 0004).
        if (preg_match('#/page-(\d+)$#', $base, $m)) {
            $n = (int) $m[1];
            redirect($canonical . ($n > 1 ? '?page=' . $n : ''), 301);
        }
        $perPage = \RetroBB\Core\Settings::int('posts_per_page');
        // Staff see hidden posts in place (with restore/purge controls); a
        // hidden topic is a 404 for everyone else (#65).
        $isStaff = Auth::hasStaffPowers();
        $data = Topic::posts($id, Page::requestedPage(), $perPage, $isStaff);
        $page = Page::fromRequest($data['total'], $perPage);
        $page->redirectIfOutOfRange();
        $forum = Board::forum((int) $topic['forum_id']);
        $reactions = feature('reactions') ? \RetroBB\Models\Reaction::countsForPosts(array_map(fn($p) => (int) $p['id'], $data['posts'])) : [];
        if ($me) {
            \RetroBB\Models\TopicRead::markRead((int) $me['id'], $id);
        }
        // One policy decides the buttons and the endpoints (#34); the view
        // only reads these booleans.
        $firstPostId = Topic::firstPostId($id);
        $topicLocked = (int) $topic['locked'] === 1;
        $postActions = [];
        if ($me) {
            foreach ($data['posts'] as $p) {
                $postActions[(int) $p['id']] = [
                    'edit' => Moderation::postActionError($p, 'edit', $topicLocked, $firstPostId, (int) $data['total']) === null,
                    'delete' => Moderation::postActionError($p, 'delete', $topicLocked, $firstPostId, (int) $data['total']) === null,
                ];
            }
        }

        // page_users first (issue #23): the starter plus this page's post
        // authors, so plugin caches are warm before the first postbit renders.
        page_users('topic', array_merge([(int) $topic['user_id']], array_column($data['posts'], 'user_id')));
        $forumAncestors = $forum
            ? ForumAccess::visibleAncestors($me, array_slice(Board::ancestry((int) $forum['id']), 0, -1)) : [];
        View::render('topic/show', [
            'topic' => $topic,
            'forum' => $forum,
            'forumAncestors' => $forumAncestors,
            'posts' => $data['posts'],
            'reactions' => $reactions,
            'postActions' => $postActions,
            'canModerate' => Auth::hasStaffPowers(),
            'canReply' => (int) $topic['deleted'] === 0
                && ForumAccess::allowed($me, (int) $topic['forum_id'], ForumAccess::REPLY),
            'total' => $data['total'],
            'page' => $page,
            'perPage' => $perPage,
            'pageTitle' => $topic['title'] . ' — ' . board_name(),
            'metaDesc' => \RetroBB\Core\BBCode::excerpt($data['posts'][0]['body_bbcode'] ?? $topic['title']),
            'canonical' => canonical_url($page->urlFor($page->page())),
        ]);
    }

    public function newForm(int $forumId): void
    {
        Guard::requireLogin('/new-topic/' . $forumId);
        $forum = Board::forum($forumId);
        if (!$forum) {
            Guard::notFound('/new-topic/' . $forumId);
        }
        $me = Auth::user();
        ForumAccess::requireView($me, $forumId, '/new-topic/' . $forumId);
        if (!ForumAccess::allowed($me, $forumId, ForumAccess::START)) {
            Guard::forbidden('New topics are closed in this forum.');
        }
        View::render('topic/new', [
            'forum' => $forum,
            'ancestors' => ForumAccess::visibleAncestors($me, array_slice(Board::ancestry($forumId), 0, -1)),
            'pageTitle' => 'New topic — ' . board_name(), 'error' => null,
        ]);
    }

    public function newSubmit(int $forumId): void
    {
        Guard::requireLogin('/new-topic/' . $forumId);
        $forum = Board::forum($forumId);
        if (!$forum) {
            Guard::notFound('/new-topic/' . $forumId);
        }
        $me = Auth::user();
        ForumAccess::requireView($me, $forumId, '/new-topic/' . $forumId);
        if (!ForumAccess::allowed($me, $forumId, ForumAccess::START)) {
            Guard::forbidden('New topics are closed in this forum.');
        }
        Guard::csrf(Slug::forumUrl($forum));
        Guard::requireVerified();
        $res = Topic::create($forumId, (int) $me['id'], (string) ($_POST['title'] ?? ''), (string) ($_POST['body'] ?? ''));
        if (!$res['ok']) {
            View::render('topic/new', [
                'forum' => $forum,
                'ancestors' => ForumAccess::visibleAncestors($me, array_slice(Board::ancestry($forumId), 0, -1)),
                'pageTitle' => 'New topic', 'error' => $res['error'],
            ]);
            return;
        }
        redirect(Slug::topicUrl($res['topic']));
    }

    public function reply(string $segment): void
    {
        Guard::requireLogin('/topic/' . $segment);
        $parsed = Slug::parseSuffixed($segment, 't');
        if (!$parsed) {
            Guard::notFound('/topic/' . $segment);
        }
        [, $id] = $parsed;
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $segment);
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $segment);
        // A refusal would redirect to the slug, which is the deleted title.
        if ((int) $topic['deleted'] === 1 && !Auth::hasStaffPowers()) {
            Guard::notFound('/topic/' . $segment);
        }
        if (!ForumAccess::allowed($me, (int) $topic['forum_id'], ForumAccess::REPLY)) {
            Guard::forbidden('Replies are closed in this forum.');
        }
        Guard::csrf(Slug::topicUrl($topic));
        Guard::requireVerified();
        $res = Topic::reply($id, (int) $me['id'], (string) ($_POST['body'] ?? ''));
        if (!$res['ok']) {
            $_SESSION['flash_error'] = $res['error'];
        }
        redirect(Slug::topicUrl($topic) . '#reply');
    }

    public function toggleFlag(int $id, string $flag): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/' . $flag);
        }
        ForumAccess::requireView(Auth::user(), (int) $topic['forum_id'], '/topic/' . $id . '/' . $flag);
        // POST-only: no token-via-URL fallback.
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, $flag === 'pinned' ? 'pin' : 'lock');
        Topic::setFlags($id, $flag, ((int) $topic[$flag] === 1) ? 0 : 1);
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], (((int) $topic[$flag] === 1) ? 'un' : '') . $flag, 'topic', $id, mb_substr($topic['title'], 0, 150));
        redirect(Slug::topicUrl($topic));
    }

    public function delete(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/delete');
        }
        ForumAccess::requireView(Auth::user(), (int) $topic['forum_id'], '/topic/' . $id . '/delete');
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, 'delete');
        Topic::hide($id, (int) Auth::user()['id']);
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'delete', 'topic', $id, mb_substr($topic['title'], 0, 150));
        redirect(Slug::forumUrl(['id' => $topic['forum_id'], 'name' => $topic['forum_name']]));
    }

    /** Bring a hidden topic back into listings, search and the counters. */
    public function restore(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/restore');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/restore');
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, 'restore');
        Topic::restore($id);
        \RetroBB\Core\Modlog::log((int) $me['id'], 'restore', 'topic', $id, mb_substr($topic['title'], 0, 150));
        redirect(Slug::topicUrl($topic));
    }

    /** Delete a hidden topic for good. Its counters were refunded at hide. */
    public function purge(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/purge');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/purge');
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, 'purge');
        if (!Topic::purge($id)) {
            Guard::flashThenReturn(Slug::topicUrl($topic), 'Only a hidden topic can be purged.');
        }
        \RetroBB\Core\Modlog::log((int) $me['id'], 'purge', 'topic', $id, mb_substr($topic['title'], 0, 150));
        redirect(Slug::forumUrl(['id' => $topic['forum_id'], 'name' => $topic['forum_name']]));
    }

    /** Un-hide a single post (staff only; the topic must be visible). */
    public function restorePost(int $postId): void
    {
        Guard::requireModerator();
        $post = \RetroBB\Models\Post::find($postId);
        if (!$post) {
            Guard::notFound('/post/' . $postId . '/restore');
        }
        $me = Auth::user();
        $topicUrl = Slug::topicUrl(['id' => $post['topic_id'], 'title' => $post['topic_slug']]);
        ForumAccess::requireView($me, (int) $post['forum_id'], '/post/' . $postId . '/restore');
        Guard::csrf($topicUrl . '#p' . $postId);
        if ($err = Moderation::staffPostError($post, (int) $me['id'], Auth::isSuper(), 'restore')) {
            Guard::forbidden($err);
        }
        if (!\RetroBB\Models\Post::restore($postId)) {
            Guard::flashThenReturn($topicUrl, 'Only a hidden post can be restored.');
        }
        \RetroBB\Core\Modlog::log((int) $me['id'], 'restore', 'post', $postId, 'topic ' . $post['topic_id']);
        redirect($topicUrl . '#p' . $postId);
    }

    /** Delete a hidden post for good. */
    public function purgePost(int $postId): void
    {
        Guard::requireModerator();
        $post = \RetroBB\Models\Post::find($postId);
        if (!$post) {
            Guard::notFound('/post/' . $postId . '/purge');
        }
        $me = Auth::user();
        $topicUrl = Slug::topicUrl(['id' => $post['topic_id'], 'title' => $post['topic_slug']]);
        ForumAccess::requireView($me, (int) $post['forum_id'], '/post/' . $postId . '/purge');
        Guard::csrf($topicUrl . '#p' . $postId);
        if ($err = Moderation::staffPostError($post, (int) $me['id'], Auth::isSuper(), 'purge')) {
            Guard::forbidden($err);
        }
        if (!\RetroBB\Models\Post::purge($postId)) {
            Guard::flashThenReturn($topicUrl, 'Only a hidden post can be purged.');
        }
        \RetroBB\Core\Modlog::log((int) $me['id'], 'purge', 'post', $postId, 'topic ' . $post['topic_id']);
        redirect($topicUrl);
    }

    public function moveForm(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/move');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/move');
        View::render('topic/move', [
            'topic' => $topic,
            'cats' => ForumAccess::visibleIndex($me, ForumAccess::START),
            'pageTitle' => 'Move topic — ' . board_name(), 'error' => null,
        ]);
    }

    public function moveSubmit(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/move');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/move');
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, 'move');
        $destId = (int) ($_POST['forum_id'] ?? 0);
        if (!Board::forum($destId) || !ForumAccess::allowed($me, $destId, ForumAccess::START)) {
            Guard::forbidden('You cannot move topics into that forum.');
        }
        $res = Topic::move($id, $destId, isset($_POST['ghost']), (int) $me['id']);
        if (!$res['ok']) {
            View::render('topic/move', [
                'topic' => $topic,
                'cats' => ForumAccess::visibleIndex($me, ForumAccess::START),
                'pageTitle' => 'Move topic', 'error' => $res['error'],
            ]);
            return;
        }
        $_SESSION['flash_ok'] = 'Topic moved.';
        redirect(Slug::topicUrl($topic));
    }

    public function splitForm(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/split');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/split');
        if (!ForumAccess::allowed($me, (int) $topic['forum_id'], ForumAccess::START)) {
            Guard::forbidden('You cannot split a topic into a forum where you cannot start one.');
        }
        $all = Topic::posts($id, 1, 10000);
        View::render('topic/split', [
            'topic' => $topic, 'posts' => $all['posts'],
            'pageTitle' => 'Split topic — ' . board_name(), 'error' => null,
        ]);
    }

    public function splitSubmit(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/split');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/split');
        if (!ForumAccess::allowed($me, (int) $topic['forum_id'], ForumAccess::START)) {
            Guard::forbidden('You cannot split a topic into a forum where you cannot start one.');
        }
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, 'split');
        $ids = array_map('intval', (array) ($_POST['post_ids'] ?? []));
        $res = Topic::split($id, $ids, (string) ($_POST['title'] ?? ''), (int) $me['id']);
        if (!$res['ok']) {
            $all = Topic::posts($id, 1, 10000);
            View::render('topic/split', [
                'topic' => $topic, 'posts' => $all['posts'],
                'pageTitle' => 'Split topic', 'error' => $res['error'],
            ]);
            return;
        }
        $_SESSION['flash_ok'] = 'Posts split into a new topic.';
        redirect(Slug::topicUrl(['id' => $res['new_id'], 'title' => (string) ($_POST['title'] ?? 'topic')]));
    }

    public function mergeForm(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/merge');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/merge');
        $q = trim((string) ($_GET['q'] ?? ''));
        View::render('topic/merge', [
            'topic' => $topic,
            'q' => $q,
            'candidates' => Topic::search($q, $id, $me),
            'pageTitle' => 'Merge topic — ' . board_name(),
        ]);
    }

    public function mergeSubmit(int $id): void
    {
        Guard::requireModerator();
        $topic = Topic::find($id);
        if (!$topic) {
            Guard::notFound('/topic/' . $id . '/merge');
        }
        $me = Auth::user();
        ForumAccess::requireView($me, (int) $topic['forum_id'], '/topic/' . $id . '/merge');
        Guard::csrf(Slug::topicUrl($topic));
        self::staffTopicGuard($topic, 'merge');
        // Accept a topic id or a full/partial URL containing ".t123".
        $raw = (string) ($_POST['target'] ?? '');
        $targetId = 0;
        if (preg_match('/\.t(\d+)/', $raw, $m)) {
            $targetId = (int) $m[1];
        } elseif (preg_match('/^\d+$/', trim($raw))) {
            $targetId = (int) trim($raw);
        }
        if ($targetId <= 0) {
            $_SESSION['flash_error'] = 'Pick a target topic below.';
            redirect('/topic/' . $id . '/merge');
        }
        $dst = Topic::find($targetId);
        // A target the actor cannot view answers like a missing one (#362).
        if ($dst && !ForumAccess::allowed($me, (int) $dst['forum_id'], ForumAccess::VIEW)) {
            $_SESSION['flash_error'] = 'Topic not found.';
            redirect(Slug::topicUrl($topic));
        }
        if ($dst && !ForumAccess::allowed($me, (int) $dst['forum_id'], ForumAccess::REPLY)) {
            Guard::forbidden('You cannot merge into a forum where you cannot reply.');
        }
        $res = Topic::merge($id, $targetId, (int) $me['id']);
        if (!$res['ok']) {
            $_SESSION['flash_error'] = $res['error'];
            redirect(Slug::topicUrl($topic));
        }
        $_SESSION['flash_ok'] = 'Topics merged.';
        redirect($dst ? Slug::topicUrl($dst) : '/');
    }

    public function editPostForm(int $postId): void
    {
        Guard::requireLogin('/post/' . $postId . '/edit');
        $post = \RetroBB\Models\Post::find($postId);
        if (!$post || \RetroBB\Models\Post::isHiddenFromViewer($post)) {
            Guard::notFound('/post/' . $postId . '/edit');
        }
        ForumAccess::requireView(Auth::user(), (int) $post['forum_id'], '/post/' . $postId . '/edit');
        $allowed = Moderation::postActionError($post, 'edit', (int) $post['locked'] === 1);
        if ($allowed !== null) {
            Guard::forbidden($allowed);
        }
        View::render('topic/edit', ['post' => $post, 'is_first' => $postId === Topic::firstPostId((int) $post['topic_id']), 'pageTitle' => 'Edit post — ' . board_name(), 'error' => null]);
    }

    public function editPostSubmit(int $postId): void
    {
        Guard::requireLogin('/post/' . $postId . '/edit');
        $post = \RetroBB\Models\Post::find($postId);
        if (!$post || \RetroBB\Models\Post::isHiddenFromViewer($post)) {
            Guard::notFound('/post/' . $postId . '/edit');
        }
        ForumAccess::requireView(Auth::user(), (int) $post['forum_id'], '/post/' . $postId . '/edit');
        $isFirst = $postId === Topic::firstPostId((int) $post['topic_id']);
        $allowed = Moderation::postActionError($post, 'edit', (int) $post['locked'] === 1);
        if ($allowed !== null) {
            Guard::forbidden($allowed);
        }
        Guard::csrf(Slug::topicUrl(['id' => $post['topic_id'], 'title' => $post['topic_slug']]) . '#p' . $postId);
        $body = trim((string) ($_POST['body'] ?? ''));
        if (mb_strlen($body) < 2 || mb_strlen($body) > 20000) {
            View::render('topic/edit', ['post' => $post, 'is_first' => $isFirst, 'pageTitle' => 'Edit post', 'error' => 'Post is too short or too long.']);
            return;
        }
        if ($isFirst && isset($_POST['title'])) {
            $res = Topic::retitle((int) $post['topic_id'], (string) $_POST['title']);
            if (!$res['ok']) {
                View::render('topic/edit', ['post' => $post, 'is_first' => $isFirst, 'pageTitle' => 'Edit post', 'error' => $res['error']]);
                return;
            }
            \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'retitle', 'topic', (int) $post['topic_id'], mb_substr((string) $_POST['title'], 0, 150));
            $post['topic_slug'] = \RetroBB\Core\Slug::make((string) $_POST['title']);
        }
        \RetroBB\Core\PostBody::update($postId, $body);
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'edit', 'post', $postId, "topic {$post['topic_id']}");
        redirect(Slug::topicUrl(['id' => $post['topic_id'], 'title' => $post['topic_slug']]) . '#p' . $postId);
    }

    public function deletePost(int $postId): void
    {
        // Static next: a guest must not learn a hidden topic slug/title or
        // whether the post exists before authentication.
        Guard::requireLogin('/');
        $post = \RetroBB\Models\Post::find($postId);
        if (!$post || \RetroBB\Models\Post::isHiddenFromViewer($post)) {
            Guard::notFound('/post/' . $postId);
        }
        ForumAccess::requireView(Auth::user(), (int) $post['forum_id'], '/post/' . $postId);
        $allowed = Moderation::postActionError($post, 'delete', (int) $post['locked'] === 1);
        if ($allowed !== null) {
            Guard::forbidden($allowed);
        }
        Guard::csrf(Slug::topicUrl(['id' => $post['topic_id'], 'title' => $post['topic_slug']]) . '#p' . $postId);
        $topicId = \RetroBB\Models\Post::hide($postId, (int) Auth::user()['id']);
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'delete', 'post', $postId, "topic {$post['topic_id']}");
        if ($topicId === null) {
            // The opening post anchors its topic, so hiding it hid the topic too.
            \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'delete', 'topic', (int) $post['topic_id'], 'opening post');
            $forum = Board::forum((int) $post['forum_id']);
            redirect($forum ? Slug::forumUrl($forum) : '/');
        }
        $topic = Topic::find($topicId);
        redirect(($topic ? Slug::topicUrl($topic) : '/') . '#reply');
    }

    /** Another staffer's topic is super-admin territory for every destructive
        action: delete, merge and split share this one rule. */
    private static function staffTopicGuard(array $topic, string $verb): void
    {
        if ($err = Moderation::staffTopicError($topic, (int) Auth::user()['id'], Auth::isSuper(), $verb)) {
            Guard::forbidden($err);
        }
    }
}
