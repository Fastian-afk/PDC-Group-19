#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
results=${1:-${RESULTS_DIR:-}}
if [[ -z "$results" ]]; then
    results=results
    if [[ -d results/local ]]; then results=results/local; fi
fi
archive=${2:-../PDC_B_Group19.zip}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# Assemble from the selected run so the archive PDFs and tables share provenance.
python3 scripts/build_documents.py --results-dir "$results" --output "$work"
python3 - "$results" "$work" "$archive" <<'PY'
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

results, docs, destination = map(Path, sys.argv[1:])
selected = {
    name: Path(name) for name in (
        'Makefile', '.gitignore', 'README.md', 'RUNGUIDE.md', 'AI_LOG.md', 'DECISIONS.md',
        'CHECKLIST.md', 'demo-links', 'third_party/colpack.mk', 'src/Makefile',
        'data/team.json', 'data/README.md', 'data/real_sha256.txt', 'data/download_graphs.sh')
}
for directory, patterns in {'src': ('*.cpp', '*.hpp'), 'scripts': ('*.py', '*.sh'),
                            'data/small': ('*.edge', '*.json')}.items():
    for pattern in patterns:
        for source in Path(directory).glob(pattern):
            selected[source.as_posix()] = source
for name in ('report.pdf', 'presentation.pdf'):
    selected[name] = docs / name
for name in ('machine_info.txt', 'colpack_commit.txt', 'thread_plan.csv', 'run_info.txt', 'validation.txt'):
    path = results / name
    if path.is_file():
        selected[f'results/{name}'] = path
if 'results/colpack_commit.txt' not in selected:
    marker = (results / 'machine_info.txt').read_text().partition('ColPack commit:\n')[2].splitlines()
    (docs / 'colpack_commit.txt').write_text((marker[0] if marker else 'unavailable') + '\n')
    selected['results/colpack_commit.txt'] = docs / 'colpack_commit.txt'
for folder, patterns in {'tables': ('*.csv', '*.md'), 'plots': ('*.png',)}.items():
    for pattern in patterns:
        for source in (results / folder).glob(pattern):
            selected[f'results/{folder}/{source.name}'] = source
required = ('results/machine_info.txt', 'results/validation.txt', 'results/tables/performance.csv',
            'results/plots/speedup.png')
for name in required:
    if name not in selected:
        raise SystemExit(f'Missing result evidence: {name}. Run scripts/reproduce_all.sh first.')
destination.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
    pending = Path(temp) / destination.name
    with ZipFile(pending, 'w', ZIP_DEFLATED, compresslevel=7) as archive:
        for name, source in sorted(selected.items()):
            if not source.is_file() or source.is_symlink():
                raise SystemExit(f'Expected a regular submission file: {source}')
            archive.write(source, 'Group19/' + name)
    with ZipFile(pending) as archive:
        if archive.testzip() is not None:
            raise SystemExit('ZIP integrity check failed.')
    pending.replace(destination)
print(f'Created {destination.resolve()} ({len(selected)} files). Raw samples remain in {results.resolve()}.')
PY
