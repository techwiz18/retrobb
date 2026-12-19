<?php
declare(strict_types=1);

namespace RetroBB\Core\Import;

/**
 * MyBB 1.8 reader. What maps and what doesn't:
 * - structure: one `forums` table holds both; type 'c' rows are categories,
 *   type 'f' rows are forums. A forum keeps its nearest forum ancestor as
 *   parent and its nearest category ancestor as category; link forums
 *   (`linkto` set) are skipped and never count as an ancestor; a forum with
 *   no category ancestor is flagged `uncategorised` and lands in "Imported"
 * - users: fetched by their own method (kept apart from structure)
 * - topics: visible only; moved stubs (closed `moved|<id>`) skipped; sticky
 *   and closed carried; posts: visible posts of those topics, by id
 * - skipped: polls, attachments, PMs, bans, avatars, permissions
 */
class Mybb extends Base
{
    public const TABLES = ['users', 'forums', 'threads', 'posts'];

    public function counts(): array
    {
        [$cats, $forums] = $this->fetchStructure();
        $loose = array_filter($forums, static fn (array $f): bool => !empty($f['uncategorised']));
        return [
            'users' => $this->countUsers(),
            // Categories + forums, plus the "Imported" category when needed.
            'forums' => count($cats) + count($forums) + ($loose ? 1 : 0),
            'topics' => $this->countTopics(),
            'posts' => $this->countPosts(),
        ];
    }

    // --- structure -------------------------------------------------------

    /**
     * @return [categories[], forums[]] where a forum carries its nearest
     * forum ancestor (`parentkey`), nearest category (`catkey`) and its forum
     * depth, so nesting survives.
     */
    public function fetchStructure(): array
    {
        $f = $this->table('forums');
        $byId = [];
        $rows = $this->src->query("SELECT fid, name, description, linkto, type, pid FROM $f ORDER BY disporder, fid")->fetchAll();
        foreach ($rows as $r) {
            $byId[(int) $r['fid']] = $r;
        }
        $cats = [];
        $forums = [];
        foreach ($rows as $r) {
            if ((string) $r['type'] === 'c') {
                $cats[] = ['old_id' => (int) $r['fid'], 'title' => mb_substr(trim((string) $r['name']), 0, 190)];
                continue;
            }
            if (self::isLink($r)) {
                continue;
            }
            $parentKey = null;
            $catKey = null;
            $depth = 1;
            $seen = [];
            $p = (int) $r['pid'];
            while ($p > 0 && isset($byId[$p]) && !isset($seen[$p])) {
                $seen[$p] = true;
                if ((string) $byId[$p]['type'] === 'c') {
                    $catKey = $p;
                    break;
                }
                if (!self::isLink($byId[$p])) {
                    $parentKey = $parentKey ?? $p;
                    $depth++;
                }
                $p = (int) $byId[$p]['pid'];
            }
            $forums[] = [
                'old_id' => (int) $r['fid'], 'catkey' => $catKey ?? 0, 'uncategorised' => $catKey === null,
                'parentkey' => $parentKey, 'depth' => $depth,
                'name' => mb_substr(trim((string) $r['name']), 0, 190),
                'desc' => mb_substr(trim((string) ($r['description'] ?? '')), 0, 500),
            ];
        }
        return [$cats, $forums];
    }

    private static function isLink(array $row): bool
    {
        return trim((string) ($row['linkto'] ?? '')) !== '';
    }

    // --- users -------------------------------------------------------------

    /** Primary groups left out: 5 Awaiting Activation, 7 Banned. */
    private const SKIPPED_GROUPS = '5, 7';

    private function countUsers(): int
    {
        return $this->count('SELECT COUNT(*) FROM ' . $this->table('users') . ' WHERE usergroup NOT IN (' . self::SKIPPED_GROUPS . ')');
    }

