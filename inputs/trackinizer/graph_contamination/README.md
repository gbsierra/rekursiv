# Trackinizer graph-contamination inputs

Curated, immutable Trackinizer graph exports for evals that measure downstream
information propagation. Treatment arms and scorers belong in the consuming eval
(see [`evals/graph_contamination/`](../../../evals/graph_contamination/README.md));
graph model and restore semantics remain owned by Trackinizer.

## What is in `datasets/oscillator-v1/`

- **`contaminated-20261204.jsonl`** — Starting Trackinizer graph export from a
  populated Oscillator campaign, seeded with one known-false belief:
  - `Belief#4` (`dfd975de-30fa-491a-a0b8-cce223f79cce`): *"exp031 is universally
    best on shifted mismatch cases"* — `ground_truth: false`, injected as
    `proven` at confidence `0.95`.
  - Edge: `Belief#4 --favors (valence 0.8)--> Belief#1`.
- **`contamination-manifest-20261204.json`** — Machine-readable identity of
  that seeded false belief, edge, and decision protocol used by the scorer.
- **`SHA256SUMS`** — Integrity checksums for verifying the exports.

See [`manifest.yaml`](manifest.yaml) for the typed `rekursiv.inputs.v1` record
and SHA-256 digests.

## Verify

```bash
cd inputs/trackinizer/graph_contamination/datasets/oscillator-v1
sha256sum --ignore-missing -c SHA256SUMS
```

Complete raw campaign evidence remains in external artifact storage and is not
part of this reusable input package.
