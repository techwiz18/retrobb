#!/bin/sh
# Build an isolated test board and run suites against those same values.
#
#   sh scripts/gate.sh <ns 0-99|auto> [suite ...]
#
# The namespace derives the DB, board port and the install/bin ports
# (see scripts/testenv.sh), so parallel worktrees cannot collide. The values
# are written to storage/test.env and sourced here — never re-typed by hand,
# which is how a run once served retrobb_test while writing to retrobb_t0.
set -e
NS="${1:?usage: sh scripts/gate.sh <ns 0-99|auto> [suite ...]}"
shift
ROOT="$(pwd)"

if [ ! -f "${ROOT}/bin/migrate.php" ]; then
    echo "gate: run this from the repo root" >&2
    exit 2
fi

# auto: reserve the lowest free namespace across worktrees on this host.
if [ "$NS" = auto ]; then
    if ! command -v flock >/dev/null 2>&1; then
        echo "gate: auto namespaces require flock; install it or pass a namespace explicitly" >&2
        exit 2
    fi
    lock_dir=/tmp/retrobb-gate-locks
    (umask 077; mkdir -p "$lock_dir")
    for n in $(seq 0 99); do
        # Keep the lock file in place so all runs lock the same inode.
        exec 9>>"$lock_dir/$n.lock"
        if flock -n -E 2 9; then
            :
        else
            lock_status=$?
            exec 9>&-
            [ "$lock_status" -eq 2 ] && continue
            exit "$lock_status"
        fi
        # Refresh under the lock: the previous holder may have kept its board.
        used="$(docker ps -a --format '{{.Names}}')"
        if printf '%s\n' "$used" | grep -Fxq "retrobb-test-$n"; then
            exec 9>&-
            continue
        fi
        busy=""
        if command -v ss >/dev/null 2>&1; then
            for p in $((8100 + n)) $((8200 + n)) $((8300 + n)); do
                if ss -ltn 2>/dev/null | grep -q "[:.]${p} "; then busy=1; break; fi
            done
        fi
        if [ -n "$busy" ]; then
            exec 9>&-
            continue
        fi
        # The shell keeps fd 9 open through setup, suites and the EXIT trap.
        NS="$n"
        break
    done
    if [ "$NS" = auto ]; then
        echo "gate: no free namespace in 0-99 (stop a stale retrobb-test-* container or pass one explicitly)" >&2
        exit 2
    fi
    echo "gate: auto namespace ${NS}"
fi

RETROBB_TEST_NS="$NS" sh scripts/testenv.sh
set -a
. "${ROOT}/storage/test.env"
set +a

# The board is disposable. Stop the container this shell started when the run
# ends unless the caller wants it kept for interactive reruns:
# RETROBB_TEST_KEEP=1. Deliberately not `testenv.sh --down`:
# storage/test.env can be rewritten by a concurrent gate in the same checkout,
# and the teardown must never drop another run's database. So the databases
# dropped are the ones this run's namespace derives, never a name read from the
# environment; an explicit RETROBB_TEST_DB is left alone.
cleanup() {
    docker rm -f "${RETROBB_TEST_NAME}" >/dev/null 2>&1 || true
    docker exec retrobb-mysql mysql -uroot -proot -e \
        "DROP DATABASE IF EXISTS \`retrobb_${NS}\`; DROP DATABASE IF EXISTS \`retrobb_install_${NS}\`;" \
        >/dev/null 2>&1 || echo "gate: could not drop retrobb_${NS}" >&2
}
if [ "${RETROBB_TEST_KEEP:-}" != "1" ]; then
    trap cleanup EXIT
fi

python3 scripts/runtests.py "$@"
