<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * Outcome of an image stage: ok + stored name, or a user-facing message.
 * Expected failures are results, never exceptions.
 */
final class ImageResult
{
    public function __construct(
        public readonly bool $ok,
        public readonly string $name = '',
        public readonly ?string $message = null,
    ) {
    }

    public static function ok(string $name): self
    {
        return new self(true, $name);
    }

    public static function fail(string $message): self
    {
        return new self(false, '', $message);
    }
}
