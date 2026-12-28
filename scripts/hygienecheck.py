#!/usr/bin/env python3
r"""Repository hygiene for the regression suite (static; no board needed).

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

- the design-integrity contract (spec #125, issue #131): five static rules
  over the shipped files; see "Design guard" below for each rule and its limits.

- a CHANGELOG release section holding a duplicated bullet or a repeated `###`
  heading (issue #135): the `merge=union` attribute lets parallel branches both
  add lines, and a bad hand resolution is how duplicates got in.

- a POST form without an `action`: it submits to whatever URL rendered the
  page, and pages here also render at other routes after a refusal.

Registered in runtests.py so the gate and CI run it.
"""
import glob
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check, note, finish
import _suites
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

# Which scripts are suites, and the by-hand exceptions: scripts/_suites.py.

# These predate the discover-your-ids rule and still read the canonical seed
# users/forums. The check guards new code; convert a file when it is next edited.
LEGACY_IDS = {'modflow'}


def suite_names():
    """Every script matching the suite rule, by-hand ones included."""
    return set(_suites.discover(include_excluded=True))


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


CONFIG_REQUIRE_ONCE = re.compile(r'require_once[^;]*config\.php')


def config_require_once_problems():
    """config.php returns an array, so require_once hands back `true` on the
    second inclusion and a logged-in request 500s. Only class files use
    require_once."""
    problems = []
    for rel in first_party_php():
        for lineno, line in enumerate(read_rel(rel).splitlines(), 1):
            if CONFIG_REQUIRE_ONCE.search(line) and not line.lstrip().startswith(('//', '#', '*', '/*')):
                problems.append('%s:%d' % (rel, lineno))
    return problems


# Empty catches degrade silently (CODING_STANDARDS.md "Failures leave a trace").
# Existing best-effort cleanup/telemetry catches predate this check; keep their
# per-file counts as the baseline. Do not add entries: log the cause instead.
EMPTY_CATCH_BASELINE = {
    'controllers/AuthController.php': 3,
    'controllers/ImportController.php': 1,
    'controllers/MfaController.php': 1,
    'controllers/SitemapController.php': 1,
    'core/Bootstrap.php': 1,
    'core/helpers.php': 3,
    'models/EmailVerification.php': 1,
    'models/Mfa.php': 1,
    'models/Notification.php': 2,
    'models/PasswordReset.php': 2,
    'models/PendingErasure.php': 1,
    'models/Pm.php': 1,
    'models/RememberToken.php': 3,
    'models/Topic.php': 1,
    'models/TopicRead.php': 1,
    'public/install.php': 2,
}
EMPTY_CATCH = re.compile(r'catch\s*\([^)]*\)\s*\{([^{}]*)\}', re.S)


def empty_catch_hits(text):
    """Line numbers of catch blocks with no code (comments do not count)."""
    masked = mask_comments(text)
    return [masked[:m.start()].count('\n') + 1
            for m in EMPTY_CATCH.finditer(masked) if not m.group(1).strip()]


def empty_catch_problems():
    problems = []
    for rel in first_party_php():
        hits = empty_catch_hits(read_rel(rel))
        allowed = EMPTY_CATCH_BASELINE.get(rel, 0)
        if len(hits) > allowed:
            problems.extend('%s:%d empty catch' % (rel, line) for line in hits[allowed:])
    return problems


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


# --- POST forms name their action --------------------------------------------
# A form without an `action` submits to the URL that rendered the page. A view
# rendered again at another route (login at /login/passkey, "request a fresh
# one" at /reset-password) then posts to the wrong handler. The scan reads
# source text, so the token it demands is the attribute itself. A tag ends at
# the first `>` outside PHP and quotes. In PHP strings the quotes may be
# backslash-escaped. Known limit: a tag assembled from several PHP strings is
# judged on the part up to its first `>`.
PHP_ISLAND = re.compile(r'<\?(?:php\b|=).*?(?:\?>|\Z)', re.S)
FORM_TAG = re.compile(r'''<form\b(?:"[^"]*"|'[^']*'|[^>"'])*>''', re.I)
POST_METHOD = re.compile(r'''\smethod\s*=\s*\\?["']?\s*post\b''', re.I)
ACTION_VALUE = re.compile(r'''\saction\s*=\s*(?:\\?(["'])(?!\s*\\?\1)|[^\s"'>\\])''', re.I)
FORM_CASES = [
    ('a bare post form', '<form method="post">', True),
    ('attributes in any order and case', '<FORM class="a" METHOD=\'POST\'>', True),
    ('an unquoted method', '<form method=post>', True),
    ('a tag that spans lines', '<form\n  class="form"\n  method="post"\n>', True),
    ('PHP holding a > before the method',
     '<form class="<?= $a->b ? \'x\' : \'y\' ?>" method="post">', True),
    ('PHP between attributes', '<form <?php if ($a > 1): ?>id="x"<?php endif; ?> method="post">', True),
    ('action only inside PHP or a handler',
     '<form method="post" <?= $action = 1 ?> onsubmit="return go(\' action=\')">', True),
    ('a data-action attribute', '<form method="post" data-action="/x">', True),
    ('an empty action', '<form method="post" action="">', True),
    ('a post form echoed from a PHP string', "<?php echo '<form method=\"post\">';", True),
    ('an escaped post form in a PHP string', '<?php echo "<form method=\\"post\\">";', True),
    ('a post form with an action', '<form method="post" action="<?= e(url(\'/x\')) ?>">', False),
    ('an action on another line', '<form method="post"\n      action="<?= e(url(\'/x\')) ?>">', False),
    ('an action in a PHP string', "<?php echo '<form method=\"post\" action=\"install.php\">';", False),
    ('an escaped action in a PHP string', '<?php echo "<form method=\\"post\\" action=\\"$u\\">";', False),
    ('a get form', '<form method="get" class="form">', False),
    ('a form with no method (GET)', '<form class="form">', False),
    ('a commented-out form', '<?php // <form method="post">\n', False),
]


def actionless_forms(text):
    """Line numbers of POST forms that carry no action."""
    def island(match):
        code = mask_comments(match[0])
        # Markup built in a PHP string is scanned; other PHP is blanked to a
        # placeholder of equal length so its quotes and `>` cannot end a tag.
        return code if '<form' in code.lower() else re.sub(r'[^\n]', '_', code)

    text = PHP_ISLAND.sub(island, text)
    hits = []
    for match in FORM_TAG.finditer(text):
        tag = match[0]
        # Attribute values must not be mistaken for attributes.
        bare = re.sub(r'''(\bon\w+\s*=\s*)("[^"]*"|'[^']*')''', r'\1x', tag)
        if POST_METHOD.search(bare) and not ACTION_VALUE.search(bare):
            hits.append(text.count('\n', 0, match.start()) + 1)
    return hits


