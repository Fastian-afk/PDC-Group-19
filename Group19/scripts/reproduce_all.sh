#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/affinity.sh
target=${1:-results/local}
profile=${2:-full}
[[ "$profile" == full || "$profile" == quick ]] || { echo 'Usage: scripts/reproduce_all.sh [RESULTS_DIR] [full|quick]' >&2; exit 2; }
target=$(realpath -m "$target")
mkdir -p "$(dirname "$target")"
stage=$(mktemp -d "$target.run.XXXXXX")
mkdir -p "$stage/raw"
trap 'if [[ -d "$stage" ]]; then echo "Partial run retained at $stage" >&2; fi' EXIT
make -j "${JOBS:-4}" all 2>&1 | tee "$stage/raw/build.log"
if scripts/setup_colpack.sh >"$stage/raw/colpack-setup.log" 2>&1; then
    cp results/colpack_commit.txt "$stage/colpack_commit.txt"
else
    export GCOLOR_SKIP_COLPACK=1
    printf 'unavailable\n' > "$stage/colpack_commit.txt"
    echo "ColPack unavailable. Running the project kernels. See $stage/raw/colpack-setup.log."
fi
make test | tee "$stage/raw/tests.log"
make -j "${JOBS:-4}" sanitize 2>&1 | tee "$stage/raw/sanitizers.log"
if [[ "$profile" == full ]]; then
    if ! scripts/download_graphs.sh >"$stage/raw/datasets.log" 2>&1; then
        echo "Some SNAP inputs are unavailable. Continuing with synthetic and verified cached inputs."
    fi
fi
scripts/reference_run.sh "$stage/raw" "$profile" | tee "$stage/raw/benchmark.log"
printf 'Evidence origin: %s\n' "${PDC_RUN_LABEL:-Benchmark run on this host}" >> "$stage/run_info.txt"
python3 scripts/build_documents.py --results-dir "$stage" --output "$stage"
if [[ -e "$target" ]]; then
    previous=$(mktemp -d "$target.previous.XXXXXX")
    mv "$target" "$previous/run"
    echo "Previous results retained at $previous/run"
fi
mv "$stage" "$target"
cp "$target/report.pdf" "$target/presentation.pdf" .
echo "Recorded raw samples, tables, plots and PDFs in $target"
