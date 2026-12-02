#!/usr/bin/env python3
"""Rebuild the guide's technical report and slide deck from measured evidence."""
import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from make_tables import COLPACK, GMMP, ROOT

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--results-dir', '--results', type=Path)
parser.add_argument('--output', type=Path, default=ROOT)
parser.add_argument('--prepared', action='store_true', help='reuse existing tables and plots')
args = parser.parse_args()
results = args.results_dir or (ROOT / 'results/local' if (ROOT / 'results/local').is_dir() else ROOT / 'results')
args.output.mkdir(parents=True, exist_ok=True)
raw = results / 'raw'
plots = results / 'plots'
tables = results / 'tables'
if not args.prepared and any(raw.glob('bench_*.csv')):
    for script, directory in [('make_tables.py', tables), ('make_plots.py', plots)]:
        subprocess.run([sys.executable, str(ROOT / 'scripts' / script), '--raw', str(raw),
                        '--output', str(directory)], check=True)

team = json.loads((ROOT / 'data/team.json').read_text())
members = team['members']
group = team['group']
section = team['section']
roster_note = team.get('roster_note', '')
with (tables / 'performance.csv').open(newline='') as f:
    evidence = list(csv.DictReader(f))
rows = [r for r in evidence if r['hardware_status'] == 'OK']
machine = (results / 'machine_info.txt').read_text()
validation_path = results / 'validation.txt'


def optional_text(path):
    return path.read_text() if path.is_file() else ''


def field(pattern, data, missing='unavailable'):
    match = re.search(pattern, data, re.M)
    return match[1].strip() if match else missing


test_log = optional_text(raw / 'tests.log')
sanitizer_log = optional_text(raw / 'sanitizers.log')
if validation_path.is_file() and not (test_log or sanitizer_log):
    validation = validation_path.read_text()
else:
    count = field(r'PASS all checks \((\d+) program invocations\)', test_log, '')
    test_threads = field(r'Test teams: ([0-9 ]+)', test_log, '')
    test_line = (f'Release suite passed {int(count):,} invocations with teams of '
                 f'{"/".join(test_threads.split())}.' if count else 'Release test record unavailable.')
    before_tsan, _, after_tsan = sanitizer_log.partition('TSan synchronization bridge probe:')
    asan_count = field(r'PASS all checks \((\d+) program invocations\)', before_tsan, '')
    tsan_count = field(r'PASS all checks \((\d+) program invocations\)', after_tsan, '')
    leak_mode = field(r'^ASAN_OPTIONS=.*detect_leaks=([01])', before_tsan, '')
    if 'SKIP LeakSanitizer:' in before_tsan or 'Retrying with LeakSanitizer disabled' in before_tsan:
        leak_mode = '0'
    leak_text = {'0': ' Leak detection was disabled for this run.', '1': ' Leak detection was enabled.'}.get(leak_mode, '')
    asan_line = f'ASan + UBSan passed {asan_count} invocations.{leak_text}' if asan_count else 'ASan + UBSan pass record unavailable.'
    tsan_line = (f'TSan passed {tsan_count} invocations with the OpenMP synchronization bridge.' if tsan_count else
                 'TSan was skipped after a runtime shadow-memory initialization failure.' if 'SKIP TSan:' in sanitizer_log
                 else 'TSan did not run on the HP host because GCC 9 could not link libtsan_preinit.o.'
                 if 'TSan not run on this host:' in sanitizer_log else 'TSan pass record unavailable.')
    validation = '\n'.join((test_line, asan_line, tsan_line)) + '\n'
    validation_path.write_text(validation)
validation_lines = validation.splitlines()

cpu_name = field(r'^(?:model name|Model name)\s*:\s*(.+)$', machine)
system = field(r'^PRETTY_NAME="?([^"\n]+)', machine)
gcc = field(r'^((?:g\+\+|c\+\+|gcc).*\d.*)$', machine)
ram_kib = field(r'^MemTotal:\s*(\d+)', machine, '')
ram = f'{int(ram_kib) / (1024 ** 2):.2f} GiB' if ram_kib else 'unavailable'
logical = field(r'^Available logical CPUs:\s*(\d+)', machine)
physical = field(r'^Available physical cores:\s*(\w+)', machine)
places = field(r'^OMP_PLACES=(.*)$', machine)
binding = field(r'^OMP_PROC_BIND=(.*)$', machine)
flags = field(r'^Project flags: (.*)$', machine)
commit = optional_text(results / 'colpack_commit.txt').strip() or field(r'^ColPack commit:\n([a-f0-9]{40})', machine)
primary = field(r'^Primary threads:\s*(\d+)', optional_text(results / 'run_info.txt'), '')
thread_counts = sorted({int(r['threads']) for r in rows if r['algo'] in ('v1','v1b','v2','v3')})
if primary not in set(map(str, thread_counts)):
    primary = str(max((p for p in thread_counts if p <= 4), default=thread_counts[0] if thread_counts else 1))
