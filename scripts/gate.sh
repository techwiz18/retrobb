#!/bin/sh
# Build an isolated test board and run suites against those same values.
#
#   sh scripts/gate.sh <ns 0-99> [suite ...]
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

# auto: pick the lowest namespace no live/stale test board holds. testenv
# already refuses a foreign container, but guessing a free ns by hand is the
# step that used to collide.
if [ "$NS" = auto ]; then
    used="$(docker ps -a --format '{{.Names}}' | sed -n 's/^retrobb-test-\([0-9][0-9]*\)$/\1/p')"
    for n in $(seq 0 99); do
        case " ${used} " in *" ${n} "*) continue ;; esac
        busy=""
        if command -v ss >/dev/null 2>&1; then
            for p in $((8100 + n)) $((8200 + n)) $((8300 + n)); do
                if ss -ltn 2>/dev/null | grep -q "[:.]${p} "; then busy=1; break; fi
            done
        fi
        [ -n "$busy" ] && continue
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

# The board is disposable. Stop it when the run ends unless the caller wants
# it kept for interactive reruns: RETROBB_TEST_KEEP=1.
if [ "${RETROBB_TEST_KEEP:-}" != "1" ]; then
    trap 'docker rm -f "${RETROBB_TEST_NAME}" >/dev/null 2>&1 || true' EXIT
fi

python3 scripts/runtests.py "$@"
