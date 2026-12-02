<?php
declare(strict_types=1);

namespace RetroBB\Core;

/**
 * The one proxy-trust decision (spec #108, policy in ADR 0002).
 *
 * Constructed from already-resolved values — the proxy configuration, a
 * $_SERVER-shaped array and the Board URL — so the whole truth table is
 * exercisable without a board, a proxy or a database. It never reads
 * configuration, superglobals or the database: proxy_trust() in
 * core/helpers.php is the composition root and the only reader.
 */
final class ProxyTrust
{
    /** @var array<string, bool> */
    private array $answers = [];

    /** @var array<int, array{0: string, 1: int}>|null */
    private ?array $ranges = null;

    private bool $rangesParsed = false;

    /**
     * @param array{header: string, secret: string, secret_header: string, allowlist: string, legacy_header: bool} $config
     * @param array<string, mixed> $server
     */
    public function __construct(
        private readonly array $config,
        private readonly array $server,
        private readonly string $boardUrl,
    ) {
    }

    /** A valid credential, or the direct peer inside a non-empty allowlist.
     *  A configured credential is authoritative: a bad one never falls back
     *  to the allowlist. */
    public function trusted(): bool
    {
        return $this->answers['trusted'] ??= $this->resolveTrusted();
    }

    /** The forwarded host is the Board URL host (or host:port when the Board
     *  URL names that port) and the request came from a trusted proxy. */
    public function hostExempt(): bool
    {
        return $this->answers['host'] ??= $this->resolveHostExempt();
    }

    /** Direct HTTPS wins; otherwise a single "https" forwarded protocol may
     *  only come from a trusted proxy. */
    public function https(): bool
    {
        return $this->answers['https'] ??= $this->resolveHttps();
    }

    /** A forwarded header is configured but no usable trust is set. A
     *  configuration verdict, not a per-request "this peer is untrusted". */
    public function misconfigured(): bool
    {
        return $this->answers['misconfigured'] ??= $this->resolveMisconfigured();
    }

    private function resolveTrusted(): bool
    {
        if ($this->config['secret'] !== '') {
            return $this->credentialValid();
        }
        $ranges = $this->ranges();
        if ($ranges === null || $ranges === []) {
            return false;
        }
        return $this->peerTrusted();
    }

    /** The request value of a configured header name, trimmed; '' when absent. */
    private function headerValue(string $header): string
    {
        return $header === ''
            ? ''
            : trim((string) ($this->server['HTTP_' . strtoupper(str_replace('-', '_', $header))] ?? ''));
    }

    private function resolveHostExempt(): bool
    {
        $value = $this->headerValue($this->config['header']);
        if ($value === '') {
            return false;
        }
        $parts = preg_match('#^https?://#i', $this->boardUrl) ? parse_url($this->boardUrl) : null;
        $expected = strtolower((string) ($parts['host'] ?? ''));
        $port = isset($parts['port']) ? (int) $parts['port'] : 0;
        // A proxy that appends rather than overwrites must not let a
        // client-supplied value steer the decision: the first value wins.
        $first = trim(explode(',', $value)[0]);
        $match = $expected !== '' && strcasecmp($first, $expected) === 0;
        // nginx commonly forwards $http_host (host:port); accept that form when
        // the Board URL names the same port. The portless $host stays valid.
        if (!$match && $expected !== '' && $port > 0) {
            $match = strcasecmp($first, $expected . ':' . $port) === 0;
        }
        if (!$match) {
            return false;
        }
        if ($this->config['secret'] !== '') {
            return $this->credentialValid();
        }
        $ranges = $this->ranges();
        if ($ranges === null) {
            return false; // malformed list: fail closed
        }
        if ($ranges === []) {
            // Explicit, temporary: the silent default is "trust nobody".
            return $this->config['legacy_header'];
        }
        return $this->peerTrusted();
    }

