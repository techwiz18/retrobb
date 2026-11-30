<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\Guard;
use RetroBB\Core\View;
use RetroBB\Models\Pm;

class PmController
{
    /** Counts for the Inbox/Sent/Drafts/Trash tabs. */
    private function tabs(int $me): array
    {
        return [
            'unread' => Pm::unreadCount($me),
            'sent' => Pm::sentCount($me),
            'drafts' => Pm::draftsCount($me),
            'trash' => Pm::trashCount($me),
        ];
    }

    public function inbox(): void
    {
        Guard::requireFeature('pms', '/pm');
        Guard::requireLogin('/pm');
        $me = (int) Auth::user()['id'];
        $page = max(1, (int) ($_GET['page'] ?? 1));
        $data = Pm::inbox($me, $page);
        $pages = max(1, (int) ceil($data['total'] / 25));
        page_users('messages', array_column($data['items'], 'sender_id'));
        View::render('pm/index', [
            'items' => $data['items'], 'total' => $data['total'],
            'page' => $page, 'pages' => $pages, 'tabs' => $this->tabs($me),
            'pageTitle' => 'Private messages — ' . board_name(),
        ]);
    }

    public function sent(): void
    {
        Guard::requireFeature('pms', '/pm/sent');
        Guard::requireLogin('/pm/sent');
        $me = (int) Auth::user()['id'];
        $page = max(1, (int) ($_GET['page'] ?? 1));
        $data = Pm::outbox($me, $page);
        $pages = max(1, (int) ceil($data['total'] / 25));
        page_users('messages', array_column($data['items'], 'recipient_id'));
        View::render('pm/sent', [
            'items' => $data['items'], 'total' => $data['total'],
            'page' => $page, 'pages' => $pages, 'tabs' => $this->tabs($me),
            'pageTitle' => 'Sent messages — ' . board_name(),
        ]);
    }

    public function trash(): void
    {
        Guard::requireFeature('pms', '/pm/trash');
        Guard::requireLogin('/pm/trash');
        $me = (int) Auth::user()['id'];
        $page = max(1, (int) ($_GET['page'] ?? 1));
        $data = Pm::trash($me, $page);
        $pages = max(1, (int) ceil($data['total'] / 25));
        $visible = [];
        foreach ($data['items'] as $m) {
            // The trash row shows the other party, same rule the view uses.
            $visible[] = (int) $m['sender_id'] === $me ? $m['recipient_id'] : $m['sender_id'];
        }
        page_users('messages', $visible);
        View::render('pm/trash', [
            'items' => $data['items'], 'total' => $data['total'],
            'page' => $page, 'pages' => $pages, 'tabs' => $this->tabs($me), 'me' => $me,
            'pageTitle' => 'Deleted messages — ' . board_name(),
        ]);
    }

    public function show(int $id): void
    {
        Guard::requireFeature('pms', '/pm/' . $id);
        Guard::requireLogin('/pm/' . $id);
        $me = (int) Auth::user()['id'];
        $pm = Pm::findFor($id, $me);
        if (!$pm) {
            Guard::notFound('/pm/' . $id);
        }
        if ((int) $pm['recipient_id'] === $me) {
            Pm::markRead($id, $me);
        }
        $parent = null;
        if (!empty($pm['reply_to_id'])) {
            $parent = Pm::findFor((int) $pm['reply_to_id'], $me);
        }
        $otherName = (int) $pm['sender_id'] === $me ? $pm['recipient_name'] : $pm['sender_name'];
        $replies = Pm::replies($id, $me);
        page_users('messages', array_merge(
            [$pm['sender_id'], $pm['recipient_id']],
            $parent ? [$parent['sender_id']] : [],
            array_column($replies, 'sender_id'),
        ));
        View::render('pm/show', [
            'pm' => $pm, 'parent' => $parent, 'replies' => $replies, 'otherName' => $otherName,
            'pageTitle' => 'PM — ' . board_name(),
        ]);
    }

    public function delete(int $id): void
    {
        Guard::requireFeature('pms', '/pm/' . $id);
        Guard::requireLogin('/pm');
        Guard::csrf('/pm');
        $me = (int) Auth::user()['id'];
        if (Pm::deleteFor($id, $me)) {
            $_SESSION['flash_ok'] = 'Message deleted.';
        }
        redirect('/pm');
    }

    public function newForm(): void
    {
        Guard::requireFeature('pms', '/pm/new');
        Guard::requireLogin('/pm/new');
        $me = (int) Auth::user()['id'];
        $to = trim((string) ($_GET['to'] ?? ''));
        $subject = '';
        $body = '';
        $replyTo = max(0, (int) ($_GET['reply_to'] ?? 0));
        if ($replyTo > 0) {
            $parent = Pm::findFor($replyTo, $me);
            if ($parent) {
                $to = (int) $parent['sender_id'] === $me ? $parent['recipient_name'] : $parent['sender_name'];
                $subject = (string) $parent['subject'];
                if (!preg_match('/^re:/i', $subject)) {
                    $subject = 'Re: ' . $subject;
                }
                $quoted = \RetroBB\Core\BBCode::stripQuotes((string) $parent['body_bbcode']);
                $body = '[quote=' . (string) $parent['sender_name'] . ']' . $quoted . "[/quote]\n\n";
            } else {
                $replyTo = 0;
            }
        }
        View::render('pm/new', [
            'to' => $to, 'subject' => $subject, 'body' => $body, 'reply_to' => $replyTo, 'error' => null,
            'pageTitle' => 'New message — ' . board_name(),
        ]);
    }

