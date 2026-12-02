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
NS="${1:?usage: sh scripts/gate.sh <ns 0-99> [suite ...]}"
shift
ROOT="$(pwd)"

if [ ! -f "${ROOT}/bin/migrate.php" ]; then
    echo "gate: run this from the repo root" >&2
    exit 2
fi

RETROBB_TEST_NS="$NS" sh scripts/testenv.sh
set -a
. "${ROOT}/storage/test.env"
set +a

# The board is disposable. Stop the container this shell started when the run
# ends unless the caller wants it kept for interactive reruns:
# RETROBB_TEST_KEEP=1. Deliberately not `testenv.sh --down`:
# storage/test.env can be rewritten by a concurrent gate in the same checkout,
# and the teardown must never drop another run's database.
if [ "${RETROBB_TEST_KEEP:-}" != "1" ]; then
    trap 'docker rm -f "${RETROBB_TEST_NAME}" >/dev/null 2>&1 || true' EXIT
fi

python3 scripts/runtests.py "$@"
