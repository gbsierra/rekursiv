# Definitions

Typed dataclasses and YAML loaders for declarative Rekursiv manifests. This
subpackage only parses and validates declarations — it does not execute native
workloads.

| Module | Owns |
| --- | --- |
| `manifest.py` | `CampaignManifest` and `load_campaign_manifest()` (`rekursiv.campaign.v1`) |
| `eval.py` | `EvalDefinition`, `TreatmentDefinition`, and treatment binding types |
| `campaign_loaders.py` | `load_eval()`, `load_treatment()`, and `load_input_refs()` |
| `inputs.py` | `InputRef` declarations |
| `integrations.py` | `IntegrationSpec` declarations |
| `native.py` | `NativeRuntimeTarget` specs |
| `prompt_profiles.py` | `ResolvedPromptProfile` and `load_prompt_profile()` |
