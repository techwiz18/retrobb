#!/bin/sh
# helper: lint all php via docker (mount needs absolute path, so build it at runtime)
ROOT="$(pwd)"
# Every PHP file git knows or would add, so a new directory cannot be missed.
# Prints failures only.
php_files="$(git ls-files -co --exclude-standard -- '*.php')" || exit 1
[ -n "$php_files" ] || { echo "lint: no PHP files found (run from the repo root)" >&2; exit 1; }
printf '%s\n' "$php_files" | docker run --rm -i -v "${ROOT}:/app" -w /app php:8.3-cli sh -c '
    n=0; rc=0
    while IFS= read -r f; do
        [ -f "$f" ] || continue   # deleted but not yet staged
        n=$((n + 1))
        out="$(php -l "$f" 2>&1 </dev/null)" || { echo "$out"; rc=1; }
    done
    echo "lint: $n PHP files checked"
    exit $rc' || exit 1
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
