<?php
declare(strict_types=1);
// Release-hook: POST /release-hook accepts finished announcement copy from
// the RetroBB release session and posts it as the configured author in the
// configured forum, recording repo+tag atomically so a repeat is 409.
// Live-only site plugin (never on main or in release zips). See docs/security/
// release-hook.md on main and README.md beside this file.

use RetroBB\Core\Db;
use RetroBB\Core\Guard;
use RetroBB\Core\Hooks;
use RetroBB\Core\Slug;
use RetroBB\Models\Topic;
use RetroBB\Models\User;

Hooks::add_action('routes', static function ($r): void {
    $r->post('#^/release-hook$#', static function (): void {
        $send = static function (int $status, array $body, array $headers = []): void {
            http_response_code($status);
            header('Content-Type: application/json; charset=utf-8');
            foreach ($headers as $name => $value) {
                header($name . ': ' . $value);
            }
            echo json_encode($body, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        };
        $invalid = static function (string $field) use ($send): void {
            $send(422, ['ok' => false, 'error' => 'invalid_input', 'field' => $field]);
        };
        $rateLimited = static function (int $wait) use ($send): void {
            $send(429, ['ok' => false, 'error' => 'rate_limited', 'retry_after' => $wait],
                ['Retry-After' => (string) $wait]);
        };

        // Kill switch: no settings block or no secret means the route does not
        // exist (the same 404 HTML a disabled plugin produces).
        $settings = config_value('release_hook');
        $secret = is_array($settings) && is_string($settings['secret'] ?? null) ? $settings['secret'] : '';
        if (!is_array($settings) || $secret === '') {
            Guard::notFound('/release-hook');
        }

        // Setup-first: fail closed before reading the request or checking the
        // secret, so the rollout probes prove the hook is fully installed.
        try {
            $authorName = is_string($settings['author'] ?? null) ? trim($settings['author']) : '';
            $author = $authorName !== '' ? User::findByUsername($authorName) : null;
            if ($author === null || (string) ($author['user_group'] ?? '') === 'deleted') {
                error_log('release-hook: configured author is missing or invalid');
                $send(500, ['ok' => false, 'error' => 'server_error']);
                return;
            }
            $userId = (int) $author['id'];

            try {
                Db::pdo()->query('SELECT 1 FROM release_hook_announcements LIMIT 1');
            } catch (\Throwable) {
                error_log('release-hook: record table is missing; run database updates');
                $send(500, ['ok' => false, 'error' => 'server_error']);
                return;
            }

            if (canonical_absolute_url('/') === '') {
                error_log('release-hook: board_url is missing or not absolute');
                $send(500, ['ok' => false, 'error' => 'server_error']);
                return;
            }

            $forums = $settings['forums'] ?? null;
            $forumIds = [];
            $forumsOk = is_array($forums) && $forums !== [];
            if ($forumsOk) {
                $forumCheck = Db::pdo()->prepare('SELECT id FROM forums WHERE id=?');
                foreach ($forums as $repoKey => $forumId) {
                    if (!is_string($repoKey) || trim($repoKey) === '') {
                        $forumsOk = false;
                        break;
                    }
                    $fid = is_int($forumId)
                        ? $forumId
                        : (is_string($forumId) && ctype_digit($forumId) ? (int) $forumId : 0);
                    if ($fid <= 0) {
                        $forumsOk = false;
                        break;
                    }
                    $forumCheck->execute([$fid]);
                    if ($forumCheck->fetchColumn() === false) {
                        $forumsOk = false;
                        break;
                    }
                    $forumIds[$repoKey] = $fid;
                }
            }
            if (!$forumsOk) {
                error_log('release-hook: a configured forum is missing');
                $send(500, ['ok' => false, 'error' => 'server_error']);
                return;
            }
        } catch (\Throwable $e) {
            error_log('release-hook: setup failed: ' . $e->getMessage());
            $send(500, ['ok' => false, 'error' => 'server_error']);
            return;
        }

        // Authentication: dedicated shared-secret header, constant-time compare.
        $sent = $_SERVER['HTTP_X_RELEASE_HOOK_SECRET'] ?? '';
        if (!is_string($sent) || !hash_equals($secret, $sent)) {
            $send(403, ['ok' => false, 'error' => 'forbidden']);
            return;
        }

        $raw = (string) file_get_contents('php://input');
        try {
            $in = json_decode($raw, false, 512, JSON_THROW_ON_ERROR);
        } catch (\JsonException) {
            $send(400, ['ok' => false, 'error' => 'bad_json']);
            return;
        }
        if (!$in instanceof \stdClass) {
            $send(400, ['ok' => false, 'error' => 'bad_json']);
            return;
        }

        $repo = property_exists($in, 'repo') ? $in->repo : null;
        if (!is_string($repo) || $repo === '' || !array_key_exists($repo, $forumIds)) {
            $invalid('repo');
            return;
        }
        $tag = property_exists($in, 'tag') ? $in->tag : null;
        if (!is_string($tag)) {
            $invalid('tag');
            return;
        }
        $tag = trim($tag);
        if ($tag === '' || mb_strlen($tag) > 100) {
            $invalid('tag');
            return;
        }
        $title = property_exists($in, 'title') ? $in->title : null;
        if (!is_string($title)) {
            $invalid('title');
            return;
        }
        $title = trim($title);
        if (mb_strlen($title) < 3 || mb_strlen($title) > 120) {
            $invalid('title');
            return;
        }
        $bbcode = property_exists($in, 'bbcode') ? $in->bbcode : null;
        if (!is_string($bbcode)) {
            $invalid('bbcode');
            return;
        }
        $bbcode = trim($bbcode);
        if (mb_strlen($bbcode) < 2 || mb_strlen($bbcode) > 20000) {
            $invalid('bbcode');
            return;
        }

        $pdo = Db::pdo();
        $find = $pdo->prepare('SELECT topic_id, topic_url FROM release_hook_announcements WHERE repo=? AND tag=?');
        $find->execute([$repo, $tag]);
        $existing = $find->fetch();
        $already = static function (array $row) use ($send): void {
            $send(409, [
                'ok' => false,
                'error' => 'already_announced',
                'topic_id' => (int) $row['topic_id'],
                'url' => (string) $row['topic_url'],
            ]);
        };
        $sendIfDuplicate = static function () use ($find, $repo, $tag, $already): bool {
            $find->execute([$repo, $tag]);
            $row = $find->fetch();
            if ($row === false) {
                return false;
            }
            $already($row);
            return true;
        };

        // Duplicate check comes before the flood window: a quick retry is 409.
        if ($existing !== false) {
            $already($existing);
            return;
        }

        $wait = Topic::floodWait($userId, false);
        if ($wait > 0) {
            // A concurrent winner can commit between the duplicate check and
            // the flood query; report that as 409, not 429.
            if ($sendIfDuplicate()) {
                return;
            }
            $rateLimited($wait);
            return;
        }

        $duplicate = false;
        $result = null;
        try {
            $result = Db::transact(function () use ($pdo, $repo, $tag, $title, $bbcode, $forumIds, $userId, &$duplicate): ?array {
                try {
                    $pdo->prepare('INSERT INTO release_hook_announcements (repo, tag, topic_id, topic_url, created_at) '
                        . "VALUES (?, ?, 0, '', ?)")
                        ->execute([$repo, $tag, date('Y-m-d H:i:s')]);
                } catch (\PDOException $e) {
                    if ((int) ($e->errorInfo[1] ?? 0) === 1062) {
                        $duplicate = true;
                        return null;
                    }
                    throw $e;
                }
                $created = Topic::create($forumIds[$repo], $userId, $title, $bbcode);
                if (empty($created['ok'])) {
                    throw new \RuntimeException((string) ($created['error'] ?? 'Topic::create failed'));
                }
                $topic = $created['topic'];
                $topicId = (int) $topic['id'];
                $topicUrl = canonical_absolute_url(Slug::topicUrl($topic));
                if ($topicUrl === '') {
                    throw new \RuntimeException('board_url is not configured');
                }
                $pdo->prepare('UPDATE release_hook_announcements SET topic_id=?, topic_url=? WHERE repo=? AND tag=?')
                    ->execute([$topicId, $topicUrl, $repo, $tag]);
                return ['topic_id' => $topicId, 'url' => $topicUrl];
            });
        } catch (\Throwable $e) {
            error_log('release-hook: post failed: ' . $e->getMessage());
            $wait = Topic::floodWait($userId, false);
            if ($wait > 0) {
                if ($sendIfDuplicate()) {
                    return;
                }
                $rateLimited($wait);
                return;
            }
            $send(500, ['ok' => false, 'error' => 'server_error']);
            return;
        }

        if ($duplicate || $result === null) {
            if ($sendIfDuplicate()) {
                return;
            }
            error_log('release-hook: duplicate record disappeared after insert conflict');
            $send(500, ['ok' => false, 'error' => 'server_error']);
            return;
        }

        $send(201, ['ok' => true, 'topic_id' => $result['topic_id'], 'url' => $result['url']]);
    });
});
