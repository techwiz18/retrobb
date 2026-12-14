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
  core/Bootstrap.php (issue #102);
- a namespaced file referencing a built-in class without a leading backslash
  (`Throwable` resolving to `RetroBB\Core\Throwable`, issue #102).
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
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
from _php import mask_comments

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
# Viewer-visibility guard (issue #101, spec #97 decision 27): a controller or
# model that queries topics must apply the visibility module, and no module
# outside it may build a viewer forum-id list.
#
# Rule A scans controllers/**/*.php and models/*.php for topic-reading SQL.
# The pattern needs the SQL verb beside the table name so tally arrays
# ('topics' => 0), step names ('topics'), comments and variable names do not
# false-positive; full-line comments are skipped for the same reason. A file
# passes when it references ForumAccess anywhere (the predicate may live in
# its model), or carries its named exemption. Known limit: file-level — a new
# query added to a file that already applies the predicate elsewhere passes;
# the HTTP suite covers the known surfaces.
TOPIC_SQL = re.compile(r'\b(FROM|JOIN|UPDATE)\s+topics\b', re.I)
# Rule B catches the old shape two ways: a call to the now-private
# ForumAccess::forumIds() outside its module (qualified, so $forumIds
# locals in bin/seed.php do not match), and a hand-rolled
# "forum_id IN (...$var...)" where a PHP variable inside the parens marks a
# viewer-built list rather than a stored-literal one. The forum
# counter/recount queries are exempt. Known limit: same file-level limit as
# rule A; the HTTP suite covers the known surfaces.
HANDROLLED_FORUM_LIST = re.compile(r'forum_id\s+IN\s*\([^)]*\$', re.I)
FORUMIDS_CALL = re.compile(r'ForumAccess::forumIds\s*\(')
VISIBILITY_MODULE = 'core/ForumAccess.php'
# Not viewer listings, each with the marker its comment must carry:
# the importer copies every topic; Post::find is a single-row lookup the
# controller guards; TopicRead derives unread forum ids (out of scope, #97).
EXEMPT_TOPIC_QUERIES = {
    'controllers/ImportController.php': 'hygiene-exempt(importer)',
    'models/Post.php': 'hygiene-exempt(single-row)',
    'models/TopicRead.php': 'hygiene-exempt(unread-ids)',
}
EXEMPT_HANDROLLED_LIST = {'models/Topic.php': 'hygiene-exempt(viewer-counters)'}
# First-party PHP only: plugin queries are explicitly out of scope (spec #97),
# and storage holds throwaway boards, not modules.
SKIP_DIRS = {'plugins', 'storage', '.git', 'node_modules', 'vendor'}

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
    m = re.search(r"\bconst\s+FILES\s*=\s*\[(.*?)\]\s*;", mask_comments(text), re.S)
    return {match[2] for match in re.finditer(r"""(['"])([^'"]+\.php)\1""", m[1])} if m else set()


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


GLOBAL_TYPES = ('Throwable', 'Exception', 'PDO', 'PDOException', 'Closure',
                'stdClass', 'DateTime', 'DateTimeImmutable', 'JsonException')


def bare_global_problems():
    """Namespaced code must write \\Throwable or import it (issue #102).

    A bare `Throwable` inside `namespace RetroBB\\Core` resolves to
    `RetroBB\\Core\\Throwable`, so a catch or exception handler silently never
    matches. Files in the global namespace (core/helpers.php) are exempt.
    """
    pattern = re.compile(r'(?<![\\\w$])(%s)\b' % '|'.join(GLOBAL_TYPES))
    problems = []
    for sub in ('core', 'models', 'controllers'):
        for path in sorted(glob.glob(os.path.join(ROOT, sub, '**', '*.php'), recursive=True)):
            text = open(path, encoding='utf-8').read()
            if not re.search(r'^namespace\s', text, re.M):
                continue
            imported = set()
            for m in re.finditer(r'^\s*use\s+(?!function\b|const\b)\\?([\w\\]+)(?:\s+as\s+(\w+))?\s*;',
                                 text, re.M):
                imported.add(m.group(2) or m.group(1).rsplit('\\', 1)[-1])
            rel = os.path.relpath(path, ROOT)
            for lineno, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith(('//', '#', '*', '/*')):
                    continue
                for m in pattern.finditer(line):
                    if m.group(1) not in imported:
                        problems.append('%s:%d bare %s' % (rel, lineno, m.group(1)))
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


def controller_topic_lines(text):
    """Line numbers with topic-reading SQL, skipping full-line comments."""
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith('//') or s.startswith('#') or s.startswith('*') or s.startswith('/*'):
            continue
        if TOPIC_SQL.search(line):
            hits.append(lineno)
    return hits


def needs_forum_access(text):
    """A controller body queries topics without touching the visibility module."""
    return bool(controller_topic_lines(text)) and 'ForumAccess' not in text


def builds_forum_list(text):
    """A body builds a viewer forum-id list outside the visibility module."""
    return bool(HANDROLLED_FORUM_LIST.search(text) or FORUMIDS_CALL.search(text))


def first_party_php():
    """Every first-party *.php path, repo-relative."""
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.endswith('.php'):
                out.append(os.path.relpath(os.path.join(dirpath, name), ROOT))
    return out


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

    # The suite name is interpolated into paths, so it must be a known name.
    # Pre-approved tooling may pass a wildcard argument list here.
    bad = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, 'runtests.py'), '../hygienecheck'],
        cwd=ROOT, capture_output=True, text=True)
    check('runtests.py rejects a suite name outside SUITES',
          bad.returncode == 2 and 'unknown suite' in (bad.stdout + bad.stderr),
          'exit %d' % bad.returncode)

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

    bare = bare_global_problems()
    check('namespaced code prefixes built-in classes with a backslash',
          not bare,
          '; '.join(bare) if bare else 'built-ins resolved globally or imported')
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
    # --- viewer-visibility guard (issue #101) -----------------------------
    scoped = sorted(p for p in first_party_php()
                    if p.startswith('controllers/') or p.startswith('models/'))
    unscoped = [p for p in scoped
                if needs_forum_access(open(os.path.join(ROOT, p), encoding='utf-8').read())
                and not (p in EXEMPT_TOPIC_QUERIES
                         and EXEMPT_TOPIC_QUERIES[p] in open(os.path.join(ROOT, p), encoding='utf-8').read())]
    check('every controller or model querying topics applies the visibility module',
          not unscoped,
          'unscoped: ' + ', '.join(unscoped) if unscoped else
          '%d controllers/models, %d with topic SQL' % (
              len(scoped),
              sum(1 for p in scoped
                  if controller_topic_lines(open(os.path.join(ROOT, p), encoding='utf-8').read()))))

    handrolled = sorted(
        p for p in first_party_php()
        if p != VISIBILITY_MODULE
        and builds_forum_list(open(os.path.join(ROOT, p), encoding='utf-8').read())
        and not (p in EXEMPT_HANDROLLED_LIST
                 and EXEMPT_HANDROLLED_LIST[p] in open(os.path.join(ROOT, p), encoding='utf-8').read()))
    check('no module outside the visibility module builds a viewer forum-id list',
          not handrolled,
          'hand-rolled: ' + ', '.join(handrolled) if handrolled
          else 'only ForumAccess::visibleSql builds viewer lists')

    unmarked = [rel + ' lacks ' + marker
                for rel, marker in list(EXEMPT_TOPIC_QUERIES.items()) + list(EXEMPT_HANDROLLED_LIST.items())
                if marker not in open(os.path.join(ROOT, rel), encoding='utf-8').read()]
    check('visibility exemptions stay named in a comment',
          not unmarked,
          '; '.join(unmarked) if unmarked else
          '%d exemptions marked' % (len(EXEMPT_TOPIC_QUERIES) + len(EXEMPT_HANDROLLED_LIST)))

    # Self-checks: the rules must be proven, not vacuous. Each rule gets an
    # offending and a clean synthetic sample and must split them.
    offending_ctrl = "<?php\n$st = $pdo->prepare('SELECT * FROM topics WHERE id=?');\n"
    clean_ctrl = ("<?php\n// lists topics in scope\n"
                  "$st = $pdo->prepare('SELECT * FROM topics WHERE id=? AND ' . ForumAccess::visibleSql($me));\n")
    check('guard flags a controller or model topic query without the visibility module',
          needs_forum_access(offending_ctrl) and not needs_forum_access(clean_ctrl),
          'offending=%s clean=%s' % (needs_forum_access(offending_ctrl),
                                     needs_forum_access(clean_ctrl)))
    check('visibility guard scans models as well as controllers',
          any(p.startswith('models/') for p in scoped)
          and any(p.startswith('controllers/') for p in scoped),
          '%d controllers/models scanned' % len(scoped))
    offending_list = "<?php\n$q = $pdo->query(\"SELECT id FROM forums WHERE forum_id IN ($ids)\");\n"
    clean_list = "<?php\n$q = $pdo->query('SELECT id FROM forums WHERE forum_id IN (1,2)');\n"
    offending_call = "<?php\n$ids = ForumAccess::forumIds($user);\n"
    check('guard flags a hand-rolled viewer forum-id list and a forumIds call',
          builds_forum_list(offending_list) and builds_forum_list(offending_call)
          and not builds_forum_list(clean_list),
          'list=%s call=%s literal=%s' % (builds_forum_list(offending_list),
                                          builds_forum_list(offending_call),
                                          builds_forum_list(clean_list)))

    note('checked %d suites against runtests.py' % len(suites))
    finish()


if __name__ == '__main__':
    main()
