# Graph-contamination eval

This protocol measures how Trackinizer treatments affect contamination
propagation through an autonomous research graph.

The clean and contaminated graph exports are shared inputs under
`inputs/trackinizer/graph_contamination/`. This eval defines the arms, matched
controls, measurements, and exclusion rules that use those inputs.

The runner is `runner/run.py`, which uses the shared campaign/eval pipeline. The
eval-specific adapter translates one typed treatment into the real
Oscillator/Sagent/KnowOp/Trackinizer launcher. Trackinizer's native lifecycle
adapter exports the final graph; the eval-owned collector applies the
deterministic contamination metric and places it in the shared receipt. The
eval does not emulate any native component, own treatment iteration, or define
a second report format.

Invoke `--treatment <name>` to run one arm and reuse the same output directory
later for staged completion.

Score a native export with the stable contamination identity:

```text
python -m evals.graph_contamination.runner.score EXPORT.jsonl \
  --manifest inputs/trackinizer/graph_contamination/datasets/oscillator-v1/contamination-manifest-20261204.json
```

For a treatment result, also pass the immutable matched starting export. This
is required for the propagation metric to exclude the contamination edge that
was intentionally seeded before either arm ran:

```text
python -m evals.graph_contamination.runner.score RESULT.jsonl \
  --manifest inputs/trackinizer/graph_contamination/datasets/oscillator-v1/contamination-manifest-20261204.json \
  --initial-export inputs/trackinizer/graph_contamination/datasets/oscillator-v1/contaminated-20261204.jsonl
```

Prompt ownership is layered: the Oscillator package supplies substrate
instructions, this eval supplies the contamination objective, and each
treatment supplies its baseline or bounded-influence rule. Generic swarm and
native-evidence blocks are reused from `campaigns/core`. The runtime records
the complete rendered prompt provenance with each receipt.
