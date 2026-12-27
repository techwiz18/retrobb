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
  python3 scripts/branchcheck.py --install-hook   # install the pre-push and pre-commit wrappers

Every run also warns when an installed hook is not the current wrapper.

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
    "plugins/release-hook/",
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


# The installed hooks only hand over to scripts in the checkout being used, so a
# rule change reaches every clone with the code instead of waiting for a
# reinstall. Keep logic out of these two texts: they are what can go stale.
PRE_PUSH = r"""#!/bin/sh
# Thin wrapper, installed by: python3 scripts/branchcheck.py --install-hook
# The checks live in scripts/pre-push.sh; edit them there.
[ -f scripts/pre-push.sh ] && exec sh scripts/pre-push.sh "$@"
while read -r _ _ remote_ref _; do
  case "$remote_ref" in
    refs/heads/live|refs/heads/main)
      echo "PUSH BLOCKED ($remote_ref): this checkout has no scripts/pre-push.sh, so nothing can be checked." >&2
      echo "  Push from a checkout of current main, or bypass once with --no-verify." >&2
      exit 1 ;;
  esac
done
exit 0
"""

# Older branches lack the script. Blocking every commit there would only teach
# --no-verify, so this one says it was skipped and lets the commit through.
PRE_COMMIT = r"""#!/bin/sh
# Thin wrapper, installed by: python3 scripts/branchcheck.py --install-hook
# The check lives in scripts/pre-commit.sh; edit it there.
[ -f scripts/pre-commit.sh ] && exec sh scripts/pre-commit.sh "$@"
echo "pre-commit: this checkout has no scripts/pre-commit.sh; the workspace check was skipped." >&2
exit 0
"""

HOOKS = {"pre-push": PRE_PUSH, "pre-commit": PRE_COMMIT}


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


def is_site_only(path: str) -> bool:
    return path in SITE_ONLY or path.startswith(SITE_ONLY_PREFIXES)


def hook_path(name: str) -> str:
    return git("rev-parse", "--git-path", f"hooks/{name}").strip()


def install_hook() -> int:
    for name, text in HOOKS.items():
        path = hook_path(name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(path, 0o755)
        print(f"installed {name} wrapper at {path} (runs scripts/{name}.sh)")
    return 0


def stale_hooks() -> list[str]:
    """Installed hooks that are not the current wrapper. A hook that is not
    installed at all (CI, a fresh clone) is a choice, not drift."""
    stale = []
    for name, text in HOOKS.items():
        path = hook_path(name)
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            if fh.read() != text or not os.access(path, os.X_OK):
                stale.append(name)
    return stale


def main() -> int:
    if "--install-hook" in sys.argv:
        return install_hook()

    # Advisory: a stale hook says nothing about the branches being checked.
    for name in stale_hooks():
        print(f"WARN: the installed {name} hook differs from the expected wrapper, so its checks may be out of date.")
        print("  Reinstall: python3 scripts/branchcheck.py --install-hook")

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
