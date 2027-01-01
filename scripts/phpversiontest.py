#!/usr/bin/env python3
"""An unsupported PHP gets a plain message, not a parse error (#355).

Runs the real entry points under the php:7.4-cli and php:8.0-cli images:
the board and installer through PHP's built-in server, bin/migrate.php on the
command line. Running them on 7.4 is also what keeps every file loaded before
the check parseable there. Needs Docker, not a board.
"""
import json
import subprocess

from _harness import check, finish
from _webtest import ROOT

# Serves public/ inside the container and reports each page's status and body.
PROBE = r'''
php -S 127.0.0.1:8000 -t public >/dev/null 2>&1 &
sleep 1
php -r '
$out = [];
foreach (["/index.php", "/install.php"] as $path) {
    $ctx = stream_context_create(["http" => ["ignore_errors" => true, "follow_location" => 0]]);
    $body = file_get_contents("http://127.0.0.1:8000" . $path, false, $ctx);
    preg_match("~\s(\d{3})\b~", $http_response_header[0] ?? "", $m);
    $out[$path] = [(int) ($m[1] ?? 0), (string) $body, PHP_VERSION];
}
echo json_encode($out);
'
'''


def run(image, script):
    return subprocess.run(
        ['docker', 'run', '--rm', '-v', ROOT + ':/app:ro', '-w', '/app', image,
         'sh', '-c', script], capture_output=True, text=True, timeout=600)


for image in ('php:7.4-cli', 'php:8.0-cli'):
    web = run(image, PROBE)
    try:
        pages = json.loads(web.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        check(image + ': built-in server answered', False, web.stderr.strip()[-300:])
        continue
    for path, (status, body, running) in pages.items():
        label = '%s %s' % (image, path)
        check(label + ': status 503', status == 503, status)
        check(label + ': names the required version', 'PHP 8.1' in body, body[:200])
        check(label + ': names the running version', running in body, body[:200])
        check(label + ': no PHP error text', 'error' not in body.lower(), body[:200])
    cli = run(image, 'php bin/migrate.php')
    said = cli.stdout + cli.stderr
    check(image + ': migrate exits non-zero', cli.returncode != 0, cli.returncode)
    check(image + ': migrate names the required version', 'PHP 8.1' in said, said[:200])
    check(image + ': migrate reports no parse or fatal error',
          'Parse error' not in said and 'Fatal error' not in said, said[:200])

finish()
