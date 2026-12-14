# RetroBB — start here

@AGENTS.md

`AGENTS.md` above is the source of truth: layout, commands, test discipline,
branch discipline. Obey it before acting. Judgement calls live in
`CODING_STANDARDS.md`, domain terms in `GLOSSARY.md`.

## State at handoff (re-checked 2026-12-13)

Everything here was true when this file was written. Re-verify with one command
before you rely on it, don't re-derive it.

- **MySQL first.** The test harness needs the DB container:
  `sh scripts/mysql-up.sh` (idempotent, volume `retrobb-mysql-data`, all three
  databases intact). `AGENTS.md` omits this; without it `scripts/gate.sh` and
  `scripts/testenv.sh` fail confusingly.
- **The CI recipe is the local recipe** (`.github/workflows/ci.yml`):
  `sh scripts/lint.sh`, then
  `docker build -t retrobb-php -f docker/Dockerfile.cli-mysql .`,
  `sh scripts/mysql-up.sh`, `sh scripts/testenv.sh`,
  `python3 scripts/runtests.py`. The suite must leave `git status` clean.
- **Start from `origin/main`.** If `git branch --show-current` is empty
  (detached) or `git rev-list --count HEAD..origin/main` is non-zero, fix that
  before reading any code. Do not "resume from HEAD".
- **Dozens of stale local `ticket/*` and `integration/*` branches** from
  earlier specs. Ignore them; they are not a map of the current work.
- **Work queue:** #125 (design-integrity spec) with #126–#131, then #89 as the
  1.0.0 gate. All labelled `ready-for-agent`; `gh issue view <n>` has the spec.
- **`live` lags `main` on purpose** (deploy pending; the operator clicks cPanel
  deploy). A rule-1 `branchcheck` failure is not drift.
- The browser board (`retrobb` :8080, mailpit :8025) is down unless the user
  started it — `sh scripts/serve.sh` brings it up. Not needed for tests.
