#!/usr/bin/env python3
"""Plot matched performance and validation evidence from one results directory."""
import argparse
import csv
import re
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from make_tables import COLPACK, GMMP, LABELS, ROOT, aggregates

p = argparse.ArgumentParser()
p.add_argument('--raw', type=Path, default=ROOT / 'results/raw')
p.add_argument('--output', type=Path, default=ROOT / 'results/plots')
args = p.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
rows = [r for r in aggregates(args.raw) if r['hardware_status'] == 'OK']
if not rows:
    raise SystemExit('No eligible benchmark rows to plot.')
plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False,
                     'axes.labelcolor': '#243b53', 'text.color': '#142c44', 'figure.facecolor': 'white'})
pal = ['#247777', '#e18337', '#4c6bb1', '#a2517b', '#536272', '#8b7b30', '#b27255', '#7488a5', '#569276']
graphs = sorted({r['graph'] for r in rows if r['algo'] == 'v3'})
graphs = [g for g in graphs if g.endswith('_medium')] or [g for g in graphs if g.endswith('_small')] or graphs[:4]
threads = sorted({int(r['threads']) for r in rows if r['algo'] == 'v3'})
run_info = args.raw.parent / 'run_info.txt'
primary = re.search(r'Primary threads: (\d+)', run_info.read_text()) if run_info.exists() else None
primary = primary[1] if primary and int(primary[1]) in threads else str(
    max((t for t in threads if t <= 4), default=threads[0] if threads else 1))


def save(fig, name):
    fig.savefig(args.output / f'{name}.png', dpi=170, bbox_inches='tight', pad_inches=.16)
    plt.close(fig)


def choose(**values):
    return [row for row in rows if all(row[key] == value for key, value in values.items())]


def name(graph):
    return graph.replace('community_', 'Community ').replace('grid_', 'Grid ').replace(
        'pa_', 'Attachment ').replace('er_', 'ER ').replace('_', ' ')


def no_data(ax):
    ax.text(.5, .5, 'No matching measurements', ha='center', va='center', transform=ax.transAxes, color='#657888')


for order in COLPACK:
    fig, axes = plt.subplots(2, 2, figsize=(8.6, 5.3), constrained_layout=True)
    for i, base in enumerate(('colpack', 'v0')):
        for j, metric in enumerate(('color', 'total')):
            ax = axes[j, i]
            key = f'speedup_vs_{base}_{metric}'
            for graph, shade in zip(graphs, pal):
                series = [r for r in choose(graph=graph, order=order, algo='v3', schedule='static') if r[key] != '']
                series.sort(key=lambda r: int(r['threads']))
                if series:
                    ax.plot([int(r['threads']) for r in series], [r[key] for r in series],
                            'o-', color=shade, label=name(graph))
            handles, labels = ax.get_legend_handles_labels()
            if handles:
                ax.axhline(1, color='#6e7d88', linestyle='--', linewidth=1)
                ax.legend(handles, labels, frameon=False, fontsize=7)
            else:
                no_data(ax)
            baseline = LABELS[COLPACK[order]] if base == 'colpack' else 'V0'
            ax.set(title=f'{metric.title()} time vs {baseline}', ylabel='Speedup (×)', xlabel='OpenMP threads')
            if threads:
                ax.set_xticks(threads)
            ax.grid(axis='y', alpha=.2)
    fig.suptitle(f'V3 scaling · {order.upper()}')
    save(fig, 'speedup' if order == 'ldf' else f'speedup_{order}')

