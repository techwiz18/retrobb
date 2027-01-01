<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\Guard;
use RetroBB\Core\Slug;
use RetroBB\Models\Notification;
use RetroBB\Models\Post;
use RetroBB\Models\Reaction;
use RetroBB\Models\Topic;

class ReactionController
{
    public function toggle(int $postId): void
    {
        Guard::requireFeature('reactions', '/post/' . $postId . '/react');
        // Static next: a guest must not learn a hidden topic slug/title or
        // whether the post exists before authentication.
        Guard::requireLogin('/');
        $post = Post::find($postId);
        if (!$post || Post::isHiddenFromViewer($post)) {
            // The same answer as a post in a hidden forum.
            Guard::notFound('/post/' . $postId . '/react');
        }
        $topic = Topic::find((int) $post['topic_id']);
        $back = ($topic ? Slug::topicUrl($topic) : '/') . '#p' . $postId;
        if ($topic) {
            ForumAccess::requireView(Auth::user(), (int) $topic['forum_id'], '/post/' . $postId . '/react');
        }
        Guard::csrf($back);
        $me = (int) Auth::user()['id'];
        $res = Reaction::toggle($postId, $me, (string) ($_POST['reaction'] ?? 'like'));
        // Notify only on a fresh add, not on removal or kind-switching,
        // so toggling between reactions doesn't spam the author's alerts.
        if (($res['action'] ?? '') === 'added' && (int) $post['user_id'] !== $me) {
            Notification::create((int) $post['user_id'], $me, 'reaction', (int) $post['topic_id'], $postId);
        }
        // In-place update: forum.js posts with this field and repaints the
        // counts from the reply, so the page neither reloads nor jumps.
        if (($_POST['inplace'] ?? '') === '1') {
            header('Content-Type: application/json');
            header('Cache-Control: no-store');
            echo json_encode(['counts' => Reaction::countsForPosts([$postId])[$postId] ?? new \stdClass()]);
            return;
        }
        // No-JS fallback: land on the same page of the topic, not page one.
        $pg = (int) ($_POST['page'] ?? 1);
        redirect(($topic ? Slug::topicUrl($topic) : '/') . ($pg > 1 ? '?page=' . $pg : '') . '#p' . $postId);
    }
}
