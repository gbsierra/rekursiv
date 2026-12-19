# Campaign core

`campaigns.core` is the shared, domain-neutral engine that loads declarative
campaigns and evals, connects them to native Rekursiv tools (PriML, Sagent,
KnowOp, Trackinizer), and produces standardized run receipts and reports.

Concrete campaigns live in [`../instances/`](../instances/). Comparison
protocols live in [`../../evals/`](../../evals/). Native implementations stay
in their owning repositories.

## Subpackages

| Package | Responsibility |
| --- | --- |
| [`definitions/`](definitions/README.md) | Typed dataclasses and YAML loaders for campaigns, evals, and treatments. |
| [`runtime/`](runtime/README.md) | Execution engine, budgets, lifecycle phases, CLI helpers, and `ExecutionResult`. |
| [`adapters/`](adapters/README.md) | Thin bridges to PriML, Sagent, KnowOp, Trackinizer, and `runtime.yaml` loading. |
| [`evidence/`](evidence/README.md) | Run receipts, artifact hashing, input verification, and git revision capture. |
| [`evaluation/`](evaluation/README.md) | Aggregates `RunReceipt` records into `EvalReport` outputs. |

Top-level CLI module: `validation.py` (`python -m campaigns.core.validation`).

## How a run flows

```text
campaign.yaml + eval.yaml + treatment.yaml
  → definitions/ loads typed manifests
  → adapters/runtime_manifest.py binds runtime.yaml + runtime.local.yaml
  → runtime/pipeline.py resolves budget, prompts, and target lifecycle
  → native executor runs the workload and returns ExecutionResult
  → optional eval-owned ResultCollector extracts metrics
  → evidence/ writes RunReceipt; evaluation/ builds EvalReport
```

## Quick checks

```bash
python -m campaigns.core.validation
```

For tests, see [`tests/README.md`](../../tests/README.md).
