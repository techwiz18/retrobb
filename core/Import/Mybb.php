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
 * - users, topics, posts: fetched by their own methods below (kept apart so
 *   each can grow without touching the structure code)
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

    // --- topics (extended by the MyBB topics/posts ticket) ----------------

    private function countTopics(): int
    {
        return 0;
    }

    /** @return normalized topic rows ordered by id. */
    public function fetchTopics(int $off, int $lim): array
    {
        return [];
    }

    // --- posts (extended by the MyBB topics/posts ticket) -----------------

    private function countPosts(): int
    {
        return 0;
    }

    /** @return normalized post rows ordered by id. */
    public function fetchPosts(int $off, int $lim): array
    {
        return [];
    }
}