    public function newSubmit(): void
    {
        Guard::requireFeature('pms', '/pm/new');
        Guard::requireLogin('/pm/new');
        Guard::csrf('/pm/new');
        $me = (int) Auth::user()['id'];
        $toName = trim((string) ($_POST['to'] ?? ''));
        $replyTo = max(0, (int) ($_POST['reply_to'] ?? 0));
        $input = $_POST;
        $compose = function ($error) use ($toName, $replyTo, $input) {
            return [
                'to' => $toName,
                'subject' => (string) ($input['subject'] ?? ''),
                'body' => (string) ($input['body'] ?? ''),
                'reply_to' => $replyTo,
                'error' => $error,
                'pageTitle' => 'New message',
            ];
        };
        // "Save draft" keeps the half-written message (and its reply link).
        if (isset($_POST['save'])) {
            $res = Pm::saveDraft($me, $toName, (string) ($_POST['subject'] ?? ''), (string) ($_POST['body'] ?? ''), 0, $replyTo);
            if (!$res['ok']) {
                View::render('pm/new', $compose($res['error']));
                return;
            }
            $_SESSION['flash_ok'] = 'Draft saved.';
            redirect('/pm/draft/' . $res['id']);
        }
        Guard::requireVerified();
        $to = Pm::resolveRecipient($toName);
        if (!$to) {
            View::render('pm/new', $compose('Recipient not found.'));
            return;
        }
        $res = Pm::send($me, (int) $to['id'], (string) ($_POST['subject'] ?? ''), (string) ($_POST['body'] ?? ''), $replyTo);
        if (!$res['ok']) {
            View::render('pm/new', $compose($res['error']));
            return;
        }
        $_SESSION['flash_ok'] = 'Message sent.';
        redirect('/pm/' . $res['id']);
    }

    public function drafts(): void
    {
        Guard::requireFeature('pms', '/pm/drafts');
        Guard::requireLogin('/pm/drafts');
        $me = (int) Auth::user()['id'];
        View::render('pm/drafts', [
            'items' => Pm::drafts($me), 'tabs' => $this->tabs($me),
            'pageTitle' => 'Drafts — ' . board_name(),
        ]);
    }

    public function draftForm($id = null): void
    {
        Guard::requireFeature('pms', '/pm/draft');
        Guard::requireLogin($id ? '/pm/draft/' . (int) $id : '/pm/draft/new');
        $me = (int) Auth::user()['id'];
        $draft = $id ? Pm::findDraft((int) $id, $me) : null;
        if ($id && !$draft) {
            Guard::notFound('/pm/draft/' . (int) $id);
        }
        $blank = ['id' => 0, 'to_name' => trim((string) ($_GET['to'] ?? '')), 'subject' => '', 'body_bbcode' => '', 'reply_to_id' => 0];
        View::render('pm/draft', [
            'draft' => $draft ? $draft : $blank,
            'error' => null,
            'pageTitle' => ($draft ? 'Edit draft' : 'New draft') . ' — ' . board_name(),
        ]);
    }

    /** Save (or send) a draft. Two submit buttons: "Save draft" and "Send". */
    public function draftSubmit($id = null): void
    {
        Guard::requireFeature('pms', '/pm/draft');
        Guard::requireLogin($id ? '/pm/draft/' . (int) $id : '/pm/draft/new');
        Guard::csrf($id ? '/pm/draft/' . (int) $id : '/pm/draft/new');
        $me = (int) Auth::user()['id'];
        $draftId = $id ? (int) $id : 0;
        $draftReplyTo = max(0, (int) ($_POST['reply_to'] ?? 0));
        $input = $_POST;
        $vars = [
            'draft' => [
                'id' => $draftId,
                'to_name' => (string) ($input['to'] ?? ''),
                'subject' => (string) ($input['subject'] ?? ''),
                'body_bbcode' => (string) ($input['body'] ?? ''),
                'reply_to_id' => $draftReplyTo,
            ],
            'error' => null,
            'pageTitle' => 'Draft — ' . board_name(),
        ];
        $send = ($_POST['send'] ?? '') !== '';
        if ($send) {
            Guard::requireVerified();
            $to = Pm::resolveRecipient((string) ($_POST['to'] ?? ''));
            if (!$to) {
                $vars['error'] = 'Recipient not found.';
                View::render('pm/draft', $vars);
                return;
            }
            $res = Pm::send($me, (int) $to['id'], (string) ($_POST['subject'] ?? ''), (string) ($_POST['body'] ?? ''), $draftReplyTo);
            if (!$res['ok']) {
                $vars['error'] = $res['error'];
                View::render('pm/draft', $vars);
                return;
            }
            if ($draftId) {
                Pm::discardDraft($draftId, $me);
            }
            $_SESSION['flash_ok'] = 'Message sent.';
            redirect('/pm/' . $res['id']);
        }
        $res = Pm::saveDraft($me, (string) ($_POST['to'] ?? ''), (string) ($_POST['subject'] ?? ''), (string) ($_POST['body'] ?? ''), $draftId, $draftReplyTo);
        if (!$res['ok']) {
            $vars['error'] = $res['error'];
            View::render('pm/draft', $vars);
            return;
        }
        $_SESSION['flash_ok'] = 'Draft saved.';
        redirect('/pm/draft/' . $res['id']);
    }

    public function draftDiscard(int $id): void
    {
        Guard::requireFeature('pms', '/pm/draft');
        Guard::requireLogin('/pm/drafts');
        Guard::csrf('/pm/drafts');
        Pm::discardDraft($id, (int) Auth::user()['id']);
        $_SESSION['flash_ok'] = 'Draft discarded.';
        redirect('/pm/drafts');
    }
}
