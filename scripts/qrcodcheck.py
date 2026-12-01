#!/usr/bin/env python3
"""QR encoder golden self-check (ticket #79).

core/Qr.php encodes the TOTP provisioning URI as an inline SVG (byte mode,
level M, automatic version, 4-module quiet zone). This suite runs it inside
the shared CLI image for three otpauth:// payloads, parses each SVG back into
a module matrix, decodes the BCH-protected format and version information
out of that matrix, and compares every module (quiet zone included) against
the committed golden matrices in scripts/fixtures/qr_golden.json. It then
rasterises one payload with rsvg and decodes it with zbar, so a code the
matrix says is right but the page paints blank still fails (issue #87).

The goldens came from an independent implementation, Python `qrcode` 7.4.2
(same payload, EC level M, explicit mask pattern chosen by our encoder), so
the suite needs no Python packages at run time. Regenerate only after a
deliberate encoder change, with the generator installed:

    python3 scripts/qrcodcheck.py --regen

--regen refuses to write the fixture unless the PHP and Python matrices are
identical, so regeneration can never weaken the comparison.

No board or database is needed: like cryptocheck, only core/ is mounted.
"""
import base64
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish, note

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, 'scripts', 'fixtures', 'qr_golden.json')

G15, G15_MASK, G18 = 0x537, 0x5412, 0x1F25
SVG = '{http://www.w3.org/2000/svg}'


def otpauth(issuer, account):
    """The URI shape MfaController::enrollVars() builds."""
    from urllib.parse import quote
    iss = quote(issuer, safe='')
    return ('otpauth://totp/%s:%s?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP'
            '&issuer=%s&algorithm=SHA1&digits=6&period=30'
            % (iss, quote(account, safe=''), iss))


# One payload per code path the enrollment page can hit: the remainder-bit
# versions (v6), the version-info versions (v7), and v10's 16-bit length
# field plus unequal interleaved blocks.
PAYLOADS = [
    otpauth('R', 'ab'),
    otpauth('RetroBB', 'dan'),
    otpauth('RetroBB Forums Community & Feedback', 'mfa_probe_user'),
]

PHP = r'''<?php
declare(strict_types=1);
require '/app/core/Qr.php';
use RetroBB\Core\Qr;
foreach (json_decode((string) base64_decode((string) getenv('QR_CASES')),
        true) as $payload) {
    $svg = Qr::svg((string) $payload);
    echo $svg === null ? "QR-TOO-LONG" : $svg;
    echo "\n\x1e";
}
'''


def run_php(payloads):
    """One SVG (or QR-TOO-LONG) per payload, straight from core/Qr.php."""
    proc = subprocess.run(
        ['docker', 'run', '--rm', '-i',
         '-e', 'QR_CASES=' + base64.b64encode(json.dumps(payloads).encode()).decode(),
         '-v', ROOT + '/core:/app/core', '-w', '/app', 'retrobb-php', 'php'],
        input=PHP, capture_output=True, text=True,
    )
    if '\x1e' not in proc.stdout and proc.returncode != 0:
        return None, (proc.stderr or proc.stdout).strip()[-400:]
    parts = proc.stdout.split('\n\x1e')
    return parts[:-1], None


def scan_svg(svg):
    """Rasterise the SVG with rsvg and decode it with zbar (independent of
    our matrix). Returns (decoded text, error)."""
    proc = subprocess.run(
        ['docker', 'run', '--rm', '-i', 'retrobb-php',
         'sh', '-c', 'rsvg-convert -w 480 -o /tmp/qr.png && zbarimg --quiet --raw /tmp/qr.png'],
        input=svg, capture_output=True, text=True,
    )
    if proc.returncode != 0:
        error = 'scan command exited %d' % proc.returncode
        if proc.stderr.strip():
            error += ': ' + proc.stderr.strip()
        if proc.returncode == 127:
            error += ('\nRebuild the scan image: '
                      'docker build -t retrobb-php -f docker/Dockerfile.cli-mysql .')
        return None, error
    return proc.stdout.strip(), None


def parse_svg(svg):
    """The module matrix the SVG paints (quiet zone included), plus the
    envelope attributes the enrollment page relies on."""
    root = ET.fromstring(svg)
    dim = int(root.get('viewBox').split()[2])
    matrix = [[0] * dim for _ in range(dim)]
    path = root.find(SVG + 'path')
    d = path.get('d', '')
    # A bare horizontal run encloses no area, so the fill paints nothing and
    # the code renders blank (issue #87). Every run must close a 1-unit-tall
    # rectangle, with only SVG whitespace allowed between runs.
    end = 0
    filled_rects = True
    for match in re.finditer(r'M([0-9]+)[ \t\r\n]+([0-9]+)h([0-9]+)v1h-([0-9]+)z', d):
        x, y, run, back = map(int, match.groups())
        if d[end:match.start()].strip(' \t\r\n') or run != back:
            filled_rects = False
        end = match.end()
        if run == 0 or y >= dim or x + run > dim:
            filled_rects = False
            continue
        for k in range(run):
            matrix[y][x + k] = 1
    envelope = {
        'filled_rects': end > 0 and filled_rects and not d[end:].strip(' \t\r\n'),
        'd': d[:60] + ('…' if len(d) > 60 else ''),
    }
    envelope.update({
        'root': root.tag == SVG + 'svg',
        'width': root.get('width'),
        'viewBox': root.get('viewBox') == '0 0 %d %d' % (dim, dim),
        'role': root.get('role'),
        'label': root.get('aria-label') or '',
        'title': (root.findtext(SVG + 'title') or '').strip(),
        'rect': root.find(SVG + 'rect') is not None
        and root.find(SVG + 'rect').get('width') == str(dim),
    })
    return matrix, envelope


