#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
threadList="1 2 4"
suite=medium
output=results/raw
runs=10
warmup=2
seed=42
schedule=static
algos="v0 v1 v1b v2 v3 ref-colpack-lf ref-colpack-sdl ref-colpack-r ref-colpack-ff ref-colpack-omp ref-colpack-omp-lf"
orders="ldf sdl r ff"
tag=""
match="*"
while (($#)); do
    [[ $# -ge 2 ]] || { echo "Missing option value" >&2; exit 2; }
    case "$1" in
        --threads) threadList=$2 ;;
        --graphs) suite=$2 ;;
        --output) output=$2 ;;
        --runs) runs=$2 ;;
        --warmup) warmup=$2 ;;
        --seed) seed=$2 ;;
        --schedule) schedule=$2 ;;
        --algos) algos=$2 ;;
        --orders) orders=$2 ;;
        --tag) tag=_$2 ;;
        --match) match=$2 ;;
        *) echo "Unknown option $1" >&2; exit 2 ;;
    esac
    shift 2
done
[[ "$suite" =~ ^(small|medium|large|all|real|deep)$ ]] || { echo "Unknown graph suite" >&2; exit 2; }
[[ "$threadList" =~ ^[1-9][0-9]*([[:space:]]+[1-9][0-9]*)*$ ]] || { echo "Invalid thread list" >&2; exit 2; }
read -ra threadCounts <<< "$threadList"
read -ra selectedAlgos <<< "$algos"
read -ra selectedOrders <<< "$orders"
for algo in "${selectedAlgos[@]}"; do
    [[ "$algo" =~ ^(v0|v1|v1b|v2|v3|ref-colpack-lf|ref-colpack-sdl|ref-colpack-r|ref-colpack-ff|ref-colpack-omp|ref-colpack-omp-lf)$ ]] || exit 2
done
for order in "${selectedOrders[@]}"; do
    [[ "$order" =~ ^(ldf|sdl|r|ff)$ ]] || exit 2
done
[[ "$tag" =~ ^[a-zA-Z0-9_-]*$ ]] || exit 2
source scripts/affinity.sh
mkdir -p "$output"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
make -s -C src all
if [[ "$suite" == deep ]]; then
    scripts/gen_graphs.sh deep
elif [[ "$suite" != real ]]; then
    scripts/gen_graphs.sh "$suite"
fi
machine="$output/../machine_info.txt"
{
    date -u +%FT%TZ
    uname -a
    cat /etc/os-release
    g++ --version | head -1
    echo "Project flags: -std=c++17 -Wall -Wextra -Wpedantic -fopenmp ${CXXFLAGS:--O3}"
    echo "ColPack flags: -std=c++11 -O3 -DNDEBUG -fopenmp"
    echo "Available logical CPUs: $GCOLOR_AVAILABLE"
    echo "Available physical cores: $GCOLOR_CORES"
    awk '/^Cpus_allowed_list/{print}' /proc/self/status
    head -3 /proc/meminfo
    lscpu || awk '/^(model name|siblings|cpu cores)/ && !seen[$0]++' /proc/cpuinfo
    echo "OMP_PROC_BIND=$OMP_PROC_BIND"
    echo "OMP_PLACES=$OMP_PLACES"
    echo "OMP_DYNAMIC=$OMP_DYNAMIC"
    echo "ColPack commit:"
    if [[ -x src/colpack_driver && -f results/colpack_commit.txt && "${GCOLOR_SKIP_COLPACK:-0}" != 1 ]]; then
        cat results/colpack_commit.txt
    else
        echo "unavailable"
    fi
} > "$machine" 2>&1