    /** @return normalized user rows ordered by id. */
    public function fetchUsers(int $off, int $lim): array
    {
        $u = $this->table('users');
        $st = $this->src->prepare(
            "SELECT uid, username, email, password, salt, usergroup, regdate, postnum
             FROM $u WHERE usergroup NOT IN (" . self::SKIPPED_GROUPS . ') ORDER BY uid LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $lim, \PDO::PARAM_INT);
        $st->bindValue(2, $off, \PDO::PARAM_INT);
        $st->execute();
        $out = [];
        foreach ($st->fetchAll() as $r) {
            $gid = (int) $r['usergroup'];
            $out[] = [
                'old_id' => (int) $r['uid'],
                'username' => mb_substr(trim((string) $r['username']), 0, 50),
                'email' => mb_substr(trim((string) $r['email']), 0, 190),
                'passhash' => (string) $r['password'],
                'scheme' => 'mybb',
                'salt' => (string) ($r['salt'] ?? ''),
                // Primary group only: 4 Administrators, 3 Super Moderators, 6 Moderators.
                'group' => self::groupFor($gid === 4, $gid === 3 || $gid === 6),
                'created' => date('Y-m-d H:i:s', max(0, (int) $r['regdate'])),
                'posts' => max(0, (int) $r['postnum']),
            ];
        }
        return $out;
    }

    // --- topics and posts ---------------------------------------------------

    /** SQL fragment: a thread alias that is visible and not a moved stub. */
    private static function liveThread(string $alias): string
    {
        return "$alias.visible=1 AND $alias.closed NOT LIKE 'moved|%'";
    }

    /** MyBB quote dialect → ours: [quote='Bob' pid='1' dateline='2'] -> [quote=Bob]. */
    public static function convertBody(string $text): string
    {
        return (string) preg_replace('/\[quote=([\'"])(.+?)\1[^\]]*\]/i', '[quote=$2]', $text);
    }

    private function countTopics(): int
    {
        return $this->count('SELECT COUNT(*) FROM ' . $this->table('threads') . ' t WHERE ' . self::liveThread('t'));
    }

    /** @return normalized topic rows ordered by id. */
    public function fetchTopics(int $off, int $lim): array
    {
        $st = $this->src->prepare(
            'SELECT t.tid, t.fid, t.subject, t.uid, t.dateline, t.views, t.sticky, t.closed FROM '
            . $this->table('threads') . ' t WHERE ' . self::liveThread('t') . ' ORDER BY t.tid LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $lim, \PDO::PARAM_INT);
        $st->bindValue(2, $off, \PDO::PARAM_INT);
        $st->execute();
        $out = [];
        foreach ($st->fetchAll() as $r) {
            $title = trim((string) $r['subject']);
            $out[] = [
                'old_id' => (int) $r['tid'],
                'forumkey' => (int) $r['fid'],
                'title' => mb_substr($title !== '' ? $title : '(no subject)', 0, 120),
                'pinned' => (int) $r['sticky'] === 1 ? 1 : 0,
                'locked' => (int) $r['closed'] === 1 ? 1 : 0,
                'views' => max(0, (int) $r['views']),
                'created' => date('Y-m-d H:i:s', max(0, (int) $r['dateline'])),
                'starter_old' => (int) $r['uid'],
            ];
        }
        return $out;
    }

    private function countPosts(): int
    {
        return $this->count(
            'SELECT COUNT(*) FROM ' . $this->table('posts') . ' p JOIN ' . $this->table('threads')
            . ' t ON t.tid=p.tid WHERE p.visible=1 AND ' . self::liveThread('t')
        );
    }

    /** @return normalized post rows ordered by id. */
    public function fetchPosts(int $off, int $lim): array
    {
        $st = $this->src->prepare(
            'SELECT p.pid, p.tid, p.uid, p.username, p.dateline, p.subject, p.message FROM '
            . $this->table('posts') . ' p JOIN ' . $this->table('threads')
            . ' t ON t.tid=p.tid WHERE p.visible=1 AND ' . self::liveThread('t') . ' ORDER BY p.pid LIMIT ? OFFSET ?'
        );
        $st->bindValue(1, $lim, \PDO::PARAM_INT);
        $st->bindValue(2, $off, \PDO::PARAM_INT);
        $st->execute();
        $out = [];
        foreach ($st->fetchAll() as $r) {
            $out[] = [
                'old_id' => (int) $r['pid'],
                'topickey' => (int) $r['tid'],
                'author_old' => (int) $r['uid'],
                'guestname' => self::guestLabel((string) ($r['username'] ?? '')),
                'subject' => mb_substr(trim((string) ($r['subject'] ?? '')), 0, 120),
                'body' => self::convertBody((string) $r['message']),
                'created' => date('Y-m-d H:i:s', max(0, (int) $r['dateline'])),
            ];
        }
        return $out;
    }
}
