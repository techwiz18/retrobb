#!/usr/bin/env python3
"""core/Guard.php is the only place a request is refused (issue #39).

A refusal must not be invented per controller: no 403/404/419 status, no error
view, no hand-rolled CSRF check, and no bare refusal body. Those four shapes
are scanned across the PHP that serves the board; the shared module is the one
allowed home.

Documented exception: the single 404 in Bootstrap::cli() enforces the CLI mode
contract (issue #105). The check requires that call and scans for any other
refusal status in Bootstrap as usual.

The request's Referer header has one reader, Guard::refererPath() (issue #160):
any other read of HTTP_REFERER under controllers, core, plugins or public is a
violation, so no caller grows its own validation.

Not in scope: bin/*.php carry no refusal at all — Bootstrap::cli owns it, so
bincheck asserts the empty-404 behaviour instead — and public/install.php (a
standalone installer with its own request handling).
views/errors/* are the templates Guard renders, so they are allowed by design.

    python3 scripts/guardcheck.py     # static; no board needed

Exit 0 = the contract holds. Exit 1 = a controller refuses on its own.
"""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from _php import mask_comments

ROOT = Path(__file__).resolve().parent.parent
SEAM = ROOT / 'core' / 'Guard.php'
BOOTSTRAP = ROOT / 'core' / 'Bootstrap.php'
ROOTS = ['controllers', 'core', 'plugins']

CLI_REFUSAL = re.compile(
    r'^[ \t]*public static function cli\s*\(\s*string\s+\$root\s*\)\s*:\s*void\s*\{'
    r"""\s*if\s*\(\s*PHP_SAPI\s*!==\s*(['"])cli\1\s*\)\s*\{"""
    r'\s*(?P<status>http_response_code)\s*\(\s*404\s*\)\s*;\s*exit\s*;\s*\}', re.M)

RULES = [
    ('refusal status', re.compile(r'http_response_code\s*\(\s*(?:403|404|419)\b')),
    ('refusal view', re.compile(r"View::render\s*\(\s*['\"]errors/(?:403|404|refused)['\"]")),
    ('hand-rolled CSRF check', re.compile(r'Csrf::verify\s*\(')),
    ('bare refusal body', re.compile(r"echo\s+['\"](?:Forbidden|CSRF mismatch)")),
]


def sources():
    for root in ROOTS:
        for path in sorted((ROOT / root).rglob('*.php')):
            if path == SEAM:
                continue
            yield path


violations = []
cli_refusal = None
for path in sources():
    source = path.read_text(encoding='utf-8')
    lines = source.splitlines()
    if path == BOOTSTRAP:
        source = mask_comments(source)
        cli_refusal = CLI_REFUSAL.search(source)
    for label, pattern in RULES:
        for match in pattern.finditer(source):
            if (path == BOOTSTRAP and label == 'refusal status' and cli_refusal
                    and match.start() == cli_refusal.start('status')):
                continue
            lineno = source.count('\n', 0, match.start()) + 1
            violations.append('%s:%d [%s] %s' % (
                path.relative_to(ROOT), lineno, label, lines[lineno - 1].strip()))

check('Guard.php is the only refusal renderer', not violations,
      '\n  ' + '\n  '.join(violations) if violations else '')

referer_reads = []
referer_pattern = re.compile(r"HTTP_REFERER")
for root in ROOTS + ['public']:
    for path in sorted((ROOT / root).rglob('*.php')):
        if path == SEAM:
            continue
        source = mask_comments(path.read_text(encoding='utf-8'))
        for match in referer_pattern.finditer(source):
            lineno = source.count('\n', 0, match.start()) + 1
            referer_reads.append('%s:%d' % (path.relative_to(ROOT), lineno))
check('Guard::refererPath() is the only HTTP_REFERER reader', not referer_reads,
      '\n  ' + '\n  '.join(referer_reads) if referer_reads else '')
check('Guard owns the referer read', 'HTTP_REFERER' in mask_comments(SEAM.read_text(encoding='utf-8')))

# Guard must actually own each rendered shape, or the scan above proves nothing.
seam = SEAM.read_text(encoding='utf-8')
for label, pattern in RULES[:3]:
    check('Guard owns ' + label, bool(pattern.search(seam)))

# The one exemption must keep its refusal, or it is an unused hole.
check('Bootstrap cli() owns the CLI-refusal status', cli_refusal is not None)

finish()
