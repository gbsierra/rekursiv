# Adapters

Thin translation boundaries between `campaigns.core` and the native Rekursiv
repositories. Native implementations remain in their owning repos.

| Module | Owns |
| --- | --- |
| `runtime_manifest.py` | `load_runtime_binding()` — loads `runtime.yaml` and expands `${KEY}` from `${REKURSIV_ROOT}` plus optional repo-root and sibling `runtime.local.yaml` |
| `priml.py` | PriML factory validation and CLI command construction |
| `sagent.py` | Sagent CLI argument helpers (`tool_args`) |
| `knowop.py` | KnowOp session submission, connection checks, and result parsing |
| `knowop_runtime.py` | Typed parsing for the `knowop:` section of `runtime.yaml` |
| `trackinizer.py` | `TrackinizerTarget` validation, probing, and `TrackinizerLifecycleAdapter` |
| `trackinizer_runtime.py` | Typed parsing for `trackinizer_targets:` in `runtime.yaml` |
| `trackinizer_deployment.py` | Local Trackinizer server startup/shutdown lifecycle |
