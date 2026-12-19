# Runtime

Domain-neutral execution engine that runs declarative campaigns and evals
through injected native executors.

| Module | Owns |
| --- | --- |
| `pipeline.py` | `CampaignPackage`, `EvalPackage`, `RuntimeBinding`, `run_campaign()`, `require_target()` |
| `cli.py` | Generic CLI entrypoint plus shared `resolve_runtime_path()` and `select_treatments()` helpers |
| `budget.py` | `ExecutionBudget` normalization from `controls.resource_budget` |
| `lifecycle.py` | Target lifecycle phase runner (`preflight`, `prepare`, `restore`, `inspect`, `collect_artifacts`) |
| `capabilities.py` | Optional typed target capability protocols |
| `results.py` | `ExecutionResult`, `ResultCollector`, and receipt normalization |
| `execution.py` | Subprocess runner, timeout cleanup, and stdout log draining |
| `native.py` | Built-in `KnowOpExecutor` and `PriMLExecutor` bridges |
| `native_runtime.py` | Pinned native checkout/revision/import checks |
| `preflight.py` | Deployment and KnowOp topology preflight checks |
| `integrations.py` | Integration validation |

By default, runs wait for terminal native results. `--submit-only` is an
explicit opt-in for asynchronous submission and is not benchmark evidence.
