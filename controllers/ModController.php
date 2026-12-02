<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\Guard;
use RetroBB\Core\Settings;
use RetroBB\Core\View;
use RetroBB\Models\Moderation;
use RetroBB\Models\Topic;

/** Moderator control panel: mod-visible lists. Admins see it too. */
class ModController
{
    /** ModCP home: queue + bans at a glance. */
    public function index(): void
    {
        Guard::requireModerator();
        View::render('mod/index', [
            'openReports' => \RetroBB\Models\Report::openCount(Auth::user()),
            'activeBans' => Moderation::activeBanCount(),
            'pageTitle' => 'ModCP',
        ]);
    }

    /** Ban history with active / lifted / expired status + unban forms. */
    public function bans(): void
    {
        Guard::requireModerator();
        $perPage = 50;
        $page = max(1, (int) ($_GET['page'] ?? 1));
        $pages = max(1, (int) ceil(Moderation::banCount() / $perPage));
        if ($page > $pages) {
            $page = $pages;
        }
        View::render('mod/bans', [
            'bans' => Moderation::banPage($page, $perPage),
            'page' => $page,
            'pages' => $pages,
            'pageTitle' => 'ModCP — Bans',
        ]);
    }

    /**
     * Bulk topic actions (#66), step one: show the chosen topics and the
     * destination picker so nothing is applied by a stray click.
     */
    public function bulkForm(): void
    {
        Guard::requireModerator();
        $return = Guard::localPath((string) ($_GET['return'] ?? ''), '/');
        $action = (string) ($_GET['action'] ?? '');
        $topics = self::bulkSelection($_GET['topic_ids'] ?? [], $action, $return);
        View::render('mod/bulk', [
            'topics' => $topics,
            'action' => $action,
            // Only destinations this actor may start topics in (#64).
            'cats' => $action === 'move' ? ForumAccess::visibleIndex(Auth::user(), ForumAccess::START) : [],
            'return' => $return,
            'pageTitle' => 'Bulk action — ' . board_name(),
        ]);
    }

    /** Step two: apply the batch in one transaction and report each topic. */
    public function bulkSubmit(): void
    {
        Guard::requireModerator();
        $return = Guard::localPath((string) ($_POST['return'] ?? ''), '/');
        Guard::csrf($return);
        $action = (string) ($_POST['action'] ?? '');
        $topics = self::bulkSelection($_POST['topic_ids'] ?? [], $action, $return);
        $destId = 0;
        if ($action === 'move') {
            $destId = (int) ($_POST['forum_id'] ?? 0);
            if (!ForumAccess::allowed(Auth::user(), $destId, ForumAccess::START)) {
                Guard::forbidden('You cannot move topics into that forum.');
            }
        }
        $res = Moderation::bulkTopics(array_map(fn(array $t): int => (int) $t['id'], $topics), $action, $destId);
        $lines = array_map(
            fn(array $r): string => $r['title'] . ': ' . $r['message'],
            $res['results']
        );
        $summary = ($res['ok'] ? '' : $res['error'] . ' Nothing was changed. ') . implode('; ', $lines);
        Guard::flashThenReturn($return, mb_substr($summary, 0, 1000), $res['ok']);
    }

    /**
     * Limits shared by both steps: capped to one page, a known action, at
     * least one topic, and every chosen topic visible to the actor.
     *
     * @return array<int, array> topic rows in posted order
     */
    private static function bulkSelection(mixed $raw, string $action, string $back): array
    {
        $ids = array_values(array_unique(array_map('intval', (array) $raw)));
        $cap = Settings::int('topics_per_page');
        if (count($ids) > $cap) {
            Guard::forbidden('Select at most ' . $cap . ' topics at once.');
        }
        if (!$ids) {
            Guard::flashThenReturn($back, 'Select at least one topic.');
        }
        if (!in_array($action, Moderation::BULK_ACTIONS, true)) {
            Guard::flashThenReturn($back, 'Pick an action for the selected topics.');
        }
        $topics = [];
        foreach ($ids as $id) {
            $topic = Topic::find($id);
            if (!$topic) {
                Guard::notFound('/mod/topics/bulk');
            }
            ForumAccess::requireView(Auth::user(), (int) $topic['forum_id'], '/mod/topics/bulk');
            $topics[] = $topic;
        }
        return $topics;
    }
}