threads_text = ', '.join(map(str, thread_counts)) or 'none'
plan = optional_text(results / 'thread_plan.csv')
skipped = re.findall(r'^(\d+),SKIPPED_OVERSUBSCRIBED$', plan, re.M)
over_rows = sum(int(r['samples']) for r in evidence if r['hardware_status'] == 'OVERSUBSCRIBED')
raw_count = sum(int(r['samples']) for r in evidence)
data_count = len({r['graph'] for r in evidence})
samples = sorted({int(r['samples']) for r in evidence})
warmups = sorted({int(r['warmups']) for r in evidence if r.get('warmups', '') != ''})
seeds = ', '.join(sorted({r['seed'] for r in evidence}, key=int))
run_label = field(r'^Evidence origin: (.+)$', optional_text(results / 'run_info.txt'), 'Recorded benchmark run').rstrip('.')


def find(graph, order, algo, p=None, schedule='static'):
    p = str(p or primary)
    return next((r for r in rows if (r['graph'], r['order'], r['algo'], r['threads'], r['schedule'])
                 == (graph, order, algo, p, schedule)), None)


def number(row, key, places=2):
    return f'{float(row[key]):,.{places}f}' if row and row.get(key, '') != '' else '—'


def quality(row):
    if not row:
        return '—'
    low, high = int(float(row['colors_min'])), int(float(row['colors_max']))
    return str(low) if low == high else f'{low}–{high}'


def graph_name(name):
    families = {'er': 'Erdős–Rényi', 'pa': 'Attachment', 'grid': 'Grid', 'community': 'Community'}
    family, sep, tier = name.partition('_')
    return f'{families[family]} ({tier})' if sep and family in families else name.replace('_', ' ')


cases = {}
for order, family in [('ldf', 'er'), ('sdl', 'community'), ('r', 'pa'), ('ff', 'grid')]:
    eligible = [r for r in rows if r['algo'] == 'v3' and r['order'] == order
                and r['threads'] == primary and r['schedule'] == 'static']
    for suffix in ('medium', 'small'):
        selected = next((r for r in eligible if r['graph'] == f'{family}_{suffix}'), None)
        if selected:
            break
    cases[order] = selected or (eligible[0] if eligible else None)
case_rows = [(order, row) for order, row in cases.items() if row]
sdl = cases['sdl']
ldf = cases['ldf']
main_graph = (sdl or ldf or next(iter(rows), {'graph': 'unavailable'}))['graph']
scan = find(main_graph, 'sdl', 'v1')
shortcut = find(main_graph, 'sdl', 'v2')
serial = find(main_graph, 'sdl', 'v0', '1')
road = find('roadNet-PA', 'ldf', 'v3')
deep = find('path_deep', 'ff', 'v3')
deep_short = find('path_deep', 'ff', 'v2')
available_pairs = sum(bool(r.get('baseline_colpack')) for _, r in case_rows)

font_dir = Path('/usr/share/fonts/truetype/dejavu')
for name, filename in [('Body','DejaVuSans.ttf'), ('Bold','DejaVuSans-Bold.ttf'),
                       ('Mono','DejaVuSansMono.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(font_dir / filename)))
pdfmetrics.registerFontFamily('Body', normal='Body', bold='Bold')

navy = colors.HexColor('#142c44')
teal = colors.HexColor('#176b6b')
light = colors.HexColor('#eff6f7')
ink = colors.HexColor('#263d51')
muted = colors.HexColor('#4e6272')
line = colors.HexColor('#d1dce4')
white = colors.white


def style(name, font='Body', size=10.2, leading=15, text=ink, before=0, after=8):
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading, textColor=text,
                          spaceBefore=before, spaceAfter=after, alignment=TA_LEFT)


st = {
    'title': style('title', 'Bold', 30, 36, navy, after=15),
    'h1': style('h1', 'Bold', 23, 29, navy, after=14),
    'h2': style('h2', 'Bold', 13, 18, navy, before=6, after=5),
    'p': style('body'),
    'caption': style('caption', size=8.3, leading=12, text=muted, after=10),
    'label': style('label', 'Bold', 9.1, 13, teal, after=6),
    'table': style('table', size=8.3, leading=12, after=0),
    'th': style('th', 'Bold', 8.2, 11.8, white, after=0),
    'mono': style('mono', 'Mono', 8.9, 14, after=1),
}
story = []


def para(text, kind='p'):
    story.append(Paragraph(text, st[kind]))


def header(label, title):
    para(label.upper(), 'label')
    para(title, 'h1')


def table(data, widths):
    content = [[Paragraph(escape(str(x)), st['th' if i == 0 else 'table']) for x in r]
               for i, r in enumerate(data)]
    t = Table(content, colWidths=widths, hAlign='LEFT', repeatRows=1)
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), navy),
                           ('ROWBACKGROUNDS', (0, 1), (-1, -1), [light, white]),
                           ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                           ('LEFTPADDING', (0, 0), (-1, -1), 8),
                           ('TOPPADDING', (0, 0), (-1, -1), 6),
                           ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                           ('LINEBELOW', (0, -1), (-1, -1), .45, line)]))
    story.extend([t, Spacer(1, 9)])


