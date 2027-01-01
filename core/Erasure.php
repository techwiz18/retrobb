<?php
declare(strict_types=1);

namespace RetroBB\Core;

use RetroBB\Models\Topic;

/**
 * Member erasure (ADR 0008, spec #184): re-attribute a member's contributions
 * to the Deleted user and remove their personal data, in one transaction.
 *
 *     $result = Erasure::run($userId, $actorId);   // see ErasureResult
 *
 * The routine enforces only the protections that hold for everyone: the
 * Deleted user, a super admin and the last admin are refused. WHO may call it,
 * and any password, MFA or pending-period step, belong to the caller.
 *
 * After the commit, outside the transaction: the avatar file is unlinked
 * (failure is logged, never fatal) and the `member_erased` action fires with
 * the old user id so plugins can purge their own data. Each callback is
 * isolated: one that throws is logged and listed in the result, and neither
 * stops the others nor undoes the erasure.
 */
final class Erasure
{
    /** Action fired after a committed erasure: do_action('member_erased', int $oldUserId). */
    public const HOOK = 'member_erased';

    /**
     * Every column that references a member, and what erasure does to it:
     * [verdict, note, extra SQL predicate or null].
     *
     *  repoint  rows are kept and now point at the Deleted user
     *  delete   rows are removed
     *  cascade  removed by the database when the users row goes (foreign key)
     *  keep     left alone
     *
     * The predicate narrows a column that only names a member for some rows.
     * erasuretest fails the gate when a migration adds a member-looking column
     * (user_id, *_user_id, *_by, actor_id, sender_id, recipient_id,
     * reporter_id ...) that is not listed here: add it, and add it to the Data
     * export (core/DataExport.php) too when it is personal data. Every repoint, delete and cascade entry is
     * exercised by that suite. The pms columns are re-pointed with the
     * per-side rule in erasePms(); login_attempts.ip is keyed by login name.
     *
     * @var array<string, array{0: string, 1: string, 2: ?string}>
     */
    public const MEMBER_COLUMNS = [
        'topics.user_id' => ['repoint', 'topic author', null],
        'topics.last_post_user_id' => ['repoint', "each topic's last poster", null],
        'topics.deleted_by' => ['repoint', 'who hid the topic', null],
        'posts.user_id' => ['repoint', 'post author; body untouched', null],
        'posts.deleted_by' => ['repoint', 'who hid the post', null],
        'reports.reporter_id' => ['repoint', 'moderation record', null],
        'reports.handled_by' => ['repoint', 'moderation record', null],
        'warnings.user_id' => ['repoint', 'moderation record', null],
        'warnings.warned_by' => ['repoint', 'moderation record', null],
        'bans.user_id' => ['repoint', 'moderation record; an active ban also keeps email_fingerprint', null],
        'bans.banned_by' => ['repoint', 'moderation record', null],
        'modlog.actor_id' => ['repoint', 'moderation record', null],
        'modlog.target_id' => ['repoint', 'only rows whose target is a user', "target_type='user'"],
        'notifications.actor_id' => ['repoint', 'alerts other members received because of this member', null],
        'pms.sender_id' => ['repoint', 'the other party keeps their copy; deleted once neither side holds it', null],
        'pms.recipient_id' => ['repoint', 'the other party keeps their copy; deleted once neither side holds it', null],
        'notifications.user_id' => ['delete', 'alerts the member received', null],
        'post_reactions.user_id' => ['delete', 'reactions the member gave', null],
        'pm_drafts.user_id' => ['delete', 'drafts', null],
        'topic_reads.user_id' => ['delete', 'read-tracking', null],
        'password_resets.user_id' => ['delete', 'reset tokens', null],
        'import_links.local_id' => ['delete', 'importer mapping for a user', "entity='user'"],
        'login_attempts.ip' => ['delete', 'throttle rows keyed to the username or email', null],
        'remember_tokens.user_id' => ['cascade', 'remember-me tokens', null],
        'mfa_credentials.user_id' => ['cascade', 'MFA secrets and passkeys', null],
        'mfa_recovery_codes.user_id' => ['cascade', 'MFA recovery codes', null],
        'email_verifications.user_id' => ['cascade', 'email verification tokens', null],
        'erasure_cancels.user_id' => ['cascade', 'Pending erasure cancel tokens', null],
    ];

