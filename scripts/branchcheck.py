#!/usr/bin/env python3
"""Assert the main/live branch invariant.

`live` is a GENERATED deploy branch (scripts/build-live.sh): the runtime set in
scripts/runtime-set.txt, taken from `main`, plus a few site-only files. cPanel
pulls it, so it must not carry agent notes, docs, scripts or tests.

  RULE deploy (completeness)  the runtime files on live equal those on main.
          Catches a main fix that never reached the deploy branch. Advisory
          while main is legitimately ahead of the last release.

  RULE lean (nothing extra)   every file on live is in the runtime set or on
          the site-only list. Catches agent files, dev tooling or a hand-made
          product change leaking into the deploy branch.

Usage:
  python3 scripts/branchcheck.py                  # both rules, local refs
  python3 scripts/branchcheck.py --remote         # both rules, origin refs
  python3 scripts/branchcheck.py --rule deploy    # one rule
  python3 scripts/branchcheck.py --rule lean
  python3 scripts/branchcheck.py --live-ref SHA   # check this commit as live (pre-push)
  python3 scripts/branchcheck.py --install-hook   # install the pre-push and pre-commit gates

Exit 0 = invariant holds. Exit 1 = violation. Exit 2 = setup problem.
"""
from __future__ import annotations

import os
import subprocess
import sys

# Files that legitimately exist only on `live`: one hosting account's deploy
# plumbing and site chrome. Anything else outside the runtime set is a leak.
SITE_ONLY_PREFIXES = (
    "plugins/hub-shell/",
)
SITE_ONLY = {
    ".cpanel.yml",
    "DEPLOY.md",
}


def runtime_set() -> tuple[list[str], list[str]]:
    inc: list[str] = []
    exc: list[str] = []
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime-set.txt"), encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 2 and parts[0] == "include":
                inc.append(parts[1])
            elif len(parts) == 2 and parts[0] == "exclude":
                exc.append(parts[1])
    return inc, exc


def in_runtime_set(path: str) -> bool:
    inc, exc = runtime_set()
    if any(path == e or path.startswith(e + "/") for e in exc):
        return False
    return any(path == i or path.startswith(i + "/") for i in inc)

HOOK = r"""#!/bin/sh
# pre-push gate: python3 scripts/branchcheck.py --install-hook
#
# push to live -> BOTH rules on the pushed commit. `deploy` stops a deploy
#                 missing main's fixes; `lean` stops agent files and dev tooling
#                 reaching what cPanel pulls.
# push to main -> nothing to check about live (main is legitimately ahead of
#                 live until the next build), so only doccheck runs.
#
# Both pushes also run scripts/doccheck.py: the README must agree with the
# source it describes (version, cited paths, seed credentials, test count).
# Those are the mistakes code review never catches, because docs are prose.
#
# Bypass once with: git push --no-verify
status=0
while read -r local_ref local_sha remote_ref remote_sha; do
  case "$remote_ref" in
    refs/heads/live) rule=both ;;
    refs/heads/main) rule= ;;
    *) continue ;;
  esac
  doc_flag=
  [ "$remote_ref" = refs/heads/live ] && doc_flag=--release
  case "$local_sha" in 0000000000000000000000000000000000000000) continue ;; esac
  if [ "$remote_ref" = refs/heads/live ] && ! out=$(python3 scripts/branchcheck.py --rule "$rule" --live-ref "$local_sha" 2>&1); then
    echo "$out"
    echo ""
    echo "PUSH BLOCKED ($remote_ref). Fix the above, or bypass with --no-verify."
    status=1
  fi
  if ! out=$(python3 scripts/doccheck.py $doc_flag 2>&1); then
    echo "$out"
    echo ""
    echo "PUSH BLOCKED (docs). Fix the above, or bypass with --no-verify."
    status=1
  fi
done
exit $status
"""


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def ref_exists(ref: str) -> bool:
    return (
        subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", ref], capture_output=True
        ).returncode
        == 0
    )


