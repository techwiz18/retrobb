#!/usr/bin/env python3
"""Repository hygiene for the regression suite (static; no board needed).

Silent-failure modes get a deterministic check so review does not have to
catch them (retro, ready-for-agent batch #1-#30):

- a suite file that is never registered in runtests.py therefore never runs;
- a suite that hardcodes a shared-fixture id instead of discovering it
  (AGENTS.md "Test discipline"), which only fails on a drifted board;
- a migration that breaks a mechanical rule in docs/ops/migrations.md (a
  misnumbered header, a missing final `;`, a table missing from the migrator's
  `$ours` whitelist, a non-InnoDB engine).
- a core, model or controller file missing from the startup require graph in
  core/Bootstrap.php (issue #102).

Registered in runtests.py so the gate and CI run it.
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
MIGRATIONS = os.path.join(ROOT, 'migrations')

# Library + tooling live beside the suites; the skip list is the suites that
# need their own board/zips and are invoked explicitly (see runtests.py).
NOT_SUITES = {'_harness', '_webtest', 'runtests', 'doccheck'}
SKIP = {'avatartest', 'v2test', 'viewcount-mysql'}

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
    return set(re.findall(r"'([a-z0-9_]+)'", body))


def ours_tables():
    """The charset-healing whitelist in core/Migrator.php."""
    text = open(os.path.join(ROOT, 'core', 'Migrator.php'), encoding='utf-8').read()
    m = re.search(r"\$ours\s*=\s*\[(.*?)\];", text, re.S)
    return set(re.findall(r"'([a-z0-9_]+)'", m.group(1))) if m else set()


def bootstrap_graph():
    """The single ordered require graph in core/Bootstrap.php."""
    text = open(os.path.join(ROOT, 'core', 'Bootstrap.php'), encoding='utf-8').read()
    m = re.search(r"FILES\s*=\s*\[(.*?)\];", text, re.S)
    return set(re.findall(r"'([^']+\.php)'", m.group(1))) if m else set()


def graph_problems():
    """Every core/model/controller file must be in the startup graph (issue #102)."""
    graph = bootstrap_graph()
    if not graph:
        return ['core/Bootstrap.php: could not parse the FILES require graph']
    problems = []
    for sub in ('core', 'models', 'controllers'):
        for path in sorted(glob.glob(os.path.join(ROOT, sub, '**', '*.php'), recursive=True)):
            rel = os.path.relpath(path, ROOT)
            if rel == os.path.join('core', 'Bootstrap.php'):
                continue
            if rel not in graph:
                problems.append('%s: missing from the Bootstrap FILES require graph' % rel)
    return problems


def migration_problems():
    """Mechanical rules from docs/ops/migrations.md, per migrations/*.sql."""
    ours = ours_tables()
    if not ours:
        return ['core/Migrator.php: could not parse the $ours whitelist']
    problems = []
    for path in sorted(glob.glob(os.path.join(MIGRATIONS, '*.sql'))):
        name = os.path.basename(path)
        number = name[:3]
        text = open(path, encoding='utf-8').read()
        lines = text.splitlines()

        header = []
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith('--'):
                break
            header.append(stripped)
        for line in header:
            m = re.match(r'--\s+(?:RetroBB\s+)?(\d{3})\b', line)
            if m and m.group(1) != number:
                problems.append('%s: header says %s, filename says %s'
                                % (name, m.group(1), number))

        body = list(lines)
        while body and (not body[-1].strip() or body[-1].strip().startswith('--')):
            body.pop()
        if not body or not body[-1].rstrip().endswith(';'):
            problems.append('%s: last statement does not end with a semicolon' % name)

        for table in re.findall(
                r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?([A-Za-z0-9_]+)',
                text, re.I):
            if table not in ours:
                problems.append('%s: CREATE TABLE %s is not in core/Migrator.php $ours'
                                % (name, table))

        for engine in re.findall(r'ENGINE\s*=\s*(\w+)', text, re.I):
            if engine.lower() != 'innodb':
                problems.append('%s: ENGINE=%s (only InnoDB)' % (name, engine))
    return problems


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

    problems = migration_problems()
    check('migrations follow docs/ops/migrations.md',
          not problems,
          '; '.join(problems) if problems else 'header, terminator, $ours, engine')

    missing = graph_problems()
    check('every core/model/controller file is in the startup require graph',
          not missing,
          '; '.join(missing) if missing else '%d files in graph' % len(bootstrap_graph()))

    note('checked %d suites against runtests.py' % len(suites))
    finish()


if __name__ == '__main__':
    main()
