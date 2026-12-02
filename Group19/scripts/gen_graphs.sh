#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
size=${1:-all}
case "$size" in
    small|medium|large|all|deep) ;;
    *) echo "Expected small, medium, large, deep or all" >&2; exit 2 ;;
esac
make -s -C src gen_graphs
mkdir -p data/generated
staging=$(mktemp -d data/generated/.generate.XXXXXX)
trap 'rm -rf "$staging"' EXIT
generate() {
    local family=$1 n=$2 filename=$3
    src/gen_graphs "$family" "$n" 19 "$staging/$filename"
    mv -f "$staging/$filename" "data/generated/$filename"
}
for tier in small medium large; do
    [[ "$size" == all || "$size" == "$tier" ]] || continue
    case "$tier" in
        small) n=4096 ;;
        medium) n=100000 ;;
        large) n=400000 ;;
    esac
    for family in grid er pa community; do
        generate "$family" "$n" "${family}_${tier}.edge"
    done
done
generate path 4096 path_deep.edge
