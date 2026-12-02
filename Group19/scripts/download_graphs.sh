#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/real
fetch() (
    name=$1
    destination="data/real/$name.snap"
    expected=$(awk -v name="$destination" '$2 == name {print $1}' data/real_sha256.txt)
    [[ -n "$expected" ]] || exit 2
    if [[ -f "$destination" ]] && printf '%s  %s\n' "$expected" "$destination" | sha256sum --status -c; then
        echo "Verified cached $name"
        exit 0
    fi
    tmp=$(mktemp -d data/real/download.XXXXXX) || exit 1
    trap 'rm -rf "$tmp"' EXIT
    curl -fLsS --retry 1 --connect-timeout 10 --max-time 60 "https://snap.stanford.edu/data/$name.txt.gz" -o "$tmp/graph.gz" || exit 1
    gzip -dc "$tmp/graph.gz" > "$tmp/graph.snap" || exit 1
    if ! printf '%s  %s\n' "$expected" "$tmp/graph.snap" | sha256sum --status -c; then
        echo "SHA-256 mismatch for $name" >&2
        exit 1
    fi
    mv "$tmp/graph.snap" "$destination" || exit 1
    echo "Downloaded and verified $name"
)
case "${1:-all}" in
    roadNet-PA|email-EuAll) names=("$1") ;;
    all) names=(roadNet-PA email-EuAll) ;;
    *) echo "Expected roadNet-PA, email-EuAll or all" >&2; exit 2 ;;
esac
status=0
for name in "${names[@]}"; do
    if ! (set -e; fetch "$name"); then
        echo "SKIP $name: verified input unavailable." >&2
        status=1
    fi
done
exit "$status"
