#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:-results/raw}
profile=${2:-full}
source scripts/affinity.sh
requested=${PDC_THREADS:-"1 2 4 8 16"}
[[ "$requested" =~ ^[1-9][0-9]*([[:space:]]+[1-9][0-9]*)*$ ]] || { echo 'PDC_THREADS must be positive integers.' >&2; exit 2; }
read -ra wanted <<< "$requested"
if [[ -z "${PDC_THREADS:-}" && "$GCOLOR_CORES" =~ ^[1-9][0-9]*$ ]] && (( GCOLOR_CORES <= 16 )); then
    wanted+=("$GCOLOR_CORES")
fi
mkdir -p "$out"
printf 'threads,status\n' > "$out/../thread_plan.csv"
all=()
for p in $(printf '%s\n' "${wanted[@]}" | sort -nu); do
    if (( p > GCOLOR_AVAILABLE )); then
        printf '%s,SKIPPED_OVERSUBSCRIBED\n' "$p" >> "$out/../thread_plan.csv"
        echo "Skip P=$p (OVERSUBSCRIBED, $GCOLOR_AVAILABLE available)."
    else
        all+=("$p")
        status=AVAILABLE
        if [[ "$GCOLOR_CORES" != unknown ]] && (( p > GCOLOR_CORES )); then status=ABOVE_PHYSICAL_CORES; fi
        printf '%s,%s\n' "$p" "$status" >> "$out/../thread_plan.csv"
    fi
done
(("${#all[@]}")) || { echo 'No requested thread count fits this machine.' >&2; exit 2; }
primary=${all[0]}
for p in "${all[@]}"; do
    if (( p <= 4 )); then primary=$p; fi
done
printf 'Primary threads: %s\n' "$primary" > "$out/../run_info.txt"
echo "Benchmark teams: ${all[*]} (primary P=$primary)"
external="ref-colpack-lf ref-colpack-sdl ref-colpack-r ref-colpack-ff ref-colpack-omp ref-colpack-omp-lf"
scripts/run_bench.sh --output "$out" --threads "${all[*]}" --graphs small
[[ "$profile" == full ]] || exit 0
scripts/run_bench.sh --output "$out" --threads "$primary" --graphs medium
extra=()
for p in "${all[@]}"; do
    if (( p != primary )); then extra+=("$p"); fi
done
if (("${#extra[@]}")); then
    scripts/run_bench.sh --output "$out" --threads "${extra[*]}" --graphs medium \
        --algos 'v3 ref-colpack-omp ref-colpack-omp-lf' --tag scaling
fi
scripts/run_bench.sh --output "$out" --threads "$primary" --graphs large --algos "v0 v3 $external"
scripts/run_bench.sh --output "$out" --threads "$primary" --graphs deep --orders ff --algos 'v0 v1 v1b v2 v3'
if compgen -G 'data/real/*.snap' >/dev/null; then
    scripts/run_bench.sh --output "$out" --threads "$primary" --graphs real --algos "v0 v3 $external"
else
    echo 'SKIP real datasets (verified downloads unavailable).'
fi
for schedule in dynamic:8 guided degree; do
    scripts/run_bench.sh --output "$out" --threads "$primary" --graphs medium --match pa_medium.edge \
        --orders ldf --algos v3 --schedule "$schedule" --tag "${schedule//:/_}"
done