def figure(name, width, caption):
    path = plots / f'{name}.png'
    if not path.is_file():
        para('Plot unavailable for this run.', 'caption')
        return
    pic = Image(str(path))
    pic.drawHeight = width * pic.imageHeight / pic.imageWidth
    pic.drawWidth = width
    pic.hAlign = 'LEFT'
    story.append(pic)
    para(caption, 'caption')


def code(lines):
    for code_line in lines:
        para(escape(code_line).replace(' ', '&nbsp;'), 'mono')
    story.append(Spacer(1, 9))


def next_page():
    story.append(PageBreak())


def footer(c, doc):
    w, h = A4
    c.setStrokeColor(line)
    c.line(44, h-36, w-44, h-36)
    c.line(44, 39, w-44, 39)
    c.setFillColor(muted)
    c.setFont('Body', 8)
    c.drawString(44, h-28, 'CS-3006 · FALL 2026')
    c.drawRightString(w-44, h-28, f'{group} / {section}')
    c.drawString(44, 25, 'Parallel graph coloring on CPUs')
    c.drawRightString(w-44, 25, str(doc.page))


para('MILESTONE 3 TECHNICAL REPORT', 'label')
para('Parallel graph coloring<br/>on CPUs', 'title')
para('Dependency shortcuts, vertex ordering and active frontiers', 'h2')
para(escape(f"{team['group']} · {team['section']} · Paper 19"))
for member in members:
    para(escape(f"{member['name']} ({member['roll']})"), 'caption')
if roster_note and roster_note != 'Add the registered teammate(s) and verify every contribution before submission.':
    para(escape(roster_note), 'caption')
para('Abstract', 'h2')
para('We study deterministic greedy distance-1 coloring on shared-memory CPUs. We implement serial greedy, two '
     'scan baselines, a synchronous CPU interpretation of the paper’s Shortcut 1, and an active frontier that '
     'updates predecessor counters. Four vertex orders let us distinguish the quality of the greedy output from '
     'the work required to produce that output. On the reference workspace, every checked parallel sample matched '
     'the oracle for the same order, and the external ColPack outputs passed an independent edge checker.')
para(escape(f'{run_label}. This report includes {raw_count:,} measured samples from {data_count} inputs. '
            f'Of the {len(case_rows)} representative ordering comparisons, {available_pairs} have matching '
            'external serial timings. The results distinguish ColPack performance from internal V0 scaling.'))
para('Problem and source paper', 'h2')
para('A valid distance-1 coloring gives adjacent vertices different integers. Finding a minimum coloring is NP-hard. '
     'Greedy chooses the minimum excluded color (mex) from earlier neighbors and produces valid colorings whose color '
     'counts depend on the chosen priority. Alabandi and Burtscher [1] orient LDF edges into a DAG for '
     'Jones–Plassmann (JP) parallelism. Shortcut 1 skips waiting when an uncolored predecessor cannot select the '
     'current best candidate. Shortcut 2 drops an edge whose endpoint candidate sets are disjoint.')
para('The paper also proposes two post-coloring heuristics to eliminate the highest color. The first seeks a common '
     'recoloring pair and suits cases with few highest-colored vertices. The second groups highest-colored '
     'vertices sharing a neighbor and resolves competing recoloring candidates among groups. Their experiments '
     'measure dependency steps, quality and throughput on 18 graphs and include GPU and CPU comparators. Our '
     'study uses the CPU comparators and tests how the mechanisms behave under OpenMP.')
