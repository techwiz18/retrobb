#!/bin/sh
# Prune local branches (and their worktrees) that are fully merged into
# origin/main, or into origin/live (old deploy-merge branches land there, never
# on main).
#
#   sh scripts/prune-merged.sh                 # dry run: list, delete nothing
#   sh scripts/prune-merged.sh --delete        # delete merged branches + clean worktrees
#   sh scripts/prune-merged.sh --delete --remote   # also delete origin/<branch> when merged
#   sh scripts/prune-merged.sh [--delete] <branch>…   # only these branches
#
# `git branch -d` compares against the checked-out branch, not main, so it
# refuses branches that are merged. This checks ancestry against origin/main
# itself, or origin/live (after a fetch), and only then deletes with -D.
#
# Never touched: main, live, live-build (the generated deploy build), the current branch, a branch checked out in the
# primary worktree, an unmerged branch, a worktree with uncommitted changes
# (or locked), and any worktree not holding a merged branch. Each skip is
# reported with a reason.
set -e
DELETE=0
REMOTE=0
ONLY=""
for a in "$@"; do
    case "$a" in
        --help|-h) sed -n '2,/^set -e/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
        --delete) DELETE=1 ;;
        --remote) REMOTE=1 ;;
        -*) echo "usage: sh scripts/prune-merged.sh [--delete] [--remote] [<branch>…]" >&2; exit 2 ;;
        *) ONLY="$ONLY $a" ;;
    esac
done
if [ "$REMOTE" = 1 ] && [ "$DELETE" = 0 ]; then
    echo "prune-merged: --remote only applies with --delete (dry run is the default)" >&2
    exit 2
fi

git rev-parse --git-dir >/dev/null 2>&1 || {
    echo "prune-merged: not in a git repository" >&2; exit 2
}
git fetch --quiet --prune origin || {
    echo "prune-merged: git fetch origin failed" >&2; exit 2
}
BASE="$(git rev-parse --verify --quiet origin/main^{commit})" || {
    echo "prune-merged: no origin/main" >&2; exit 2
}
CUR="$(git branch --show-current)"
PRIMARY="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
LIVE="$(git rev-parse --verify --quiet origin/live^{commit} || true)"
echo "prune-merged: merged = ancestor of origin/main ($BASE)${LIVE:+ or origin/live ($LIVE)}"
[ "$DELETE" = 1 ] && echo "prune-merged: DELETING" || echo "prune-merged: dry run (pass --delete to act)"

# branch<TAB>worktree path for every worktree with a branch checked out
WT="$(git worktree list --porcelain | awk '
    /^worktree /{p=substr($0,10)}
    /^branch refs\/heads\//{print substr($0,19) "\t" p}')"
LOCKED="$(git worktree list --porcelain | awk '
    /^worktree /{p=substr($0,10)} /^locked/{print p}')"

for b in $ONLY; do
    git rev-parse --verify --quiet "refs/heads/$b" >/dev/null || {
        echo "prune-merged: no such local branch: $b" >&2; exit 2
    }
done
n_del=0
n_skip=0
skip() { echo "  skip   $1: $2"; n_skip=$((n_skip + 1)); }

for br in $(git for-each-ref --format='%(refname:short)' refs/heads/); do
    # With branch names given, every other branch is out of scope, not skipped.
    if [ -n "$ONLY" ] && ! printf '%s\n' $ONLY | grep -qxF "$br"; then continue; fi
    case "$br" in
        main|live|live-build) skip "$br" "protected"; continue ;;
    esac
    if [ "$br" = "$CUR" ]; then skip "$br" "current branch"; continue; fi
    if ! git merge-base --is-ancestor "refs/heads/$br" "$BASE" \
        && ! { [ -n "$LIVE" ] && git merge-base --is-ancestor "refs/heads/$br" "$LIVE"; }; then
        skip "$br" "not merged into origin/main or origin/live"; continue
    fi
    wt="$(printf '%s\n' "$WT" | awk -F'\t' -v b="$br" '$1==b{print $2}')"
    if [ -n "$wt" ]; then
        if [ "$wt" = "$PRIMARY" ]; then skip "$br" "checked out in the primary worktree"; continue; fi
        if printf '%s\n' "$LOCKED" | grep -qxF "$wt"; then skip "$br" "worktree $wt is locked"; continue; fi
        if [ -n "$(git -C "$wt" status --porcelain 2>/dev/null)" ]; then
            skip "$br" "worktree $wt has uncommitted changes"; continue
        fi
    fi
    sha="$(git rev-parse "refs/heads/$br")"
    if [ "$DELETE" = 0 ]; then
        echo "  would delete $br ($sha)${wt:+ and worktree $wt}"
        n_del=$((n_del + 1))
        continue
    fi
    if [ -n "$wt" ]; then
        git worktree remove "$wt" || { skip "$br" "git refused to remove worktree $wt"; continue; }
    fi
    git branch -D "$br" >/dev/null
    echo "  deleted $br (was $sha)${wt:+; removed worktree $wt}"
    n_del=$((n_del + 1))
    if [ "$REMOTE" = 1 ] && git rev-parse --verify --quiet "refs/remotes/origin/$br" >/dev/null; then
        if git merge-base --is-ancestor "refs/remotes/origin/$br" "$BASE"; then
            git push --quiet origin --delete "$br" && echo "  deleted origin/$br"
        else
            skip "origin/$br" "remote branch not merged into origin/main"
        fi
    fi
done
echo "prune-merged: $n_del $([ "$DELETE" = 1 ] && echo deleted || echo would be deleted), $n_skip skipped"
