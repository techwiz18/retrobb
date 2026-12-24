<?php
declare(strict_types=1);

namespace RetroBB\Controllers\Admin;

use RetroBB\Core\Db;
use RetroBB\Core\ForumAccess;
use RetroBB\Core\Guard;
use RetroBB\Core\View;
use RetroBB\Core\Auth;

/** Forum/category structure: the only AdminCP module that writes board
 *  layout (issue #47). */
class StructureAdminController
{
    /** Categories each with a tree of forums (children keyed). */
    private function cats(): array
    {
        return \RetroBB\Models\Board::index();
    }

    /** Every forum root-first with its depth, for parent pickers. */
    private function flatForums(): array
    {
        $all = [];
        foreach ($this->cats() as $c) {
            array_push($all, ...\RetroBB\Models\Board::flatten($c['forums']));
        }
        return $all;
    }

    /** Parent candidates: every forum except $id and its descendants. */
    private function parentOptions(int $id): array
    {
        $blocked = array_merge([$id], \RetroBB\Models\Board::descendantIds($id));
        return array_values(array_filter(
            $this->flatForums(),
            fn(array $f): bool => !in_array((int) $f['id'], $blocked, true)
        ));
    }

    public function structurePage(): void
    {
        Guard::requireAdmin();
        View::render('admin/structure', [
            'cats' => $this->cats(), 'parents' => $this->flatForums(),
            'pageTitle' => 'Structure — AdminCP',
        ]);
    }

