#!/bin/sh
# Deterministic test environment (issue #9).
#
# Builds a fresh, canonical database and serves it on an isolated port so the
# suites run against known ids instead of whatever the dev board happens to
# point at.
#
#   database : $RETROBB_TEST_DB   (default retrobb_test — RECREATED each run)
#   port     : $RETROBB_TEST_PORT (default 8081)
#   container: $RETROBB_TEST_NAME (default retrobb-test; hostcheck reads it too)
#   namespace: $RETROBB_TEST_NS   (0-99; derives all of the above and the
#              install/bin ports, e.g. NS=43 -> retrobb_43, :8143,
#              retrobb-test-43, install :8243, bin :8343)
#   fixture  : bin/migrate.php --seed  -> admin/PixelMod/dialup_dan/Guest_2003,
#              categories/forums/topics at fixed ids 1..N
#   config   : storage/test-config.<container>.php, mounted by that board only
#   env      : storage/test.env.<container>, the record of that board. A board
#              started by hand is also storage/test.env; a gate's is not, so a
#              gate never takes over the name of the board you are looking at.
#   --down   : remove the board storage/test.env names, or the one
#              RETROBB_TEST_NS / RETROBB_TEST_NAME picks: container, databases,
#              config and env files
#
# Never touches retrobb_live (user data), retrobb (scratch) or the dev board
# on :8080. Idempotent: re-running drops and rebuilds retrobb_test.
set -e
ROOT="$(pwd)"
# The namespace comes from RETROBB_TEST_NS (or `sh scripts/gate.sh <ns|auto>`),
# never a positional argument. Silently dropping one built the default board
# on :8081 when the caller meant a namespace.
case "${1:-}" in
    ''|--down) ;;
    *)
        echo "testenv: unknown argument '$1'" >&2
        echo "usage: [RETROBB_TEST_NS=<0-99>] sh scripts/testenv.sh [--down]" >&2
        echo "       (to run suites in a namespace: sh scripts/gate.sh <ns 0-99|auto> [suite…])" >&2
        exit 2
        ;;
esac
# One namespace derives an isolated board worth of names, so parallel
# worktrees cannot collide and an agent cannot mix one run's DB with another's
# port. NS is 0-99; explicit RETROBB_TEST_* variables still win.
NS="${RETROBB_TEST_NS:-}"
PICKED="${NS}${RETROBB_TEST_NAME:-}"
if [ -n "$NS" ]; then
    case "$NS" in
        *[!0-9]*) echo "testenv: RETROBB_TEST_NS must be an integer 0-99 (got '$NS')" >&2; exit 2 ;;
    esac
    if [ "$NS" -gt 99 ]; then
        echo "testenv: RETROBB_TEST_NS must be 0-99 (got '$NS')" >&2; exit 2
    fi
fi
PORT="${RETROBB_TEST_PORT:-${NS:+$((8100 + NS))}}"
PORT="${PORT:-8081}"
DB="${RETROBB_TEST_DB:-${NS:+retrobb_$NS}}"
DB="${DB:-retrobb_test}"
NAME="${RETROBB_TEST_NAME:-${NS:+retrobb-test-$NS}}"
NAME="${NAME:-retrobb-test}"
export RETROBB_INSTALL_DB="${RETROBB_INSTALL_DB:-${NS:+retrobb_install_$NS}}"
export RETROBB_INSTALL_DB="${RETROBB_INSTALL_DB:-retrobb_install_check}"
export RETROBB_INSTALL_NAME="${RETROBB_INSTALL_NAME:-${NS:+retrobb-install-$NS}}"
export RETROBB_INSTALL_NAME="${RETROBB_INSTALL_NAME:-retrobb-install-check}"
export RETROBB_INSTALL_PORT="${RETROBB_INSTALL_PORT:-${NS:+$((8200 + NS))}}"
export RETROBB_INSTALL_PORT="${RETROBB_INSTALL_PORT:-8098}"
export RETROBB_BIN_NAME="${RETROBB_BIN_NAME:-${NS:+retrobb-bin-$NS}}"
export RETROBB_BIN_NAME="${RETROBB_BIN_NAME:-retrobb-bincheck}"
export RETROBB_BIN_PORT="${RETROBB_BIN_PORT:-${NS:+$((8300 + NS))}}"
export RETROBB_BIN_PORT="${RETROBB_BIN_PORT:-8099}"
export RETROBB_TEST_BASE="${RETROBB_TEST_BASE:-http://localhost:$PORT}"
export RETROBB_TEST_DB="$DB"
export RETROBB_TEST_PORT="$PORT"
export RETROBB_TEST_NAME="$NAME"
CFG="${ROOT}/storage/test-config.${NAME}.php"
CURRENT="${ROOT}/storage/test.env"
RECORD="${CURRENT}.${NAME}"

