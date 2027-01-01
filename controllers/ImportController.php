<?php
declare(strict_types=1);

namespace RetroBB\Controllers;

use RetroBB\Core\Auth;
use RetroBB\Core\Db;
use RetroBB\Core\DeletedUser;
use RetroBB\Core\Guard;
use RetroBB\Core\Import\Guard as ImportGuard;
use RetroBB\Core\Import\Sources;
use RetroBB\Core\PostBody;
use RetroBB\Core\Slug;
use RetroBB\Core\View;

class ImportController
{
    private const CHUNK = 500;

    private ImportGuard $guard;

    /** @return \RetroBB\Core\Import\Base */
    private function reader(array $cfg, \PDO $src): object
    {
        $cls = Sources::reader((string) $cfg['source']);
        return new $cls($src, (string) ($cfg['prefix'] ?? ''), (string) $cfg['db']);
    }

    public function form(): void
    {
        Guard::requireSuper();
        // Back at the start: any run in progress is abandoned.
        Auth::forgetImportSource();
        View::render('admin/import', ['stage' => 'form', 'error' => null, 'pageTitle' => 'Import — AdminCP']);
    }

    /** Check the source database and preview counts. Credentials live in the session only. */
    public function test(): void
    {
        Guard::requireSuper();
        Guard::csrf('/admin/import');
        \RetroBB\Controllers\MfaController::requireRecent('/admin/import');
        $source = (string) ($_POST['source'] ?? '');
        if (!Sources::has($source)) {
            View::render('admin/import', ['stage' => 'form', 'error' => Sources::pickPrompt(), 'pageTitle' => 'Import — AdminCP']);
            return;
        }
        $cfg = [
            'source' => $source,
            'host' => trim((string) ($_POST['host'] ?? '')),
            'port' => max(1, (int) ($_POST['port'] ?? 3306)),
            'db' => trim((string) ($_POST['db'] ?? '')),
            'user' => trim((string) ($_POST['user'] ?? '')),
            'pass' => (string) ($_POST['pass'] ?? ''),
            'prefix' => trim((string) ($_POST['prefix'] ?? '')),
        ];
        try {
            $src = \RetroBB\Core\Import\Base::connect($cfg);
            $reader = $this->reader($cfg, $src);
            $tables = Sources::tables($source);
            $missing = $reader->missingTables($tables);
        } catch (\Throwable $t) {
            View::render('admin/import', ['stage' => 'form', 'error' => $t->getMessage(), 'pageTitle' => 'Import — AdminCP']);
            return;
        }
        if ($missing) {
            View::render('admin/import', [
                'stage' => 'form', 'error' => 'That database is missing: ' . implode(', ', $missing) . '. Wrong prefix?',
                'pageTitle' => 'Import — AdminCP',
            ]);
            return;
        }
        try {
            $counts = $reader->counts();
        } catch (\Throwable $t) {
            View::render('admin/import', ['stage' => 'form', 'error' => 'Could not read that board (' . $t->getMessage() . ')', 'pageTitle' => 'Import — AdminCP']);
            return;
        }
        $_SESSION['import_cfg'] = $cfg;
        $_SESSION['import_cfg_at'] = time();
        $_SESSION['import_token'] = bin2hex(random_bytes(16));
        unset($_SESSION['import_started']);
        $_SESSION['import_tally'] = ['users' => 0, 'forums' => 0, 'topics' => 0, 'posts' => 0, 'skipped' => 0];
        // Imported logins need migration 011 and the re-run guard needs 024.
        try {
            $ready = Db::pdo()->query('SHOW COLUMNS FROM users LIKE \'auth_scheme\'')->fetchAll()
                && Db::pdo()->query('SHOW COLUMNS FROM import_links LIKE \'entity\'')->fetchAll();
        } catch (\Throwable) {
            $ready = false;
        }
        if (!$ready) {
            View::render('admin/import', ['stage' => 'form', 'error' => 'This board needs `php bin/migrate.php` first (it lacks the login or import tables).', 'pageTitle' => 'Import — AdminCP']);
            return;
        }
        View::render('admin/import', [
            'stage' => 'counts', 'error' => null, 'counts' => $counts, 'source' => $source,
            // Step/offset travel in the POST body, never the URL (issue #2).
            'next' => ['step' => 'users', 'offset' => 0],
            'token' => $_SESSION['import_token'],
            'pageTitle' => 'Import — AdminCP',
        ]);
    }

