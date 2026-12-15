"""Tests scripts/build-live.sh and branchcheck's deploy/lean rules (static).

Builds a bare "origin" plus a clone in a temp dir; no board needed. Covers:
agent files kept off live, site-only files carried forward, dev-only files
excluded, fast-forward history, idempotence, and the lean/deploy rules.
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import check as _check, finish

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, 'build-live.sh')
BRANCHCHECK = os.path.join(HERE, 'branchcheck.py')
ENV = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t',
           GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t',
           GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_SYSTEM='/dev/null')


def check(name, cond, detail=''):
    return _check(name, cond, '' if cond else detail)


def run(cwd, *cmd):
    r = subprocess.run(list(cmd), cwd=cwd, env=ENV, capture_output=True, text=True)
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
    origin = os.path.join(tmp, 'origin.git')
    work = os.path.join(tmp, 'work')
    git(tmp, 'init', '-q', '--bare', '-b', 'main', origin)
    git(tmp, 'clone', '-q', origin, work)
    git(work, 'checkout', '-q', '-b', 'main')
    for rel in ('index.php', 'LICENSE', 'config.example.php', '.htaccess',
                'core/A.php', 'bin/migrate.php', 'bin/seed.php',
                'bin/import-sqlite.php', 'public/index.php', 'public/router.php',
                'plugins/hello-world/plugin.json',
                'AGENTS.md', 'CLAUDE.md', 'docs/x.md', 'scripts/s.sh',
                '.claude/settings.json', '.github/workflows/ci.yml'):
        write(work, rel)
    write(work, 'deploy/cpanel.yml', 'deployment: {}\n')
    git(work, 'add', '-A')
    git(work, 'commit', '-qm', 'main 1')
    git(work, 'push', '-q', 'origin', 'main')
    # A legacy live: full copy of main plus site-only files.
    git(work, 'checkout', '-q', '-b', 'live')
    write(work, 'DEPLOY.md', 'site\n')
    write(work, 'plugins/hub-shell/bootstrap.php', 'site\n')
    git(work, 'add', '-A')
    git(work, 'commit', '-qm', 'site-only')
    git(work, 'push', '-q', 'origin', 'live')
    git(work, 'checkout', '-q', 'main')

    code, out = run(work, 'python3', BRANCHCHECK, '--remote', '--rule', 'lean')
    check('legacy full-copy live fails lean', code == 1 and 'AGENTS.md' in out, out)

    old_live = git(work, 'rev-parse', 'origin/live')
    code, out = run(work, 'sh', BUILD, 'origin/main')
    check('build-live succeeds', code == 0, out)
    files = git(work, 'ls-tree', '-r', '--name-only', 'live-build').split('\n')
    check('runtime files present', all(f in files for f in (
        'index.php', 'core/A.php', 'bin/migrate.php', 'public/index.php')), str(files))
    check('agent files and dev tooling absent', not any(
        f.split('/')[0] in ('AGENTS.md', 'CLAUDE.md', 'docs', 'scripts', '.claude',
                            '.github', 'deploy') for f in files), str(files))
    check('dev-only files absent', not any(f in files for f in (
        'bin/seed.php', 'bin/import-sqlite.php', 'public/router.php',
        'plugins/hello-world/plugin.json')), str(files))
    check('site-only files carried forward', 'DEPLOY.md' in files
          and 'plugins/hub-shell/bootstrap.php' in files, str(files))
    check('.cpanel.yml comes from deploy/cpanel.yml',
          git(work, 'show', 'live-build:.cpanel.yml') == 'deployment: {}', '')
    check('fast-forward on origin/live',
          git(work, 'rev-parse', 'live-build^') == old_live, '')

    git(work, 'push', '-q', 'origin', 'live-build:live')
    git(work, 'fetch', '-q', 'origin')
    code, out = run(work, 'python3', BRANCHCHECK, '--remote')
    check('rebuilt live passes deploy + lean', code == 0, out)
    code, out = run(work, 'sh', BUILD, 'origin/main')
    check('rebuild with no change is a no-op', code == 0 and 'up to date' in out, out)

    write(work, 'core/A.php', 'changed\n')
    git(work, 'commit', '-qam', 'main 2')
    git(work, 'push', '-q', 'origin', 'main')
    code, out = run(work, 'python3', BRANCHCHECK, '--remote', '--rule', 'deploy')
    check('main ahead on a runtime file fails deploy', code == 1 and 'core/A.php' in out, out)

    git(work, 'checkout', '-q', '-b', 'dirty', 'origin/live')
    write(work, 'docs/leak.md')
    git(work, 'add', '-A')
    git(work, 'commit', '-qm', 'leak')
    code, out = run(work, 'python3', BRANCHCHECK, '--rule', 'lean', '--live-ref', 'dirty')
    check('a leaked doc fails lean', code == 1 and 'docs/leak.md' in out, out)

finish()
