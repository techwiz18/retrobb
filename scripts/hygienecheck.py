#!/usr/bin/env python3
"""Repository hygiene for the regression suite (static; no board needed).

Silent-failure modes get a deterministic check so review does not have to
catch them (retro, ready-for-agent batch #1-#30):

- a suite file that is never registered in runtests.py therefore never runs;
- a suite that hardcodes a shared-fixture id instead of discovering it
  (AGENTS.md "Test discipline"), which only fails on a drifted board;
- a migration that breaks a mechanical rule in docs/ops/migrations.md (a
  misnumbered header, a missing final `;`, a table missing from migrate.php's
  `$ours` whitelist, a non-InnoDB engine);
- a controller or model that re-invents the page seam, or a view that emits its
  own page links, instead of using core/Page.php and the shared pager
  (ADR 0004, spec #109).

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

# The one module that may read a page parameter or count pages, and the one
# partial that may emit page links (ADR 0004). These are file-level source
# rules: a list that funnels its page through another helper still passes, so
# the HTTP suites cover the list families we know.
PAGE_MODULE = os.path.join('core', 'Page.php')
PAGER = os.path.join('views', 'partials', 'page-pager.php')
PAGE_RULES = (
    ('controllers', re.compile(
        r"\$_(?:GET|REQUEST)\s*\[\s*['\"](?:mod)?page['\"]\s*\]"
        r"|filter_input\s*\(\s*INPUT_GET\s*,\s*['\"](?:mod)?page['\"]"),
     'parses a page parameter'),
    ('models', re.compile(
        r"\$_(?:GET|REQUEST)\s*\[\s*['\"](?:mod)?page['\"]\s*\]"
        r"|filter_input\s*\(\s*INPUT_GET\s*,\s*['\"](?:mod)?page['\"]"),
     'parses a page parameter'),
    ('controllers', re.compile(
        r"(?:ceil|round|intdiv)\s*\([^;\n]*\bper_?pages?\b"
        r"|\$pages?\s*=[^;\n]*/\s*\$?[A-Za-z_]*per_?pages?\b", re.I),
     'computes a page count'),
    ('models', re.compile(
        r"(?:ceil|round|intdiv)\s*\([^;\n]*\bper_?pages?\b"
        r"|\$pages?\s*=[^;\n]*/\s*\$?[A-Za-z_]*per_?pages?\b", re.I),
     'computes a page count'),
    ('views', re.compile(
        r"<a\b[^>]*\bhref=\"[^\"]*(?:[?&](?:amp;)?(?:mod)?page=|/page-\d+)"),
     'emits page links'),
)
# Planted bad snippets must offend; the real allowed files must not. Pins the
# matchers themselves so a rule that silently stops matching fails the gate.
PAGE_CASES = [
    ('page parameter read', 'controllers/Bad.php',
     "$p = (int) ($_GET['page'] ?? 1);", True),
    ('dead modpage read', 'controllers/Bad.php',
     "$p = (int) ($_GET['modpage'] ?? 1);", True),
    ('page count from a per-page size', 'models/Bad.php',
     '$pages = (int) ceil($total / $perPage);', True),
    ('view-built page link', 'views/bad.php',
     '<a href="?page=<?= $i ?>"><?= $i ?></a>', True),
    ('view-built pretty page link', 'views/bad.php',
     '<a href="<?= e($base . \'/page-2\') ?>">2</a>', True),
    ('a non-anchor helper call is not page-link emission', 'views/bad.php',
     '<?php $next = $seam->urlFor(\'list\', [\'page\' => $i]); ?>', False),
    ('the page module may parse and count', PAGE_MODULE, None, False),
    ('the shared pager may emit links', PAGER, None, False),
]


def page_seam_hits(rel, text):
    """Page-seam problems in one file; its path decides which rules apply."""
    if rel in (PAGE_MODULE, PAGER):
        return []
    hits = []
    for folder, pattern, what in PAGE_RULES:
        if not rel.startswith(folder + os.sep):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                hits.append('%s:%d %s' % (rel, lineno, what))
    return hits


def page_seam_offenders():
    offenders = []
    for folder, _pattern, _what in PAGE_RULES:
        for path in sorted(glob.glob(os.path.join(ROOT, folder, '**', '*.php'),
                                     recursive=True)):
            rel = os.path.relpath(path, ROOT)
            with open(path, encoding='utf-8') as fh:
                offenders.extend(page_seam_hits(rel, fh.read()))
    return sorted(set(offenders))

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
    """The charset-healing whitelist in bin/migrate.php."""
    text = open(os.path.join(ROOT, 'bin', 'migrate.php'), encoding='utf-8').read()
    m = re.search(r"\$ours\s*=\s*\[(.*?)\];", text, re.S)
    return set(re.findall(r"'([a-z0-9_]+)'", m.group(1))) if m else set()


def migration_problems():
    """Mechanical rules from docs/ops/migrations.md, per migrations/*.sql."""
    ours = ours_tables()
    if not ours:
        return ['bin/migrate.php: could not parse the $ours whitelist']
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
                problems.append('%s: CREATE TABLE %s is not in bin/migrate.php $ours'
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

    offenders = page_seam_offenders()
    check('the page seam is the only page arithmetic (ADR 0004)',
          not offenders,
          '; '.join(offenders[:5]) if offenders else
          'no controller/model page parse, no view page link')

    wrong = []
    for label, rel, snippet, want in PAGE_CASES:
        if snippet is None:
            with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
                snippet = fh.read()
        if bool(page_seam_hits(rel, snippet)) != want:
            wrong.append(label)
    check('the page-seam rules bite (planted snippets + allowed files)',
          not wrong,
          'mismatched: ' + ', '.join(wrong) if wrong else '%d cases' % len(PAGE_CASES))

    note('checked %d suites against runtests.py' % len(suites))
    finish()


if __name__ == '__main__':
    main()