    /**
     * Chunked import runner. Each request moves ≤500 rows then hands a
     * continuation link (auto-followed by JS, clickable without it). The
     * token binds every step to the admin session that started the run.
     */
    public function run(): void
    {
        Guard::requireSuper();
        // POST + CSRF (issue #2): the import token used to ride in the URL,
        // where it leaked through Referer and server logs.
        Guard::csrf('/admin/import');
        // Proven once per run: the chunks post themselves, and a large board
        // outlasts the step-up window.
        if (empty($_SESSION['import_started'])) {
            \RetroBB\Controllers\MfaController::requireRecent('/admin/import');
        }
        $cfg = $_SESSION['import_cfg'] ?? null;
        $token = (string) ($_POST['t'] ?? '');
        if (!$cfg || !isset($_SESSION['import_token']) || !hash_equals((string) $_SESSION['import_token'], $token)) {
            redirect('/admin/import');
        }
        $_SESSION['import_started'] = true;
        $step = (string) ($_POST['step'] ?? 'users');
        $offset = max(0, (int) ($_POST['offset'] ?? 0));
        if (!in_array($step, ['users', 'forums', 'topics', 'posts', 'recount'], true)) {
            redirect('/admin/import');
        }
        $_SESSION['import_cfg_at'] = time();
        try {
            $src = \RetroBB\Core\Import\Base::connect($cfg);
            $reader = $this->reader($cfg, $src);
        } catch (\Throwable $t) {
            View::render('admin/import', ['stage' => 'form', 'error' => $t->getMessage(), 'pageTitle' => 'Import — AdminCP']);
            return;
        }
        $this->guard = new ImportGuard(ImportGuard::sourceKey($cfg));
        $next = function (string $s, int $o): array {
            return ['step' => $s, 'offset' => $o];
        };
        try {
            if ($step === 'users') {
                if ($offset === 0) {
                    $this->ensureImportPlaceholder();
                }
                $rows = $reader->fetchUsers($offset, self::CHUNK);
                $n = 0;
                foreach ($rows as $r) {
                    $n += (int) $this->importUser($r);
                }
                $this->bump('users', $n);
                $to = count($rows) === self::CHUNK
                    ? $next('users', $offset + self::CHUNK)
                    : $next('forums', 0);
                $this->progress('users', $to);
                return;
            }
            if ($step === 'forums') {
                [$cats, $forums] = $reader->fetchStructure();
                $catMap = [];
                $n = 0;
                foreach ($cats as $c) {
                    $newId = $this->guard->local('category', $c['old_id']);
                    if ($newId <= 0) {
                        Db::pdo()->prepare('INSERT INTO categories (title, sort) VALUES (?,0)')->execute([$c['title']]);
                        $newId = (int) Db::pdo()->lastInsertId();
                        $this->guard->put('category', $c['old_id'], $newId);
                        $n++;
                    }
                    $catMap[$c['old_id']] = $newId;
                }
                // "Imported" is the home for forums with no category, created the
                // first time one needs it. Keyed as source category 0 so a re-run reuses it.
                $ensureImportedCat = function () use (&$n): int {
                    $id = $this->guard->local('category', 0);
                    if ($id <= 0) {
                        Db::pdo()->prepare('INSERT INTO categories (title, sort) VALUES (?,0)')->execute(['Imported']);
                        $id = (int) Db::pdo()->lastInsertId();
                        $this->guard->put('category', 0, $id);
                        $n++;
                    }
                    return $id;
                };
                // A board with forums but no categories still needs a home.
                $fallbackCat = $catMap ? (int) reset($catMap) : $ensureImportedCat();
                foreach ($forums as $f) {
                    if ($this->guard->local('forum', $f['old_id']) > 0) {
                        continue;
                    }
                    $catId = !empty($f['uncategorised']) ? $ensureImportedCat() : ($catMap[$f['catkey']] ?? $fallbackCat);
                    Db::pdo()->prepare('INSERT INTO forums (category_id, name, slug, description, sort) VALUES (?,?,?,?,0)')
                        ->execute([$catId, $f['name'], Slug::make($f['name']), $f['desc']]);
                    $this->guard->put('forum', $f['old_id'], (int) Db::pdo()->lastInsertId());
                    $n++;
                }
                $this->bump('forums', $n);
                $this->linkImportParents($forums);
                $this->progress('forums', $next('topics', 0));
                return;
            }
            if ($step === 'topics') {
                $rows = $reader->fetchTopics($offset, self::CHUNK);
                $n = 0;
                foreach ($rows as $r) {
                    $n += (int) $this->importTopic($r);
                }
                $this->bump('topics', $n);
                $to = count($rows) === self::CHUNK
                    ? $next('topics', $offset + self::CHUNK)
                    : $next('posts', 0);
                $this->progress('topics', $to);
                return;
            }
            if ($step === 'posts') {
                $rows = $reader->fetchPosts($offset, self::CHUNK);
                $n = 0;
                foreach ($rows as $r) {
                    $n += (int) $this->importPost($r);
                }
                $this->bump('posts', $n);
                $to = count($rows) === self::CHUNK
                    ? $next('posts', $offset + self::CHUNK)
                    : $next('recount', 0);
                $this->progress('posts', $to);
                return;
            }
            // recount: exact per-topic/forum counters (imports estimate first).
            // hygiene-exempt(importer): the importer copies every topic regardless of viewer; it is not a listing.
            $topics = Db::pdo()->query('SELECT id FROM topics ORDER BY id LIMIT 200 OFFSET ' . $offset)->fetchAll();
            foreach ($topics as $t) {
                \RetroBB\Models\Topic::recountTopic((int) $t['id']);
            }
            if (count($topics) === 200) {
                $this->progress('recount', $next('recount', $offset + 200));
                return;
            }
            if ($reader::RECOUNT_MEMBER_POSTS) {
                foreach (array_chunk($this->guard->localIds('user'), self::CHUNK) as $ids) {
                    \RetroBB\Models\Topic::recountUsers($ids);
                }
            }
            foreach (Db::pdo()->query('SELECT id FROM forums')->fetchAll() as $f) {
                \RetroBB\Models\Topic::recountForum((int) $f['id']);
            }
            $tally = $_SESSION['import_tally'] ?? [];
            $source = $cfg['source'];
            Auth::forgetImportSource();
            \RetroBB\Core\Modlog::log((int) Auth::user()['id'], 'import', 'board', 0, $source . ' import finished');
            View::render('admin/import', [
                'stage' => 'done', 'error' => null, 'tally' => $tally, 'source' => $source,
                'pageTitle' => 'Import — AdminCP',
            ]);
        } catch (\Throwable $t) {
            View::render('admin/import', [
                'stage' => 'form', 'error' => 'Import stopped with an error (' . $t->getMessage() . '). Fix it and re-run — already-imported rows stay put.',
                'pageTitle' => 'Import — AdminCP',
            ]);
        }
    }

