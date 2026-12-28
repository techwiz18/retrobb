# Working a ticket (worker rules)

Single source for these rules. A ticket brief should be the ticket pointer
plus a link here; do not restate them there.

1. **Create your worktree.** From the main checkout's repo root:
   `sh scripts/ticket-worktree.sh [--allow-dirty] <ticket-number> <slug> [base-branch]`.
   It makes the sibling `<repo>-t<number>` on a new `ticket/<number>-<slug>`
   branch from the base (the current integration branch if you are on one,
   else `origin/main`), checks the remote is `techwiz18/retrobb`, and prints
   the path. It refuses a dirty main checkout, or an existing path or branch;
   pass `--allow-dirty` when the main checkout holds the operator's
   uncommitted work (the worktree is cut from the base commit and leaves that
   checkout untouched).
   No issue yet? Open one first (`gh issue create`) and use its number: the
   branch, PR and changelog line all key on it.
2. **Work only in that worktree.** `cd` there and run `pwd` before any edit.
   Never edit, commit in or check out branches in the main checkout: it
   often holds the operator's uncommitted work.
3. **Read the ticket** (`gh issue view <n>`) and the rules in `AGENTS.md`
   and `CODING_STANDARDS.md`.
4. **Changelog:** add `changelog.d/<issue>-<slug>.<category>.md` (see
   `changelog.d/README.md`); never edit `CHANGELOG.md`, so open PRs cannot
   conflict on it. A new suite is just a new `scripts/<name>.py` that imports
   `_harness`: suites are discovered, there is no list to edit.
5. **Implement test-first**, committing to the ticket branch. Run
   `git branch --show-current` immediately before each commit. End each commit
   message with the attribution trailer if your session provides one
   (`Co-Authored-By: ...`); skip it when the session supplies none.
6. **Run one gate at a time:** `sh scripts/mysql-up.sh`, then
   `sh scripts/gate.sh auto [suite...]`. Use `auto`; never hand-pick a
   namespace, other worktrees share the pool. While iterating, run only the
   suites you touch; run the full gate once, after your final edit.
7. **Merge the base** into the ticket branch before finishing
   (`git fetch origin && git merge <base>`) and resolve conflicts. Re-run the
   full gate only if that merge changed anything (a merge that reports
   "Already up to date" needs no second run). The integrator runs the full
   gate once on the integration branch, not after each clean ticket merge.
8. **Do not push** and do not open a PR unless the brief says to. The
   integrator merges the branch with `scripts/merge-ticket.sh`.
9. **Changed `views/`, CSS or `forum.js`? Run the UI pass** with
   `sh scripts/gate.sh auto uipass` (the matrix and manual debugging steps are
   in `docs/ops/ui-pass.md`).
10. **Tear down any board you started by hand**: `sh scripts/testenv.sh --down`.
   Leave the worktree in place for the integrator and leave `git status`
   clean.

**Done when:** the base is merged in, the full gate is green after your last edit, the UI pass
passed (or the diff touches nothing a visitor sees), the test board is down,
work is committed, and nothing is pushed. Report the branch name and tip
SHA (`git rev-parse HEAD`).