    /** Free-text moderation fields the erased username is scrubbed from. */
    private const SCRUB = [
        ['modlog', 'detail'],
        ['reports', 'reason'],
        ['reports', 'handle_note'],
        ['warnings', 'reason'],
        ['bans', 'reason'],
        ['notifications', 'detail'],
    ];

    /**
     * @param int $actorId who asked for it (the member themself, or an admin)
     * @param ?callable(array): bool $stillPending checked against the locked
     *        user row before anything changes; false refuses with
     *        ErasureResult::NOT_DUE.
     *        PendingErasure passes this so a cancellation that wins the race
     *        cannot be followed by an erasure.
     */
    public static function run(int $userId, int $actorId, ?callable $stillPending = null): ErasureResult
    {
        $pdo = Db::pdo();
        if ($pdo->inTransaction()) {
            // The after-commit steps would run inside the caller's transaction.
            throw new \LogicException('Erasure::run() must not run inside a transaction.');
        }
        $sentinel = DeletedUser::id();
        if ($userId === $sentinel && $sentinel > 0) {
            return new ErasureResult(false, ErasureResult::DELETED_USER);
        }
        if ($sentinel <= 0) {
            return new ErasureResult(false, null, 'The Deleted user account does not exist yet: run Database updates.');
        }

        $avatar = '';
        try {
            Db::transact(function () use ($pdo, $userId, $actorId, $sentinel, &$avatar, $stillPending): void {
                // Locked read: the admin count below must not change under us.
                $st = $pdo->prepare('SELECT id, username, email, user_group, is_super, avatar_file, erasure_requested_at FROM users WHERE id=? FOR UPDATE');
                $st->execute([$userId]);
                $user = $st->fetch();
                if (!$user) {
                    throw new \DomainException(ErasureResult::NOT_FOUND);
                }
                if ($stillPending !== null && !$stillPending($user)) {
                    throw new \DomainException(ErasureResult::NOT_DUE);
                }
                if ($user['user_group'] === DeletedUser::GROUP) {
                    throw new \DomainException(ErasureResult::DELETED_USER);
                }
                if ((int) $user['is_super'] === 1) {
                    throw new \DomainException(ErasureResult::SUPER_ADMIN);
                }
                if ($user['user_group'] === 'admin') {
                    $others = $pdo->prepare("SELECT COUNT(*) FROM (SELECT id FROM users WHERE user_group='admin' AND id<>? FOR UPDATE) a");
                    $others->execute([$userId]);
                    if ((int) $others->fetchColumn() === 0) {
                        throw new \DomainException(ErasureResult::LAST_ADMIN);
                    }
                }
                $avatar = (string) $user['avatar_file'];
                $now = date('Y-m-d H:i:s');

                self::fingerprintActiveBans($pdo, $userId, (string) $user['email'], $now);
                self::scrubUsername($pdo, (string) $user['username']);
                self::erasePms($pdo, $userId, $sentinel);
                self::apply($pdo, 'repoint', $userId, $sentinel);
                Topic::recountUsers([$sentinel]);
                self::apply($pdo, 'delete', $userId, $sentinel);
                self::deleteThrottleRows($pdo, [(string) $user['username'], (string) $user['email']]);
                $gone = $pdo->prepare('DELETE FROM users WHERE id=? AND user_group<>?');
                $gone->execute([$userId, DeletedUser::GROUP]);
                if ($gone->rowCount() !== 1) {
                    throw new \RuntimeException('The member row could not be removed.');
                }
                // Written here, not through Modlog::log(), which swallows failures:
                // a missing trace must roll the erasure back. No username in it.
                $pdo->prepare('INSERT INTO modlog (actor_id, action, target_type, target_id, detail, created_at) VALUES (?,?,?,?,?,?)')
                    ->execute([$actorId === $userId ? $sentinel : $actorId, 'erase_member', 'user', $sentinel, '', $now]);
            });
        } catch (\DomainException $refusal) {
            return new ErasureResult(false, $refusal->getMessage());
        } catch (\Throwable $t) {
            error_log('RetroBB erasure of member ' . $userId . ' rolled back: ' . $t->getMessage());
            return new ErasureResult(false, null, $t->getMessage());
        }

        self::removeAvatar($userId, $avatar);
        $failures = Hooks::do_action_isolated(self::HOOK, $userId);
        return new ErasureResult(true, null, null, $failures);
    }

