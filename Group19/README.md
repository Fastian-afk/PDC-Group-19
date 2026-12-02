# Parallel graph coloring on CPUs

**CS-3006 · Fall 2026 · Section B · Group 19 “Zero to One” · Paper 19**

Deterministic distance-1 coloring of cleaned undirected graphs. At a fixed priority, the four parallel kernels reproduce the complete serial greedy vector. The project evaluates how changing the priority changes the number of colors, how Shortcut 1 shortens dependencies, and how a ready queue avoids rescanning blocked vertices.

## Build and run

Tested with GCC 14.2.0 and libgomp on Debian 13. A GCC toolchain with C++17 and OpenMP, GNU Make, Bash and Python 3.8+ builds and tests the project. Matplotlib generates plots and ReportLab regenerates the PDFs. Git and network access fetch ColPack and curl/gzip fetch SNAP.
 
```bash
make -j4
make test
scripts/setup_colpack.sh
scripts/demo.sh
src/gcolor --graph data/small/p4.edge --order ff --algo v3 --threads 4 --check
# v3 ff n=4 m=3 colors=2 rounds=4 check=PASS equals_v0=YES
```

See [RUNGUIDE.md](RUNGUIDE.md) for prerequisites, benchmark recipes and cross-machine comparisons. `make clean` removes project executables and the ColPack build/install outputs. Generated graphs and downloaded datasets can be regenerated and are excluded from the distribution.

## Input and output

| Input | Representation |
|---|---|
| Edge list, default `.edge` | Line `n m`, then exactly `m` pairs of zero-based vertex IDs. `n` includes isolates. |
| Matrix Market, `.mtx` | Square coordinate matrix, one-based IDs. Pattern or weighted entries are treated as structural edges. |
| SNAP, `.snap` or `--format snap` | Two nonnegative IDs per row. `#` comments are ignored. IDs are remapped in ascending order. Isolates require a mentioned label. |

All inputs become unweighted, undirected CSR with sorted adjacency, 32-bit IDs and 64-bit offsets. Reversed duplicates and self-loops are removed. The CSV records cleaned graph size. `--colors-file` writes a color per line by vertex ID. `--priority-file` accepts a permutation of `0..n-1`, one rank per vertex with higher rank first. `--levels-file` records SDL peel levels and `--profile-file` records per-round committed vertex counts. For P4 with descending order 0, 1, 2, 3, vertex 0 takes color 0 and each subsequent vertex takes the opposite color of its single predecessor. The result is `0 1 0 1`. V3 takes four rounds. V2 commits vertices 1 and 2 together in its second round.

| Priority | Higher priority first |
|---|---|
| LDF | Higher original degree, then seeded hash, then smaller ID |
| SDL | Later minimum-degree removal level, then higher original degree, seeded hash, smaller ID |
| R | Higher seeded hash, then smaller ID |
| FF | Smaller ID |

SDL removes every vertex at the current minimum remaining degree together. Parallel workers apply atomic decrements to remaining neighbors and record the touched vertices in local queues. The coordinator relocates only touched vertices before computing the next minimum. Degrees in the ordering tie-break use the original CSR. The laboratory variant re-evaluates the global minimum every batch.

## Implementations and timing

- **V0** traverses the strict ordering once and assigns mex from predecessor colors. **V1** scans all IDs in synchronized rounds. **V1b** scans a compact list of uncolored IDs.
- **V2** adds the paper's Shortcut 1 to the compact scan. Its 64-bit masks prove when the current minimum candidate cannot be selected by an uncolored predecessor. Larger predecessor sets retain the ordinary JP readiness rule.
- **V3** maintains active predecessor counts and transitions only those vertices made ready by the last completed predecessor. The team merges queues using a prefix sum. Use `--schedule static|dynamic[:N]|guided|degree`.
- **External** ColPack LF-D1 uses serial DISTANCE_ONE with Largest First. The serial driver also runs Smallest Last, Random and Natural. The parallel driver uses GMMP-NT (global and local natural) and GMMP-LF (global and local largest-first). Both use identical cleaned input and pass the independent edge checker. External ordering tie-breaks and GMMP conflict repair can produce different valid vectors. See [DECISIONS.md](DECISIONS.md).

