#!/bin/sh
# helper: lint all php via docker (mount needs absolute path, so build it at runtime)
ROOT="$(pwd)"
docker run --rm -v "${ROOT}:/app" -w /app php:8.3-cli sh -c 'for f in $(find core models controllers bin public -name "*.php"); do php -l "$f" || exit 1; done' || exit 1
# The client bundle has no other syntax check; a typo here breaks the composer silently.
if command -v node >/dev/null 2>&1; then
    node --check public/assets/forum.js || exit 1
fi
# The Python suites are code too; CI installs ruff before this runs.
if command -v ruff >/dev/null 2>&1; then
    ruff check --select F scripts
else
    echo "lint: ruff not installed - Python F rules NOT checked (CI will); python3 -m pip install ruff" >&2
fi
