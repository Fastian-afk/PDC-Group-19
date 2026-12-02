# Run, compare and submit

## Ubuntu or Ubuntu on WSL2

Work in the Linux filesystem for consistent build and input I/O. In WSL2 you can copy the downloaded ZIP from `/mnt/c/Users/<Windows user>/Downloads/` to your Linux home before extracting it. Each team member should use a distinct results folder or run on their own machine.

```bash
sudo apt update
sudo apt install -y build-essential git curl gzip unzip python3 python3-matplotlib   python3-reportlab fonts-dejavu-core ripgrep util-linux
unzip PDC_B_Group19.zip
cd Group19
nproc
lscpu
PDC_THREADS="1 2 4 8 16" scripts/reproduce_all.sh results/local full
```

The script builds with GCC and OpenMP, checks the pinned unmodified ColPack checkout, runs release and sanitizer suites, verifies SNAP inputs with SHA-256, and benchmarks synthetic and available real graphs. If the network is unavailable, it uses verified cached inputs and records missing comparators or datasets. Native runs attempt LeakSanitizer first. If the process tracer is blocked, it logs the failure and retries with leak detection disabled while ASan and UBSan stay active. TSan uses the GCC OpenMP synchronization bridge and logs any runtime skip. A genuine sanitizer report stops the run and leaves its partial results directory with the failing log.

The default thread request is 1, 2, 4, 8 and 16, plus the visible physical-core count when known and at most 16. Setting `PDC_THREADS` supplies the exact requested counts. The harness runs the small suite at all supported counts and records the remaining counts as `SKIPPED_OVERSUBSCRIBED` in `thread_plan.csv`. Medium repeats V3 and GMMP scaling at the other counts in addition to the primary complete matrix. Large and real suites use the primary count. Explicit requests via `run_bench.sh` above `nproc` are labeled `OVERSUBSCRIBED`. Keep these out of scaling conclusions. Counts beyond visible physical cores can use SMT and share execution and cache resources. In WSL2, the reported topology is the Linux guest's view.

Keep the power mode, affinity, and background workload consistent when comparing machines. If WSL2 exposes fewer than 16 CPUs, the pipeline will skip the 16-thread run and still generate the PDFs. The full profile can take several minutes or longer on a slower CPU. `GCOLOR_TIMEOUT=900` raises the per-configuration limit from 300 seconds. The `quick` profile runs the smaller benchmark matrix and builds a valid reduced-evidence report.

## Save and compare your measurements

```bash
ls results/local/raw/bench_*.csv
cat results/local/thread_plan.csv
python3 scripts/compare_machines.py results/tables/performance.csv   results/local/tables/performance.csv results/local/comparison.csv
tar -czf ../Group19-local-evidence.tar.gz -C results local
```

The tar archive retains raw timed samples, frontier widths, environment details, tests and the generated analyses. Keep it separately from the clean submission ZIP. Send teammates their own rerun `tables/performance.csv` files and `machine_info.txt` files for matched comparisons. Cross-machine `reference_over_local` above 1 means the local median coloring time was lower. The script joins on cleaned graph size, ordering, method, seed, schedule, and thread count.

| Result | Meaning |
|---|---|
| `t_order_median_ms`, `t_color_median_ms`, `t_total_median_ms` | Ordering, coloring, and ordering-plus-coloring medians. Each sample's total is the sum of its two stages. |
| `speedup_vs_colpack_color`, `speedup_vs_colpack_total` | Matched serial ColPack median divided by our median. Match LF-D1 to LDF, SL-D1 to SDL, R-D1 to R, and NAT-D1 to FF. |
| `speedup_vs_v0_color`, `speedup_vs_v0_total`, `efficiency_vs_v0_*` | Own serial-reference scaling and speedup divided by the thread count. |
| `speedup_vs_gmmp_*`, `throughput_mvertices_s` | Same-thread, same-order family GMMP ratios and millions of vertices colored per second. |
| `colors_min`, `colors_max`, `rounds`, `width_*` | Observed valid color range, depth, and available work per synchronized round. |
| `*_iqr_ms`, `*_min_ms`, `*_max_ms` | Middle-half spread and extremes. Use IQR with the median when discussing variance. |

A blank ratio means a matching eligible baseline was unavailable. Benchmark samples record cleaned (n,m), per-run times and checker status. OpenMP workers are pinned close by default, using core places where topology is exposed. The frontiers, runtimes, quality, scaling and SDL figures are in `results/local/plots/`.

To run a focused check with one graph:

```bash
make -j4
source scripts/affinity.sh
src/gcolor --graph data/small/p4.edge --order ff --algo v3 --threads 4 --check
scripts/demo.sh
```

The FF P4 test returns colors `0 1 0 1`. V3 uses four rounds and V2 three. The demo tests vector agreement and calls each installed ColPack mode.

## Update the roster, rebuild the PDFs and package

```bash
nano data/team.json
nano demo-links
python3 scripts/build_documents.py --results-dir results/local
make package RESULTS_DIR=results/local
unzip -t ../PDC_B_Group19.zip
```

In `data/team.json`, verify `group` and `section`. Give each member a `name`, `roll`, `email` and `contribution`, and clear `roster_note` once complete. Each member should record their real work. In `demo-links`, add the required recording and repository URLs when available. The PDF builder reads the selected run and updated team metadata. Submit the new `../PDC_B_Group19.zip`. Changing the roster or links does not require repeating benchmarks.
