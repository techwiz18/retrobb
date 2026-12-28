#!/bin/sh
# Create a ticket worktree, safely.
#
#   sh scripts/ticket-worktree.sh [--allow-dirty] <ticket-number> <slug> [base-branch]
#
# Creates a sibling worktree <repo>-t<number> on a new ticket/<number>-<slug>
# branch cut from the base (default: the current branch when it is an
# integration/spec branch, else origin/main) and prints its path. Refuses a
# dirty main checkout unless --allow-dirty is passed (creating a worktree
# does not touch that checkout), a remote that is not the project repository,
# a bad number or slug, a missing base, and an existing path or branch.
# Rules for working inside it: docs/agents/ticket-worker.md.
set -e
ALLOW_DIRTY=""
if [ "${1:-}" = "--allow-dirty" ]; then
    ALLOW_DIRTY=1
    shift
fi
N="${1:?usage: sh scripts/ticket-worktree.sh [--allow-dirty] <ticket-number> <slug> [base-branch]}"
SLUG="${2:?usage: sh scripts/ticket-worktree.sh [--allow-dirty] <ticket-number> <slug> [base-branch]}"
BASE="${3:-}"
REPO_SLUG="techwiz18/retrobb"
ROOT="$(pwd)"

die() { echo "ticket-worktree: $1" >&2; exit 2; }

[ -f "${ROOT}/bin/migrate.php" ] || die "run this from the repo root"
case "$N" in ''|*[!0-9]*) die "ticket number must be digits (got: $N)" ;; esac
case "$SLUG" in
    ''|-*|*[!a-z0-9-]*) die "slug must be lowercase letters, digits and dashes (got: $SLUG)" ;;
esac

URL="$(git config --get remote.origin.url)" || die "no remote named origin"
case "$URL" in
    *"github.com/${REPO_SLUG}"|*"github.com/${REPO_SLUG}.git"|*"github.com:${REPO_SLUG}"|*"github.com:${REPO_SLUG}.git") ;;
    *) die "origin is $URL, not ${REPO_SLUG} - wrong repository" ;;
esac

if [ -z "$ALLOW_DIRTY" ]; then
    [ -z "$(git status --porcelain)" ] || die "this checkout is dirty - commit or stash first, or pass --allow-dirty to cut the worktree from the base without touching it"
fi

if [ -z "$BASE" ]; then
    CUR="$(git branch --show-current)"
    case "$CUR" in
        spec/*|integration/*) BASE="$CUR" ;;
        *) BASE="origin/main" ;;
    esac
fi
case "$BASE" in
    origin/*) git fetch -q origin || die "git fetch origin failed" ;;
esac
git rev-parse --verify --quiet "$BASE^{commit}" >/dev/null || die "no such base: $BASE"
if [ -f "$(git rev-parse --git-dir)/shallow" ]; then
    die "clone is shallow - run: git fetch --unshallow"
fi

BRANCH="ticket/${N}-${SLUG}"
DEST="$(dirname "$ROOT")/$(basename "$ROOT")-t${N}"
[ ! -e "$DEST" ] || die "path already exists: $DEST"
if git rev-parse --verify --quiet "refs/heads/${BRANCH}" >/dev/null; then
    die "branch already exists: $BRANCH"
fi

# --no-track: the ticket branch must not track its base, or a bare push
# would target it.
git worktree add --no-track -b "$BRANCH" "$DEST" "$BASE" >/dev/null 2>&1 \
    || die "git worktree add failed"
echo "ticket-worktree: $BRANCH from $BASE" >&2
echo "$DEST"
