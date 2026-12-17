# Test layout

Tests are grouped by ownership and dependency rather than by migration phase.

```text
tests/core/            reusable campaign-core behavior
tests/integration/     loading real package manifests together
tests/evals/           campaign/eval composition contracts
tests/_archive/        historical checks for legacy APIs
```

Core tests must not import a concrete campaign or an archived package.
Integration and eval tests may depend on active instances, evals, and
benchmarks. Compatibility tests preserve old imports only while migration is
in progress; they are not part of the long-term domain contract.