para('Paper citation: G. Alabandi and M. Burtscher, ACM TOPC 9(3), Article 10, 2022. DOI 10.1145/3543545.', 'caption')

next_page()
header('Design', 'Graph, priority and baselines')
para('Representation and fixed order', 'h2')
para('The loader accepts edge lists, Matrix Market and SNAP. It canonicalizes undirected pairs, removes loops, '
     'sorts and deduplicates, then emits sorted CSR with 32-bit vertex IDs and 64-bit offsets. The strict priority '
     'assigns each edge a direction from predecessor to successor. A cycle would imply an impossible strict decrease '
     'back to the original priority. Independent ready vertices can therefore share a round.')
table([['Order', 'High-priority selection', 'Purpose'],
       ['LDF', 'Higher original degree, seeded hash, smaller ID', 'Paper’s main JP heuristic and instructor requirement'],
       ['SDL', 'Later removal batch, higher original degree, hash, smaller ID', 'Higher-cost ordering with a structural color bound'],
       ['R', 'Higher seeded hash, smaller ID', 'Deterministic example of random priorities'],
       ['FF', 'Smaller vertex ID', 'Isolates input ordering and long chains']], [53, 220, 222])
para('The brief’s SDL re-evaluates the global minimum current degree after each parallel removal batch. The paper describes '
     'repeated removals at a degree threshold. Here, we mark the entire minimum bucket removed, decrement the degree '
     'of every surviving neighbor once per incident edge, and move touched vertices into new buckets. The reverse '
     'batch order defines the priority. Hashes use SplitMix64 and become unique 64-bit ranks after sorting.')
para('The parallel SDL phase marks the frontier on the coordinator. Workers atomically decrement live neighbors. The worker '
     'that sees the original bucket degree owns the touched-vertex ticket. The join publishes all updates before the '
     'coordinator relocates each touched vertex once. A stable live set and the same multiset of decrements imply identical '
     'serial and parallel degree states by induction. The serial bucket extraction and relocation keep costs visible.')
para('Reference programs', 'h2')
code(['V0: for v in descending priority:',
      '      color[v] = mex(colors of higher-priority neighbors)',
      'V1: repeat readiness scan of all IDs, then commit together',
      'V1b: scan and compact the remaining uncolored IDs each round'])
para('We also build unmodified ColPack [2]. Serial LF-D1 calls LARGEST_FIRST and DISTANCE_ONE. Serial SMALLEST_LAST, RANDOM '
     'and NATURAL give SL-D1, R-D1 and NAT-D1. GMMP-NT uses natural global and local '
     'orders. The additional GMMP-LF mode uses largest-first globally and locally. GMMP tentatively colors batches and repairs conflicts [3]. Its distinct color count can vary between runs. '
     'The internal V0 vector is the exact reference. ColPack is validated independently for edge conflicts.')

next_page()
header('Implementation', 'Shortcut 1 and the active frontier')
para('V2 · Snapshot candidate masks', 'h2')
para('A vertex with k predecessors can use one of colors 0 through k. V2 builds one bit per candidate and clears '
     'bits matching committed predecessors. An implicit barrier publishes a stable mask snapshot. Workers test the '
     'lowest remaining bit against the masks of uncolored predecessors, stage proposals, then commit simultaneously.')
code(['refresh every uncolored vertex mask from committed colors',
      'for each uncolored vertex v (parallel):',
      '    b = lowest candidate of v',
      '    if every uncolored predecessor excludes b: propose b',
      'commit proposals after the scan barrier'])
para('The eventual greedy color remains in each live mask. A clear predecessor bit cannot become set later. When no '
     'uncolored predecessor can take b, all smaller colors are already ruled out by committed predecessors, so the '
     'proposal equals V0’s mex. For k ≥ 64 the vertex waits and uses ordinary mex. Other vertices treat this vertex’s '
     'uncolored mask as permitting every low color. This conservative bound can defer a shortcut safely.')
para('V3 · Counter-driven work', 'h2')
code(['count[v] = number of predecessors of v',
      'current = vertices with count 0',
      'while current is nonempty:',
      '    color current using predecessor colors in parallel',
      '    for each arc v → u from current (parallel):',
      '        if fetch_sub(count[u], 1) == 1: enqueue u locally',
      '    prefix-sum queue sizes, copy disjoint slices, swap'])
para('A zero counter means all predecessors committed. Busy vertices in a round have no edges to one another. '
     'The color barrier publishes writes before successor processing. Counter modification order elects exactly one '
     'enqueuer, so relaxed atomics suffice. A barrier protects the disjoint queue slices, then a single worker switches '
     'frontiers. This preserves the V0 vector and V1 round partition.')
