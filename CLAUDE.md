# RetroBB — start here

@AGENTS.md

Working a ticket? Follow `docs/agents/ticket-worker.md` (worktree script and worker rules).

`AGENTS.md` above is the source of truth: layout, commands, test discipline,
branch discipline. Obey it before acting. Judgement calls live in
`CODING_STANDARDS.md`, domain terms in `GLOSSARY.md`.

## Before you start

- **MySQL first.** The test harness needs the DB container:
  `sh scripts/mysql-up.sh` (idempotent, volume `retrobb-mysql-data`, live data
  intact). `AGENTS.md` omits this; without it `scripts/gate.sh` and
  `scripts/testenv.sh` fail confusingly.
- **Test locally with** `sh scripts/gate.sh <ns 0-99|auto> [suite…]` and do not
  hand-run the pieces; CI spells the same cycle out
  (`.github/workflows/ci.yml`): `python3 -m pip install --quiet ruff`,
  `sh scripts/lint.sh` (ruff is optional there, so without it lint silently
  skips the Python F rules), `docker build -t retrobb-php -f
  docker/Dockerfile.cli-mysql .`, `sh scripts/mysql-up.sh`,
  `sh scripts/testenv.sh`, `python3 scripts/runtests.py`. The suite must leave
  `git status` clean.
- **The browser board** (`retrobb` :8080, mailpit :8025) needs that image and
  MySQL first, then `sh scripts/serve.sh` — not needed for tests.
- **Ignore local `ticket/*` and `integration/*` branches.** They are stale
  leftovers, not a map of current work.
- **Work queue:** `gh issue list --state open` — the v1.0 milestone is the
  gate. Pick tickets labelled `ready-for-agent`; `gh issue view <n>` has the
  spec. Issue numbers are not listed here because they go stale.
