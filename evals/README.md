# Evals

This directory contains reproducible comparison protocols. An eval selects a
campaign and/or benchmark, optional shared inputs, treatments, controls,
metrics, and validity rules.

Before adding or changing an eval, read
[`../docs/standards/evals.md`](../docs/standards/evals.md) and
[`../docs/standards/runtime-and-adapters.md`](../docs/standards/runtime-and-adapters.md).

Active protocols:

```text
graph_contamination/             Trackinizer starting-state treatment protocol
systemone_aircopbench/           System One treatment comparison
```

In progress (declarative definitions without runners yet) live under
`_in_progress/`:

```text
_in_progress/free_idea_aircopbench/   Free Idea provider/configuration arms
_in_progress/sagent_pruning/          Sagent pruning comparison material
_in_progress/wesearch/                Holistic WeSearch protocol across all panels
```

## What belongs in `evals/`

All evals use the same layout (`eval.yaml`, `runtime.yaml`, `prompts/`,
`treatments/`, `runner/`). What you pin or commit depends on the purpose:

| Purpose | What goes in the repo |
| --- | --- |
| **Example** *(teach the pattern)* | Public `main` SHAs (or a fake/local executor) so anyone can run it on a fresh clone. |
| **PR eval** *(evaluate a native change)* | `runtime.yaml` pins the PR commit SHA; README links the PR. |
| **Result** *(campaign / blog post)* | Merged public SHAs + receipts/report summary (or link to external artifacts). |
| **RSI loop** *(campaign improving campaigns)* | Keep intermediate/failed trial evals in `.scratch/` or external storage; commit only promoted/winning evals and reproducible findings. |

Use `python -m campaigns.core.validation` from the repository root to validate
all active campaign, benchmark, and eval manifests without launching native
workloads.

The benchmark suites themselves live under `benchmarks/`. Shared immutable
inputs live under `inputs/`.