para('Work and depth', 'h2')
para('After ordering, V0 and V3 visit each vertex and edge a bounded number of times, with V3 additionally paying '
     'team synchronization and queue merging per round. V1 scans all n IDs for each of D rounds, with additional '
     'readiness checks on uncolored vertices. V1b reduces candidate-list scans with per-round compaction. V2 trades '
     'mask refresh and membership checks for fewer rounds. V3 tests static, dynamic, guided and a degree-based '
     'dynamic chunk rule. Narrow frontiers and a single hub’s long adjacency list limit available parallel work.')
para('Scope exclusions include CUDA, Shortcut 2 and recoloring. Saturation degree (SD) and incidence degree (ID) '
     'update priorities as coloring proceeds and would require a different dependency model from our fixed DAG.', 'caption')

next_page()
header('Evidence', 'Correctness and measurement')
para('Hand case and independent checks', 'h2')
para('For the path 0–1–2–3 in FF order, ordinary JP commits each vertex separately and produces '
     '[0, 1, 0, 1]. After vertex 0 commits, vertex 1’s mask excludes color 0, so V2 can commit '
     'vertices 1 and 2 together. Tests compare the exact priority order, SDL levels, and color vector '
     'with serial V0. The edge checker validates the project kernels and every ColPack result.')
para('A vertex removed in SDL has at most its then-current degree in higher-priority neighbors, '
     'including neighbors in its removal batch. The greatest minimum degree encountered is the '
     'degeneracy, so reverse-batch greedy coloring needs at most degeneracy + 1 colors.')
for line_text in validation_lines:
    para(escape(line_text), 'caption')
para('Machine and run protocol', 'h2')
table([['Field', 'Recorded value'], ['CPU', cpu_name], ['Physical cores / logical CPUs', f'{physical} / {logical}'],
       ['Memory and OS', f'{ram} / {system}'], ['Compiler and flags', f'{gcc} / {flags}'],
       ['Affinity', f'OMP_PROC_BIND={binding}, OMP_PLACES={places}'],
       ['Measured teams / primary', f'{threads_text} / {primary}']], [155, 340])
timing = ', '.join(map(str, samples)) or 'unavailable'
warmup_text = ', '.join(map(str, warmups)) or 'unavailable in recorded CSV'
para(escape(f'{run_label}. {raw_count:,} timed samples across {data_count} graph inputs. Observed timed repeats '
            f'per configuration: {timing}. Warm-ups per configuration: {warmup_text}. Project seeds: {seeds}.'))
para(escape(f'Flagged oversubscribed samples: {over_rows}. Skipped oversubscribed teams: {", ".join(skipped) or "none recorded"}. '
            'Scaling plots omit flagged samples. When topology is exposed, thread counts beyond physical cores should be interpreted as logical-thread scaling.'))
para('Both implementations ingest and clean graphs outside the clocks. The total is ordering plus coloring. '
     'Coloring includes kernel initialization and synchronization. GMMP’s coloring call includes its local '
     'reordering, partitioning, allocation and repair. Graph I/O, checking and our output are excluded.')

next_page()
header('Results', 'ColPack and V0 comparisons')
matrix = [['Graph / order (V3)', 'n / m', 'Color / total ms', 'ColPack', 'CP C / T ×', 'V0 C / T ×', 'V0 E %']]
for order, row in case_rows:
    matrix.append([f'{graph_name(row["graph"])} / {order.upper()}', f'{int(row["n"]):,} / {int(row["m"]):,}',
                   f'{number(row,"t_color_median_ms")} / {number(row,"t_total_median_ms")}',
                   row.get('baseline_colpack') or '—',
                   f'{number(row,"speedup_vs_colpack_color")} / {number(row,"speedup_vs_colpack_total")}',
                   f'{number(row,"speedup_vs_v0_color")} / {number(row,"speedup_vs_v0_total")}',
                   f'{float(row["efficiency_vs_v0_color"])*100:.0f}' if row.get('efficiency_vs_v0_color','') != '' else '—'])
table(matrix, [117, 81, 72, 52, 65, 65, 43])
para(f'Table 1. Median V3 performance at P={primary}. C = coloring, T = ordering plus coloring. '
     'Speedup divides the matching baseline median by the project median. Efficiency is V0 coloring speedup / P. '
     'A dash marks an unavailable pair.', 'caption')