    public function addForum(): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $res = \RetroBB\Models\Board::addForum(
            (int) ($_POST['category_id'] ?? 0),
            (string) ($_POST['name'] ?? ''),
            (string) ($_POST['description'] ?? ''),
            (int) ($_POST['parent_id'] ?? 0)
        );
        if (!$res['ok']) {
            Guard::flashThenReturn('/admin/structure', $res['error']);
        }
        redirect('/admin/structure');
    }

    public function addCategory(): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $title = trim((string) ($_POST['title'] ?? ''));
        if ($title !== '') {
            Db::pdo()->prepare('INSERT INTO categories (title, sort) VALUES (?,0)')->execute([$title]);
        }
        redirect('/admin/structure');
    }

    public function moveCategory(int $id, string $dir): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        \RetroBB\Models\Board::moveCategory($id, $dir === 'up' ? -1 : 1);
        redirect('/admin/structure');
    }

    public function moveForum(int $id, string $dir): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        \RetroBB\Models\Board::moveForum($id, $dir === 'up' ? -1 : 1);
        redirect('/admin/structure');
    }

    public function editCategoryForm(int $id): void
    {
        Guard::requireAdmin();
        $cat = \RetroBB\Models\Board::category($id);
        if (!$cat) {
            Guard::notFound('/admin/category/' . $id . '/edit');
        }
        View::render('admin/edit-category', ['cat' => $cat, 'error' => null, 'pageTitle' => 'Edit category — AdminCP']);
    }

    public function renameCategory(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $res = \RetroBB\Models\Board::renameCategory($id, (string) ($_POST['title'] ?? ''));
        if (!$res['ok']) {
            $cat = \RetroBB\Models\Board::category($id);
            if (!$cat) {
                redirect('/admin/structure');
            }
            View::render('admin/edit-category', ['cat' => $cat, 'error' => $res['error'], 'pageTitle' => 'Edit category']);
            return;
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'rename', 'category', $id, mb_substr(trim((string) ($_POST['title'] ?? '')), 0, 150));
        $_SESSION['flash_ok'] = 'Category renamed.';
        redirect('/admin/structure');
    }

    public function deleteCategory(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $cat = \RetroBB\Models\Board::category($id);
        $res = \RetroBB\Models\Board::deleteCategory($id);
        if (!$res['ok']) {
            Guard::flashThenReturn('/admin/structure', $res['error']);
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'delete', 'category', $id, $cat ? mb_substr($cat['title'], 0, 150) : '');
        $_SESSION['flash_ok'] = 'Category deleted.';
        redirect('/admin/structure');
    }

    public function editForumForm(int $id): void
    {
        Guard::requireAdmin();
        $forum = \RetroBB\Models\Board::forum($id);
        if (!$forum) {
            Guard::notFound('/admin/forum/' . $id . '/edit');
        }
        View::render('admin/edit-forum', [
            'forum' => $forum, 'cats' => $this->cats(), 'parents' => $this->parentOptions($id),
            'error' => null, 'pageTitle' => 'Edit forum — AdminCP',
        ]);
    }

    public function permissionsForm(int $id): void
    {
        Guard::requireAdmin();
        $forum = \RetroBB\Models\Board::forum($id);
        if (!$forum) {
            Guard::notFound('/admin/forum/' . $id . '/permissions');
        }
        View::render('admin/forum-permissions', [
            'forum' => $forum,
            'overrides' => ForumAccess::overrides($id),
            'pageTitle' => 'Forum permissions — AdminCP',
        ]);
    }

    public function savePermissions(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin/forum/' . $id . '/permissions');
        if (!\RetroBB\Models\Board::forum($id)) {
            Guard::flashThenReturn('/admin/structure', 'Forum not found.');
        }
        $this->permissionsSaved($id, ForumAccess::save($id, $_POST), 'Forum permissions saved.');
    }

    public function staffOnlyPosting(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin/forum/' . $id . '/permissions');
        if (!\RetroBB\Models\Board::forum($id)) {
            Guard::flashThenReturn('/admin/structure', 'Forum not found.');
        }
        $kept = ForumAccess::saveStaffOnlyPosting($id);
        $effective = ForumAccess::matrix($id);
        $blocked = [];
        foreach (['mod' => 'Mod', 'admin' => 'Admin'] as $group => $name) {
            if (!$effective[$group][ForumAccess::START]) {
                $blocked[] = $name;
            }
        }
        if (!$blocked) {
            $this->permissionsSaved($id, $kept, 'Staff-only posting set.');
            return;
        }
        $who = implode(' and ', $blocked);
        $this->permissionsSaved($id, $kept, 'Member is now blocked, but ' . $who
            . ' still cannot start topics here, because this forum already blocks them.'
            . ' Set “Start topics” to Allow for ' . $who . ' and press Save permissions.', false);
    }

    /** Log what the forum now stores and return to its permissions page. */
    private function permissionsSaved(int $id, array $kept, string $flash, bool $ok = true): void
    {
        \RetroBB\Core\Modlog::log(
            (int) Auth::user()['id'],
            'permissions',
            'forum',
            $id,
            $kept ? implode(', ', $kept) : 'all groups inherit'
        );
        $_SESSION[$ok ? 'flash_ok' : 'flash_error'] = $flash;
        redirect('/admin/forum/' . $id . '/permissions');
    }

    public function renameForum(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $res = \RetroBB\Models\Board::renameForum(
            $id,
            (string) ($_POST['name'] ?? ''),
            (string) ($_POST['description'] ?? ''),
            (int) ($_POST['category_id'] ?? 0),
            (int) ($_POST['parent_id'] ?? 0)
        );
        if (!$res['ok']) {
            $forum = \RetroBB\Models\Board::forum($id);
            if (!$forum) {
                redirect('/admin/structure');
            }
            View::render('admin/edit-forum', [
                'forum' => $forum, 'cats' => $this->cats(), 'parents' => $this->parentOptions($id),
                'error' => $res['error'], 'pageTitle' => 'Edit forum',
            ]);
            return;
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'rename', 'forum', $id, mb_substr(trim((string) ($_POST['name'] ?? '')), 0, 150));
        $_SESSION['flash_ok'] = 'Forum saved.';
        redirect('/admin/structure');
    }

    public function deleteForum(int $id): void
    {
        Guard::requireAdmin();
        Guard::csrf('/admin');
        $forum = \RetroBB\Models\Board::forum($id);
        $res = \RetroBB\Models\Board::deleteForum($id);
        if (!$res['ok']) {
            Guard::flashThenReturn('/admin/structure', $res['error']);
        }
        \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'delete', 'forum', $id, $forum ? mb_substr($forum['name'], 0, 150) : '');
        $_SESSION['flash_ok'] = 'Forum deleted.';
        redirect('/admin/structure');
    }
}
