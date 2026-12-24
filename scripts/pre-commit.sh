#!/bin/sh
# pre-commit gate, run by the installed hook wrapper (python3
# scripts/branchcheck.py --install-hook). The main checkout lives on `workspace`
# and stays commit-free (AGENTS.md "Where things live").
if [ "$(git branch --show-current)" = "workspace" ]; then
    echo "pre-commit: refusing to commit on 'workspace' (the main checkout stays commit-free)." >&2
    echo "  Work in a worktree: git worktree add -b <branch> ../<dir> origin/main" >&2
    echo "  (bypass once with: git commit --no-verify)" >&2
    exit 1
fi
