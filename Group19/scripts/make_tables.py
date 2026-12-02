#!/usr/bin/env python3
"""Aggregate checked samples and join matched ColPack and V0 baselines."""
import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLPACK = {'ldf': 'ref-colpack-lf', 'sdl': 'ref-colpack-sdl', 'r': 'ref-colpack-r', 'ff': 'ref-colpack-ff'}
GMMP = {'ldf': 'ref-colpack-omp-lf', 'ff': 'ref-colpack-omp'}
LABELS = dict(zip(COLPACK.values(), ('LF-D1', 'SL-D1', 'R-D1', 'NAT-D1')))
LABELS.update(zip(GMMP.values(), ('GMMP-LF', 'GMMP-NT')))
IDENTITY = ('graph', 'n', 'm', 'max_degree', 'order', 'algo', 'threads', 'schedule',
            'seed', 'hardware_threads', 'hardware_status')


def aggregates(folder):
    by_key = defaultdict(list)
    for file in sorted(Path(folder).glob('bench_*.csv')):
        with file.open(newline='') as stream:
            samples = list(csv.DictReader(stream))
        for row in samples:
            # Older archives used one serial method identifier for all orders.
            if row['algo'] == 'ref-colpack-lf':
                row['algo'] = COLPACK[row['order']]
            assert row['check'] == 'PASS', (file, row)
            if row['algo'] in ('v1', 'v1b', 'v2', 'v3'):
                assert row['equals_v0'] == 'YES', (file, row)
            by_key[tuple(row[key] for key in IDENTITY)].append(row)
    if not by_key:
        raise SystemExit('No bench_*.csv samples found')
    output = []
    for key, samples in by_key.items():
        summary = dict(zip(IDENTITY, key))
        summary['samples'] = len(samples)
        warmups = {row.get('warmups', '') for row in samples}
        summary['warmups'] = next(iter(warmups)) if len(warmups) == 1 else ''
        for metric in ('t_order_s', 't_color_s', 't_total_s'):
            values = [float(row[metric]) * 1000 for row in samples]
            q1, _, q3 = statistics.quantiles(values, n=4, method='inclusive') if len(values) > 1 else (values[0],)*3
            name = metric[:-2]
            for label, value in (('median', statistics.median(values)), ('iqr', q3-q1),
                                 ('min', min(values)), ('max', max(values))):
                summary[f'{name}_{label}_ms'] = value
        for metric in ('colors', 'rounds', 'width_min', 'width_mean', 'width_max', 'candidate_tests',
                       'shortcut_hits', 'barriers', 'max_predecessors', 'sdl_levels', 'degeneracy'):
            values = [float(row[metric]) for row in samples if row[metric]]
            summary[metric] = statistics.median(values) if values else ''
            if metric == 'colors':
                summary['colors_min'], summary['colors_max'] = min(values), max(values)
        elapsed = summary['t_color_median_ms']
        summary['throughput_mvertices_s'] = int(summary['n']) / (1000 * elapsed) if elapsed else ''
        output.append(summary)

    def pair_key(row):
        return tuple(row[field] for field in ('graph', 'n', 'm', 'order', 'seed', 'hardware_threads'))

    references = {(pair_key(row), row['algo'], row['threads']): row for row in output
                  if row['hardware_status'] == 'OK' and (row['algo'] == 'v0' or row['algo'] in LABELS)}
    for row in output:
        key = pair_key(row)
        order = row['order']
        ours = row['algo'] in ('v0', 'v1', 'v1b', 'v2', 'v3') and row['hardware_status'] == 'OK'
        candidates = {
            'colpack': references.get((key, COLPACK[order], '1')),
            'v0': references.get((key, 'v0', '1')),
            'gmmp': references.get((key, GMMP.get(order), row['threads'])),
        }
        for name, baseline in candidates.items():
            row[f'baseline_{name}'] = LABELS.get(baseline['algo'], 'V0') if ours and baseline else ''
        for metric in ('color', 'total'):
            field = f't_{metric}_median_ms'
            for name, baseline in candidates.items():
                ratio = baseline[field] / row[field] if ours and baseline and row[field] else ''
                row[f'speedup_vs_{name}_{metric}'] = ratio
            relative = row[f'speedup_vs_v0_{metric}']
            row[f'efficiency_vs_v0_{metric}'] = relative / int(row['threads']) if relative != '' else ''
            # Keep backwards compatibility with existing comparison notebooks.
            row[f'speedup_{metric}'] = relative
            row[f'efficiency_{metric}'] = row[f'efficiency_vs_v0_{metric}']
    return sorted(output, key=lambda r: (r['graph'], r['order'], r['algo'], int(r['threads']), r['schedule']))


def write_csv(path, rows):
    if rows:
        with path.open('w', newline='') as stream:
            out = csv.DictWriter(stream, fieldnames=list(rows[0]))
            out.writeheader()
            out.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--raw', type=Path, default=ROOT / 'results/raw')
    parser.add_argument('--output', type=Path, default=ROOT / 'results/tables')
    options = parser.parse_args()
    rows = aggregates(options.raw)
    options.output.mkdir(parents=True, exist_ok=True)
    write_csv(options.output / 'performance.csv', rows)
    qualityFields = ('graph', 'n', 'm', 'order', 'algo', 'threads', 'seed', 'hardware_status',
                     'colors', 'colors_min', 'colors_max')
    quality = [{key: row[key] for key in qualityFields} for row in rows
               if row['algo'] == 'v0' or row['algo'] in LABELS]
    write_csv(options.output / 'quality.csv', quality)
    with (options.output / 'summary.md').open('w') as stream:
        print('# ColPack and internal baseline comparisons\n', file=stream)
        print('Times are median milliseconds. Speedups are baseline time divided by project time. '
              'A dash indicates a missing or ineligible comparison. Full IQR and throughput are in performance.csv.\n',
              file=stream)
        print('| Graph | Order | Method | P | Schedule | Kernel ms | Total ms | Colors | ColPack | CP color × | CP total × | V0 color × | V0 total × | V0 E color | GMMP color × | Hardware |', file=stream)
        print('|---|---|---|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|', file=stream)

        def metric(row, key):
            return f'{row[key]:.3f}' if row[key] != '' else '—'

        for row in rows:
            entries = [row['graph'], row['order'], LABELS.get(row['algo'], row['algo']),
                       row['threads'], row['schedule'], metric(row, 't_color_median_ms'),
                       metric(row, 't_total_median_ms'), f"{row['colors']:g}", row['baseline_colpack'] or '—']
            entries.extend(metric(row, field) for field in ('speedup_vs_colpack_color',
                           'speedup_vs_colpack_total', 'speedup_vs_v0_color', 'speedup_vs_v0_total',
                           'efficiency_vs_v0_color', 'speedup_vs_gmmp_color'))
            print('| ' + ' | '.join([*entries, row['hardware_status']]) + ' |', file=stream)



if __name__ == '__main__':
    main()
