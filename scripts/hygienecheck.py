#!/usr/bin/env python3
"""Repository hygiene for the regression suite (static; no board needed).

Two silent-failure modes get a deterministic check so review does not have to
catch them (retro, ready-for-agent batch #1-#30):

- a suite file that is never registered in runtests.py therefore never runs;
- a suite that hardcodes a shared-fixture id instead of discovering it
  (AGENTS.md "Test discipline"), which only fails on a drifted board.

Registered in runtests.py so the gate and CI run it.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')

# Library + tooling live beside the suites; the skip list is the suites that
# need their own board/zips and are invoked explicitly (see runtests.py).
NOT_SUITES = {'_harness', 'runtests', 'doccheck'}
SKIP = {'installflow', 'avatartest', 'v2test', 'upgradetest', 'viewcount-mysql'}

# These predate the discover-your-ids rule and still read the canonical seed
# users/forums. The check guards new code; convert a file when it is next edited.
LEGACY_IDS = {'modflow'}


def suite_names():
    names = set()
    for name in os.listdir(SCRIPTS):
        if not name.endswith('.py'):
            continue
        stem = name[:-3]
        if stem in NOT_SUITES:
            continue
        text = open(os.path.join(SCRIPTS, name), encoding='utf-8').read()
        if '_harness' in text or 'RETROBB_TEST_BASE' in text:
            names.add(stem)
    return names


def registered():
    text = open(os.path.join(SCRIPTS, 'runtests.py'), encoding='utf-8').read()
    body = text.split('SUITES = [', 1)[1].split(']', 1)[0]
    return set(re.findall(r"'([a-z0-9]+)'", body))


def main():
    suites = suite_names()
    listed = registered()

    unregistered = sorted(s for s in suites if s not in listed and s not in SKIP)
    check('every test suite is registered in runtests.py SUITES',
          not unregistered,
          'unregistered: ' + ', '.join(unregistered) if unregistered else
          '%d suites' % len(suites))

    missing = sorted(listed - suites)
    check('every SUITES entry has a script',
          not missing,
          'no script: ' + ', '.join(missing) if missing else '%d entries' % len(listed))

    # Shared-fixture ids (user/forum/sender). A `WHERE id=<n>` lookup is
    # allowed: testenv seeds canonical row ids, but the shared user/forum
    # fixtures drift between suites. Zero-initialised variables are not ids.
    pattern = re.compile(r"\b(?:user_id|forum_id|sender_id)\s*=\s*[1-9]\d*")
    offenders = []
    for stem in sorted(suites - LEGACY_IDS):
        path = os.path.join(SCRIPTS, stem + '.py')
        for lineno, line in enumerate(open(path, encoding='utf-8'), 1):
            if pattern.search(line):
                offenders.append('%s:%d' % (stem, lineno))
    check('suites discover fixture ids instead of hardcoding them',
          not offenders,
          'hardcoded: ' + ', '.join(offenders) if offenders else
          'no shared-fixture literals (%s exempt)' % ', '.join(sorted(LEGACY_IDS)))

    note('checked %d suites against runtests.py' % len(suites))
    finish()


if __name__ == '__main__':
    main()
