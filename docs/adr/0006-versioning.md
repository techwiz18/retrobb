# Versioning and compatibility

Status: accepted

RetroBB versions are `0.MINOR.0-beta.N` until 1.0: a MINOR is a feature set, the beta counter is fixes within that same set, and the counter resets when the MINOR bumps — a shipped MINOR is never reused for a new feature set. 1.0 is reached through `1.0.0-rc.1`, then `1.0.0`. After 1.0 the scheme is plain `MAJOR.MINOR.PATCH`: MINOR adds features and additive migrations, PATCH is fixes only, and only a MAJOR may break plugin hooks, the database schema, or require manual upgrade steps. `RETROBB_VERSION` is the single source of truth; the git tag is `v<version>` and the package is `retrobb-v<version>.zip`.

Within a major, upgrades are drop-in: upload the release and run the database updates from the AdminCP. There is no downgrade path, and skipping a major requires that major's upgrade runbook.

**Considered options**: date-based versioning (breaks the existing tag, package-name, doccheck, and update-check plumbing for no user benefit) and a suffix on every release (the update check and doccheck assume `x.y.z` plus an optional pre-release, and users cannot tell a beta from a stable build).

**Consequences**: `doccheck` enforces README/CHANGELOG agreement, so every version token in the README needs a changelog entry. Pre-releases exist only for majors after 1.0. The AdminCP update check must consider pre-releases, because every release before 1.0 is one.