    /**
     * A salted one-way hash of an email, derived with the board's app key, or
     * null when the board has none. Case and outer space do not matter.
     */
    public static function banFingerprint(string $email): ?string
    {
        $key = Crypto::key();
        if ($key === null) {
            return null;
        }
        $salt = hash_hmac('sha256', 'retrobb-ban-fingerprint-v1', $key, true);
        return hash_hmac('sha256', mb_strtolower(trim($email)), $salt);
    }

    /** Active (not lifted, not expired) bans keep the email's fingerprint, never the email. */
    private static function fingerprintActiveBans(\PDO $pdo, int $userId, string $email, string $now): void
    {
        $active = $pdo->prepare('SELECT COUNT(*) FROM bans WHERE user_id=? AND ' . \RetroBB\Models\Moderation::IN_FORCE);
        $active->execute([$userId, $now]);
        if ((int) $active->fetchColumn() === 0) {
            return;
        }
        $fp = self::banFingerprint($email);
        if ($fp === null) {
            // Erasing without it would let the member walk straight back in.
            throw new \DomainException(ErasureResult::NO_APP_KEY);
        }
        $pdo->prepare('UPDATE bans SET email_fingerprint=? WHERE user_id=? AND ' . \RetroBB\Models\Moderation::IN_FORCE)
            ->execute([$fp, $userId, $now]);
    }

    /** Replace the username, as a whole word in any letter case, in free-text moderation fields. */
    private static function scrubUsername(\PDO $pdo, string $username): void
    {
        $like = '%' . addcslashes($username, '\\%_') . '%';
        $pattern = '/(?<![\p{L}\p{N}_])' . preg_quote($username, '/') . '(?![\p{L}\p{N}_])/iu';
        foreach (self::SCRUB as [$table, $col]) {
            $rows = $pdo->prepare("SELECT id, `$col` AS txt FROM `$table` WHERE `$col` LIKE ?");
            $rows->execute([$like]);
            $update = $pdo->prepare("UPDATE `$table` SET `$col`=? WHERE id=?");
            foreach ($rows->fetchAll() as $row) {
                $clean = preg_replace($pattern, DeletedUser::NAME, (string) $row['txt']);
                if ($clean !== null && $clean !== $row['txt']) {
                    $update->execute([$clean, $row['id']]);
                }
            }
        }
    }

    /**
     * The other party keeps their copy. The erased member's side is marked
     * deleted (the Deleted user holds no inbox); a message whose other side is
     * already gone is deleted outright.
     */
    private static function erasePms(\PDO $pdo, int $userId, int $sentinel): void
    {
        // Sent to oneself: both sides are this member, so nobody is left to keep it.
        $pdo->prepare('DELETE FROM pms WHERE sender_id=? AND recipient_id=?')->execute([$userId, $userId]);
        $pdo->prepare('DELETE FROM pms WHERE sender_id=? AND recipient_deleted=1')->execute([$userId]);
        $pdo->prepare('DELETE FROM pms WHERE recipient_id=? AND sender_deleted=1')->execute([$userId]);
        $pdo->prepare('UPDATE pms SET sender_id=?, sender_deleted=1 WHERE sender_id=?')->execute([$sentinel, $userId]);
        $pdo->prepare('UPDATE pms SET recipient_id=?, recipient_deleted=1 WHERE recipient_id=?')->execute([$sentinel, $userId]);
    }

