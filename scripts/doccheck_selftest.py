"""Self-test for doccheck's README version parsing.

doccheck's "Current pre-release" regex was greedy and captured a backtick from
a later paragraph once the README grew more code spans, so it reported the
wrong version and nothing noticed. These fixtures pin the parse.

Runs in the gate/CI via runtests.py SUITES; static, no board needed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, finish
from doccheck import looks_like_path, prerelease_claims

CASES = [
    # label, README text, expected claims
    ('correct line', 'Current pre-release: `0.7.0-beta.3`', ['0.7.0-beta.3']),
    ('wrong version is still parsed', 'Current pre-release: `0.6.9`', ['0.6.9']),
    ('later backticks are not captured',
     'Current pre-release: `0.7.0-beta.3`\n\nSee `core/helpers.php` and `README.md`.\n',
     ['0.7.0-beta.3']),
    ('stable line', 'Current release — `1.0.0`', ['1.0.0']),
    ('missing line claims nothing',
     'No release claimed. `core/helpers.php`.', []),
]


PATH_CASES = [
    # label, token, expected is-a-repo-path
    ('host deployment example', 'public_html/forum', False),
    ('www deployment example', 'www/forum', False),
    ('nested deployment example', 'public_html/sites/forum', False),
    ('repo path still checked', 'core/helpers.php', True),
    ('missing repo-looking path still checked', 'scripts/nope.py', True),
]


def main():
    for label, text, want in CASES:
        got = prerelease_claims(text)
        check(label, got == want, 'got %r, want %r' % (got, want))
    for label, token, want in PATH_CASES:
        got = looks_like_path(token)
        check(label, got == want, 'got %r, want %r' % (got, want))
    finish()


if __name__ == '__main__':
    main()
