# Coding standards

Review-time rules that automated checks cannot substitute for. Mechanical
rules belong in a suite or a linter; this file is for judgement calls.

## Security compatibility

Security defaults fail closed. A compatibility shim that weakens a security
control must be:

- explicit opt-in and default off;
- named for removal, with a documented upgrade path;
- covered by a regression test;
- called out in the changelog.

A silent fallback that restores the old weaker behaviour is a review failure,
even when it keeps an existing deployment working.
