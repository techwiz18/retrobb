"""Tests scripts/prune-merged.sh in a scratch repository (issue #140).

Static: builds a bare "origin" plus a clone in a temp dir; no board needed.
Covers dry run, delete, unmerged branch, dirty worktree, main/live/current,
and --remote.
"""
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check as _check, finish

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prune-merged.sh')
ENV = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t',
           GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t',
           GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null')


def check(name, cond, detail=''):
    # detail (script output) is only useful on failure
    return _check(name, cond, '' if cond else detail)


def git(cwd, *args):
    r = subprocess.run(['git'] + list(args), cwd=cwd, env=ENV,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError('git %s: %s' % (' '.join(args), r.stderr))
    return r.stdout.strip()


def prune(cwd, *args):
    r = subprocess.run(['sh', SCRIPT] + list(args), cwd=cwd, env=ENV,
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def commit(cwd, name):
    with open(os.path.join(cwd, name), 'w') as f:
        f.write(name)
    git(cwd, 'add', name)
    git(cwd, 'commit', '-q', '-m', name)


def branches(cwd):
    return git(cwd, 'for-each-ref', '--format=%(refname:short)', 'refs/heads/').split()


def main():
    tmp = tempfile.mkdtemp(prefix='prunetest-')
    origin = os.path.join(tmp, 'origin.git')
    repo = os.path.join(tmp, 'repo')
    git(tmp, 'init', '-q', '--bare', '-b', 'main', origin)
    git(tmp, 'clone', '-q', origin, repo)
    git(repo, 'checkout', '-q', '-b', 'main')
    commit(repo, 'base')
    git(repo, 'push', '-q', 'origin', 'main')
    git(repo, 'branch', 'live')
    git(repo, 'checkout', '-q', '-b', 'workspace')

    # merged branch with a clean worktree, pushed to origin
    wt_merged = os.path.join(tmp, 'wt-merged')
    git(repo, 'worktree', 'add', '-q', '-b', 'ticket/merged', wt_merged, 'main')
    commit(wt_merged, 'merged')
    git(repo, 'push', '-q', 'origin', 'ticket/merged')
    # merged branch with no worktree
    git(repo, 'branch', 'ticket/bare', 'main')
    # merged branch with a dirty worktree
    wt_dirty = os.path.join(tmp, 'wt-dirty')
    git(repo, 'worktree', 'add', '-q', '-b', 'ticket/dirty', wt_dirty, 'main')
    open(os.path.join(wt_dirty, 'scratch.txt'), 'w').write('wip')
    # unmerged branch
    git(repo, 'checkout', '-q', '-b', 'ticket/unmerged', 'main')
    commit(repo, 'unmerged')
    # an old deploy-merge branch: only ever merged into live, never into main
    git(repo, 'checkout', '-q', '-b', 'deploy/old', 'main')
    commit(repo, 'deploy-old')
    git(repo, 'push', '-q', 'origin', 'deploy/old:live')
    git(repo, 'branch', 'live-build', 'deploy/old')
    git(repo, 'checkout', '-q', 'workspace')
    # land ticket/merged on origin/main (as a merged PR would), and an
    # unrelated worktree on a detached HEAD
    git(repo, 'merge', '-q', '--no-ff', '-m', 'merge', 'ticket/merged')
    git(repo, 'push', '-q', 'origin', 'workspace:main')
    git(repo, 'checkout', '-q', '-B', 'workspace', 'origin/main')
    wt_other = os.path.join(tmp, 'wt-detached')
    git(repo, 'worktree', 'add', '-q', '--detach', wt_other, 'main')
    # live's local ref is behind, still an ancestor: must be skipped anyway

    rc, out = prune(repo)
    check('dry run exits 0', rc == 0, out)
    check('dry run lists merged branch', 'would delete ticket/merged' in out, out)
    check('dry run lists bare merged branch', 'would delete ticket/bare' in out, out)
    check('dry run deletes nothing',
          {'ticket/merged', 'ticket/bare', 'ticket/dirty', 'ticket/unmerged'} <= set(branches(repo))
          and os.path.isdir(wt_merged), branches(repo))

    rc, out = prune(repo, '--remote')
    check('--remote without --delete is refused', rc == 2, out)

    # naming one branch limits the run to it (and still applies every check)
    git(repo, 'branch', 'ticket/other', 'main')
    rc, out = prune(repo, '--delete', 'ticket/bare')
    check('named branch deleted', rc == 0 and 'ticket/bare' not in branches(repo), out)
    check('other merged branch untouched by a named run',
          'ticket/other' in branches(repo) and os.path.isdir(wt_merged), out)
    rc, out = prune(repo, '--delete', 'ticket/unmerged')
    check('named unmerged branch still refused',
          'ticket/unmerged' in branches(repo) and 'skip   ticket/unmerged' in out, out)
    rc, out = prune(repo, 'no/such')
    check('unknown named branch is an error', rc == 2, out)
    rc, out = prune(repo, '--help')
    check('--help prints usage', rc == 0 and 'dry run' in out.lower(), out)
    git(repo, 'branch', '-D', 'ticket/other')
    git(repo, 'branch', 'ticket/bare', 'main')

    rc, out = prune(repo, '--delete')
    check('delete exits 0', rc == 0, out)
    left = set(branches(repo))
    check('merged branch deleted', 'ticket/merged' not in left, left)
    check('merged worktree removed', not os.path.exists(wt_merged))
    check('bare merged branch deleted', 'ticket/bare' not in left, left)
    check('unmerged branch kept', 'ticket/unmerged' in left, left)
    check('branch merged only into origin/live is deleted', 'deploy/old' not in left, left)
    check('live-build is protected', 'live-build' in left and 'skip   live-build: protected' in out, out)
    check('unmerged branch reported', 'skip   ticket/unmerged' in out, out)
    check('dirty worktree kept', os.path.isdir(wt_dirty) and 'ticket/dirty' in left, left)
    check('dirty worktree reported', 'skip   ticket/dirty' in out, out)
    check('main and live kept', {'main', 'live'} <= left, left)
    check('main and live reported', 'skip   main' in out and 'skip   live' in out, out)
    check('current branch kept and reported',
          'workspace' in left and 'skip   workspace: current branch' in out, out)
    check('detached worktree untouched', os.path.isdir(wt_other))
    check('remote branch kept without --remote',
          'ticket/merged' in git(repo, 'ls-remote', '--heads', 'origin', 'ticket/merged'))

    # --remote: recreate a merged local branch, remove the remote one with it
    git(repo, 'branch', 'ticket/merged', 'main')
    git(repo, 'fetch', '-q', 'origin')
    rc, out = prune(repo, '--delete', '--remote')
    check('--remote exits 0', rc == 0, out)
    check('remote merged branch deleted',
          git(repo, 'ls-remote', '--heads', 'origin', 'ticket/merged') == '', out)

    # unmerged remote branch is never deleted
    git(repo, 'push', '-q', 'origin', 'ticket/unmerged')
    git(repo, 'branch', '-q', '-f', 'ticket/unmerged', 'main')  # local looks merged, remote is not
    rc, out = prune(repo, '--delete', '--remote')
    check('unmerged remote branch kept',
          'ticket/unmerged' in git(repo, 'ls-remote', '--heads', 'origin', 'ticket/unmerged'), out)
    check('unmerged remote branch reported', 'skip   origin/ticket/unmerged' in out, out)
    shutil.rmtree(tmp, ignore_errors=True)
    finish()


if __name__ == '__main__':
    main()