# Run from the repo root. (Do NOT require config.php — it is gitignored, so a
# fresh CI checkout has none; the test board gets its own generated config.)
if [ ! -f "${ROOT}/bin/migrate.php" ]; then
    echo "testenv: run this from the repo root (no bin/migrate.php here)" >&2
    exit 2
fi

if [ "${1:-}" = "--down" ]; then
    # Tear down a board this worktree started. Names come from the record of
    # what was started, so nothing is re-typed by hand — and the guard below
    # keeps a stray retrobb_live out. A picked board must have its own record:
    # falling back to storage/test.env could remove a different one.
    if [ -n "$NS" ] && [ "$NAME" != "retrobb-test-$NS" ]; then
        # e.g. a shell that sourced another board's env: do not guess.
        echo "testenv: RETROBB_TEST_NS=$NS and RETROBB_TEST_NAME=$NAME name different boards; unset one" >&2
        exit 2
    fi
    if [ -n "${PICKED}" ]; then FROM="${RECORD}"; else FROM="${CURRENT}"; fi
    if [ ! -f "${FROM}" ]; then
        echo "testenv: no ${FROM#"${ROOT}"/}; nothing to tear down" >&2
        exit 2
    fi
    . "${FROM}"
    case "${RETROBB_TEST_NAME}" in
        retrobb|/retrobb)
            echo "testenv: refusing to remove '${RETROBB_TEST_NAME}' (the live board)" >&2
            exit 2
            ;;
    esac
    case "${RETROBB_TEST_DB:-}" in
        retrobb_test|retrobb_[0-9]*) ;;
        *)
            echo "testenv: refusing to drop '${RETROBB_TEST_DB:-}' (not a test database)" >&2
            exit 2
            ;;
    esac
    case "${RETROBB_INSTALL_DB:-}" in
        ''|retrobb_install_*) ;;
        *)
            echo "testenv: refusing to drop '${RETROBB_INSTALL_DB}' (not a test database)" >&2
            exit 2
            ;;
    esac
    if docker inspect "${RETROBB_TEST_NAME}" >/dev/null 2>&1; then
        owner=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app"}}{{.Source}}{{end}}{{end}}' "${RETROBB_TEST_NAME}" 2>/dev/null || true)
        if [ "${owner}" != "${ROOT}" ] && [ "${RETROBB_TEST_FORCE:-}" != "1" ]; then
            echo "testenv: ${RETROBB_TEST_NAME} belongs to ${owner:-another worktree}; not removing it" >&2
            exit 2
        fi
        docker rm -f "${RETROBB_TEST_NAME}" >/dev/null
    fi
    sql="DROP DATABASE IF EXISTS \`${RETROBB_TEST_DB}\`;"
    if [ -n "${RETROBB_INSTALL_DB:-}" ]; then
        sql="${sql} DROP DATABASE IF EXISTS \`${RETROBB_INSTALL_DB}\`;"
    fi
    if ! docker exec retrobb-mysql mysql -uroot -proot -e "${sql}" 2>/dev/null; then
        echo "testenv: database cleanup failed; kept ${FROM#"${ROOT}"/} for retry" >&2
        exit 1
    fi
    rm -f "${CURRENT}.${RETROBB_TEST_NAME}" "${ROOT}/storage/test-config.${RETROBB_TEST_NAME}.php"
    if grep -qx "export RETROBB_TEST_NAME=${RETROBB_TEST_NAME}" "${CURRENT}" 2>/dev/null; then
        rm -f "${CURRENT}"
    fi
    echo "testenv: tore down ${RETROBB_TEST_NAME} and ${RETROBB_TEST_DB}"
    exit 0
fi

mkdir -p "${ROOT}/storage"
cat > "$CFG" <<PHP
<?php
declare(strict_types=1);
// Generated by scripts/testenv.sh — test board config. Not for real boards.
return [
    'mysql_host' => 'retrobb-mysql',
    'mysql_port' => 3306,
    'mysql_db' => '$DB',
    'mysql_user' => 'retrobb',
    'mysql_pass' => 'retrobb',
    // Test-only MFA key: enrolment refuses without one (spec #49). Fixed so
    // every run of the suite can encrypt/decrypt; never use this on a board.
    'app_key' => '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
    // Test-only: lets plugincheck's local fixture catalog server (a private
    // address, plain http) be used. Real boards leave this unset (https only).
    'catalog_allow_http_private' => true,
    // Test-only: cheap bcrypt cost 4 instead of Argon2id (~150ms per hash) so
    // logins and account creation do not dominate the suite runtime.
    'password_hash_test_fast' => true,
];
PHP

