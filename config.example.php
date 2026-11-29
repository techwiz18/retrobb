<?php
declare(strict_types=1);

// Copy to config.php and fill in your database details (or set the env vars).
// MySQL 8+ or MariaDB 10.6+ required.
return [
    'mysql_host' => getenv('RETROBB_MYSQL_HOST') ?: '127.0.0.1',
    'mysql_port' => getenv('RETROBB_MYSQL_PORT') ?: 3306,
    'mysql_db' => getenv('RETROBB_MYSQL_DB') ?: 'retrobb',
    'mysql_user' => getenv('RETROBB_MYSQL_USER') ?: 'retrobb',
    'mysql_pass' => getenv('RETROBB_MYSQL_PASS') ?: '',
    // Subpath deployment (reverse proxy): '/forum' serves the board under
    // that prefix while the bare paths keep working. Env wins when set.
    // Leave '' for a normal standalone install.
    'base_path' => getenv('RETROBB_BASE_PATH') ?: '',
    // Canonical-host enforcement (e.g. subdomain → hub-subpath
    // consolidation): 301s foreign-Host requests to board_url. Off by
    // default. A request is exempt only when the configured header's first
    // value is board_url's host (or host:port when board_url names a port).
    // When trusted_proxy_ips is set, the direct peer must also be listed in
    // it. The header is not a shared secret: a presence-only value proves
    // nothing. See docs/reverse-proxy.md.
    'force_board_host' => (bool) (getenv('RETROBB_FORCE_BOARD_HOST') ?: false),
    'trusted_proxy_header' => getenv('RETROBB_PROXY_HEADER') ?: '',
    // Reverse proxies allowed to use trusted_proxy_header: a comma-separated
    // list of IPv4/IPv6 addresses or CIDR ranges, e.g. '127.0.0.1, ::1'.
    // Empty trusts nobody; a malformed list also fails closed. Only the
    // direct peer is checked: forwarded chains are not parsed and client IPs
    // are not rewritten. See docs/reverse-proxy.md.
    'trusted_proxy_ips' => getenv('RETROBB_TRUSTED_PROXY_IPS') ?: '',
    // Proxy credential for a proxy whose source address cannot be listed
    // (for example a Cloudflare Worker). High-entropy secret sent by the
    // proxy in trusted_proxy_secret_header; empty disables this mode.
    // Env: RETROBB_PROXY_SECRET / RETROBB_PROXY_SECRET_HEADER.
    'trusted_proxy_secret' => getenv('RETROBB_PROXY_SECRET') ?: '',
    'trusted_proxy_secret_header' => getenv('RETROBB_PROXY_SECRET_HEADER') ?: '',
    // Temporary one-release escape hatch for a pre-#8 allowlist-less proxy:
    // trusts the canonical forwarded-host value without an IP or credential.
    // Insecure; set only while migrating, then remove. Env:
    // RETROBB_TRUST_LEGACY_PROXY_HEADER.
    'trust_legacy_proxy_header' => (bool) (getenv('RETROBB_TRUST_LEGACY_PROXY_HEADER') ?: false),
    // Session lifetimes in seconds. Idle is how long a session survives
    // without a request; absolute is the hard age limit. 0 disables either.
    'session_idle_seconds' => (int) (getenv('RETROBB_SESSION_IDLE') ?: 1800),
    'session_absolute_seconds' => (int) (getenv('RETROBB_SESSION_ABSOLUTE') ?: 604800),
    // MFA secret encryption key: 64 hex characters (32 bytes). The installer
    // generates one on a fresh install; an existing board must add it before
    // enrolling MFA (enrollment is refused, the rest of the board is unaffected).
    // Env wins when set.
    'app_key' => getenv('RETROBB_APP_KEY') ?: '',
];
