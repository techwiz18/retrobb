<?php
declare(strict_types=1);

namespace RetroBB\Core;

/** What Erasure::run() did. Public readonly so callers and tests read it directly. */
final class ErasureResult
{
    /** Refusal reasons: nothing changed. */
    public const DELETED_USER = 'deleted_user';
    public const NOT_FOUND = 'not_found';
    /** The member is no longer pending (for example, a cancellation won). */
    public const NOT_DUE = 'not_due';
    public const SUPER_ADMIN = 'super_admin';
    public const LAST_ADMIN = 'last_admin';
    /** An active ban needs the board's app key to fingerprint the email. */
    public const NO_APP_KEY = 'no_app_key';

    /**
     * @param bool $ran true once the erasure committed
     * @param ?string $refusal one of the constants above when refused, else null
     * @param ?string $error the core failure message when the transaction rolled back, else null
     * @param list<array{callback: string, error: string}> $pluginFailures member_erased callbacks that threw
     */
    public function __construct(
        public readonly bool $ran,
        public readonly ?string $refusal = null,
        public readonly ?string $error = null,
        public readonly array $pluginFailures = [],
    ) {
    }
}