    private function progress(string $step, array $next): void
    {
        View::render('admin/import', [
            'stage' => 'run', 'error' => null, 'step' => $step,
            'tally' => $_SESSION['import_tally'] ?? [], 'next' => $next,
            'token' => $_SESSION['import_token'] ?? '',
            'pageTitle' => 'Import — AdminCP',
        ]);
    }

    /** Placeholder account owning unmatched imported content. Reused across runs. */
    private function ensureImportPlaceholder(): void
    {
        if (DeletedUser::importPlaceholderId() > 0) {
            return;
        }
        $pdo = Db::pdo();
        $name = DeletedUser::IMPORT_NAME;
        $chk = $pdo->prepare(\RetroBB\Models\User::lookupIsCaseInsensitive()
            ? 'SELECT 1 FROM users WHERE username=?'
            : 'SELECT 1 FROM users WHERE LOWER(username)=LOWER(?)');
        for ($i = 0; $i < 50; $i++) {
            $chk->execute([$name]);
            if (!$chk->fetchColumn()) {
                break;
            }
            $name = 'Guest_imported' . ($i > 0 ? $i : '');
        }
        if ($i >= 50) {
            do {
                $name = 'Guest_' . bin2hex(random_bytes(4));
                $chk->execute([$name]);
            } while ($chk->fetchColumn());
        }
        $pdo->prepare('INSERT INTO users (username, email, password_hash, user_group, posts_count, email_verified, created_at) VALUES (?,?,?,?,?,1,?)')
            ->execute([$name, DeletedUser::generateEmail($pdo, 'import-placeholder'), DeletedUser::LOCKED_HASH, 'member', 0, date('Y-m-d H:i:s')]);
        DeletedUser::setImportPlaceholderId((int) $pdo->lastInsertId());
    }

    /** Free username+email for an import, suffixing on collision. */
    private function uniqueUser(string $name, string $email, int $oldId): array
    {
        $name = $name !== '' ? mb_substr($name, 0, 50) : 'imported-user-' . $oldId;
        $email = $email !== '' && filter_var($email, FILTER_VALIDATE_EMAIL) ? mb_substr($email, 0, 190) : '';
        $chk = Db::pdo()->prepare(\RetroBB\Models\User::lookupIsCaseInsensitive()
            ? 'SELECT id FROM users WHERE username=? OR email=? LIMIT 1'
            : 'SELECT id FROM users WHERE LOWER(username)=LOWER(?) OR LOWER(email)=LOWER(?) LIMIT 1');
        $try = $name;
        for ($i = 0; $i < 50; $i++) {
            $tryEmail = $i === 0 ? $email : '';
            $reserved = DeletedUser::isReservedName($try)
                || ($tryEmail !== '' && DeletedUser::isReservedEmail($tryEmail));
            $chk->execute([$try, $tryEmail]);
            $taken = (bool) $chk->fetch();
            if (!$reserved && !$taken) {
                return [$try, $tryEmail !== '' ? $tryEmail : 'imported-' . $oldId . '@example.invalid'];
            }
            $try = mb_substr($name, 0, 40) . '_imported' . ($i > 0 ? $i : '');
        }
        return ['imported-user-' . $oldId, 'imported-' . $oldId . '@example.invalid'];
    }

