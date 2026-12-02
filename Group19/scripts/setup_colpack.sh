#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
commit=9a7293a8dfd66a60434496b8df5ebb4274d70339
checkout=third_party/ColPack
if [[ ! -d "$checkout/.git" ]]; then
    staging=$(mktemp -d third_party/.colpack-fetch.XXXXXX)
    trap 'rm -rf "$staging"' EXIT
    GIT_TERMINAL_PROMPT=0 timeout "${COLPACK_FETCH_TIMEOUT:-120}" \
        git clone --no-checkout https://github.com/CSCsw/ColPack.git "$staging/repo"
    git -C "$staging/repo" checkout --detach "$commit"
    mv -T "$staging/repo" "$checkout"
fi
git -C "$checkout" checkout --detach "$commit"
if [[ -n "$(git -C "$checkout" status --porcelain --untracked-files=all)" ]]; then
    echo 'ColPack checkout has local changes. Use an unmodified checkout.' >&2
    exit 1
fi
make -C third_party -f colpack.mk -j "${JOBS:-4}"
git -C "$checkout" rev-parse HEAD | tee results/colpack_commit.txt
make -C src colpack-driver
