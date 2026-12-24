# Changelog fragments

Do not edit `CHANGELOG.md` for a change; add one file here instead, so two
open PRs never conflict on the same lines.

    changelog.d/<issue>-<slug>.<category>.md      e.g. 234-board-tagline.added.md

- `<category>`: `added`, `changed`, `fixed`, `security`, `removed`, `internal`
  or `upgrading` (the `###` headings).
- The file holds the bullet(s) exactly as they should read in `CHANGELOG.md`:
  `- text`, with continuation lines indented. No headings.
- `python3 scripts/changelog.py check` validates; `hygienecheck` runs the same
  rules in the gate.
- Cutting a release: `python3 scripts/changelog.py assemble` folds every
  fragment into `[Unreleased]` and deletes the files; then cut that section as
  before (`docs/ops/release.md`). `doccheck --release` fails while fragments remain.
