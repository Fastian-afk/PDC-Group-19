#!/usr/bin/env python3
"""Check literal hand vectors, independent peeling, exact vectors and malformed inputs."""
import argparse
import csv
import io
import itertools
import json
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SMALL = ROOT / 'data/small'
GENERATED = ROOT / 'data/generated'
ORDERS = ('ff', 'r', 'ldf', 'sdl')
METHODS = ('v1', 'v1b', 'v2', 'v3')
parser = argparse.ArgumentParser()
parser.add_argument('--binary', type=Path, default=ROOT / 'src/gcolor')
parser.add_argument('--threads', default='1 2 4')
parser.add_argument('--medium', action='store_true')
parser.add_argument('--quick', action='store_true')
args = parser.parse_args()
threads = [int(p) for p in args.threads.split()]
counter = 0


def execute(graph, algo='v0', order='ff', p=1, seed=42, extra=(), fail=False):
    global counter
    result = subprocess.run(
        [str(args.binary.resolve()), '--graph', str(graph), '--algo', algo, '--order', order,
         '--threads', str(p), '--seed', str(seed), '--check', '--output-csv', '-', *map(str, extra)],
        text=True, capture_output=True, timeout=90)
    counter += 1
    if fail:
        assert result.returncode == 2 and 'error:' in result.stderr, result
        return None
    if result.returncode:
        raise AssertionError(f'{result.args} exited {result.returncode}\n{result.stderr}')
    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    assert len(rows) == 1 and None not in rows[0], result.stdout
    assert rows[0]['check'] == 'PASS', result.stdout
    if algo in METHODS:
        assert rows[0]['equals_v0'] == 'YES', result.stdout
    return rows[0]


def ints(file):
    return [int(value) for value in file.read_text().split()]


def write_ints(file, values):
    file.write_text(''.join(f'{value}\n' for value in values))


def validate_sdl(graph, tmp, expected=None, degeneracy=None):
    levels = tmp / 'levels'
    for algo, p in [('v0', 1), *(('v3', p) for p in threads)]:
        row = execute(graph, algo, 'sdl', p, extra=('--levels-file', levels))
        observed = ints(levels)
        if expected is None:
            expected = observed
            degeneracy = int(row['degeneracy'])
        assert observed == expected, (graph.name, observed[:20], expected[:20])
        assert int(row['degeneracy']) == degeneracy
        assert int(row['colors']) <= degeneracy + 1


def hand_tests(tmp, fixtures):
    ranks, observed = tmp / 'ranks', tmp / 'colors'
    selected = {'p4', 'core_hub', 'empty'} if args.quick else fixtures
    for name, case in fixtures.items():
        if name not in selected:
            continue
        graph = SMALL / f'{name}.edge'
        validate_sdl(graph, tmp, case['levels'], case['degeneracy'])
        for order, (descending, expected) in case['cases'].items():
            inverse = [0] * len(descending)
            for index, vertex in enumerate(descending):
                inverse[vertex] = len(descending) - 1 - index
            write_ints(ranks, inverse)
            combos = [('v0', 1), *itertools.product(METHODS, threads)]
            for algo, p in combos:
                measured = execute(graph, algo, order, p, extra=('--priority-file', ranks, '--colors-file', observed))
                assert ints(observed) == expected, (graph.name, order, algo, ints(observed), expected)
                if name == 'p4' and order == 'ff' and algo == 'v2':
                    assert int(measured['shortcut_hits']) and int(measured['rounds']) < 4
        print(f'PASS hand vectors / SDL levels / bounds {name}', flush=True)


def robust_tests(tmp):
    graph = tmp / 'clean.edge'
    graph.write_text('4 7\n0 1\n1 0\n0 0\n1 2\n1 2\n2 1\n3 3\n')
    assert execute(graph, 'v3', p=threads[-1])['m'] == '2'
    graph = tmp / 'clean.mtx'
    graph.write_text('%%MatrixMarket matrix coordinate real general\n% comment\n4 4 3\n1 2 2.0\n2 1 -1\n3 3 1\n')
    assert execute(graph)['m'] == '1'
    graph = tmp / 'clean.snap'
    graph.write_text('# comment\n100 4\n4 100\n4 9\n8 8\n')
    row = execute(graph)
    assert (row['n'], row['m']) == ('4', '2')
    for text in ('garbage\n', '2 1\n0 2\n', '2 2\n0 1\n', '2 1\n0 x\n', '-1 0\n'):
        bad = tmp / 'bad.edge'
        bad.write_text(text)
        execute(bad, fail=True)
    execute(tmp / 'missing', fail=True)
    execute(graph, p=0, fail=True)
    badRanks = tmp / 'bad-ranks'
    badRanks.write_text('0 0 1 2\n')
    execute(graph, extra=('--priority-file', badRanks), fail=True)
    # K66 exercises 63-bit shift boundaries and >64 predecessor fallback.
    dense = tmp / 'k66.edge'
    edges = list(itertools.combinations(range(66), 2))
    dense.write_text(f'66 {len(edges)}\n'+''.join(f'{a} {b}\n' for a, b in edges))
    row = execute(dense, 'v2', 'ff', threads[-1])
    assert row['colors'] == '66' and row['max_predecessors'] == '65'
    print('PASS loaders, cleaning, malformed inputs, and 64-bit bitmap fallback', flush=True)


def equality_tests(graphs):
    seeds = (42,) if args.quick else (0, 42, 2026)
    for graph in graphs:
        for order, seed, p in itertools.product(ORDERS, seeds, threads):
            for algo in METHODS:
                execute(graph, algo, order, p, seed)
            if seed == 42:
                for schedule in ('dynamic:8', 'guided', 'degree'):
                    execute(graph, 'v3', order, p, seed, ('--schedule', schedule))
        print(f'PASS exact equality / scheduling {graph.stem}', flush=True)


with tempfile.TemporaryDirectory(prefix='gcolor-test-') as workspace:
    tmp = Path(workspace)
    fixtures = json.loads((SMALL / 'fixtures.json').read_text())
    hand_tests(tmp, fixtures)
    robust_tests(tmp)
    graphs = [SMALL / f'{name}.edge' for name in fixtures]
    generated = sorted(GENERATED.glob('*_small.edge'))
    assert len(generated) == 4, 'Run scripts/gen_graphs.sh small first'
    if args.quick:
        graphs = []
    equality_tests(graphs + generated)
    for graph in generated:
        validate_sdl(graph, tmp)
    if args.medium:
        medium = sorted(GENERATED.glob('*_medium.edge'))
        assert len(medium) == 4, 'Generate medium inputs first'
        for graph in medium:
            for order in ORDERS:
                for algo in METHODS:
                    execute(graph, algo, order, threads[-1])
            validate_sdl(graph, tmp)
            print(f'PASS medium kernel matrix and SDL levels {graph.stem}', flush=True)
print(f'PASS all checks ({counter} program invocations)', flush=True)
