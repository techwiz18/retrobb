<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Data export (spec #184, docs/privacy.md): a member's own copy of the
 * personal data the board holds about them, as one JSON document.
 *
 *     if (DataExport::claim($userId)) {            // once per 24 hours
 *         echo DataExport::encode(DataExport::build($userId));
 *     }
 *
 * Contents: the profile, the member's topics and posts (BBCode source),
 * messages they still hold, reactions given, alerts received, drafts,
 * warnings and bans issued against them, and reports they filed.
 *
 * Never included: the password hash and salt, MFA secrets and recovery codes,
 * remember-me tokens and sessions, the mod log, reports filed about them, who
 * issued a warning or ban, and other members' profile data (a message names
 * only the username of the other party).
 *
 * Plugins add sections through the `member_export` filter, which is handed
 * the array of plugin sections and the member id. A callback that throws is
 * skipped and listed under `skipped_plugins` (callback name only: an
 * exception message can carry anything).
 */
final class DataExport
{
    /** Filter: apply_filters('member_export', array $pluginSections, int $userId): array. */
    public const FILTER = 'member_export';

    /** One export per member per this many seconds. */
    public const INTERVAL = 86400;

    /**
     * Record an export for this member now, or refuse when one was made in the
     * last INTERVAL seconds. A single conditional UPDATE, so two simultaneous
     * requests cannot both succeed.
     */
    public static function claim(int $userId, ?int $now = null): bool
    {
        $now ??= time();
        $st = Db::pdo()->prepare('UPDATE users SET last_export_at=? WHERE id=? AND (last_export_at IS NULL OR last_export_at<=?)');
        $st->execute([date('Y-m-d H:i:s', $now), $userId, date('Y-m-d H:i:s', $now - self::INTERVAL)]);
        return $st->rowCount() === 1;
    }

    /** Hand back a claim whose export could not be produced. */
    public static function release(int $userId, ?string $previous): void
    {
        Db::pdo()->prepare('UPDATE users SET last_export_at=? WHERE id=?')->execute([$previous, $userId]);
    }

    /** @return array<string, mixed> */
    public static function build(int $userId): array
    {
        $pdo = Db::pdo();
        $rows = static function (string $sql) use ($pdo, $userId): array {
            $st = $pdo->prepare($sql);
            $st->execute([$userId]);
            return $st->fetchAll();
        };

        $st = $pdo->prepare('SELECT username, email, bio, avatar_kind, avatar_url, avatar_file, user_group, created_at FROM users WHERE id=?');
        $st->execute([$userId]);
        $u = $st->fetch();
        if (!$u) {
            throw new \RuntimeException('No such member.');
        }
        $avatar = '';
        if ($u['avatar_kind'] === 'upload' && preg_match('#^[A-Za-z0-9_-]+\.(jpg|jpeg|png|gif)$#', (string) $u['avatar_file'])) {
            $avatar = url('/avatars/' . $u['avatar_file']);
        } elseif ($u['avatar_kind'] === 'link') {
            $avatar = (string) $u['avatar_url'];
        }

        $export = [
            'exported_at' => date('c'),
            'profile' => [
                'username' => $u['username'],
                'email' => $u['email'],
                'bio' => (string) $u['bio'],
                'avatar_url' => $avatar,
                'joined' => $u['created_at'],
                'group' => $u['user_group'],
            ],
            'topics' => $rows('SELECT id, forum_id, title, created_at, deleted FROM topics WHERE user_id=? ORDER BY id'),
            'posts' => $rows('SELECT id, topic_id, body_bbcode, created_at, edited_at, deleted FROM posts WHERE user_id=? ORDER BY id'),
            'messages' => self::messages($pdo, $userId),
            'reactions' => $rows('SELECT post_id, reaction, created_at FROM post_reactions WHERE user_id=? ORDER BY created_at, post_id'),
            'alerts' => $rows('SELECT type, topic_id, post_id, detail, created_at, read_at FROM notifications WHERE user_id=? ORDER BY id'),
            'drafts' => $rows('SELECT to_name, subject, body_bbcode, created_at, updated_at FROM pm_drafts WHERE user_id=? ORDER BY id'),
            'warnings' => $rows('SELECT reason, topic_id, post_id, created_at FROM warnings WHERE user_id=? ORDER BY id'),
            'bans' => $rows('SELECT reason, created_at, expires_at, lifted_at FROM bans WHERE user_id=? ORDER BY id'),
            'reports' => $rows('SELECT post_id, topic_id, reason, status, created_at FROM reports WHERE reporter_id=? ORDER BY id'),
        ];

        $hooked = Hooks::apply_filters_isolated(self::FILTER, [], $userId);
        $plugins = is_array($hooked['value']) ? $hooked['value'] : [];
        $export['plugins'] = (object) $plugins;
        $export['skipped_plugins'] = array_map(
            static fn(array $f): array => ['callback' => $f['callback']],
            $hooked['failures']
        );
        return $export;
    }

    /** @param array<string, mixed> $export */
    public static function encode(array $export): string
    {
        $json = json_encode(
            $export,
            JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE
            | JSON_INVALID_UTF8_SUBSTITUTE | JSON_PARTIAL_OUTPUT_ON_ERROR
        );
        if ($json === false) {
            throw new \RuntimeException('The export could not be encoded.');
        }
        return $json;
    }

    /** Messages the member still holds, with only the other party's username. */
    private static function messages(\PDO $pdo, int $userId): array
    {
        $st = $pdo->prepare(
            'SELECT m.id, m.sender_id, s.username AS sender, r.username AS recipient, m.subject, m.body_bbcode, m.created_at, m.read_at'
            . ' FROM pms m LEFT JOIN users s ON s.id=m.sender_id LEFT JOIN users r ON r.id=m.recipient_id'
            . ' WHERE (m.sender_id=? AND m.sender_deleted=0) OR (m.recipient_id=? AND m.recipient_deleted=0)'
            . ' ORDER BY m.id'
        );
        $st->execute([$userId, $userId]);
        $out = [];
        foreach ($st->fetchAll() as $m) {
            $sent = (int) $m['sender_id'] === $userId;
            $out[] = [
                'id' => (int) $m['id'],
                'direction' => $sent ? 'sent' : 'received',
                'with' => (string) ($sent ? $m['recipient'] : $m['sender']),
                'subject' => $m['subject'],
                'body_bbcode' => $m['body_bbcode'],
                'created_at' => $m['created_at'],
                'read_at' => $m['read_at'],
            ];
        }
        return $out;
    }
}