figure('speedup', 385, 'Figure 1. V3 LDF scaling against LF-D1 and V0. Each ratio uses matched graph and seed settings.')
qmatrix = [['Graph / order', 'Project colors', 'Serial ColPack colors', 'Parallel external colors']]
for order, row in case_rows:
    graph = row['graph']
    ref = find(graph, order, COLPACK[order], '1')
    omp = find(graph, order, GMMP[order], primary, 'library') if order in GMMP else None
    qmatrix.append([f'{graph_name(graph)} / {order.upper()}', quality(row), quality(ref), quality(omp)])
table(qmatrix, [151, 97, 124, 123])
para('Table 2. Distinct colors or observed ranges for matched ordering families. '
     'Parallel external data use GMMP-LF for LDF and GMMP-NT for FF. Full runtime, IQR, quality and throughput tables accompany the report.', 'caption')

next_page()
header('Discussion', 'Work, depth and color quality')
figure('frontiers', 375, 'Figure 2. Commit widths for measured path and grid cases. The y-axis is logarithmic.')
if sdl:
    para(f'On {escape(graph_name(main_graph))} with SDL, V3 took {number(sdl,"t_color_median_ms")} ms in '
         f'{number(sdl,"rounds",0)} rounds. V1 took {number(scan,"t_color_median_ms")} ms, and '
         f'V2 took {number(shortcut,"t_color_median_ms")} ms in {number(shortcut,"rounds",0)} rounds. '
         f'Peeling and priority sorting took {number(serial,"t_order_median_ms")} ms in V0 '
         f'and {number(sdl,"t_order_median_ms")} ms in V3. Early commits can reduce depth while masks still cost CPU work.')
if deep and deep_short:
    para(f'The FF path used {number(deep,"rounds",0)} V3 rounds with a maximum width of '
         f'{number(deep,"width_max",0)}, compared with {number(deep_short,"rounds",0)} V2 rounds. '
         f'V3 recorded {number(deep,"barriers",0)} synchronization points. '
         'Narrow rounds leave little work to amortize barriers.')
if ldf:
    graph = ldf['graph']
    pair = find(graph, 'ldf', GMMP['ldf'], primary, 'library')
    natural = find(graph, 'ff', GMMP['ff'], primary, 'library')
    natural_project = find(graph, 'ff', 'v3')
    para(f'On {escape(graph_name(graph))}, V3 LDF reached {number(ldf,"speedup_vs_colpack_total")}× total speedup '
         f'over LF-D1 and {number(ldf,"speedup_vs_v0_total")}× over V0. V3 / GMMP-LF kernel throughput '
         f'was {number(ldf,"throughput_mvertices_s")} / {number(pair,"throughput_mvertices_s")} Mvertices/s. '
         f'Under FF, the V3 / GMMP-NT pair was {number(natural_project,"throughput_mvertices_s")} / '
         f'{number(natural,"throughput_mvertices_s")} Mvertices/s.')
    quality_orders = ', '.join(f'{key.upper()} {quality(find(graph,key,"v0","1"))}' for key in COLPACK)
    para(f'Project colors on this same graph were {quality_orders}. Equal order-family labels still permit different '
         'tie-breaks or peel conventions. ColPack RANDOM chooses its own seed. The color-count and timing comparisons '
         'therefore describe implementations of the same ordering families.')
attachment = find('pa_medium', 'ldf', 'v3') or find('pa_small', 'ldf', 'v3')
if attachment:
    para(f'The attachment input reached degree {int(attachment["max_degree"]):,} and maximum predecessor '
         f'count {number(attachment,"max_predecessors",0)} under LDF. These measure potential imbalance and counter pressure.', 'caption')
if road:
    para(f'RoadNet-PA LDF used {quality(road)} colors and V3 reached {number(road,"speedup_vs_colpack_total")}× '
         'total speedup against LF-D1. Road and email results are tabulated separately from synthetic inputs.', 'caption')
para('Conclusion and limits', 'h2')
para('V3 avoids rescanning blocked vertices, whereas V2 can reduce dependency depth. A hub can concentrate '
     'adjacency work and atomic updates on a counter. Degree and predecessor counts are proxies, and the '
     'timings do not isolate atomic contention. Narrow frontiers make fixed synchronization more visible.')

next_page()
header('References and disclosure', 'Sources and attribution')
para('[1] G. Alabandi and M. Burtscher. Improving the Speed and Quality of Parallel Graph Coloring. '
     'ACM Transactions on Parallel Computing 9(3), Article 10, 2022. '
     '<link href="https://doi.org/10.1145/3543545" color="#176b6b">doi.org/10.1145/3543545</link>.')