def form_source_files():
    """Shipped files that can hold a form, plugins included."""
    out = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard',
                          '--', '*.php', '*.js', '*.html'],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return sorted(p for p in out.splitlines() if os.path.isfile(os.path.join(ROOT, p)))


# --- Inline event handlers never interpolate server data (issue #290) -------
# Views keep PHP values out of inline on* attributes: HTML-decoded attribute
# text reaches the JS parser, so e() is not enough to stop a quote-bearing
# value from escaping a string. Confirmation text goes through data-confirm
# or another data-* attribute handled by forum.js. Known limit: a handler
# assembled from concatenated PHP strings is judged on the source text here.
HANDLER_ATTR = re.compile(
    r'''\bon(?:abort|afterprint|beforeprint|beforeunload|blur|canplay|canplaythrough|'''
    r'''change|click|contextmenu|copy|cut|dblclick|drag|dragend|dragenter|dragleave|'''
    r'''dragover|dragstart|drop|durationchange|emptied|ended|error|focus|focusin|'''
    r'''focusout|hashchange|input|invalid|keydown|keypress|keyup|load|loadeddata|'''
    r'''loadedmetadata|loadstart|message|mousedown|mouseenter|mouseleave|mousemove|'''
    r'''mouseout|mouseover|mouseup|offline|online|pagehide|pageshow|paste|pause|play|'''
    r'''playing|popstate|progress|ratechange|reset|resize|scroll|search|seeked|seeking|'''
    r'''select|stalled|storage|submit|suspend|timeupdate|toggle|touchcancel|touchend|'''
    r'''touchmove|touchstart|transitionend|unload|volumechange|waiting|wheel)'''
    r'''\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''', re.I)
HANDLER_CASES = [
    ('PHP inside a quoted onsubmit',
     "<form onsubmit=\"return confirm('Update <?= e($version) ?>')\">", True),
    ('short echo in an onclick', '<button onclick="<?= $action ?>">', True),
    ('single-quoted handler with a PHP block',
     "<form onsubmit='<?php echo $js; ?>'>", True),
    ('unquoted handler value with PHP', '<button onclick=<?= $x ?>>', True),
    ('static onsubmit confirm', "<form onsubmit=\"return confirm('Delete?')\">", False),
    ('static onclick', "<button onclick=\"return confirm('Reset?')\">", False),
    ('data-confirm carrying PHP is not a handler',
     '<form data-confirm="<?= e($name) ?>">', False),
    ('commented-out PHP example',
     '<?php // <form onsubmit="<?= e($v) ?>">\n', False),
    ('PHP assignment to a variable named only', '<?php $only = $row["id"]; ?>', False),
]


def dynamic_inline_handler_lines(text):
    """Line numbers of inline on* handlers whose value contains PHP output."""
    masked = mask_comments(text)
    hits = set()
    for match in HANDLER_ATTR.finditer(masked):
        value = next(g for g in match.groups() if g is not None)
        if '<?' in value:
            hits.add(masked.count('\n', 0, match.start()) + 1)
    return sorted(hits)


# --- Stored timestamps use the shared display renderers (issue #205) --------
# Views may only print a stored *_at/user_since value through time_html(),
# date_only_html(), local_time_html() or ban_term_html(). The scan reads source
# text, so it names the forbidden shapes; it does not prove the chosen renderer
# rendered the right value (datetimetest does that).
STAMP_KEY = re.compile(r"\[['\"](?:[a-z0-9_]*_at|user_since)['\"]\]")
STAMP_RENDERER = re.compile(r'\b(?:time_html|date_only_html|local_time_html|ban_term_html)\s*\(')
STAMP_DOUBLE_ESCAPE = re.compile(
    r'\be\(\s*(?:time_html|date_only_html|local_time_html|ban_term_html)\s*\(')
OBSOLETE_TIME_CALL = re.compile(r'\b(?:time_ago|post_date)\s*\(')
SHORT_ECHO = re.compile(r'<\?=(.*?)\?>', re.S)
RAW_STAMP_CASES = [
    ('escaped raw timestamp', "<?= e($row['created_at']) ?>", True),
    ('bare raw timestamp', "<?= $post['last_post_at'] ?>", True),
    ('date truncation in a view', "<?= substr($profile['created_at'], 0, 10) ?>", True),
    ('escaped helper markup', "<?= e(time_html($p['created_at'])) ?>", True),
    ('obsolete time_ago call', "<?= time_ago($when) ?>", True),
    ('shared timestamp renderer', "<?= time_html((string) $p['created_at']) ?>", False),
    ('date-only renderer', "<?= date_only_html((string) $u['user_since']) ?>", False),
    ('non-timestamp field', "<?= e($row['slug']) ?>", False),
    ('commented raw example', "<?php // <?= e($row['created_at']) ?>\n<?= time_html($x) ?>", False),
]


def stamp_output_problem(expr):
    """Whether one output expression prints a stored stamp outside a renderer."""
    expr = re.sub(r'\b(?:empty|isset)\s*\([^)]*\)', '', expr)
    if STAMP_DOUBLE_ESCAPE.search(expr) or OBSOLETE_TIME_CALL.search(expr):
        return True
    if not STAMP_KEY.search(expr) or STAMP_RENDERER.search(expr):
        return False
    stripped = expr.strip()
    return bool(
        re.match(r'e\s*\(', stripped)
        or re.match(r'(?:\((?:string|int)\)\s*)?\$[\w]+(?:\s*(?:\[[^\]]+\]|->\w+))+', stripped)
        or re.match(r'(?:substr|date|gmdate|strftime)\s*\(', stripped))


def raw_stamp_prints(text):
    """Line numbers of views printing stored stamps outside the shared renderers."""
    masked = mask_comments(text)
    hits = set()
    for match in SHORT_ECHO.finditer(masked):
        if stamp_output_problem(match.group(1)):
            hits.add(masked.count('\n', 0, match.start()) + 1)
    for match in re.finditer(r'\b(?:echo|print)\s+([^;]+);', masked):
        if stamp_output_problem(match.group(1)):
            hits.add(masked.count('\n', 0, match.start()) + 1)
    for match in OBSOLETE_TIME_CALL.finditer(masked):
        hits.add(masked.count('\n', 0, match.start()) + 1)
    return sorted(hits)


