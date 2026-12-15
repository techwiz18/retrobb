#!/bin/sh
# Build the lean end-user package: only what installs and runs the forum.
# Usage:
#   sh scripts/package-release.sh v0.3.0-beta.1            # from HEAD (tree must be clean)
#   sh scripts/package-release.sh v0.4-dev --worktree      # current worktree, dev builds
# Output: /tmp/retrobb-release/retrobb-<ver>.zip
set -e
VER="${1:?usage: package-release.sh <version> [--worktree]}"
ROOT="$(pwd)"
HEAD_SHA="$(git rev-parse HEAD)"
OUT="/tmp/retrobb-release/retrobb-${VER}.zip"
# Everything the forum needs to install and run — and nothing else.
# Dev-only files inside those dirs are excluded below (DEV_ONLY): the demo
# seeder, the built-in-server router and the pre-1.0 SQLite rescue importer.
# Keep this list in step with the pathspec/excludes in .cpanel.yml.
# (Dev tooling, agent notes, and docs stay out: docker/ scripts/ AGENTS.md
# README.md CHANGELOG.md docs/ .gitignore .gitattributes)
FILES="public core controllers models views migrations plugins bin config.example.php .htaccess index.php LICENSE"
rm -f "$OUT"
mkdir -p /tmp/retrobb-release /tmp/zipstage
rm -rf /tmp/zipstage/rel && mkdir -p /tmp/zipstage/rel/storage
if [ "$2" = "--worktree" ]; then
  # shellcheck disable=SC2086
  zip -qr "$OUT" $FILES -x '*/storage/*' 'plugins/hub-shell/*' 'plugins/hello-world/*' 'bin/seed.php' 'bin/import-sqlite.php' 'public/router.php'
else
  if [ -n "$(git status --porcelain)" ]; then
    echo "Worktree is dirty — commit first or use --worktree."; exit 1;
  fi
  # Shipping whatever HEAD happens to be is how a release once came from a
  # feature branch. Only origin/main (what CI gated) or a tag may be packaged.
  MAIN_SHA="$(git rev-parse --verify --quiet origin/main || true)"
  if ! git describe --exact-match --tags "$HEAD_SHA" >/dev/null 2>&1 \
     && [ "$HEAD_SHA" != "$MAIN_SHA" ]; then
    echo "Refusing to package ${HEAD_SHA}: not origin/main (${MAIN_SHA:-not fetched}) and not a tag. Merge first, or use --worktree for a dev build." >&2
    exit 1
  fi
  # shellcheck disable=SC2086
  git archive --format=tar "HEAD" $FILES ':!plugins/hub-shell' ':!plugins/hello-world' ':!bin/seed.php' ':!bin/import-sqlite.php' ':!public/router.php' | tar -x -C /tmp/zipstage/rel
  (cd /tmp/zipstage/rel && zip -qr "$OUT" .)
fi
# Sanity: front door present, no secrets.
rm -rf /tmp/zipstage/chk && mkdir -p /tmp/zipstage/chk
unzip -q -o "$OUT" -d /tmp/zipstage/chk
for f in public/install.php public/index.php index.php .htaccess config.example.php bin/migrate.php LICENSE; do
  [ -e "/tmp/zipstage/chk/$f" ] || { echo "MISSING $f"; exit 1; };
done
if [ -e /tmp/zipstage/chk/config.php ]; then echo "LEAK: config.php"; exit 1; fi
if [ -e /tmp/zipstage/chk/plugins/hub-shell/bootstrap.php ]; then echo "LEAK: site-specific hub-shell in release"; exit 1; fi
if [ -e /tmp/zipstage/chk/plugins/hello-world/bootstrap.php ]; then echo "LEAK: example hello-world in release"; exit 1; fi
for f in bin/seed.php bin/import-sqlite.php public/router.php; do
  if [ -e "/tmp/zipstage/chk/$f" ]; then echo "LEAK: dev-only $f in release"; exit 1; fi
done
echo "wrote $OUT from ${HEAD_SHA} ($(du -h "$OUT" | cut -f1))"
unzip -l "$OUT" | tail -n 2