# pre-commit gate: the main checkout lives on `workspace` and stays
# commit-free (AGENTS.md "Where things live"); ticket work belongs in a worktree.
PRE_COMMIT = r"""#!/bin/sh
# pre-commit gate: python3 scripts/branchcheck.py --install-hook
if [ "$(git branch --show-current)" = "workspace" ]; then
    echo "pre-commit: refusing to commit on 'workspace' (the main checkout stays commit-free)." >&2
    echo "  Work in a worktree: git worktree add -b <branch> ../<dir> origin/main" >&2
    echo "  (bypass once with: git commit --no-verify)" >&2
    exit 1
fi
"""


def is_site_only(path: str) -> bool:
    return path in SITE_ONLY or path.startswith(SITE_ONLY_PREFIXES)


def install_hook() -> int:
    path = git("rev-parse", "--git-path", "hooks/pre-push").strip()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(HOOK)
    subprocess.run(["chmod", "+x", path], check=True)
    commit_path = git("rev-parse", "--git-path", "hooks/pre-commit").strip()
    with open(commit_path, "w", encoding="utf-8") as fh:
        fh.write(PRE_COMMIT)
    subprocess.run(["chmod", "+x", commit_path], check=True)
    print(f"installed pre-commit gate at {commit_path} (no commits on 'workspace')")
    print(f"installed pre-push gate at {path}")
    print("  push to live -> deploy + lean rules on the pushed commit")
    print("  both pushes  -> doccheck (README claims match source)")
    return 0


def main() -> int:
    if "--install-hook" in sys.argv:
        return install_hook()

    remote = "--remote" in sys.argv
    main_ref = "origin/main" if remote else "main"
    live_ref = "origin/live" if remote else "live"
    if "--live-ref" in sys.argv:
        idx = sys.argv.index("--live-ref")
        if idx + 1 >= len(sys.argv):
            print("SETUP: --live-ref needs a commit")
            return 2
        live_ref = sys.argv[idx + 1]
    if not remote and ref_exists("origin/main"):
        # A stale local main (another worktree holds it) must not fail the check.
        main_ref = "origin/main"

    rule = ""
    if "--rule" in sys.argv:
        idx = sys.argv.index("--rule")
        if idx + 1 >= len(sys.argv):
            print("SETUP: --rule needs deploy|lean")
            return 2
        rule = sys.argv[idx + 1]
        if rule not in ("deploy", "lean", "both"):
            print(f"SETUP: unknown --rule {rule!r} (deploy|lean|both)")
            return 2

    for ref in (main_ref, live_ref):
        if not ref_exists(ref):
            print(f"SETUP: ref {ref} does not exist")
            return 2

    where = "remote" if remote else "local"
    print(f"branchcheck: {main_ref} vs {live_ref} ({where})")
    failures = 0
    inc, exc = runtime_set()

    # ---- RULE deploy: runtime files on live equal main's ------------------
    if rule in ("", "deploy", "both"):
        spec = [*inc, *(":!" + e for e in exc)]
        diff = git("diff", "--name-status", main_ref, live_ref, "--", *spec).split("\n")
        diff = [d for d in diff if d.strip()]
        if diff:
            failures += 1
            print(f"\nFAIL deploy: {len(diff)} runtime file(s) differ between {main_ref} and {live_ref}")
            print("  The deploy branch is not the current runtime set. Rebuild it:")
            print("    sh scripts/build-live.sh   (then push live-build:live)")
            for line in diff[:20]:
                print(f"    {line}")
        else:
            print("  ok  deploy: live's runtime files equal main's")

    # ---- RULE lean: nothing on live outside runtime set + site-only -------
    if rule in ("", "lean", "both"):
        files = git("ls-tree", "-r", "--name-only", live_ref).splitlines()
        extra = [f for f in files if not in_runtime_set(f) and not is_site_only(f)]
        if extra:
            failures += 1
            print(f"\nFAIL lean: {len(extra)} file(s) on {live_ref} are neither runtime nor site-only")
            print("  cPanel would pull these. Rebuild live with scripts/build-live.sh:")
            for f in extra[:20]:
                print(f"    {f}")
            if len(extra) > 20:
                print(f"    ... and {len(extra) - 20} more")
        else:
            print("  ok  lean: live holds only the runtime set and site-only files")

    if failures:
        print(f"\nRESULT: {failures} violation(s)")
        return 1
    print("\nRESULT: invariant holds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
