# Evaluation

Aggregation of `RunReceipt` records into comparison reports.

| Module | Owns |
| --- | --- |
| `reports.py` | `EvalReport`, `build_report()`, and `write_report()` |

Reports derive the primary metric and direction from the typed `EvalDefinition`
— they do not hardcode eval-specific metric names or ignore invalid/incomplete
runs.