# --- Design guard (spec #125, issue #131) ------------------------------------
# Five static rules over the shipped files. The guard reads source text; it is
# not a browser, so it proves the contract is written down consistently, not
# that a page looks right (line measure, gradient restraint and overall balance
# stay manual, per the spec). The HTTP cases live in themecheck/installcheck.
#
#  1. No colour literal in a colour-bearing declaration (color, background,
#     fill, stroke, outline, box-shadow and their -color/-image forms) outside the token
#     blocks. Scanned: the stylesheet, every <style> block and every style="..."
#     attribute in first-party PHP. Exempt: borders (decorative,
#     not in the property set) and translucent rgba()/hsla() (alpha < 1).
#     Limits: SVG presentation attributes (fill="#...") are not scanned, so a
#     fixed brand mark or the QR code's black/white modules pass; a colour
#     built from several PHP pieces is judged on the text that is there. The
#     generated avatar background is the one exempt computed colour (marker
#     `design-exempt(avatar-hue)`); rule 4 proves its worst hue instead.
#  2. Every token block (any rule that declares a custom property) defines
#     exactly Theme::TOKENS, and every skin x mode has its block. The list is
#     read from core/Theme.php source, so the two sides cannot both be edited
#     by hand without the guard noticing.
#  3. Every skin's dark map defines the full token set and the auto map
#     (inside the prefers-color-scheme query) carries the same values.
#  4. The shipped palettes, resolved through the cascade the way a browser
#     does, meet Theme::CONTRAST_PAIRS at 4.5:1, and the generated avatar
#     initial (white on hsl(h,S%,L%) from core/helpers.php) meets 3:1 at its
#     worst hue. The declared pairs are joined by pairs DERIVED from the
#     stylesheet (derived_pairs, issue #136): every rule that sets `color` to
#     one token and a background made only of tokens is checked too, a gradient
#     on both stops, so an unlisted pair cannot pass. The derived pairs are
#     checked, never written back into CONTRAST_PAIRS. Known limits (skipped):
#     a rule with only one of colour/background; a side that is a literal,
#     currentColor, inherit or url(), or a custom property that is not a
#     palette token; text that inherits its colour from an ancestor rule;
#     a background set by a different rule or state than the colour (hover,
#     nesting); an inline <style> in PHP such as the installer's; and any
#     semantic pair with no single rule (link on row), which stays declared.
#  5. No decorative emoji or dingbat in view chrome (views/**, public/install.php).
#     Exempt: the picker partial, and reaction glyphs listed per file in
#     DESIGN_EMOJI_EXEMPT. Limit: only the pictograph and dingbat ranges in
#     EMOJI_RE are seen (functional arrows such as \u2191 \u2192 are text, not
#     icons); a character outside them, or an image, is not.
#
# Each rule is exercised on deliberately bad fixtures (design_guard_fixtures),
# so a rule that silently stops detecting fails the gate.
CSS_PATH = 'public/assets/style-retro.css'
COLOUR_PROP = re.compile(r'^(?:color|box-shadow|background(?:-color|-image)?|fill|stroke|outline(?:-color)?)$')
NAMED_COLOURS = set(
    'aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown '
    'burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan '
    'darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid '
    'darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet '
    'deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro '
    'ghostwhite gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki '
    'lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow '
    'lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray '
    'lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine '
    'mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise '
    'mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab '
    'orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru '
    'pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown '
    'seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan '
    'teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen'.split())
HEX_LITERAL = re.compile(r'#[0-9a-fA-F]{3,8}\b')
FUNC_LITERAL = re.compile(r'\b(rgba?|hsla?)\(([^)]*)\)', re.I)
STYLE_ATTR = re.compile(r"\bstyle=([\"'])(.*?)\1", re.S)
AVATAR_MARKER = 'design-exempt(avatar-hue)'
AVATAR_FILE = 'core/helpers.php'
AVATAR_INK = re.compile(r"color:#fff;(?=background:hsl\()")   # the initial is a fixed white, never an owner token
AVATAR_HSL = re.compile(r"background:hsl\('\s*\.\s*\$hue\s*\.\s*',\s*(\d+)%\s*,\s*(\d+)%\)")


def _translucent(args):
    """rgba()/hsla() with an explicit alpha under 1 (a decorative edge or wash)."""
    parts = re.split(r'[,/]', args)
    if len(parts) < 4:
        return False
    a = parts[-1].strip()
    try:
        return (float(a[:-1]) / 100 if a.endswith('%') else float(a)) < 1
    except ValueError:
        return False


def colour_literals(value):
    """Opaque colour literals in a declaration value (hex, rgb/hsl, named)."""
    found = HEX_LITERAL.findall(value)
    for m in FUNC_LITERAL.finditer(value):
        if not _translucent(m.group(2)):
            found.append(m.group(0))
    found += [w for w in re.findall(r'[a-z]+', FUNC_LITERAL.sub('', value).lower()) if w in NAMED_COLOURS]
    return found


def declaration_leaks(decl_text):
    """Offending 'prop:value' pairs in a run of declarations (a rule body or a
    style attribute). Custom-property declarations are never offences: the
    token blocks are where literals belong."""
    leaks = []
    for decl in decl_text.split(';'):
        if ':' not in decl:
            continue
        prop, value = decl.split(':', 1)
        prop = prop.strip().lower()
        if COLOUR_PROP.match(prop) and colour_literals(value):
            leaks.append('%s:%s' % (prop, value.strip()))
    return leaks


def css_rules(css):
    """[(selector, body)] for every innermost rule, nested @media included."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r'([^{}]+)\{([^{}]*)\}', css)]


def is_token_block(body):
    return re.search(r'(?:^|[;\s])--[a-z0-9-]+\s*:', body) is not None


def css_colour_leaks(css):
    """Rule 1 over a stylesheet: literals outside the token blocks."""
    out = []
    for sel, body in css_rules(css):
        out.extend('%s { %s }' % (sel, leak) for leak in declaration_leaks(body))
    return out


def php_inline_colour_leaks(text):
    """Rule 1 over PHP source: <style> blocks and style="..." attributes."""
    out = []
    for m in re.finditer(r'<style\b[^>]*>(.*?)</style>', text, re.S | re.I):
        out.extend(css_colour_leaks(m.group(1)))
    for m in STYLE_ATTR.finditer(text):
        out.extend(declaration_leaks(m.group(2)))
    return out


def token_list():
    """Theme::TOKENS, read from the module's source."""
    m = re.search(r'const\s+TOKENS\s*=\s*\[(.*?)\];', read_rel('core/Theme.php'), re.S)
    return re.findall(r"'([a-z0-9-]+)'", m.group(1)) if m else []


