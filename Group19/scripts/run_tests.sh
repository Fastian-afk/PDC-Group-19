#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/affinity.sh
scripts/gen_graphs.sh small
if [[ -n "${TEST_THREADS:-}" ]]; then
    threads=$TEST_THREADS
else
    threads=1
    for p in 2 4 8 16; do
        if (( p <= GCOLOR_AVAILABLE )); then threads+=" $p"; fi
    done
fi
echo "Test teams: $threads"
python3 scripts/test.py --threads "$threads" "$@"
