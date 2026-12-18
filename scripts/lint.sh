#!/bin/sh
# helper: lint all php via docker (mount needs absolute path, so build it at runtime)
ROOT="$(pwd)"
docker run --rm -v "${ROOT}:/app" -w /app php:8.3-cli sh -c 'for f in $(find core models controllers bin public -name "*.php"); do php -l "$f" || exit 1; done' || exit 1
# The client bundle has no other syntax check; a typo here breaks the composer silently.
if command -v node >/dev/null 2>&1; then
    node --check public/assets/forum.js || exit 1
fi
# The Python suites are code too. Use the host's ruff, else a throwaway
# container (like the PHP lint above), so the F rules run before CI does.
if command -v ruff >/dev/null 2>&1; then
    ruff check --select F scripts || exit 1
else
    docker run --rm -v "${ROOT}:/app" -w /app python:3-slim sh -c \
        'pip install -q ruff >/dev/null 2>&1 || exit 99; ruff check --no-cache --select F scripts'
    rc=$?
    [ "$rc" = 99 ] && echo "lint: could not install ruff (offline?) - Python F rules NOT checked (CI will)" >&2
    [ "$rc" = 0 ] || [ "$rc" = 99 ] || exit 1
fi
# Static repo rules (colour tokens, suite registration, require_once) need no board: fail here in
# seconds rather than four minutes into the gate. The gate runs it too.
out="$(python3 scripts/hygienecheck.py 2>&1)" || { echo "$out" | grep -v '^PASS'; exit 1; }
