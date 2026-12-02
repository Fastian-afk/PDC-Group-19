#!/usr/bin/env python3
"""Join two performance.csv files on graph, order, algorithm, seed and thread count."""
import argparse
import csv


def rows(path):
    with open(path, newline='') as stream:
        return {tuple(r[k] for k in fields): r for r in csv.DictReader(stream)
                if r['hardware_status'] == 'OK'}


fields = ('graph', 'n', 'm', 'order', 'algo', 'threads', 'schedule', 'seed')
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('reference')
parser.add_argument('local')
parser.add_argument('output')
args = parser.parse_args()
a, b = rows(args.reference), rows(args.local)
common = sorted(a.keys() & b.keys())
if not common:
    raise SystemExit('No matching non-oversubscribed benchmark configurations.')
with open(args.output, 'w', newline='') as stream:
    writer = csv.writer(stream)
    writer.writerow((*fields, 'reference_ms', 'local_ms', 'reference_over_local',
                     'reference_total_ms', 'local_total_ms', 'reference_over_local_total',
                     'ref_colpack_color_speedup', 'local_colpack_color_speedup',
                     'ref_colpack_total_speedup', 'local_colpack_total_speedup',
                     'ref_v0_speedup', 'local_v0_speedup', 'reference_colors', 'local_colors'))
    for key in common:
        x, y = a[key], b[key]
        tx, ty = float(x['t_color_median_ms']), float(y['t_color_median_ms'])
        total_x, total_y = float(x['t_total_median_ms']), float(y['t_total_median_ms'])
        writer.writerow((*key, tx, ty, tx/ty if ty else '', total_x, total_y,
                         total_x/total_y if total_y else '',
                         x.get('speedup_vs_colpack_color', ''), y.get('speedup_vs_colpack_color', ''),
                         x.get('speedup_vs_colpack_total', ''), y.get('speedup_vs_colpack_total', ''),
                         x['speedup_color'], y['speedup_color'], x['colors'], y['colors']))
print(f'Matched {len(common)} configurations, reference-only {len(a)-len(common)}, local-only {len(b)-len(common)}.')
