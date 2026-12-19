# Test layout

Tests are grouped by ownership and dependency:

```text
tests/core/            reusable campaign-core behavior and contracts
tests/benchmarks/      benchmark-core and benchmark-package contracts
tests/evals/           active eval adapter, collector, and boundary tests
tests/integration/     loading real package manifests together
```

Core tests must not import a concrete campaign, eval, or archived package.
Benchmark, eval, and integration tests may depend on active packages.

## Running tests

```bash
pytest
pytest tests/core
pytest tests/benchmarks
pytest tests/evals
pytest tests/integration
```