    /** @return bool true when this run created the account. */
    private function importUser(array $r): bool
    {
        if ($this->guard->local('user', (int) $r['old_id']) > 0) {
            return false;
        }
        [$name, $email] = $this->uniqueUser($r['username'], $r['email'], $r['old_id']);
        Db::pdo()->prepare(
            "INSERT INTO users (username, email, password_hash, auth_scheme, passwd_salt, user_group, posts_count, email_verified, created_at) VALUES (?,?,?,?,?,?,?,1,?)"
        )->execute([$name, $email, $r['passhash'], $r['scheme'], $r['salt'], $r['group'], $r['posts'], $r['created']]);
        $this->guard->put('user', (int) $r['old_id'], (int) Db::pdo()->lastInsertId());
        return true;
    }

    /**
     * Second forums pass: give each imported forum its source parent. A
     * source chain deeper than Board::MAX_DEPTH is flattened onto the deepest
     * legal ancestor, never dropped.
     */
    private function linkImportParents(array $forums): void
    {
        $bySource = [];
        foreach ($forums as $f) {
            $bySource[(int) $f['old_id']] = $f;
        }
        usort($forums, fn(array $a, array $b): int => (int) ($a['depth'] ?? 1) <=> (int) ($b['depth'] ?? 1));
        $depthOf = [];
        foreach ($forums as $f) {
            $local = $this->guard->local('forum', (int) $f['old_id']);
            if ($local <= 0) {
                continue;
            }
            $parentLocal = 0;
            $seen = [];
            $p = (int) ($f['parentkey'] ?? 0);
            while ($p > 0 && isset($bySource[$p]) && !isset($seen[$p])) {
                $seen[$p] = true;
                $candidate = $this->guard->local('forum', $p);
                if ($candidate > 0 && ($depthOf[$candidate] ?? 1) < \RetroBB\Models\Board::MAX_DEPTH) {
                    $parentLocal = $candidate;
                    break;
                }
                $p = (int) ($bySource[$p]['parentkey'] ?? 0);
            }
            $depthOf[$local] = ($parentLocal > 0 ? ($depthOf[$parentLocal] ?? 1) : 0) + 1;
            if ($parentLocal > 0) {
                $parent = \RetroBB\Models\Board::forum($parentLocal);
                Db::pdo()->prepare('UPDATE forums SET parent_id=?, category_id=? WHERE id=?')
                    ->execute([$parentLocal, (int) ($parent['category_id'] ?? 0), $local]);
            }
            $this->guard->put('forum', (int) $f['old_id'], $local, $parentLocal ?: null);
        }
    }

    /** @return bool true when this run created the topic. */
    private function importTopic(array $r): bool
    {
        if ($this->guard->local('topic', (int) $r['old_id']) > 0) {
            return false;
        }
        $forumId = $this->guard->local('forum', (int) $r['forumkey']);
        if ($forumId <= 0) {
            $this->bump('skipped', 1);
            return false;
        }
        $starter = $this->guard->local('user', (int) $r['starter_old']);
        if ($starter <= 0) {
            $starter = DeletedUser::importPlaceholderId();
        }
        $title = $r['title'] !== '' ? mb_substr($r['title'], 0, 120) : '(no subject)';
        Db::pdo()->prepare(
            'INSERT INTO topics (forum_id, user_id, title, slug, pinned, locked, views, posts_count, created_at, last_post_at, last_post_user_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)'
        )->execute([$forumId, $starter, $title, Slug::make($title), $r['pinned'], $r['locked'], $r['views'], 0, $r['created'], $r['created'], $starter]);
        $this->guard->put('topic', (int) $r['old_id'], (int) Db::pdo()->lastInsertId());
        return true;
    }

    /** @return bool true when this run created the post. */
    private function importPost(array $r): bool
    {
        if ($this->guard->local('post', (int) $r['old_id']) > 0) {
            return false;
        }
        $topicId = $this->guard->local('topic', (int) $r['topickey']);
        if ($topicId <= 0) {
            $this->bump('skipped', 1);
            return false;
        }
        $author = $this->guard->local('user', (int) $r['author_old']);
        if ($author <= 0) {
            $author = DeletedUser::importPlaceholderId();
        }
        $postId = PostBody::insert($topicId, $author, $r['body'], $r['created']);
        $this->guard->put('post', (int) $r['old_id'], $postId);
        Db::pdo()->prepare('UPDATE users SET posts_count=posts_count+1 WHERE id=?')->execute([$author]);
        return true;
    }

    private function bump(string $key, int $n): void
    {
        $_SESSION['import_tally'][$key] = (($_SESSION['import_tally'][$key] ?? 0)) + $n;
    }
}