para('[2] A. H. Gebremedhin, D. Nguyen, M. A. Patwary and A. Pothen. ColPack: Graph Coloring Software for '
     'Derivative Computation and Beyond. ACM Transactions on Mathematical Software 40(1), Article 1, 2013. '
     'Pinned source at <link href="https://github.com/CSCsw/ColPack" color="#176b6b">github.com/CSCsw/ColPack</link>. '
     f'Commit <font name="Mono" size="8">{escape(commit)}</font>.')
para('[3] A. H. Gebremedhin and F. Manne. Scalable Parallel Graph Coloring Algorithms. Concurrency: Practice and '
     'Experience 12(12), 1131–1146, 2000.')
para('[4] M. T. Jones and P. E. Plassmann. A Parallel Graph Coloring Heuristic. SIAM Journal on Scientific Computing '
     '14(3), 654–669, 1993.')
para('[5] Stanford Network Analysis Project. <link href="https://snap.stanford.edu/data/roadNet-PA.html" color="#176b6b">'
     'Pennsylvania road network</link> and <link href="https://snap.stanford.edu/data/email-EuAll.html" color="#176b6b">'
     'email-EuAll</link>. Cleaned by treating recorded arcs as undirected and removing duplicates and loops.')
para('[6] ECL-GC reference source. <link href="https://cs.txstate.edu/~burtscher/research/ECL-GC/" color="#176b6b">'
     'Texas State University</link>. The submitted CPU implementation was written independently from the paper description.')
para('AI Assistance Disclosure', 'h2')
para('Codex assisted with the implementation, fixtures, scripts, ColPack wrapper, report and slides. '
     'The team ran the HP laptop benchmarks and validation reported here. AI_LOG.md records the '
     'representative instructions, implementation decisions and prior workspace verification.')
contributions = [(member, member.get('contribution', '').strip()) for member in members]
contributions = [(member, contribution) for member, contribution in contributions
                 if contribution and contribution != 'Add verified student contribution']
if contributions:
    para('Member contributions', 'h2')
    for member, contribution in contributions:
        para(escape(f"{member['name']} ({member['roll']}) · {contribution}"))


report = SimpleDocTemplate(str(args.output / 'report.pdf'), pagesize=A4, rightMargin=44, leftMargin=44,
                          topMargin=56, bottomMargin=52, title='Parallel graph coloring on CPUs',
                          author=team['group'])
report.build(story, onFirstPage=footer, onLaterPages=footer)

# The guide requests a PDF deck. Preserve vector text and use measured charts.
W, H = 960, 540
slide = canvas.Canvas(str(args.output / 'presentation.pdf'), pagesize=(W, H))
slide.setTitle('Parallel graph coloring on CPUs')
slide.setAuthor(team['group'])


def stext(text, x, y, size=19, font='Body', color=ink, width=845, leading=None):
    leading = leading or size * 1.35
    block = Paragraph(text, style('slide', font, size, leading, color, after=0))
    _, height = block.wrap(width, 1000)
    block.drawOn(slide, x, y-height)
    return y-height


def frame(number, title, subtitle=None):
    slide.setFillColor(white)
    slide.rect(0, 0, W, H, fill=1, stroke=0)
    slide.setStrokeColor(line)
    slide.line(55, 46, W-55, 46)
    slide.setFillColor(muted)
    slide.setFont('Body', 10)
    slide.drawString(55, 27, f'CS-3006  /  {group}  /  {section}')
    slide.drawRightString(W-55, 27, f'{number} / 7')
    stext(title, 55, 484, 34, 'Bold', navy)
    if subtitle:
        stext(subtitle, 56, 426, 16, 'Body', muted)


def item(y, heading, body, x=56, width=830):
    stext(heading, x, y, 20, 'Bold', teal, width)
    return stext(body, x, y-31, 18, 'Body', ink, width)-21


def slide_image(name, x, top, width, max_height):
    path = plots / f'{name}.png'
    if not path.is_file():
        stext('Plot unavailable for this run.', x, top)
        return
    image = ImageReader(str(path))
    iw, ih = image.getSize()
    scale = min(width/iw, max_height/ih)
    slide.drawImage(image, x, top-ih*scale, width=iw*scale, height=ih*scale, mask='auto')


slide.setFillColor(navy)
slide.rect(0, 0, W, H, fill=1, stroke=0)
pale = colors.HexColor('#b8e0dc')
stext('CS-3006  /  FALL 2026  /  PAPER 19', 60, 465, 16, 'Bold', pale)
stext('Parallel graph coloring<br/>on CPUs', 58, 400, 53, 'Bold', white, leading=63)
stext('Dependency shortcuts, vertex ordering and active frontiers', 62, 241, 21, 'Body', pale)
stext(escape(f"{team['group']} · {team['section']}"), 62, 133, 15, 'Bold', white)
y = 102
for member in members:
    y = stext(escape(f"{member['name']} · {member['roll']}"), 62, y, 13, 'Body', white)-3
