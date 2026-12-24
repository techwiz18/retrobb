"""Tests the git hooks branchcheck installs, with real pushes and commits (static).

The installed hook used to be a copy of the rules and went stale: a push to
`live` skipped a check the repo had since added. Now it is a wrapper around
scripts/pre-push.sh and scripts/pre-commit.sh. Runs in a temp clone; it never
touches this repository's own hooks folder.
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check as _check, finish

HERE = os.path.dirname(os.path.abspath(__file__))
# A gate started from a hook inherits GIT_DIR and friends; they would point
# these commands at the real repository.
ENV = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
ENV.update(GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t',
           GIT_COMMITTER_EMAIL='t@t', GIT_CONFIG_GLOBAL='/dev/null',
           GIT_CONFIG_SYSTEM='/dev/null')
# Records its arguments and fails on request, so the test sees what ran.
DOCCHECK = """import os, sys
open(os.environ['DOCCHECK_LOG'], 'a').write(' '.join(sys.argv[1:]) + '|')
if os.environ.get('DOCCHECK_FAIL'):
    print('stub doccheck failure')
    sys.exit(1)
"""


def check(name, cond, detail=''):
    return _check(name, cond, '' if cond else detail)


def run(cwd, *cmd, **env):
    r = subprocess.run(list(cmd), cwd=cwd, env=dict(ENV, **env), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def git(cwd, *args):
    code, out = run(cwd, 'git', *args)
    if code != 0:
        raise RuntimeError('git %s: %s' % (' '.join(args), out))
    return out.strip()


def write(root, rel, text='x\n'):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        fh.write(text)


with tempfile.TemporaryDirectory() as tmp:
    origin, work = os.path.join(tmp, 'origin.git'), os.path.join(tmp, 'work')
    log = os.path.join(tmp, 'doccheck.log')
    ENV['DOCCHECK_LOG'] = log
    git(tmp, 'init', '-q', '--bare', '-b', 'main', origin)
    git(tmp, 'clone', '-q', origin, work)
    git(work, 'checkout', '-q', '-b', 'main')
    for rel in ('branchcheck.py', 'runtime-set.txt', 'pre-push.sh', 'pre-commit.sh'):
        os.makedirs(os.path.join(work, 'scripts'), exist_ok=True)
        shutil.copy(os.path.join(HERE, rel), os.path.join(work, 'scripts', rel))
    write(work, 'scripts/doccheck.py', DOCCHECK)
    write(work, 'index.php')
    git(work, 'add', '-A')
    git(work, 'commit', '-qm', 'main 1')
    git(work, 'push', '-q', 'origin', 'main')

    def branch_from_main(name, *keep):
        """A commit holding only `keep`, the way build-live makes live."""
        git(work, 'checkout', '-q', '--orphan', name)
        git(work, 'rm', '-rqf', '--cached', '.')
        git(work, 'add', *keep)
        git(work, 'commit', '-qm', name)
        git(work, 'checkout', '-qf', 'main')

    branch_from_main('good-live', 'index.php')
    branch_from_main('leaky-live', 'index.php', 'scripts/doccheck.py')
    git(work, 'push', '-q', 'origin', 'good-live:live')
    git(work, 'fetch', '-q', 'origin')

    def branchcheck():
        return run(work, 'python3', 'scripts/branchcheck.py', '--remote')

    serial = iter(range(1000))

    def push(*specs, message='', **env):
        """Push `source:branch` specs. Each source gets a new empty commit on
        top, since git runs no checks for a ref that is already up to date.
        Returns (exit code, output, doccheck args)."""
        refs = []
        for spec in specs:
            source, _, branch = spec.partition(':')
            sha = git(work, 'commit-tree', source + '^{tree}', '-p', source,
                      '-m', '%d %s' % (next(serial), message))
            refs.append('%s:refs/heads/%s' % (sha, branch or source))
        open(log, 'w').close()
        code, out = run(work, 'git', 'push', '--force', 'origin', *refs, **env)
        with open(log) as fh:
            return code, out, fh.read()

    # --- drift warning -----------------------------------------------------
    hooks = os.path.join(work, '.git', 'hooks')
    code, out = branchcheck()
    check('no installed hook is not drift', code == 0 and 'WARN' not in out, out)
    write(work, '.git/hooks/pre-push', '#!/bin/sh\n# an old full copy\nexit 0\n')
    os.chmod(os.path.join(hooks, 'pre-push'), 0o755)
    code, out = branchcheck()
    check('a stale hook warns, names itself and the fix, and does not fail the check',
          code == 0 and 'WARN: the installed pre-push hook' in out and '--install-hook' in out
          and 'pre-commit hook' not in out, out)
    code, out = run(work, 'python3', 'scripts/branchcheck.py', '--install-hook')
    check('install succeeds', code == 0, out)
    code, out = branchcheck()
    check('a freshly installed hook does not warn', code == 0 and 'WARN' not in out, out)
    os.chmod(os.path.join(hooks, 'pre-commit'), 0o644)
    check('a hook git would ignore (not executable) warns', 'installed pre-commit hook' in branchcheck()[1])
    os.chmod(os.path.join(hooks, 'pre-commit'), 0o755)

    # --- the rules run through the wrapper ---------------------------------
    code, out, args = push('main')
    check('a push to main runs doccheck', code == 0 and args == '|', (code, args, out))
    code, out, args = push('main', DOCCHECK_FAIL='1')
    check('a failing doccheck blocks main and shows why',
          code != 0 and 'stub doccheck failure' in out and 'PUSH BLOCKED (docs)' in out, out)
    # build-live.sh names the source commit in the message (livebuildtest pins that).
    built = 'Generated by scripts/build-live.sh from %s. Do not edit by hand.' % git(work, 'rev-parse', 'main')
    code, out, args = push('good-live:live', message=built)
    check('an untagged live build runs the plain doccheck', code == 0 and args == '|', (code, args, out))
    code, out, args = push('good-live:live', message=built, DOCCHECK_FAIL='1')
    check('a failing doccheck still blocks an untagged live build', code != 0, out)
    git(work, 'tag', 'not-a-version', 'main')
    check('a tag that is not a version does not make it a release',
          push('good-live:live', message=built)[2] == '|')
    git(work, 'tag', 'v9.9.9', 'main')
    code, out, args = push('good-live:live', message=built)
    check('a live build of a version tag runs the release doccheck',
          code == 0 and args == '--release|', (code, args, out))
    code, out, args = push('good-live:live')
    check('a live commit that names no source is held to the release doccheck',
          code == 0 and args == '--release|', (code, args, out))
    unknown = built.replace(git(work, 'rev-parse', 'main'), '1' * 40)
    check('so is one whose source is not in this clone',
          push('good-live:live', message=unknown)[2] == '--release|')
    code, out, args = push('leaky-live:live')
    check('a leaked file blocks live', code != 0 and 'scripts/doccheck.py' in out, out)
    code, out, args = push('main:ticket', DOCCHECK_FAIL='1')
    check('other branches are not checked', code == 0 and args == '', (code, args, out))
    code, out, args = push('main', 'good-live:live', DOCCHECK_FAIL='1')
    check('a push of several refs checks each', sorted(args.split('|')) == ['', '', '--release'], args)

    # --- no drift: a rule edited in the repo applies without a reinstall ----
    rules = os.path.join(work, 'scripts', 'pre-push.sh')
    shutil.copy(rules, os.path.join(tmp, 'kept.sh'))
    write(work, 'scripts/pre-push.sh', 'echo "new rule" >&2\nexit 1\n')
    code, out, _ = push('main')
    check('an edited rule applies without a reinstall', code != 0 and 'new rule' in out, out)

    # --- a checkout without the script -------------------------------------
    os.remove(rules)
    for ref in ('main', 'good-live:live'):
        code, out, _ = push(ref)
        check('without the script a push of %s is blocked, saying why' % ref,
              code != 0 and 'no scripts/pre-push.sh' in out, out)
    code, out, _ = push('main:ticket', 'main')
    check('main is blocked even when it is not the first ref', code != 0, out)
    code, out, _ = push('main:ticket')
    check('without the script other branches still push', code == 0, out)
    shutil.copy(os.path.join(tmp, 'kept.sh'), rules)

    # --- pre-commit --------------------------------------------------------
    git(work, 'checkout', '-q', '-b', 'workspace')
    code, out = run(work, 'git', 'commit', '--allow-empty', '-m', 'x')
    check('a commit on workspace is refused', code != 0 and "refusing to commit on 'workspace'" in out, out)
    git(work, 'checkout', '-q', '-b', 'ticket')
    code, out = run(work, 'git', 'commit', '--allow-empty', '-m', 'x')
    check('a commit on a ticket branch passes', code == 0, out)
    os.remove(os.path.join(work, 'scripts', 'pre-commit.sh'))
    code, out = run(work, 'git', 'commit', '--allow-empty', '-m', 'x')
    check('without the script a commit passes but says the check was skipped',
          code == 0 and 'workspace check was skipped' in out, out)

    # --- a linked worktree shares the hooks folder and uses its own scripts -
    side = os.path.join(tmp, 'side')
    git(work, 'worktree', 'add', '-q', '-b', 'side', side, 'main')
    write(side, 'scripts/pre-push.sh', 'echo "side rule" >&2\nexit 1\n')
    code, out = run(side, 'git', 'push', 'origin', 'side:main')
    check('a worktree push uses the script in that worktree', code != 0 and 'side rule' in out, out)

finish()
