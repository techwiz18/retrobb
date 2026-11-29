#!/bin/sh
# Read-only public checks for the live board. Catches the self-301 that appears
# when the Worker and origin proxy trust disagree.
#
#   sh scripts/livecheck.sh [base-url]
#
# Defaults to the live hub path; expects the forum-shop plugin on that board.
set -eu
BASE="${1:-${RETROBB_LIVE_BASE:-https://techwiz.dad/forum}}"
BASE="${BASE%/}"

fail=0
for path in / /login /shop /sitemap.xml; do
    url="${BASE}${path}"
    if ! response=$(curl -sS -o /dev/null -D - --max-time 15 "$url" 2>&1); then
        echo "FAIL ${path} request failed"
        fail=1
        continue
    fi
    code=$(printf '%s\n' "$response" | awk 'NR==1 {print $2}')
    loc=$(printf '%s\n' "$response" | sed -n 's/^[Ll]ocation:[[:space:]]*//p' | tr -d '\r' | head -n 1)
    if [ "$code" != "200" ]; then
        echo "FAIL ${path} HTTP ${code}${loc:+ -> ${loc}}"
        fail=1
    elif [ "$loc" = "$url" ]; then
        echo "FAIL ${path} redirects to itself"
        fail=1
    else
        echo "ok   ${path} ${code}"
    fi
done

exit "$fail"