# The board and the suites must read the same values; hand-copying five env
# vars is how one run wrote to retrobb_t0 while serving retrobb_test.
# export, not bare assignment: a caller doing `. storage/test.env` must get the
# values in its child processes, or the suites fall back to the default board.
# The namespace goes in too: upgradetest derives its own db/port/container from
# RETROBB_TEST_NS, and without it every parallel gate used 57 and collided.
# Only when one was given — an empty value breaks its int(NS).
NS_LINE=""
if [ -n "$NS" ]; then NS_LINE="export RETROBB_TEST_NS=${NS}"; fi
cat > "${RECORD}" <<ENV
export RETROBB_TEST_BASE=${RETROBB_TEST_BASE}
export RETROBB_TEST_DB=${RETROBB_TEST_DB}
export RETROBB_TEST_PORT=${RETROBB_TEST_PORT}
export RETROBB_TEST_NAME=${RETROBB_TEST_NAME}
export RETROBB_TEST_CONFIG=${CFG}
export RETROBB_INSTALL_DB=${RETROBB_INSTALL_DB}
export RETROBB_INSTALL_NAME=${RETROBB_INSTALL_NAME}
export RETROBB_INSTALL_PORT=${RETROBB_INSTALL_PORT}
export RETROBB_BIN_NAME=${RETROBB_BIN_NAME}
export RETROBB_BIN_PORT=${RETROBB_BIN_PORT}
${NS_LINE}
ENV
[ "${RETROBB_TEST_GATE:-}" = "1" ] || cp "${RECORD}" "${CURRENT}"

# MySQL must be up (starts the container if needed).
sh scripts/mysql-up.sh >/dev/null 2>&1 || true
if ! docker exec retrobb-mysql mysqladmin ping -h127.0.0.1 -uroot -proot --silent 2>/dev/null; then
    echo "testenv: mysql is not reachable (run scripts/mysql-up.sh)" >&2
    exit 2
fi

# A second worktree picking the same namespace would otherwise drop this
# board's database and kill its container. Refuse unless the board is ours.
if docker inspect "${NAME}" >/dev/null 2>&1; then
    owner=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/app"}}{{.Source}}{{end}}{{end}}' "${NAME}" 2>/dev/null || true)
    if [ "${RETROBB_TEST_FORCE:-}" != "1" ] && [ "${owner}" != "${ROOT}" ]; then
        echo "testenv: ${NAME} belongs to ${owner:-another worktree}; pick another RETROBB_TEST_NS or set RETROBB_TEST_FORCE=1" >&2
        exit 2
    fi
fi

echo "testenv: rebuilding database ${DB}…"
docker exec retrobb-mysql mysql -uroot -proot -e \
  "DROP DATABASE IF EXISTS \`${DB}\`; CREATE DATABASE \`${DB}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci; GRANT ALL ON \`${DB}\`.* TO 'retrobb'@'%'; FLUSH PRIVILEGES;" 2>/dev/null

echo "testenv: migrate + seed…"
docker run --rm -v "${ROOT}:/app" -v "${CFG}:/app/config.php" -w /app --network retrobb-net \
  retrobb-php php bin/migrate.php --seed | tail -2

echo "testenv: starting board on :${PORT}…"
docker rm -f "${NAME}" >/dev/null 2>&1 || true
if command -v ss >/dev/null 2>&1 && ss -ltn 2>/dev/null | grep -q "[:.]${PORT} "; then
    echo "testenv: port ${PORT} is already in use; use RETROBB_TEST_NS=<0-99> or another RETROBB_TEST_PORT" >&2
    exit 2
fi
docker run -d --rm --name "${NAME}" -p "${PORT}:8000" \
  -v "${ROOT}:/app" -v "${CFG}:/app/config.php" -w /app --network retrobb-net \
  retrobb-php php -d opcache.enable=0 -S 0.0.0.0:8000 -t public public/router.php >/dev/null

for i in $(seq 1 20); do
    if curl -sf -o /dev/null "http://localhost:${PORT}/login"; then break; fi
    sleep 0.5
done

echo
echo "testenv ready"
echo "  board : http://localhost:${PORT}"
echo "  db    : ${DB}"
echo "  run   : sh scripts/gate.sh <ns> [suite…]   (or: . storage/test.env && python3 scripts/runtests.py)"
