#!/usr/bin/env python3
"""MFA secret envelope self-check (ticket #51, spec #49 "Secret encryption").

AES-256-GCM round-trip, a fresh nonce on every call, tamper rejection, and a
clean failure (null, never a fatal) when the app key is absent or malformed.
No board or database needed: the PHP half runs in the shared CLI image with
only core/ mounted, so a developer's own config.php cannot supply a key.

    python3 scripts/cryptocheck.py
"""
import os
import secrets
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PHP = r'''<?php
declare(strict_types=1);
require '/app/core/helpers.php';
require '/app/core/B64.php';
require '/app/core/Crypto.php';

use RetroBB\Core\Crypto;

$mode = getenv('CRYPTO_MODE') ?: 'valid';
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

if ($mode === 'valid') {
    $plain = 'JBSWY3DPEHPK3PXP';
    $a = Crypto::encrypt($plain);
    $b = Crypto::encrypt($plain);
    ok('encrypt emits a v1 envelope', is_string($a) && str_starts_with($a, 'v1.'));
    ok('round-trip returns the secret', is_string($a) && Crypto::decrypt($a) === $plain);
    ok('every call gets a fresh nonce', is_string($a) && is_string($b) && $a !== $b);

    $parts = explode('.', (string) $a);
    $parts[0] = 'v2';
    ok('unknown envelope version rejected', Crypto::decrypt(implode('.', $parts)) === null);

    $parts = explode('.', (string) $a);
    $parts[3][0] = $parts[3][0] === 'A' ? 'B' : 'A';
    ok('tampered ciphertext rejected', Crypto::decrypt(implode('.', $parts)) === null);

    $parts = explode('.', (string) $a);
    $parts[2][0] = $parts[2][0] === 'A' ? 'B' : 'A';
    ok('tampered tag rejected', Crypto::decrypt(implode('.', $parts)) === null);

    ok('garbage input rejected', Crypto::decrypt('') === null && Crypto::decrypt('v1...') === null);
} else {
    ok('encrypt fails cleanly with a ' . $mode . ' key', Crypto::encrypt('secret') === null);
    ok('decrypt fails cleanly with a ' . $mode . ' key', Crypto::decrypt('v1.AAAA.AAAA.AAAA') === null);
}

exit($failed === 0 ? 0 : 1);
'''

modes = [
    ('valid', secrets.token_hex(32)),
    ('malformed', 'not-a-32-byte-key'),
    ('missing', None),
]

ran = 0
for mode, key in modes:
    env_args = ['-e', 'CRYPTO_MODE=' + mode]
    if key is not None:
        env_args += ['-e', 'RETROBB_APP_KEY=' + key]
    proc = subprocess.run(
        ['docker', 'run', '--rm', '-i', *env_args,
         '-v', ROOT + '/core:/app/core', '-w', '/app', 'retrobb-php', 'php'],
        input=PHP, capture_output=True, text=True,
    )
    if proc.returncode != 0 and 'PASS' not in proc.stdout:
        check('crypto check runs (' + mode + ' key)', False,
              (proc.stderr or proc.stdout).strip()[-300:])
        continue
    ran += 1
    for line in proc.stdout.splitlines():
        if line.startswith(('PASS ', 'FAIL ')):
            check(line[5:], line.startswith('PASS '))

check('crypto check exercised every key state', ran == len(modes), '%d/%d' % (ran, len(modes)))

FAST_PHP = r'''<?php
declare(strict_types=1);
require '/app/core/helpers.php';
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
$h = password_hash_safe('fast-check');
$info = password_get_info($h);
ok('test config uses cheap bcrypt cost 4',
    $info['algoName'] === 'bcrypt' && ($info['options']['cost'] ?? 0) === 4);
ok('fast test hash verifies', password_verify('fast-check', $h));
exit($failed === 0 ? 0 : 1);
'''

with tempfile.TemporaryDirectory(prefix='retrobb-crypto-') as td:
    cfg = os.path.join(td, 'config.php')
    with open(cfg, 'w', encoding='utf-8') as fh:
        fh.write("<?php return ['password_hash_test_fast' => true];\n")
    proc = subprocess.run(
        ['docker', 'run', '--rm', '-i', '-v', ROOT + '/core:/app/core',
         '-v', cfg + ':/app/config.php:ro', '-w', '/app', 'retrobb-php', 'php'],
        input=FAST_PHP, capture_output=True, text=True,
    )
    if proc.returncode != 0 and 'PASS' not in proc.stdout:
        check('fast password hash check runs', False, (proc.stderr or proc.stdout).strip()[-300:])
    else:
        for line in proc.stdout.splitlines():
            if line.startswith(('PASS ', 'FAIL ')):
                check(line[5:], line.startswith('PASS '))

finish()