shopt -s nullglob
case "$suite" in
    all) graphs=(data/generated/*_small.edge data/generated/*_medium.edge data/generated/*_large.edge) ;;
    real)
        graphs=()
        while read -r checksum path; do
            if [[ -f "$path" ]] && printf '%s  %s\n' "$checksum" "$path" | sha256sum --status -c; then
                graphs+=("$path")
            fi
        done < data/real_sha256.txt
        if (("${#graphs[@]}" == 0)); then
            echo 'SKIP real datasets: no verified files.'
            exit 0
        fi ;;
    deep) graphs=(data/generated/path_deep.edge) ;;
    *) graphs=(data/generated/*_"$suite".edge) ;;
esac
(("${#graphs[@]}")) || { echo "No graphs found. Run scripts/download_graphs.sh for real inputs." >&2; exit 2; }
csv="$output/bench_${suite}${tag}.csv"
log="$output/bench_${suite}${tag}.log"
: > "$log"
rm -f "$csv"
if [[ ! -x src/colpack_driver || "${GCOLOR_SKIP_COLPACK:-0}" == 1 ]]; then
    echo "SKIP ColPack (run scripts/setup_colpack.sh)" | tee -a "$log"
fi

sample() {
    local graph=$1 order=$2 algo=$3 p=$4 selectedSchedule=$5
    if [[ "$algo" == ref-colpack-* && ( ! -x src/colpack_driver || "${GCOLOR_SKIP_COLPACK:-0}" == 1 ) ]]; then return; fi
    local label="${graph##*/} $order $algo P=$p $selectedSchedule"
    if (( p > GCOLOR_AVAILABLE )); then label="$label OVERSUBSCRIBED"; fi
    echo "$label" >> "$log"
    local name="${graph##*/}"
    name=${name%.*}
    local extra=()
    if [[ "$algo" == v1 || "$algo" == v3 || "$algo" == v2 ]]; then
        extra=(--profile-file "$output/profile_${name}_${order}_${algo}_${p}_${selectedSchedule//:/_}.csv")
    fi
    timeout "${GCOLOR_TIMEOUT:-300}" src/gcolor --graph "$graph" --order "$order" --algo "$algo" \
        --threads "$p" --schedule "$selectedSchedule" --seed "$seed" --runs "$runs" --warmup "$warmup" \
        --check --output-csv "$work/sample.csv" "${extra[@]}" >> "$log" 2>&1 || {
            echo "FAILED: $label (see $log)" >&2
            return 1
        }
    if [[ -s "$csv" ]]; then
        tail -n +2 "$work/sample.csv" >> "$csv"
    else
        cat "$work/sample.csv" > "$csv"
    fi
}

for graph in "${graphs[@]}"; do
    [[ "${graph##*/}" == $match ]] || continue
    echo "Benchmarking $graph" | tee -a "$log"
    for order in "${selectedOrders[@]}"; do
        for algo in "${selectedAlgos[@]}"; do
            case "$algo" in
                v0) sample "$graph" "$order" "$algo" 1 static ;;
                ref-colpack-lf|ref-colpack-sdl|ref-colpack-r|ref-colpack-ff)
                    suffix=$order
                    if [[ "$order" == ldf ]]; then suffix=lf; fi
                    if [[ "$algo" == "ref-colpack-$suffix" ]]; then
                        sample "$graph" "$order" "$algo" 1 static
                    fi ;;
                ref-colpack-omp|ref-colpack-omp-lf)
                    if [[ "$algo:$order" == ref-colpack-omp:ff || "$algo:$order" == ref-colpack-omp-lf:ldf ]]; then
                        for p in "${threadCounts[@]}"; do sample "$graph" "$order" "$algo" "$p" static; done
                    fi ;;
                v3)
                    for p in "${threadCounts[@]}"; do sample "$graph" "$order" "$algo" "$p" "$schedule"; done ;;
                *)
                    for p in "${threadCounts[@]}"; do sample "$graph" "$order" "$algo" "$p" static; done ;;
            esac
        done
    done
done
[[ -s "$csv" ]] || { echo "No benchmark rows generated" >&2; exit 2; }
echo "Saved $csv"