def contrast_pairs():
    """Theme::CONTRAST_PAIRS as (label, text token, background token)."""
    m = re.search(r'const\s+CONTRAST_PAIRS\s*=\s*\[(.*?)\n    \];', read_rel('core/Theme.php'), re.S)
    return re.findall(r"\['([^']+)',\s*'([^']+)',\s*'([^']+)'\]", m.group(1)) if m else []


def skin_ids():
    m = re.search(r"'default_skin'\s*=>\s*\[[^\]]*?'enum'\s*=>\s*\[([^\]]*)\]", read_rel('core/Settings.php'))
    return re.findall(r"'([a-z0-9-]+)'", m.group(1)) if m else []


def token_blocks(css):
    """{selector: {token: value}} for the sheet's token blocks (auto blocks
    keep their own '.theme-auto' selectors, so they never merge with dark)."""
    return {sel: {k: v.strip() for k, v in re.findall(r'--([a-z0-9-]+)\s*:\s*([^;]+)', body)}
            for sel, body in css_rules(css) if is_token_block(body)}


def expected_selectors(skins):
    """Every skin x mode block the sheet must carry: (selector, role, skin)."""
    out = []
    for i, sk in enumerate(skins):
        skin = '' if i == 0 else '.skin-' + sk
        out.append((':root' if i == 0 else 'body' + skin, 'light', sk))
        out.append(('body' + skin + '.theme-dark', 'dark', sk))
        out.append(('body' + skin + '.theme-auto', 'auto', sk))
    return out


def token_set_problems(css, tokens, skins):
    """Rule 2: every block defines exactly the token list."""
    blocks = token_blocks(css)
    problems = []
    for sel, role, sk in expected_selectors(skins):
        got = blocks.get(sel)
        if got is None:
            problems.append('%s %s: no token block (%s)' % (sk, role, sel))
            continue
        problems += ['%s %s: --%s missing' % (sk, role, t) for t in tokens if t not in got]
        problems += ['%s %s: --%s is not in the token list' % (sk, role, t) for t in sorted(set(got) - set(tokens))]
    return problems


def dark_map_problems(css, tokens, skins):
    """Rule 3: dark maps are complete and each auto map equals its dark map."""
    blocks = token_blocks(css)
    problems = []
    for sel, role, sk in expected_selectors(skins):
        if role == 'dark':
            got = blocks.get(sel, {})
            problems += ['%s dark map lacks --%s' % (sk, t) for t in tokens if t not in got]
        elif role == 'auto':
            dark = blocks.get(sel.replace('.theme-auto', '.theme-dark'), {})
            if not dark or blocks.get(sel) != dark:
                problems.append('%s auto map differs from its dark map' % sk)
    return problems


def _full_hex(v):
    v = v.strip().lower()
    return '#' + ''.join(c * 2 for c in v[1:]) if re.fullmatch(r'#[0-9a-f]{3}', v) else v


def shipped_palettes(css, skins):
    """{skin: {mode: {token: '#rrggbb'}}} through the browser cascade: classic
    light is :root; other light skins overlay it; dark starts from the classic
    dark block and the skin's own dark block overlays that."""
    blocks = token_blocks(css)
    out = {}
    for i, sk in enumerate(skins):
        skin = '.skin-' + sk
        light = dict(blocks.get(':root', {}))
        dark = {**light, **blocks.get('body.theme-dark', {})}
        if i:
            light.update(blocks.get('body' + skin, {}))
            dark.update(blocks.get('body' + skin + '.theme-dark', {}))
        out[sk] = {'light': {k: _full_hex(v) for k, v in light.items()},
                   'dark': {k: _full_hex(v) for k, v in dark.items()}}
    return out


def _lum(hexv):
    chans = [int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in chans]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def hsl_to_hex(h, s, l):
    s, l = s / 100, l / 100
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = l - c / 2
    r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h // 60) % 6]
    return '#%02x%02x%02x' % tuple(round((v + m) * 255) for v in (r, g, b))


def contrast_problems(palettes, pairs, floor=4.5):
    """Rule 4a: every palette meets every declared pair at the floor."""
    out = []
    for sk, modes in palettes.items():
        for mode, pal in modes.items():
            for label, fg, bg in pairs:
                if fg not in pal or bg not in pal:
                    out.append('%s %s: %s needs --%s and --%s' % (sk, mode, label, fg, bg))
                elif ratio(pal[fg], pal[bg]) < floor:
                    out.append('%s %s: %s is %.2f:1' % (sk, mode, label, ratio(pal[fg], pal[bg])))
    return out


TOKEN_REF = re.compile(r'var\(\s*--([a-z0-9-]+)\s*\)')


def _decl(body, prop_re):
    """The last value a rule body gives a property (later declarations win)."""
    found = re.findall(r'(?:^|[;\s])(' + prop_re + r')\s*:\s*([^;]+)', body)
    return found[-1][1].strip() if found else None


def derived_pairs(css, tokens):
    """(label, text token, background token) for every stylesheet rule that
    sets `color` to one token and a `background` made only of tokens. A gradient
    contributes each stop, so both ends are checked. Skipped (see rule 4 limits):
    a rule with no background or no colour, a side that is not a single
    Theme token (a literal, currentColor, inherit, a url(), a custom property
    that is not a palette token), and a rule that only sets one side."""
    known = set(tokens)
    out = []
    for sel, body in css_rules(css):
        if is_token_block(body):
            continue
        fg = _decl(body, r'color')
        bg = _decl(body, r'background(?:-color|-image)?')
        if fg is None or bg is None:
            continue
        m = re.fullmatch(r'var\(\s*--([a-z0-9-]+)\s*\)', fg)
        if not m or m.group(1) not in known:
            continue
        # every colour operand of the background must be a palette token
        rest = TOKEN_REF.sub('', bg)
        if colour_literals(rest) or re.search(r'\b(url|currentcolor|inherit|initial|unset)\b', rest, re.I):
            continue
        for b in dict.fromkeys(TOKEN_REF.findall(bg)):
            if b in known:
                out.append(('%s: %s on %s' % (re.sub(r'\s+', ' ', sel)[:50], m.group(1), b), m.group(1), b))
    return out


