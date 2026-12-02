#!/usr/bin/env python3
"""Proxy-trust truth table (spec #108 "Architecture candidate 6").

core/ProxyTrust.php answers the four questions the board asks about a reverse
proxy: is this request trusted, is its forwarded host the Board URL's host, did
it arrive over HTTPS, is the configuration unusable? The module is constructed
from fixture values, so the whole truth table runs in the CLI image with no
board, no database and no proxy — the failure modes the end-to-end suites
cannot reach (a malformed allowlist, a credential without a header name, a
multi-valued forwarded protocol).

The suite also carries a static rule: a forwarded-header or proxy
configuration read lives only in the module and the helper accessor/facades,
so a future entry point cannot quietly re-derive the decision.

    python3 scripts/proxycheck.py
"""
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

ROOT = Path(__file__).resolve().parent.parent
PHP_COMPLETE = 'PROXY_TRUTH_TABLE_COMPLETE'

PHP = r'''<?php
declare(strict_types=1);
require '/app/core/ProxyTrust.php';

use RetroBB\Core\ProxyTrust;

$failed = 0;
function ok(string $name, bool $cond): void
{
    global $failed;
    if ($cond) {
        echo "PASS $name\n";
        return;
    }
    $failed++;
    echo "FAIL $name\n";
}

/** Build a module from fixtures: every unset value is the safe default. */
function trust(array $overrides, array $server = [], string $boardUrl = 'https://board.example/forum'): ProxyTrust
{
    return new ProxyTrust($overrides + [
        'header' => 'X-Forwarded-Host',
        'secret' => '',
        'secret_header' => '',
        'allowlist' => '',
        'legacy_header' => false,
    ], $server, $boardUrl);
}

$peer = ['REMOTE_ADDR' => '10.1.2.3'];
$proxied = ['REMOTE_ADDR' => '10.1.2.3', 'HTTP_X_FORWARDED_PROTO' => 'https'];
$list = ['allowlist' => '10.0.0.0/8'];
$host = static fn (string $value): ProxyTrust =>
    trust(['allowlist' => '10.0.0.0/8'], ['REMOTE_ADDR' => '10.1.2.3', 'HTTP_X_FORWARDED_HOST' => $value]);
$proto = static fn (string $value): ProxyTrust =>
    trust(['allowlist' => '10.0.0.0/8'], ['REMOTE_ADDR' => '10.1.2.3', 'HTTP_X_FORWARDED_PROTO' => $value]);
$cred = ['secret' => 's3cret', 'secret_header' => 'X-Proxy-Secret'];
$good = ['HTTP_X_PROXY_SECRET' => 's3cret'];
$wrong = ['HTTP_X_PROXY_SECRET' => 'nope'];

// --- the allowlist decides who the proxy is ------------------------------
ok('an empty allowlist trusts nobody', !trust(['allowlist' => ''], $proxied)->trusted());
ok('an empty allowlist refuses forwarded HTTPS', !trust(['allowlist' => ''], $proxied)->https());
ok('an empty allowlist refuses the host exemption',
    !trust(['allowlist' => ''], $proxied + ['HTTP_X_FORWARDED_HOST' => 'board.example'])->hostExempt());
ok('a bare IPv4 address trusts that peer', trust(['allowlist' => '10.1.2.3'], $peer)->trusted());
ok('a /24 range trusts a peer inside it', trust(['allowlist' => '10.1.2.0/24'], $peer)->trusted());
ok('a /0 range trusts any IPv4 peer', trust(['allowlist' => '0.0.0.0/0'], $peer)->trusted());
ok('a /25 range refuses a peer outside it', !trust(['allowlist' => '10.1.2.128/25'], $peer)->trusted());
ok('a non-matching address is refused', !trust(['allowlist' => '192.0.2.9'], $peer)->trusted());
ok('a padded, multi-entry list still matches', trust(['allowlist' => ' 192.0.2.9 , 10.1.2.0/24 '], $peer)->trusted());

$v6 = ['REMOTE_ADDR' => '2001:db8:1:2::5'];
ok('a bare IPv6 address trusts that peer', trust(['allowlist' => '2001:db8:1:2::5'], $v6)->trusted());
ok('an IPv6 /64 range trusts a peer inside it', trust(['allowlist' => '2001:db8:1:2::/64'], $v6)->trusted());
ok('an IPv6 /127 range refuses a peer outside it', !trust(['allowlist' => '2001:db8:1:2::6/127'], $v6)->trusted());
ok('an IPv4 range never matches an IPv6 peer', !trust(['allowlist' => '0.0.0.0/0'], $v6)->trusted());
ok('an IPv6 range never matches an IPv4 peer', !trust(['allowlist' => '::/0'], $peer)->trusted());

foreach (['not-an-ip', '10.1.2.0/abc', '10.1.2.0/33', '10.1.2.0/024', '::/129', '10.1.2.0/+8'] as $bad) {
    ok('a malformed entry "' . $bad . '" fails the whole list closed',
        !trust(['allowlist' => '10.1.2.0/8,' . $bad], $peer)->trusted());
}

// --- credentials are authoritative, never a fallback ---------------------
ok('a valid credential trusts the request', trust($cred, $good)->trusted());
ok('a wrong credential is refused', !trust($cred, $wrong)->trusted());
ok('a missing credential is refused', !trust($cred, [])->trusted());
ok('a configured credential never falls back to the allowlist',
    !trust($cred + $list, $peer + $wrong)->trusted());
ok('a credential beats an unlisted peer', trust($cred, $good + ['REMOTE_ADDR' => '192.0.2.9'])->trusted());
ok('a secret with no secret header name fails closed',
    !trust(['secret' => 's3cret', 'secret_header' => ''], $good)->trusted());
ok('a secret with no header name is not rescued by the allowlist',
    !trust(['secret' => 's3cret', 'secret_header' => '', 'allowlist' => '0.0.0.0/0'], $peer + $good)->trusted());

// --- the forwarded host: first value, case, port ------------------------
ok('a forwarded host matching the Board URL is exempt', $host('board.example')->hostExempt());
ok('a custom forwarded-host header uses the same trust rules',
    trust(['header' => 'X-Board-Host'] + $list, $peer + ['HTTP_X_BOARD_HOST' => 'board.example'])->hostExempt()
    && !trust(['header' => 'X-Board-Host'], ['HTTP_X_BOARD_HOST' => 'board.example'])->hostExempt());
ok('the forwarded-host comparison is case-insensitive', $host('BOARD.Example')->hostExempt());
ok('the first of several forwarded values wins', $host('board.example, evil.example')->hostExempt());
ok('a foreign first value is refused', !$host('evil.example, board.example')->hostExempt());
ok('a foreign host is refused', !$host('evil.example')->hostExempt());
ok('an empty forwarded host is refused', !$host('')->hostExempt());
ok('an unset forwarded-header name never exempts',
    !trust(['header' => '', 'allowlist' => '10.0.0.0/8'],
        ['REMOTE_ADDR' => '10.1.2.3', 'HTTP_X_FORWARDED_HOST' => 'board.example'])->hostExempt());
ok('a matching host does not trust an unlisted peer',
    !trust($list, ['REMOTE_ADDR' => '192.0.2.9', 'HTTP_X_FORWARDED_HOST' => 'board.example'])->hostExempt());

$portUrl = 'https://board.example:8443/forum';
$portHost = static fn (string $value): ProxyTrust =>
    trust(['allowlist' => '10.0.0.0/8'],
        ['REMOTE_ADDR' => '10.1.2.3', 'HTTP_X_FORWARDED_HOST' => $value], $portUrl);
ok('host:port is accepted when the Board URL names that port', $portHost('board.example:8443')->hostExempt());
ok('the portless host stays valid when the Board URL names a port', $portHost('board.example')->hostExempt());
ok('a different forwarded port is refused', !$portHost('board.example:443')->hostExempt());
ok('host:port is refused when the Board URL names no port', !$host('board.example:80')->hostExempt());

// --- the forwarded protocol: single-valued and trusted ------------------
ok('a trusted proxy may report HTTPS', $proto('https')->https());
ok('uppercase and padded values are accepted', $proto(' HTTPS ')->https());
ok('a multi-valued forwarded protocol is refused', !$proto('https, http')->https());
ok('another scheme is refused', !$proto('http')->https());
ok('an empty forwarded protocol is refused', !$proto('')->https());
ok('an untrusted peer cannot report HTTPS',
    !trust($list, ['REMOTE_ADDR' => '192.0.2.9', 'HTTP_X_FORWARDED_PROTO' => 'https'])->https());
ok('direct HTTPS wins without any proxy',
    trust(['allowlist' => ''], ['REMOTE_ADDR' => '192.0.2.9', 'HTTPS' => 'on'])->https());
ok('HTTPS=off is not direct HTTPS',
    !trust(['allowlist' => ''], ['REMOTE_ADDR' => '192.0.2.9', 'HTTPS' => 'off'])->https());
ok('a valid credential lets the proxy report HTTPS', trust($cred + $list, $proxied + $good)->https());

// --- the legacy flag is scoped to the host exemption --------------------
$legacy = ['header' => 'X-Forwarded-Host', 'allowlist' => '', 'legacy_header' => true];
ok('the legacy flag exempts the host with an empty allowlist',
    trust($legacy, ['HTTP_X_FORWARDED_HOST' => 'board.example'])->hostExempt());
ok('the legacy flag never trusts the forwarded protocol',
    !trust($legacy, ['REMOTE_ADDR' => '10.1.2.3', 'HTTP_X_FORWARDED_PROTO' => 'https'])->https());
ok('the legacy flag never trusts the request',
    !trust($legacy, ['REMOTE_ADDR' => '10.1.2.3'])->trusted());

// --- the dashboard warning is a configuration verdict --------------------
ok('a header with no trust method is misconfigured',
    trust(['header' => 'X-Forwarded-Host', 'allowlist' => ''])->misconfigured());
ok('the legacy flag suppresses the warning',
    !trust(['header' => 'X-Forwarded-Host', 'allowlist' => '', 'legacy_header' => true])->misconfigured());
ok('a malformed allowlist is misconfigured',
    trust(['header' => 'X-Forwarded-Host', 'allowlist' => 'not-an-ip'])->misconfigured());
ok('a usable allowlist is not misconfigured', !trust($list)->misconfigured());
ok('a complete credential is not misconfigured', !trust($cred)->misconfigured());
ok('a secret with no secret header name is misconfigured',
    trust(['header' => 'X-Forwarded-Host', 'secret' => 's3cret', 'secret_header' => ''])->misconfigured());
ok('a secret alone is misconfigured even with an allowlist',
    trust(['header' => 'X-Forwarded-Host', 'secret' => 's3cret', 'secret_header' => '', 'allowlist' => '10.0.0.0/8'])->misconfigured());
ok('no forwarded header is never misconfigured',
    !trust(['header' => '', 'allowlist' => ''])->misconfigured());
ok('an ordinary visitor does not trigger the warning',
    !trust($list, ['REMOTE_ADDR' => '192.0.2.9'])->misconfigured());

echo "PROXY_TRUTH_TABLE_COMPLETE\n";
exit($failed === 0 ? 0 : 1);
'''


