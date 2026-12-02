#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/affinity.sh
scripts/gen_graphs.sh small
scripts/gen_graphs.sh medium
export ASAN_OPTIONS="${ASAN_OPTIONS:-detect_leaks=1:halt_on_error=1}"
export UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1
scratch=$(mktemp -d)
probe="$scratch/probe.log"
trap 'rm -rf "$scratch"' EXIT
if ! src/gcolor-asan --graph data/small/p4.edge --check >"$probe" 2>&1; then
    cat "$probe"
    if ! rg -q 'LeakSanitizer has encountered a fatal error' "$probe"; then
        exit 1
    fi
    # The generic fatal-error hint is insufficient. Confirm process-tracing denial.
    if ! LSAN_OPTIONS="${LSAN_OPTIONS:+$LSAN_OPTIONS:}verbosity=1:log_threads=1" \
        src/gcolor-asan --graph data/small/p4.edge --check >"$probe" 2>&1; then
        if ! rg -qi 'Could not attach to thread .*\(errno (1|13)\)|ptrace.*(operation not permitted|permission denied)' "$probe"; then
            cat "$probe"
            exit 1
        fi
        rg -i 'Could not attach to thread|ptrace.*(operation not permitted|permission denied)' "$probe"
        export ASAN_OPTIONS="$ASAN_OPTIONS:detect_leaks=0"
        echo 'SKIP LeakSanitizer: process tracing denied. ASan and UBSan remain enabled.'
    fi
fi
echo "ASAN_OPTIONS=$ASAN_OPTIONS"
echo 'ASan + UBSan (1, 2, 4 threads, small and medium)'
python3 scripts/test.py --binary src/gcolor-asan --threads '1 2 4' --quick --medium
echo 'TSan synchronization bridge probe:'
if TSAN_OPTIONS=halt_on_error=1:atexit_sleep_ms=0 src/gcolor-tsan --graph data/small/p4.edge --algo v3 --threads 4 --check >"$probe" 2>&1; then
    cat "$probe"
    suite="$scratch/tsan.log"
    if ! TSAN_OPTIONS=halt_on_error=1:atexit_sleep_ms=0 python3 scripts/test.py \
        --binary src/gcolor-tsan --threads '1 2 4' --quick --medium 2>&1 | tee "$suite"; then
        if rg -q 'unexpected memory mapping|personality|memory layout is incompatible' "$suite" &&
           ! rg -q 'WARNING: ThreadSanitizer' "$suite"; then
            echo 'SKIP TSan: a child process could not initialize shadow memory. The full suite is unverified.'
        else
            exit 1
        fi
    fi
elif rg -q 'unexpected memory mapping|personality|memory layout is incompatible' "$probe"; then
    cat "$probe"
    echo 'SKIP TSan: runtime could not initialize its shadow memory.'
else
    cat "$probe"
    exit 1
fi
