#!/bin/sh
# pre-push gate, run by the installed hook wrapper from the root of the checkout
# being pushed from (python3 scripts/branchcheck.py --install-hook). Reads git's
# "<local ref> <local sha> <remote ref> <remote sha>" lines on stdin.
#
# push to live -> BOTH branchcheck rules on the pushed commit. `deploy` stops a
#                 deploy missing main's fixes; `lean` stops agent files and dev
#                 tooling reaching what cPanel pulls.
# push to main -> nothing to check about live (main is legitimately ahead of
#                 live until the next build), so only doccheck runs.
#
# Both pushes also run scripts/doccheck.py: the README must agree with the
# source it describes (version, cited paths, seed credentials, test count).
# Those are the mistakes code review never catches, because docs are prose.
#
# Bypass once with: git push --no-verify
status=0
while read -r _ local_sha remote_ref _; do
  case "$remote_ref" in
    refs/heads/live) doc_flag=--release ;;
    refs/heads/main) doc_flag= ;;
    *) continue ;;
  esac
  case "$local_sha" in 0000000000000000000000000000000000000000) continue ;; esac
  if [ "$remote_ref" = refs/heads/live ] && ! out=$(python3 scripts/branchcheck.py --rule both --live-ref "$local_sha" 2>&1); then
    echo "$out"
    echo ""
    echo "PUSH BLOCKED ($remote_ref). Fix the above, or bypass with --no-verify."
    status=1
  fi
  # shellcheck disable=SC2086  # an empty flag must vanish
  if ! out=$(python3 scripts/doccheck.py $doc_flag 2>&1); then
    echo "$out"
    echo ""
    echo "PUSH BLOCKED (docs). Fix the above, or bypass with --no-verify."
    status=1
  fi
done
exit $status