    /** Run every MEMBER_COLUMNS entry with this verdict (pms and login_attempts have their own rules). */
    private static function apply(\PDO $pdo, string $verdict, int $userId, int $sentinel): void
    {
        foreach (self::MEMBER_COLUMNS as $key => [$v, , $where]) {
            if ($v !== $verdict || str_starts_with($key, 'pms.') || $key === 'login_attempts.ip') {
                continue;
            }
            [$table, $col] = explode('.', $key);
            $extra = $where === null ? '' : ' AND ' . $where;
            if ($verdict === 'repoint') {
                if ($key === 'reports.reporter_id') {
                    // Keep the existing sentinel report: repointing a second
                    // reporter on the same post/status would violate uq_report_once.
                    $pdo->prepare('DELETE r FROM reports r JOIN reports s ON s.post_id=r.post_id AND s.status=r.status AND s.reporter_id=? WHERE r.reporter_id=?')
                        ->execute([$sentinel, $userId]);
                }
                $pdo->prepare("UPDATE `$table` SET `$col`=? WHERE `$col`=?$extra")->execute([$sentinel, $userId]);
            } else {
                $pdo->prepare("DELETE FROM `$table` WHERE `$col`=?$extra")->execute([$userId]);
            }
        }
    }

    /**
     * Throttle keys are "<ip>|<lowercased login>" (AuthController::throttleKey,
     * capped at 191 characters), where the login is the username or email the
     * visitor typed, or "confirm-password:<username>" for sensitive-action
     * re-authentication (AuthController::confirmPassword). A capped key no
     * longer ends in the login, so a long login is also matched by its leading
     * part on a full-length key.
     *
     * @param list<string> $logins
     */
    private static function deleteThrottleRows(\PDO $pdo, array $logins): void
    {
        $del = $pdo->prepare("DELETE FROM login_attempts WHERE ip LIKE ? ESCAPE '\\\\'");
        $capped = $pdo->prepare("DELETE FROM login_attempts WHERE CHAR_LENGTH(ip)=191 AND ip LIKE ? ESCAPE '\\\\'");
        // $logins[0] is the username. erase-password is the pre-#291 erase-form
        // key, kept here so existing rows are still removed.
        $username = $logins[0] ?? '';
        $forms = array_merge($logins, [
            'confirm-password:' . $username,
            'erase-password:' . $username,
            \RetroBB\Models\Mfa::VERIFY_THROTTLE_PREFIX . $username,
            \RetroBB\Models\Mfa::ENROLL_THROTTLE_PREFIX . $username,
            \RetroBB\Models\Mfa::ACCOUNT_THROTTLE_PREFIX . $username,
        ]);
        foreach ($forms as $login) {
            $key = addcslashes(mb_strtolower(trim($login)), '\\%_');
            $del->execute(['%|' . $key]);
            // The longest IP is 45 characters, so at least 100 characters of the
            // login survive in a capped key.
            if (mb_strlen($key) > 100) {
                $capped->execute(['%|' . mb_substr($key, 0, 100) . '%']);
            }
        }
    }

    private static function removeAvatar(int $userId, string $file): void
    {
        if ($file === '') {
            return;
        }
        try {
            $policy = ImagePolicy::avatar($userId);
            ImageStore::remove($policy, $file);
            if (is_file($policy->dir . '/' . $file)) {
                error_log('RetroBB erasure: could not remove avatar file ' . $file);
            }
        } catch (\Throwable $t) {
            error_log('RetroBB erasure: avatar cleanup failed: ' . $t->getMessage());
        }
    }
}