def run_php() -> None:
    proc = subprocess.run(
        ['docker', 'run', '--rm', '-i',
         '-v', str(ROOT / 'core') + ':/app/core', '-w', '/app', 'retrobb-php', 'php'],
        input=PHP, capture_output=True, text=True,
    )
    lines = proc.stdout.splitlines()
    for line in lines:
        if line.startswith(('PASS ', 'FAIL ')):
            check(line[5:], line.startswith('PASS '))

    errors = []
    if proc.returncode != 0:
        errors.append(f'process exited with status {proc.returncode}')
    if PHP_COMPLETE not in lines:
        errors.append('completion marker missing')
    if errors:
        diagnostic = (proc.stderr or proc.stdout).strip()[-500:]
        if diagnostic:
            errors.append(diagnostic)
        check('proxy truth table runs', False, '; '.join(errors))


run_php()

# --- the seam: nothing else may read a forwarded header or proxy config --
# Header names are configurable, so flag literal HTTP_* keys except the
# ordinary request headers already used directly by the app. If an operator
# configures one of those names for proxy use, or code computes a key at
# runtime, review is needed: the scan cannot distinguish those reads.
# ProxyTrust::headerValue handles arbitrary configured names at runtime.
MODULE = ROOT / 'core' / 'ProxyTrust.php'
HELPERS = ROOT / 'core' / 'helpers.php'
# Match the top-level function layout in helpers.php; scan any unmatched code.
SEAM_FUNCTIONS = re.compile(
    r'^function (?:proxy_trust|canonical_host_exempt|request_is_https)\(\)[^\n{]*\n'
    r'^\{\n(?:^[ \t].*\n|^\n)*^\}',
    re.MULTILINE,
)
HEADER_KEY = re.compile(r'\bHTTP_[A-Z0-9_]+\b')
ORDINARY_HEADERS = {'HTTP_HOST', 'HTTP_REFERER', 'HTTP_IF_MODIFIED_SINCE', 'HTTP_IF_NONE_MATCH'}
PROXY_CONFIG = re.compile(
    r"""['"](?:RETROBB_[A-Z_]*PROXY[A-Z_]*|trusted_proxy_[a-z_]+|trust_legacy_proxy_header)['"]""")
