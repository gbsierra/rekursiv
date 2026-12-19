# Oscillator campaign

This package defines an autonomous campaign that improves PriML's native
Oscillator workload. Treatment comparisons (such as baseline versus bounded
influence) live in evals that consume this campaign.

The campaign prompt and skill are now explicit package inputs:

- [`prompts/campaign.md`](prompts/campaign.md) is the objective and operating
  contract for the swarm.
- [`skills/record-experiment/SKILL.md`](skills/record-experiment/SKILL.md)
  describes the campaign-specific evidence procedure.
- [`inputs/manifest.yaml`](inputs/manifest.yaml) names the reusable context and
  graph inputs supplied by the operator.
- [`campaign.yaml`](campaign.yaml) selects the native PriML parent contract.
- [`candidate-catalog.yaml`](candidate-catalog.yaml) defines valid native
  recipes and the evidence required for new child candidates.

PriML owns the Oscillator experiment, scoring, and artifacts. Sagent, KnowOp,
and Trackinizer remain native stack dependencies. Runtime host, repository
revisions, and Trackinizer targets are supplied by the operator/runtime
manifest when an eval runs this campaign.

Validate the package without launching a swarm:

```bash
python -m campaigns.core.validation
```
