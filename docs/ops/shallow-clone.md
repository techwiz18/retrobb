# Shallow clones (the deploy checkout)

Read this when `git merge origin/main` says "refusing to merge unrelated
histories", or after making any fresh clone.

A shallow clone grafts history at its tip (`.git/shallow`), so `live` looks
like an orphan branch and a merge of `origin/main` fails. This happened to the
deploy checkout (`RetroBB-Live`). The tempting fix,
`--allow-unrelated-histories`, would give `live` a second root: never use it.

- Detect: `ls .git/shallow` (the file exists only in a shallow clone).
- Fix: `git fetch --unshallow`, then retry the merge.
- Prevent: run the fetch on every fresh clone before any merge.