def rows(matrix):
    return [''.join('1' if v else '0' for v in row) for row in matrix]


def decode_format(inner):
    """(level, mask, bch_ok) from the first copy of the format information."""
    bits = 0
    for i in range(15):
        if i < 6:
            bit = inner[i][8]
        elif i < 8:
            bit = inner[i + 1][8]
        elif i == 8:
            bit = inner[8][7]
        else:
            bit = inner[8][14 - i]
        bits |= bit << i
    value = bits ^ G15_MASK
    data, rem = value >> 10, value & 0x3FF
    d = data << 10
    while d.bit_length() >= G15.bit_length():
        d ^= G15 << (d.bit_length() - G15.bit_length())
    return data >> 3, data & 7, d == rem


def decode_version(inner, size):
    """(version, bch_ok) from the version information, v7+ only."""
    first = second = 0
    for i in range(18):
        first |= inner[i // 3][i % 3 + size - 11] << i
        second |= inner[i % 3 + size - 11][i // 3] << i
    if first != second:
        return 0, False
    d = first & 0xFFF
    v = first >> 12
    rem = v << 12
    while rem.bit_length() >= G18.bit_length():
        rem ^= G18 << (rem.bit_length() - G18.bit_length())
    return v, rem == d


def examine(svg, label):
    """Decode a parsed symbol; return (inner matrix, mask) on success."""
    matrix, envelope = parse_svg(svg)
    ok = envelope['root'] and envelope['viewBox'] and envelope['rect']
    check(label + ' is an inline SVG with a quiet-zone background', ok, envelope)
    check(label + ' paints dark modules as filled rectangles',
          envelope['filled_rects'], envelope['d'])
    check(label + ' is capped at 240px with accessible fallback text',
          envelope['width'] == '240' and envelope['role'] == 'img'
          and envelope['label'] != '' and envelope['title'] != '', envelope)
    size = len(matrix) - 8
    inner = [row[4:-4] for row in matrix[4:-4]]
    level, mask, bch = decode_format(inner)
    check(label + ' declares error-correction level M (BCH-checked)',
          level == 0 and bch, (level, mask, bch))
    if size >= 45:  # v7+: the version information must decode and agree
        version, vbch = decode_version(inner, size)
        check(label + ' carries valid version information',
              vbch and version == (size - 17) // 4, (version, vbch))
    return inner, mask


def main():
    regen = '--regen' in sys.argv
    if regen:
        from qrcode import QRCode
        from qrcode.constants import ERROR_CORRECT_M
        svgs, error = run_php(PAYLOADS)
        check('the PHP encoder runs', error is None, error)
        if error is not None:
            finish()
            return
        cases = []
        agree = True
        for payload, svg in zip(PAYLOADS, svgs):
            label = 'payload %s' % payload[len('otpauth://totp/'):][:24]
            inner, mask = examine(svg, label)
            version = (len(inner) - 17) // 4
            golden = QRCode(error_correction=ERROR_CORRECT_M,
                            mask_pattern=mask, border=4)
            golden.add_data(payload, optimize=0)  # byte mode, like Qr.php
            golden.make()
            same_version = golden.version == version
            check(label + ' picks the same version as qrcode', same_version,
                  (version, golden.version))
            same = rows(golden.get_matrix()) == rows(
                [[v for v in row] for row in parse_svg(svg)[0]])
            check(label + ' matches the qrcode matrix exactly', same)
            agree = agree and same_version and same
            cases.append({
                'payload': payload,
                'version': version,
                'mask': mask,
                'matrix': rows(golden.get_matrix()),
            })
        if agree:
            os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
            with open(FIXTURE, 'w') as fh:
                json.dump({'cases': cases}, fh, indent=1)
                fh.write('\n')
            note('wrote %s (regenerated; compare mode is the gate)' % FIXTURE)
        else:
            note('refused to write the fixture: the implementations differ')
        finish()
        return

    with open(FIXTURE) as fh:
        cases = json.load(fh)['cases']
    payloads = [c['payload'] for c in cases]
    # Level M stops at v10 (213 bytes); beyond that the page needs the key.
    payloads.append(cases[0]['payload'] + 'x' * 300)
    svgs, error = run_php(payloads)
    check('the PHP encoder runs', error is None, error)
    if error is not None:
        finish()
        return
    for case, svg in zip(cases, svgs):
        label = 'payload %s' % case['payload'][len('otpauth://totp/'):][:24]
        inner, mask = examine(svg, label)
        size = 4 * case['version'] + 17
        check(label + ' is the recorded version',
              len(inner) == size, (len(inner), case['version']))
        check(label + ' uses the recorded mask', mask == case['mask'],
              (mask, case['mask']))
        check(label + ' matches the golden matrix module for module',
              rows(inner) == [r[4:-4] for r in case['matrix'][4:-4]])
    check('a payload too long for level M renders no code',
          svgs[-1] == 'QR-TOO-LONG', svgs[-1][:40])
    # The matrix can be perfect while the page paints nothing (issue #87), so
    # scan one for real, through a rasteriser and decoder we did not write.
    scanned, scan_error = scan_svg(svgs[0])
    check('a rasterised code scans back to its otpauth URI',
          scan_error is None and scanned == cases[0]['payload'],
          scan_error if scan_error is not None else scanned[:60])
    finish()


if __name__ == '__main__':
    main()
