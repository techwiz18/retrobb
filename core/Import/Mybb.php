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

    /** The source tally is only a seed: the recount makes it match what imported. */
    public const RECOUNT_MEMBER_POSTS = true;

    // MyBB's default primary user groups.
    private const GROUP_SUPER_MOD = 3;
    private const GROUP_ADMIN = 4;
    private const GROUP_AWAITING = 5;
    private const GROUP_MOD = 6;
    private const GROUP_BANNED = 7;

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

    /** Primary groups left out: Awaiting Activation and Banned. */
    private const SKIPPED_GROUPS = self::GROUP_AWAITING . ', ' . self::GROUP_BANNED;

    private function countUsers(): int
    {
        return $this->count('SELECT COUNT(*) FROM ' . $this->table('users') . ' WHERE usergroup NOT IN (' . self::SKIPPED_GROUPS . ')');
    }

    /** @return normalized user rows ordered by id. */
    public function fetchUsers(int $off, int $lim): array
    {
        $u = $this->table('users');
        $out = [];
        foreach ($this->page(
            "SELECT uid, username, email, password, salt, usergroup, regdate, postnum
             FROM $u WHERE usergroup NOT IN (" . self::SKIPPED_GROUPS . ') ORDER BY uid LIMIT ? OFFSET ?',
            $off,
            $lim
        ) as $r) {
            $gid = (int) $r['usergroup'];
            $out[] = [
                'old_id' => (int) $r['uid'],
                'username' => mb_substr(trim((string) $r['username']), 0, 50),
                'email' => mb_substr(trim((string) $r['email']), 0, 190),
                'passhash' => (string) $r['password'],
                'scheme' => 'mybb',
                'salt' => (string) ($r['salt'] ?? ''),
                // Primary group only.
                'group' => self::groupFor(
                    $gid === self::GROUP_ADMIN,
                    $gid === self::GROUP_SUPER_MOD || $gid === self::GROUP_MOD
                ),
                'created' => self::stamp($r['regdate']),
                'posts' => max(0, (int) $r['postnum']),
            ];
        }
        return $out;
    }

    // --- topics and posts ---------------------------------------------------

    /**
     * The forums the run creates, as an SQL list for the preview: a thread
     * outside them (link forum, category, unknown forum) is skipped by the run.
     */
    private function importableForums(): string
    {
        $ids = array_map(static fn (array $f): int => $f['old_id'], $this->fetchStructure()[1]);
        return $ids ? implode(',', $ids) : '0';
    }

    /** SQL fragment: a thread alias that is visible and not a moved stub. */
    private static function liveThread(string $alias): string
    {
        return "$alias.visible=1 AND $alias.closed NOT LIKE 'moved|%'";
    }

    /**
     * MyBB quote dialect → ours: [quote='Bob' pid='1' dateline='2'] -> [quote=Bob].
     * The name ends at its closing quote followed by a ` pid=`/` dateline=`
     * attribute or the closing bracket, so apostrophes, spaces, the other
     * quote character and `]` inside a name survive; brackets are dropped from
     * the name because ours ends at the first `]`. A bare [quote] is untouched.
     */
    public static function convertBody(string $text): string
    {
        return (string) preg_replace_callback(
            '/\[quote=([\'"])(.*?)\1(?:\s+(?:pid|dateline)=[^\]]*)?\]/i',
            static fn (array $m): string => '[quote=' . str_replace([']', '['], '', $m[2]) . ']',
            $text
        );
    }

    private function countTopics(): int
    {
        return $this->count(
            'SELECT COUNT(*) FROM ' . $this->table('threads') . ' t WHERE ' . self::liveThread('t')
            . ' AND t.fid IN (' . $this->importableForums() . ')'
        );
    }

    /** @return normalized topic rows ordered by id. */
    public function fetchTopics(int $off, int $lim): array
    {
        $out = [];
        foreach ($this->page(
            'SELECT t.tid, t.fid, t.subject, t.uid, t.dateline, t.views, t.sticky, t.closed FROM '
            . $this->table('threads') . ' t WHERE ' . self::liveThread('t') . ' ORDER BY t.tid LIMIT ? OFFSET ?',
            $off,
            $lim
        ) as $r) {
            $title = trim((string) $r['subject']);
            $out[] = [
                'old_id' => (int) $r['tid'],
                'forumkey' => (int) $r['fid'],
                'title' => mb_substr($title !== '' ? $title : '(no subject)', 0, 120),
                'pinned' => (int) $r['sticky'] === 1 ? 1 : 0,
                'locked' => (int) $r['closed'] === 1 ? 1 : 0,
                'views' => max(0, (int) $r['views']),
                'created' => self::stamp($r['dateline']),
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
            . ' AND t.fid IN (' . $this->importableForums() . ')'
        );
    }

    /** @return normalized post rows ordered by id. */
    public function fetchPosts(int $off, int $lim): array
    {
        $out = [];
        foreach ($this->page(
            'SELECT p.pid, p.tid, p.uid, p.username, p.dateline, p.subject, p.message FROM '
            . $this->table('posts') . ' p JOIN ' . $this->table('threads')
            . ' t ON t.tid=p.tid WHERE p.visible=1 AND ' . self::liveThread('t') . ' ORDER BY p.pid LIMIT ? OFFSET ?',
            $off,
            $lim
        ) as $r) {
            $out[] = [
                'old_id' => (int) $r['pid'],
                'topickey' => (int) $r['tid'],
                'author_old' => (int) $r['uid'],
                'guestname' => self::guestLabel((string) ($r['username'] ?? '')),
                'subject' => mb_substr(trim((string) ($r['subject'] ?? '')), 0, 120),
                'body' => self::convertBody((string) $r['message']),
                'created' => self::stamp($r['dateline']),
            ];
        }
        return $out;
    }
}
