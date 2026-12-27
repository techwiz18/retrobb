# Changelog fragments

Do not edit `CHANGELOG.md` for a change; add one file here instead, so two
open PRs never conflict on the same lines.

    changelog.d/<issue>-<slug>.<category>.md      e.g. 234-board-tagline.added.md

- `<category>`: `added`, `changed`, `fixed`, `security`, `removed`, `internal`
  or `upgrading` (the `###` headings).
- `internal` fragments go to `DEVELOPER_CHANGELOG.md` (developer-facing
  changes); every other category goes to `CHANGELOG.md` (board-administrator
  changes).
- The file holds the bullet(s) exactly as they should read in the matching
  changelog: `- text`, with continuation lines indented. No headings.
- `python3 scripts/changelog.py check` validates; `hygienecheck` runs the same
  rules in the gate.
- Cutting a release: `python3 scripts/changelog.py assemble` folds every
  fragment into the matching `[Unreleased]` section and deletes the files; then
  cut that section in both files as before (`docs/ops/release.md`).
  `doccheck --release` fails while fragments remain or either `[Unreleased]`
  is not empty.