def avatar_formula(helpers_src):
    """(saturation, lightness) from the generated avatar's hsl() in helpers.php."""
    m = AVATAR_HSL.search(helpers_src)
    return (int(m.group(1)), int(m.group(2))) if m else None


def avatar_worst(sat, light, initial='#ffffff'):
    """(ratio, hue) of the worst of the 360 whole-degree hues."""
    return min((ratio(initial, hsl_to_hex(h, sat, light)), h) for h in range(360))


EMOJI_RE = re.compile('[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B50\u2B55]')
# Reaction glyphs (spec #125: reactions and the picker are not chrome), per file.
REACTIONS = '\U0001F44D\U0001F64F\U0001F604'
DESIGN_EMOJI_EXEMPT = {
    'views/partials/emoji.php': None,           # the picker: all of it
    'views/topic/show.php': REACTIONS,          # like/thanks/funny set
    'views/admin/features.php': REACTIONS,
    'public/install.php': REACTIONS,
    'views/alerts/index.php': '\U0001F44D',     # "reacted to your post"
}


def emoji_leaks(rel, text):
    """Decorative pictographs in one file, honouring its exemption."""
    if rel in DESIGN_EMOJI_EXEMPT and DESIGN_EMOJI_EXEMPT[rel] is None:
        return []
    allowed = DESIGN_EMOJI_EXEMPT.get(rel) or ''
    return sorted({c for c in EMOJI_RE.findall(text) if c not in allowed})


def design_chrome_files():
    """Rule 5 scope: board view templates and the installer."""
    out = [os.path.relpath(p, ROOT).replace(os.sep, '/')
           for p in glob.glob(os.path.join(ROOT, 'views', '**', '*.php'), recursive=True)]
    return sorted(out) + ['public/install.php']


CHANGELOG_PATH = 'CHANGELOG.md'
DEVELOPER_CHANGELOG_PATH = 'DEVELOPER_CHANGELOG.md'


def changelog_sections(text):
    """[(heading, body)] for every `## ` section, in file order."""
    parts = re.split(r'(?m)^## ', text)
    return [(p.split('\n', 1)[0].strip(), p.split('\n', 1)[1] if '\n' in p else '') for p in parts[1:]]


def changelog_section_problems(heading, body):
    """Duplicates inside ONE release section: a repeated `###` heading, or the
    same bullet (continuation lines included, whitespace collapsed) twice."""
    problems = []
    subs = re.findall(r'(?m)^### .*$', body)
    for sub in sorted({x for x in subs if subs.count(x) > 1}):
        problems.append('%s: repeated heading "%s"' % (heading, sub))
    bullets = [' '.join(b.split()) for b in re.findall(r'(?m)^- .*(?:\n[ \t]+\S.*)*', body)]
    for b in sorted({x for x in bullets if bullets.count(x) > 1}):
        problems.append('%s: duplicated bullet "%s"' % (heading, b[:60]))
    return problems


def changelog_problems(text):
    """Only the sections merges still touch are checked: the first
    [Unreleased] and the newest release. Older sections are frozen history
    (0.7.0-beta.1 predates the rule and repeats Added/Security)."""
    secs = changelog_sections(text)
    live = []
    for i, (head, body) in enumerate(secs):
        if head.startswith('[Unreleased]') and not any(h.startswith('[Unreleased]') for h, _ in secs[:i]):
            live.append((head, body))
    released = [(h, b) for h, b in secs if not h.startswith('[Unreleased]')]
    if released:
        live.append(released[0])
    out = []
    for head, body in live:
        out += changelog_section_problems(head, body)
    return out


def changelog_fixtures():
    """[(label, ok)]: a clean changelog passes; each deliberate violation fails."""
    clean = '# C\n\n## [Unreleased]\n### Fixed\n- one\n  more\n- two\n### Internal\n- three\n\n## [1.0.0] - x\n### Fixed\n- one\n'
    cases = [
        ('a clean changelog passes (the same bullet in two sections is fine)', not changelog_problems(clean)),
    ]
    dup = clean.replace('- two\n', '- two\n- two\n')
    cases.append(('a duplicated bullet in one section fails', changelog_problems(dup)))
    wrapped = clean.replace('- three', '- one\n    more')
    cases.append(('a duplicated multi-line bullet fails (whitespace collapsed)', changelog_problems(wrapped)))
    cases.append(('a repeated ### Internal heading fails',
                  changelog_problems(clean.replace('### Fixed\n- one\n  more', '### Internal\n- one\n  more', 1))))
    cases.append(('the newest release section is checked too',
                  changelog_problems(clean + '### Fixed\n- x\n')))
    old = clean + '\n## [0.1.0] - x\n### Added\n- a\n### Added\n- a\n'
    cases.append(('frozen older sections are not checked', not changelog_problems(old)))
    return cases