methods = ['ref-colpack-lf', 'ref-colpack-omp', 'ref-colpack-omp-lf', 'v0', 'v1', 'v1b', 'v2', 'v3']
fig, axes = plt.subplots(1, 2, figsize=(10.6, 4.0), constrained_layout=True)
for ax, metric in zip(axes, ('color', 'total')):
    for i, method in enumerate(methods):
        base_order = 'ff' if method == 'ref-colpack-omp' else 'ldf'
        pcount = '1' if method in ('ref-colpack-lf', 'v0') else primary
        series = [choose(graph=g, order=base_order, algo=method, threads=pcount) for g in graphs]
        values = [r[0][f't_{metric}_median_ms'] if r else float('nan') for r in series]
        if any(series):
            ax.bar([j+(i-3.5)*.105 for j in range(len(graphs))], values, width=.1, color=pal[i],
                   label=LABELS.get(method, method.upper()))
    ax.set_xticks(range(len(graphs)))
    ax.set_xticklabels([name(g) for g in graphs], rotation=12)
    ax.set(title=f'{metric.title()} time', ylabel='Median (ms)')
    ax.grid(axis='y', alpha=.2)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(frameon=False, ncol=2, fontsize=7)
    else:
        no_data(ax)
fig.suptitle(f'Runtime across graphs · parallel P={primary} · LDF except GMMP-NT (FF)')
save(fig, 'runtime')

fig, axes = plt.subplots(2, 2, figsize=(8.8, 5.5), constrained_layout=True)
for ax, order in zip(axes.flat, COLPACK):
    methods = [('v0', '1'), (COLPACK[order], '1')]
    if order in GMMP:
        methods.append((GMMP[order], primary))
    width = .72 / len(methods)
    for i, (method, pcount) in enumerate(methods):
        selected = [choose(graph=g, order=order, algo=method, threads=pcount) for g in graphs]
        axis = [j+(i-(len(methods)-1)/2)*width for j in range(len(graphs))]
        if any(selected):
            ax.bar(axis, [r[0]['colors'] if r else float('nan') for r in selected], width=width*.94,
                   label=LABELS.get(method, 'Project'), color=pal[i])
    ax.set(title=order.upper(), ylabel='Distinct colors')
    ax.set_xticks(range(len(graphs)))
    ax.set_xticklabels([name(g) for g in graphs], fontsize=8)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(frameon=False, fontsize=8)
    else:
        no_data(ax)
fig.suptitle('Greedy color count by ordering and implementation')
save(fig, 'quality')

fig, axes = plt.subplots(1, 2, figsize=(8.6, 3.5), sharey=True, constrained_layout=True)
profile_cases = [('path_deep', 'ff'), ('grid_small', 'r')]
for ax, (graph, order) in zip(axes, profile_cases):
    for method, shade, dash in (('v3', pal[0], '-'), ('v2', pal[1], '-'), ('v1', pal[2], '--')):
        path = args.raw / f'profile_{graph}_{order}_{method}_{primary}_static.csv'
        if path.exists():
            with path.open(newline='') as stream:
                profile = list(csv.DictReader(stream))
            if profile:
                ax.plot([int(r['round']) for r in profile], [int(r['width']) for r in profile],
                        label=f'{method.upper()} ({len(profile):,} rounds)', color=shade, linestyle=dash)
    ax.set(title=f'{name(graph)} · {order.upper()}', xlabel='Coloring round', yscale='log')
    if ax.get_legend_handles_labels()[0]:
        ax.legend(frameon=False, fontsize=8)
    else:
        no_data(ax)
axes[0].set_ylabel('Vertices committed (log scale)')
fig.suptitle(f'Frontier width at P={primary}')
save(fig, 'frontiers')

fig, ax = plt.subplots(figsize=(7.4, 3.4), constrained_layout=True)
for i, (method, pcount, label) in enumerate((('v0', '1', 'Serial SDL'), ('v3', primary, f'OpenMP SDL (P={primary})'))):
    series = [choose(graph=g, order='sdl', algo=method, threads=pcount, schedule='static') for g in graphs]
    if any(series):
        ax.bar([j+(i-.5)*.32 for j in range(len(graphs))],
               [r[0]['t_order_median_ms'] if r else float('nan') for r in series],
               width=.3, color=pal[i], label=label)
ax.set_xticks(range(len(graphs)))
ax.set_xticklabels([name(g) for g in graphs])
ax.set(ylabel='Median ordering time (ms)', title='SDL peeling and priority sorting')
if ax.get_legend_handles_labels()[0]:
    ax.legend(frameon=False)
else:
    no_data(ax)
save(fig, 'sdl_order')