`t_order_s` includes key construction, sorting and SDL peeling when selected. `t_color_s` includes kernel initialization, its internal scratch and queue allocations, scheduling, synchronization and commits. Graph loading, CSR construction, top-level result-buffer allocation, equality oracle computation, checking and output are outside both clocks. ColPack is timed around its ordering and coloring API calls with the same wall clock. Its coloring call includes internal allocations, partitioning and repair, and its GMMP API emits one diagnostic line inside the call. `t_total_s` is their sum. Benchmarks take two warm-ups and ten measured samples per configuration, validate each run, and report median, IQR, min and max. Compare coloring speedup separately from order-plus-color speedup.

## Project files

- `src/`, `data/`, `scripts/` contain the implementation, hand fixtures, deterministic generators and experiments.
- `results/raw/`, `results/tables/`, and `results/plots/` contain recorded runs and derived results. The clean submission archive includes the summaries and plots.
- `report.pdf`, `presentation.pdf` and `demo-links` support the submission and defense.

The fixed-DAG approach excludes adaptive saturation degree (SD) and incidence degree (ID). CUDA, Shortcut 2, and the paper's recoloring heuristics are outside the CPU experiment. On deep DAGs, scan overhead can dominate. Queue merging and barriers persist even in V3, and current-degree bucket relocation and comparison sort remain serial in SDL. The upstream ColPack code and SNAP datasets are attributed in [AI_LOG.md](AI_LOG.md), [DECISIONS.md](DECISIONS.md) and the report.

**Attribution.** Alabandi and Burtscher, *Improving the Speed and Quality of Parallel Graph Coloring*, ACM TOPC 9(3), Article 10, 2022. The paper's CUDA ECL-GC implementation is referenced for context. The C++17 CPU kernels are independent implementations disclosed in [AI_LOG.md](AI_LOG.md). See [CHECKLIST.md](CHECKLIST.md) for deliverable traceability.

## Local results and submission

Start from a fresh extraction and install the Linux dependencies listed in [RUNGUIDE.md](RUNGUIDE.md). Run:

```bash
PDC_THREADS="1 2 4 8 16" scripts/reproduce_all.sh results/local full
```

The run saves the selected thread counts and hardware in `results/local/`, puts per-run CSVs and logs in `results/local/raw/`, regenerates the tables and plots, and builds both PDFs from that run. The small suite benchmarks all kernels at every eligible count. Medium adds V3 and both GMMP modes at non-primary counts. Large and real inputs use the primary count, normally four. Requested counts above nproc are recorded as skipped in `thread_plan.csv`. Explicit oversubscribed runs through `run_bench.sh` are flagged and omitted from speedup plots. The supplied PDFs illustrate the verification run. Replace that evidence with your team's measured run before submission.

| ColPack mode | CLI | Matched project ordering |
|---|---|---|
| LF-D1 | `ref-colpack-lf` | LDF |
| SL-D1 | `ref-colpack-sdl` | SDL |
| R-D1 | `ref-colpack-r` | R |
| NAT-D1 | `ref-colpack-ff` | FF |
| GMMP-NT | `ref-colpack-omp` | FF, same thread count |
| GMMP-LF | `ref-colpack-omp-lf` | LDF, same thread count |

**Primary speedup** is the same graph and order-family serial ColPack median divided by the project median. Separate ratios use coloring time and total ordering-plus-coloring time. **Internal speedup** uses V0 on the same graph, order, and seed. Efficiency is internal speedup divided by the thread count. The tables also compare the parallel GMMP modes at matched thread counts. ColPack's tie-breaks, smallest-last procedure, and Random seed can differ. The checker validates all colorings and reports the observed color counts. GMMP's total includes its global order and its coloring call. Local ordering inside that call, conflict repair, and the upstream diagnostic line are included in the reported kernel time.

Fill in `data/team.json` and `demo-links` and rebuild:

```bash
python3 scripts/build_documents.py --results-dir results/local
make package RESULTS_DIR=results/local
```

`../PDC_B_Group19.zip` includes source, hand fixtures, scripts, both PDFs, and the chosen run's compact tables, plots and provenance. The full benchmark data stays under your local run directory. Save it separately if you need to share it with your team or the instructor.

## AI Assistance Disclosure

Codex drafted and revised the C++ implementations, tests, ColPack wrapper, experiment scripts, plots, report and slides. It ran workspace checks and benchmarks during development. The group should report its own reruns, verify claims, and record its actual contributions. [AI_LOG.md](AI_LOG.md) records the workflow and attribution.
