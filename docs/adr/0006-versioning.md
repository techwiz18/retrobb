# Versioning and compatibility

Status: accepted

RetroBB versions are `0.MINOR.0-beta.N` until 1.0: a MINOR is a feature set, the beta counter is fixes within that same set, and the counter resets when the MINOR bumps — a shipped MINOR is never reused for a new feature set. 1.0 is reached through `1.0.0-rc.1`, then `1.0.0`. After 1.0 the scheme is plain `MAJOR.MINOR.PATCH`: MINOR adds features and additive migrations, PATCH is fixes only, and only a MAJOR may break plugin hooks, the database schema, or require manual upgrade steps. `RETROBB_VERSION` is the single source of truth; the git tag is `v<version>` and the package is `retrobb-v<version>.zip`.

Within a major, upgrades are drop-in: upload the release and run the database updates from the AdminCP. There is no downgrade path, and skipping a major requires that major's upgrade runbook.

## Minimum PHP version

A MINOR may raise the minimum PHP version. This is the one case where an upgrade inside a major can need a manual step on the host. It is allowed only when all of these hold:

- Every version being dropped is past PHP's own end of life (security support has ended).
- The raise was announced in the changelog of an earlier release.
- The release that raises it refuses an unsupported version with a clear message instead of a parse error (#355). Its files are the ones running after an upload, so the files that run before the check must keep parsing on versions below the floor.

A PATCH never raises it. Reaching end of life permits a raise; it does not require one.

Requiring a MAJOR for every raise was rejected: it would tie dropping an unpatched PHP to a breaking release, and phpBB, for one, has raised its floor inside a release line. Allowing it in a PATCH was rejected because operators apply patches without expecting to change their host.

## Support for the 1.0 line

1.0.x is maintained for 12 months from the day 1.1.0 ships:

- Months 1 to 6: security fixes, and fixes for serious bugs (data loss, lockouts, broken upgrades, crashes).
- Months 7 to 12: security fixes only.
- After 12 months: no further releases.

New features and cosmetic fixes go to the current line only. The 1.0 line exists so boards that cannot yet meet 1.1's PHP minimum are not left unpatched; longer support would mean patching for PHP versions that get no security fixes of their own. This window is a decision about 1.0, not a promise for later minors.

**Considered options**: date-based versioning (breaks the existing tag, package-name, doccheck, and update-check plumbing for no user benefit) and a suffix on every release (the update check and doccheck assume `x.y.z` plus an optional pre-release, and users cannot tell a beta from a stable build).

**Consequences**: `doccheck` enforces README/CHANGELOG agreement, so every version token in the README needs a changelog entry. Pre-releases exist only for majors after 1.0. The AdminCP update check must consider pre-releases, because every release before 1.0 is one.
