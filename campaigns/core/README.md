# Campaign core

This package contains the reusable campaign-level runtime, definitions,
adapters, evidence, and evaluation helpers. Concrete campaigns belong under
[`../instances/`](../instances/).

The shared composition entry point is `campaigns.core.runtime.pipeline`:
`CampaignPackage` and `EvalPackage` load declarative packages, `RuntimeBinding`
holds operator-supplied identity, and `run_campaign()` applies treatments
through an injected native executor. Instances provide declarations; they do
not subclass or copy the runner.
