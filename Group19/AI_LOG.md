# AI-assistance disclosure

Codex generated the independent C++ implementation, test fixtures and harness, ColPack build and wrapper, benchmark pipeline, plots, technical report and slides. It executed tests and timings in a Linux workspace and preserved the raw evidence. The base paper and course guide were supplied by the student. ColPack is independently authored upstream software, pinned by commit, rebuilt unmodified through a separate Makefile. Its source is excluded from the submission archive.

Representative prompts and direction:

- The team provided a detailed implementation brief for a CPU-only OpenMP project with deterministic graph coloring, all four orderings, multiple kernels and exact equality against V0.
- The team relayed instructor feedback requiring several paper orderings, including LDF, more substantive parallel work, and a compared code from the paper. SDL peeling and the active-frontier kernel address implementation depth. ColPack supplies LF-D1 and GMMP-NT.
- The final request expanded the coding brief to include a rubric-aligned report, a 5–7 slide presentation, a packaged submission and a cross-machine run guide.

The delivered archive records workspace measurements. Each group member should reproduce the experiments, review the code and claims, and document their real contribution under the course's AI disclosure rules. Fill the team roster in `data/team.json` and rebuild the PDFs with `scripts/build_documents.py`. Keep this disclosure with the submission.

During the audit, Codex verified all serial and parallel ColPack modes, added paired baselines for both timed regions, repaired the data-driven report pipeline, and verified the clean package and local rerun instructions.