slide.showPage()

frame(2, 'The paper and our CPU scope', 'Alabandi & Burtscher · ACM TOPC 9(3), Article 10, 2022')
y = item(371, 'Graph coloring', 'Adjacent vertices receive different colors. Greedy quality depends on which vertices go first.')
y = item(y, 'ECL-GC', 'The paper’s two shortcuts remove dependencies while preserving JP-LDF colors. Its two post-processing '
         'heuristics can reduce the highest color.')
item(y, 'CPU experiment', 'Reproduce JP and Shortcut 1 with OpenMP. Compare LDF, batch SDL and seeded random, with FF as a depth '
     'stress case. Use the paper’s ColPack LF-D1 and GMMP-NT baselines.')
slide.showPage()

frame(3, 'Vertex priorities and SDL peeling', 'Cleaned CSR gives each graph the same input for every kernel.')
y = item(365, 'Orient each edge', 'A higher-priority endpoint is a predecessor. V0 visits vertices in descending order and assigns '
         'the smallest color missing among its predecessors.')
y = item(y, 'LDF, random and FF', 'Use degree with a deterministic tie-break, seeded hash, or input vertex ID respectively.')
item(y, 'SDL weighting', 'Remove the entire minimum current-degree bucket. Atomically decrement surviving neighbors, '
     'then move touched vertices between buckets. Later batches receive higher priority.')
slide.showPage()

frame(4, 'Two ways to reduce waiting and work')
y = item(393, 'V1 and V1b measure the cost of scanning', 'V1 scans all IDs each round. V1b compacts the uncolored IDs. '
         'Both wait until every predecessor is colored.')
y = item(y, 'V2 · Shortcut 1', 'Read a stable 64-bit mask snapshot. Commit a lowest candidate early if every uncolored '
         'predecessor excludes it. High predecessor counts fall back to ordinary JP.')
item(y, 'V3 · Active frontier', 'Color ready vertices, decrement successor counters and locally queue the transition to zero. '
     'A prefix sum merges queues. Barriers publish colors and queue contents.')
slide.showPage()

frame(5, 'Validation and measurement', 'Every compared configuration uses the same cleaned graph.')
y = item(370, 'Priority and color agreement', escape(validation_lines[0]))
y = item(y, 'Machine', escape(f'{cpu_name}. {logical} available logical CPUs. '
         f'Measured teams: {threads_text}. Primary P={primary}.'))
item(y, 'Timing and correctness', f'{raw_count:,} timed samples across {data_count} inputs. '
     'Report coloring and ordering-plus-coloring separately. The edge checker validates ColPack.')
slide.showPage()

frame(6, f'Results at P={primary}', 'External speedups use matched ColPack ordering families.')
slide_image('speedup', 55, 395, 532, 315)
if ldf:
    x = 590
    y = item(365, 'LDF comparison',
             escape(f'{graph_name(ldf["graph"])}. V3 total speedup: '
                    f'{number(ldf,"speedup_vs_colpack_total")}× vs LF-D1 and '
                    f'{number(ldf,"speedup_vs_v0_total")}× vs V0.'), x, 312)
    if sdl and shortcut:
        item(y, 'SDL dependency rounds',
             f'V2 used {number(shortcut,"rounds",0)} rounds. V3 used {number(sdl,"rounds",0)} rounds.', x, 312)
slide.showPage()

frame(7, 'Quality, limits and live demo')
if ldf:
    color_text = ', '.join(f'{key.upper()} {quality(find(ldf["graph"],key,"v0","1"))}' for key in COLPACK)
    y = item(394, 'Ordering and color quality', escape(f'On {graph_name(ldf["graph"])}, project color counts were '
             f'{color_text}. See the report for matched ColPack counts.'))
else:
    y = item(394, 'Ordering and color quality', 'See the color counts in the recorded results.')
y = item(y, 'OpenMP costs', 'DAG depth increases round synchronization. High-degree vertices can concentrate '
         'adjacency work. SDL adds peeling and a priority sort.')
item(y, 'Live demonstration', 'Run scripts/demo.sh to verify the P4 vector and call the available ColPack baselines. '
     'The report and AI_LOG.md disclose AI assistance.')
slide.showPage()
slide.save()