    private function resolveHttps(): bool
    {
        if (!empty($this->server['HTTPS']) && $this->server['HTTPS'] !== 'off') {
            return true;
        }
        // Single-valued only: a proxy that appends gives the visitor the first
        // word, and trusting `https, http` would let them force the Secure flag.
        $proto = (string) ($this->server['HTTP_X_FORWARDED_PROTO'] ?? '');
        if ($proto === '' || str_contains($proto, ',') || strtolower(trim($proto)) !== 'https') {
            return false;
        }
        return $this->trusted();
    }

    private function resolveMisconfigured(): bool
    {
        if ($this->config['header'] === '') {
            return false;
        }
        if ($this->config['secret'] !== '') {
            return $this->config['secret_header'] === '';
        }
        $ranges = $this->ranges();
        return $ranges === null || ($ranges === [] && !$this->config['legacy_header']);
    }

    /** True when the credential header exactly matches the configured secret.
     *  A configured secret with no header name fails closed rather than
     *  downgrading to the IP allowlist. */
    private function credentialValid(): bool
    {
        $secret = $this->config['secret'];
        $header = $this->config['secret_header'];
        if ($secret === '' || $header === '') {
            return false;
        }
        $value = $this->headerValue($header);
        return $value !== '' && hash_equals($secret, $value);
    }

    /**
     * A bare address is its own /32 or /128. Null means the list is
     * malformed: one bad entry must fail the whole list closed, never be
     * skipped — skipping is how a typo ends up trusting everyone instead of
     * nobody.
     *
     * @return array<int, array{0: string, 1: int}>|null
     */
    private function ranges(): ?array
    {
        if ($this->rangesParsed) {
            return $this->ranges;
        }
        $this->rangesParsed = true;
        $raw = trim($this->config['allowlist']);
        if ($raw === '') {
            return $this->ranges = [];
        }
        $ranges = [];
        foreach (explode(',', $raw) as $entry) {
            $entry = trim($entry);
            $bits = null;
            $addr = $entry;
            if (str_contains($entry, '/')) {
                [$addr, $bits] = explode('/', $entry, 2);
            }
            $bin = @inet_pton($addr);
            $max = $bin === false ? -1 : strlen($bin) * 8;
            // Canonical prefix only: no sign, no leading zeros, no oversized value.
            if ($bin === false
                || ($bits !== null && (!preg_match('/^(?:0|[1-9][0-9]*)$/', $bits) || (int) $bits > $max))) {
                error_log('RetroBB: trusted_proxy_ips entry "' . $entry
                    . '" is not a valid IP address or CIDR range — no proxy is trusted.');
                return $this->ranges = null;
            }
            $ranges[] = [$bin, $bits === null ? $max : (int) $bits];
        }
        return $this->ranges = $ranges;
    }

    /** Whether the direct peer (REMOTE_ADDR) is inside the allowlist. */
    private function peerTrusted(): bool
    {
        $ranges = $this->ranges();
        $peer = @inet_pton((string) ($this->server['REMOTE_ADDR'] ?? ''));
        if (!$ranges || $peer === false) {
            return false;
        }
        foreach ($ranges as [$net, $bits]) {
            if ($this->rangeMatches($net, $peer, $bits)) {
                return true;
            }
        }
        return false;
    }

    /** Whether $ip (binary) falls inside the binary range started at $net. */
    private function rangeMatches(string $net, string $ip, int $bits): bool
    {
        if (strlen($net) !== strlen($ip)) {
            return false;
        }
        if ($bits === 0) {
            return true;
        }
        $bytes = intdiv($bits, 8);
        if (substr($net, 0, $bytes) !== substr($ip, 0, $bytes)) {
            return false;
        }
        $remainder = $bits % 8;
        if ($remainder === 0) {
            return true;
        }
        $mask = (0xFF << (8 - $remainder)) & 0xFF;
        return (ord($net[$bytes]) & $mask) === (ord($ip[$bytes]) & $mask);
    }
}
