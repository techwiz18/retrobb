#!/usr/bin/env python3
"""The update check compares versions, not publication order (#357).

Drives Releases::scan() with canned release pages in a throwaway PHP
container, then checks what the AdminCP dashboard shows from the cached
answer on the test board.
"""
import json
import subprocess

from _harness import check, finish
from _webtest import ROOT, get, login, session, sql

SCAN = r'''
require "core/Releases.php";
$in = json_decode(getenv("CASE"), true);
$page = fn(int $n): ?array => array_key_exists($n - 1, $in["pages"]) ? $in["pages"][$n - 1] : [];
echo json_encode(\RetroBB\Core\Releases::scan($page, $in["current"]));
'''


def scan(current, *pages):
    case = json.dumps({'current': current, 'pages': list(pages)})
    r = subprocess.run(
        ['docker', 'run', '--rm', '-e', 'CASE=' + case, '-v', ROOT + ':/app:ro', '-w', '/app',
         'php:8.3-cli', 'php', '-r', SCAN], capture_output=True, text=True, timeout=600)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {'error': (r.stdout + r.stderr)[-300:]}


def rel(tag, **kw):
    return dict({'tag_name': tag, 'draft': False, 'prerelease': False}, **kw)


got = scan('1.1.0', [rel('v1.0.9'), rel('v1.1.2'), rel('v1.1.0')])
check('newest on own line wins over a later-published older line',
      got == {'latest': 'v1.1.2', 'newer': None}, got)
got = scan('1.0.3', [rel('v1.1.0'), rel('v1.0.4'), rel('v1.2.1'), rel('v1.0.10')])
check('own line by number, newer line reported separately',
      got == {'latest': 'v1.0.10', 'newer': 'v1.2.1'}, got)
got = scan('1.0.3', [rel('v1.0.9', draft=True), rel('v1.0.5', prerelease=True),
                     rel('v1.1.0-rc1'), rel('v1.0.4')])
check('stable board: drafts and pre-releases skipped', got == {'latest': 'v1.0.4', 'newer': None}, got)
got = scan('1.1.0-rc1', [rel('v1.1.0-rc2', prerelease=True), rel('v1.0.4')])
check('pre-release board is offered a newer pre-release',
      got == {'latest': 'v1.1.0-rc2', 'newer': None}, got)
got = scan('1.0.3', [rel('v1.1.0')] * 100, [rel('v1.0.4')])
check('own line found beyond the first page', got == {'latest': 'v1.0.4', 'newer': 'v1.1.0'}, got)
got = scan('1.0.3', None)
check('a failed fetch is not an answer', got is None, got)
got = scan('1.0.3', [rel('v1.1.0')] * 100, None)
check('a failure part-way through is not an answer', got is None, got)


def cached(latest, newer):
    for key, value in (('update_latest', latest), ('update_newer', newer),
                       ('update_checked_at', 'now'), ('update_checked_for', current)):
        quoted = 'UNIX_TIMESTAMP()' if value == 'now' else "'%s'" % value
        sql('INSERT INTO settings (`key`,`value`) VALUES (\'%s\', %s) '
            'ON DUPLICATE KEY UPDATE `value`=VALUES(`value`)' % (key, quoted))


current = subprocess.run(
    ['sed', '-n', "s/^const RETROBB_VERSION = '\\(.*\\)';/\\1/p", ROOT + '/core/helpers.php'],
    capture_output=True, text=True).stdout.strip()
admin = session()
login(admin, 'admin', 'admin123')
try:
    cached(current, 'v9.9.0')
    page = get(admin, '/admin')[2]
    check('dashboard says the own line is current', '(up to date)' in page, current)
    check('dashboard reports the newer line', 'v9.9.0' in page)
    cached(current, '')
    page = get(admin, '/admin')[2]
    check('no newer line, nothing extra', 'newer release series' not in page)
finally:
    sql("DELETE FROM settings WHERE `key` LIKE 'update\\_%'")

finish()