def read_rel(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as fh:
        return fh.read()


def design_guard_fixtures(tokens, skins):
    """[(label, ok)]: a clean tiny stylesheet passes, and the same sheet with
    one deliberate violation per rule is caught, so no rule is vacuous."""
    full = ';'.join('--%s:#101010' % t for t in tokens)
    dark = ';'.join('--%s:#202020' % t for t in tokens)
    good = '\n'.join('%s { %s }' % (sel, full if role == 'light' else dark)
                     for sel, role, _sk in expected_selectors(skins))
    good += '\n.a { color:var(--text); background:linear-gradient(var(--btn-a), var(--btn-b)); }\n'
    cases = []

    def case(label, ok):
        cases.append((label, bool(ok)))

    case('a clean sheet passes rules 1-3',
         not css_colour_leaks(good) and not token_set_problems(good, tokens, skins)
         and not dark_map_problems(good, tokens, skins))
    for bad, label in [
            ('.a { color:#fff; }', 'hex in color'),
            ('.a { background:#abc; }', 'short hex in background'),
            ('.a { background:linear-gradient(180deg, #fff, var(--cat)); }', 'hex inside a gradient'),
            ('.a { fill:rgb(1,2,3); }', 'opaque rgb() in fill'),
            ('.a { stroke:white; }', 'named colour in stroke'),
            ('.a { box-shadow:0 0 0 1px #fff inset; }', 'an opaque shadow'),
            ('.a { outline:2px solid red; }', 'named colour in outline'),
            ('@media (max-width:760px) { .a { color:#000; } }', 'hex nested in a media query')]:
        case('rule 1 flags %s' % label, css_colour_leaks(good + bad))
    for ok, label in [
            ('.a { box-shadow:0 0 0 1px rgba(255,255,255,.4) inset; }', 'a translucent shadow'),
            ('.a { border:1px solid rgba(0,0,0,.3); }', 'a translucent border'),
            ('.a { background:rgba(0,0,0,.5); }', 'a translucent wash'),
            ('.a { color:currentColor; background:transparent; }', 'currentColor and transparent'),
            ('.a { color:var(--text); }\n/* color:#fff */', 'a comment')]:
        case('rule 1 allows %s' % label, not css_colour_leaks(good + ok))
    case('rule 1 flags an inline style attribute', php_inline_colour_leaks('<b style="color:#a00">x</b>'))
    case('rule 1 flags a style block', php_inline_colour_leaks('<style>.x{color:#fff}</style>'))
    case('rule 1 allows layout-only inline styles', not php_inline_colour_leaks('<form style="display:inline">'))
    case('rule 1 allows a custom-property-only style block',
         not php_inline_colour_leaks('<style>:root{--ava-post-col:<?= (int) $c ?>px}</style>'))

    first = tokens[0]
    case('rule 2 flags a token missing from the sheet',
         token_set_problems(good.replace('--%s:#101010;' % first, '', 1), tokens, skins))
    case('rule 2 flags a sheet token missing from the theme list',
         token_set_problems(good, tokens[1:], skins))
    case('rule 2 flags an absent skin block',
         token_set_problems(good.replace('body.skin-' + skins[-1] + ' {', 'body.skin-x {'), tokens, skins))
    dark_sel = 'body.skin-%s.theme-dark { ' % skins[-1]
    case('rule 3 flags a token missing from a dark map',
         dark_map_problems(good.replace(dark_sel + '--%s:#202020;' % first, dark_sel, 1), tokens, skins))
    case('rule 3 flags an auto map that drifted from its dark map',
         dark_map_problems(good.replace('body.theme-auto { --%s:#202020' % first,
                                        'body.theme-auto { --%s:#abcdef' % first, 1), tokens, skins))

    pair = [('Text on panel', 'text', 'panel')]
    case('rule 4 passes black on white',
         not contrast_problems({'x': {'light': {'text': '#000000', 'panel': '#ffffff'}}}, pair))
    case('rule 4 flags a pair under 4.5:1 (#777 on white is 4.48:1)',
         contrast_problems({'x': {'light': {'text': '#777777', 'panel': '#ffffff'}}}, pair))
    case('rule 4 flags a pair whose token is absent',
         contrast_problems({'x': {'light': {'text': '#000000'}}}, pair))
    case('rule 4 avatar formula: 45%/38% passes 3:1, 60%/50% fails',
         avatar_worst(45, 38)[0] >= 3.0 and avatar_worst(60, 50)[0] < 3.0)
    case('rule 4 reads the formula out of helpers source',
         avatar_formula("background:hsl(' . $hue . ',45%,38%)") == (45, 38)
         and avatar_formula('no hsl here') is None)

    # rule 4, derived pairs (#136): a pair absent from CONTRAST_PAIRS is still caught
    tk = ['text', 'panel', 'btn-a', 'btn-b']
    low = {'x': {'light': {'text': '#777777', 'panel': '#ffffff', 'btn-a': '#ffffff', 'btn-b': '#000000'}}}
    unlisted = '.w { color:var(--text); background:var(--panel); }'
    case('rule 4 derives a pair from a rule', derived_pairs(unlisted, tk) == [('.w: text on panel', 'text', 'panel')])
    case('rule 4 derived: an unlisted low-contrast pair fails',
         contrast_problems(low, derived_pairs(unlisted, tk)))
    case('rule 4 derived: a passing pair does not fail',
         not contrast_problems({'x': {'light': {'text': '#000000', 'panel': '#ffffff'}}},
                               derived_pairs(unlisted, tk)))
    case('rule 4 derived: a gradient checks both stops',
         [d[2] for d in derived_pairs('.g { color:var(--text); background:linear-gradient(180deg, var(--btn-a), var(--btn-b)); }', tk)]
         == ['btn-a', 'btn-b'])
    case('rule 4 derived: a gradient fails on its weaker stop',
         contrast_problems({'x': {'light': {'text': '#ffffff', 'btn-a': '#ffffff', 'btn-b': '#000000'}}},
                           derived_pairs('.g { color:var(--text); background:linear-gradient(var(--btn-a), var(--btn-b)); }', tk)))
    case('rule 4 derived: a non-token colour is skipped',
         not derived_pairs('.w { color:#777; background:var(--panel); }', tk)
         and not derived_pairs('.w { color:var(--text); background:#fff; }', tk)
         and not derived_pairs('.w { color:var(--text); background:linear-gradient(#fff, var(--panel)); }', tk))
    case('rule 4 derived: a rule with no background, or a token block, is skipped',
         not derived_pairs('.w { color:var(--text); }', tk)
         and not derived_pairs(':root { --text:#000; --panel:#fff; color:var(--text); background:var(--panel); }', tk))
    case('rule 4 derived: a translucent wash beside a token does not hide the pair',
         derived_pairs('.w { color:var(--text); background:rgba(0,0,0,.2) var(--panel); }', tk) != [])
    case('rule 5 flags a chrome emoji', emoji_leaks('views/x.php', '<b>\U0001F4C1 Forums</b>'))
    case('rule 5 flags a dingbat tick', emoji_leaks('views/x.php', '✓ ok'))
    case('rule 5 allows plain text and typographic marks',
         not emoji_leaks('views/x.php', 'Dashboard — Plugins · by x …'))
    case('rule 5 exempts the picker file', not emoji_leaks('views/partials/emoji.php', '\U0001F600'))
    case('rule 5 exempts only the named reaction glyphs in a file',
         not emoji_leaks('views/topic/show.php', '\U0001F44D') and emoji_leaks('views/topic/show.php', '\U0001F4C1'))
    return cases


def main():
    suites = suite_names()
    listed = set(_suites.discover())

    # Suites are discovered, not listed (no shared list to collide on); what can
    # go wrong is an exclusion that no longer names a script, or an empty gate.
    stale = sorted(s for s in _suites.EXCLUDED | _suites.NOT_SUITES
                   if not os.path.isfile(os.path.join(SCRIPTS, s + '.py')))
    check('every _suites.py exclusion names a script',
          not stale, 'no script: ' + ', '.join(stale) if stale else
          '%d exclusions' % len(_suites.EXCLUDED | _suites.NOT_SUITES))
    check('discovery finds the gate suites',
          {'smoke', 'hygienecheck', 'vulntest'} <= listed and not (listed & _suites.EXCLUDED),
          '%d suites' % len(listed))

    # Only known suites can be used to build script and log paths.
    for name in ('../hygienecheck', '-unknown-suite'):
        bad = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, 'runtests.py'), name],
            cwd=ROOT, capture_output=True, text=True, timeout=5)
        check('runtests.py rejects unknown suite %s' % name,
              bad.returncode == 2 and 'unknown suite' in bad.stderr,
              'exit %d' % bad.returncode)

    # A failing suite must surface its FAIL assertions in the gate summary,
    # not only the last output lines (issue: gate hid the failing check).
    sys.path.insert(0, SCRIPTS)
    import runtests
    sample = 'PASS a\nFAIL users page — (None, 1)\nPASS b\nFAILED: users page\n'
    got = runtests.failure_lines(sample)
    check('runtests.failure_lines picks FAIL assertions, not the FAILED summary',
          got == ['FAIL users page — (None, 1)'], got)
    check('runtests.failure_lines is empty for a crash with no FAIL lines',
          runtests.failure_lines('Traceback (most recent call last):\nboom\n') == [])
    check('runtests.skip_lines picks what a passing suite skipped',
          runtests.skip_lines('PASS a\nSKIP v0.4: no zip\nRESULT: 1 passed\n') == ['SKIP v0.4: no zip'])
    check('runtests.server_lines keeps errors and drops connection noise',
          runtests.server_lines('[x] 1.2.3.4:5 Accepted\n[x] PHP Warning:  boom\n'
                                '[x] 1.2.3.4:5 Closing\n') == ['[x] PHP Warning:  boom'])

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

    cfg = config_require_once_problems()
    check('config.php is included with require, never require_once (it returns a value)',
          not cfg, '; '.join(cfg) if cfg else 'no require_once of config.php')
    bare = bare_global_problems()
    check('namespaced code prefixes built-in classes with a backslash',
          not bare,
          '; '.join(bare) if bare else 'built-ins resolved globally or imported')
    ec_wrong = [label for label, snippet, want in (
        ('empty catch', '<?php try {} catch (\\Throwable) {}', True),
        ('comment-only catch', '<?php try {} catch (\\Throwable) { // ignored\n}', True),
        ('logged catch', '<?php try {} catch (\\Throwable $e) { error_log($e->getMessage()); }', False),
    ) if bool(empty_catch_hits(snippet)) != want]
    check('the empty-catch rule bites (planted snippets)', not ec_wrong,
          'mismatched: ' + ', '.join(ec_wrong) if ec_wrong else '3 fixtures')
    ec = empty_catch_problems()
    check('empty catch blocks leave a trace or stay on the baseline allowlist',
          not ec,
          '; '.join(ec[:6]) if ec else
          '%d files baseline' % len(EMPTY_CATCH_BASELINE))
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

    # --- design guard (spec #125, issue #131) -----------------------------
    tokens, skins = token_list(), skin_ids()
    pairs = contrast_pairs()
    check('design guard read the theme module (tokens, skins, contrast pairs)',
          len(tokens) > 0 and len(set(tokens)) == len(tokens) and len(skins) > 0 and len(pairs) > 0,
          '%d tokens, %d skins, %d pairs' % (len(tokens), len(skins), len(pairs)))
    fixtures = design_guard_fixtures(tokens, skins)
    wrong = [label for label, ok in fixtures if not ok]
    check('the design rules bite (clean and deliberately bad fixtures)',
          not wrong, 'mismatched: ' + ', '.join(wrong) if wrong else '%d fixtures' % len(fixtures))

    css = read_rel(CSS_PATH)
    leaks = ['%s: %s' % (CSS_PATH, x) for x in css_colour_leaks(css)]
    scanned = [p for p in first_party_php() if not p.startswith('plugins')]
    for rel in scanned:
        text = read_rel(rel)
        if rel == AVATAR_FILE and AVATAR_MARKER in text:
            text = AVATAR_HSL.sub('', AVATAR_INK.sub('', text))     # the one computed colour; rule 4 proves it
        leaks += ['%s: %s' % (rel, x) for x in php_inline_colour_leaks(text)]
    check('rule 1: no colour literal outside the token blocks (sheet, style blocks, inline styles)',
          not leaks, '; '.join(leaks[:6]) if leaks else 'sheet and %d PHP files clean' % len(scanned))
    check('rule 1: the avatar exemption stays marked', AVATAR_MARKER in read_rel(AVATAR_FILE), AVATAR_MARKER)

    problems = token_set_problems(css, tokens, skins)
    check('rule 2: every skin x mode block defines exactly the theme module token list',
          not problems, '; '.join(problems[:6]) if problems else '%d blocks' % (len(skins) * 3))
    problems = dark_map_problems(css, tokens, skins)
    check('rule 3: every dark map is complete and every auto map matches it',
          not problems, '; '.join(problems[:6]) if problems else '%d skins' % len(skins))

    palettes = shipped_palettes(css, skins)
    problems = contrast_problems(palettes, pairs)
    check('rule 4: shipped palettes meet every declared pair at 4.5:1',
          not problems, '; '.join(problems[:6]) if problems else
          '%d palettes x %d pairs' % (len(skins) * 2, len(pairs)))
    declared = {(fg, bg) for _l, fg, bg in pairs}
    derived = [d for d in derived_pairs(css, tokens) if (d[1], d[2]) not in declared]
    problems = contrast_problems(palettes, derived)
    check('rule 4: shipped palettes meet every pair derived from the stylesheet at 4.5:1',
          len(derived) > 0 and not problems,
          'no derived pairs found' if not derived else
          '; '.join(problems[:6]) if problems else
          '%d palettes x %d derived pairs' % (len(skins) * 2, len(derived)))
    formula = avatar_formula(read_rel(AVATAR_FILE))
    worst = avatar_worst(*formula, initial='#ffffff') if formula else None
    check('rule 4: the generated avatar initial meets 3:1 at its worst hue',
          worst is not None and worst[0] >= 3.0,
          'no hsl() formula found' if worst is None else '%.2f:1 at hue %d' % worst)

    # The avatar initial is a fixed white (rule 4 proves it), so no owner token
    # may reach it; the installer's active step must sit on token pairs the
    # contrast list covers (strong-text on title-a / cat), never title-b.
    av_rule = re.search(r'\.avatar\s*\{([^}]*)\}', css)
    check('the avatar initial is fixed white: no token colour on .avatar, inline ink present',
          av_rule is not None and not re.search(r'(?<![-\w])color\s*:', av_rule.group(1))
          and AVATAR_INK.search(read_rel(AVATAR_FILE)) is not None, '.avatar rule / helpers.php')
    # The glyph is sized in CSS from its own box (#142): an inline px size beat the phone
    # breakpoint and overflowed the 32px box at 360px.
    ch_rule = re.search(r'\.avatar-ch\s*\{([^}]*)\}', css)
    av_src = read_rel(AVATAR_FILE)
    check('the avatar initial scales with its box: .avatar-ch in cqmin, no inline font-size',
          ch_rule is not None and re.search(r'font-size\s*:\s*[\d.]+cqmin', ch_rule.group(1)) is not None
          and re.search(r'container-type\s*:\s*size', av_rule.group(1) if av_rule else '') is not None
          and 'font-size:' not in re.search(r'\$box\s*=.*?\n.*?class="avatar.*', av_src, re.S).group(0),
          '.avatar-ch / container-type / helpers.php')
    step_on = re.search(r'\.step\.on\s*\{([^}]*)\}', read_rel('public/install.php'))
    covered = {(fg, bg) for _, fg, bg in pairs}
    step_bgs = set(re.findall(r'var\(--([a-z0-9-]+)\)', step_on.group(1))) - {'strong-text'} if step_on else set()
    check('installer .step.on uses only background tokens the contrast pairs cover with strong-text',
          step_on is not None and 'color:var(--strong-text)' in step_on.group(1).replace(' ', '')
          and bool(step_bgs) and all(('strong-text', t) in covered for t in step_bgs),
          'backgrounds: ' + ', '.join(sorted(step_bgs)))

    wrong = [label for label, snippet, want in FORM_CASES
             if bool(actionless_forms(snippet)) != want]
    check('the form-action rule bites (planted snippets)',
          not wrong, 'mismatched: ' + ', '.join(wrong) if wrong else '%d cases' % len(FORM_CASES))
    sources = form_source_files()
    missing = ['%s:%d' % (rel, n) for rel in sources for n in actionless_forms(read_rel(rel))]
    check('every POST form names its action',
          len(sources) > 0 and not missing,
          'no action: ' + ', '.join(missing) if missing else '%d files' % len(sources))

    wrong = [label for label, snippet, want in HANDLER_CASES
             if bool(dynamic_inline_handler_lines(snippet)) != want]
    check('the inline-handler rule bites (planted snippets)',
          not wrong, 'mismatched: ' + ', '.join(wrong) if wrong else
          '%d cases' % len(HANDLER_CASES))
    view_files = sorted(
        os.path.relpath(path, ROOT).replace(os.sep, '/')
        for path in glob.glob(os.path.join(ROOT, 'views', '**', '*.php'), recursive=True))
    handler_leaks = ['%s:%d' % (rel, n) for rel in view_files
                     for n in dynamic_inline_handler_lines(read_rel(rel))]
    check('views keep PHP values out of inline on* event handlers',
          len(view_files) > 0 and not handler_leaks,
          'dynamic handler: ' + ', '.join(handler_leaks[:8]) if handler_leaks else
          '%d templates' % len(view_files))

    wrong = [label for label, snippet, want in RAW_STAMP_CASES
             if bool(raw_stamp_prints(snippet)) != want]
    check('the raw-stamp view rule bites (planted snippets)',
          not wrong, 'mismatched: ' + ', '.join(wrong) if wrong else
          '%d cases' % len(RAW_STAMP_CASES))
    stamp_files = sorted(
        os.path.relpath(path, ROOT).replace(os.sep, '/')
        for path in glob.glob(os.path.join(ROOT, 'views', '**', '*.php'), recursive=True))
    stamp_leaks = ['%s:%d' % (rel, n) for rel in stamp_files for n in raw_stamp_prints(read_rel(rel))]
    check('views print stored timestamps only through the shared renderers',
          len(stamp_files) > 0 and not stamp_leaks,
          'raw stamp: ' + ', '.join(stamp_leaks[:8]) if stamp_leaks else
          '%d templates' % len(stamp_files))
    helpers_text = read_rel('core/helpers.php')
    obsolete_helpers = re.search(r'\bfunction\s+(?:time_ago|post_date)\s*\(', helpers_text)
    check('obsolete date helpers stay removed',
          obsolete_helpers is None,
          'time_ago/post_date remain in core/helpers.php' if obsolete_helpers else
          'time_ago/post_date absent')

    chrome = design_chrome_files()
    leaks = ['%s: %s' % (rel, ''.join(emoji_leaks(rel, read_rel(rel)))) for rel in chrome
             if emoji_leaks(rel, read_rel(rel))]
    check('rule 5: no decorative emoji in view chrome (reactions and the picker exempt)',
          not leaks, '; '.join(leaks[:6]) if leaks else '%d templates' % len(chrome))

    cl_fix = changelog_fixtures()
    cl_wrong = [label for label, ok in cl_fix if not ok]
    check('the changelog rule bites (clean and deliberately bad fixtures)',
          not cl_wrong, 'mismatched: ' + ', '.join(cl_wrong) if cl_wrong else '%d fixtures' % len(cl_fix))
    for rel in (CHANGELOG_PATH, DEVELOPER_CHANGELOG_PATH):
        cl_problems = changelog_problems(read_rel(rel))
        check('%s release sections hold no duplicated bullet or repeated ### heading' % rel,
              not cl_problems, '; '.join(cl_problems[:4]) if cl_problems else 'Unreleased and newest release')

    import changelog as _cl
    frag_problems = _cl.problems(_cl.list_fragments())
    check('changelog.d fragments are well formed', not frag_problems,
          '; '.join(frag_problems[:4]) if frag_problems else '%d fragments' % len(_cl.list_fragments()))

    note('checked %d suites (discovered)' % len(suites))
    finish()


if __name__ == '__main__':
    main()