ROOTS = ['controllers', 'core', 'models', 'plugins', 'public', 'views']

violations = []
for root in ROOTS:
    for path in sorted((ROOT / root).rglob('*.php')):
        if path == MODULE:
            continue
        source = path.read_text(encoding='utf-8')
        if path == HELPERS:
            # Preserve line numbers in diagnostics.
            source = SEAM_FUNCTIONS.sub(lambda match: '\n' * match[0].count('\n'), source)
        for lineno, line in enumerate(source.splitlines(), 1):
            for label, found in [
                ('forwarded-header read', set(HEADER_KEY.findall(line)) - ORDINARY_HEADERS),
                ('proxy-configuration read', PROXY_CONFIG.search(line)),
            ]:
                if found:
                    violations.append('%s:%d [%s] %s' % (
                        path.relative_to(ROOT), lineno, label, line.strip()))

check('the module and the accessor are the only proxy readers', not violations,
      '\n  ' + '\n  '.join(violations) if violations else '')

# The scan above proves nothing unless the seam really owns each read.
seam = MODULE.read_text(encoding='utf-8')
check('ProxyTrust owns the forwarded-protocol read', 'HTTP_X_FORWARDED_PROTO' in seam)
accessor = HELPERS.read_text(encoding='utf-8')
check('the accessor owns the proxy configuration reads', all(key in accessor for key in [
    'trusted_proxy_header', 'trusted_proxy_secret', 'trusted_proxy_secret_header',
    'trusted_proxy_ips', 'trust_legacy_proxy_header',
]))

finish()
