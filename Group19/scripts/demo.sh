#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/affinity.sh
p=$((GCOLOR_AVAILABLE < 4 ? GCOLOR_AVAILABLE : 4))
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
make -C src -j "${JOBS:-4}" all
printf '3\n2\n1\n0\n' > "$tmp/priority"
printf '\nP4 with explicit priority 0, 1, 2, 3 (highest first)\n'
for algo in v0 v1 v1b v2 v3; do
    src/gcolor --graph data/small/p4.edge --algo "$algo" --order ff --threads "$p" \
        --priority-file "$tmp/priority" --check --colors-file "$tmp/colors"
    paste -sd' ' "$tmp/colors"
done
printf '\nCore + hub graph under the instructor-required orderings\n'
for order in ldf sdl r; do
    src/gcolor --graph data/small/core_hub.edge --algo v3 --order "$order" --threads "$p" --check
done
TEST_THREADS="1 $p" scripts/run_tests.sh --quick
printf '\nExternal serial LF-D1 and OpenMP GMMP-NT\n'
if [[ -x src/colpack_driver ]]; then
    for method in lf sdl r ff omp omp-lf; do
        src/gcolor --graph data/small/k33.edge --algo "ref-colpack-$method" --threads "$p" --check
    done
else
    echo 'SKIP ColPack: run scripts/setup_colpack.sh before the demo.'
fi
printf '\nPerformance evidence: results/tables/summary.md and results/plots/\n'
