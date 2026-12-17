<div align="center">
  <font size="6"><strong>rekursiv</strong></font>
</div>

<p align="center">
  <img src="https://rekursiv.ai/assets/rekursiv-site-2/img/6c29253527aeeb36.svg" alt="Rekursiv AI" width="100" style="transform: translateX(-8px);">
</p>

<div align="center">
  <strong>Wonder? Test. Discover!</strong><br>
  <sub>Reproducible autonomous AI research.</sub>
</div>

<hr>

<p align="center">
  AI research is often an iterative process. A researcher proposes a change,
  runs an experiment, studies the result, and decides what to try next.<br>
  An autonomous research campaign does this loop with AI agents.
</p>

<p align="center">
  A campaign starts with a goal and starting point. Agents propose changes, run
  experiments, evaluate results, and use evidence to choose what to try next.<br>
  The campaign may produce an improved model, training recipe, software system,
  or a new research finding.
</p>

<p align="center">
  This repository makes campaigns reproducible so contributors can rerun them,
  compare variants, and improve the campaign process itself.
</p>

<p align="center">
  The <a href="https://rekursiv.ai/blog/craftax/">Craftax campaign</a> is a motivating
  example.
  AI agents ran thousands of experiments to improve a training recipe.<br>
  This repository is intended to make that kind of work portable beyond the
  original workspace.
</p>

## Vocabulary

### Campaigns and benchmarks

```text
Campaign   A reusable autonomous AI research program that improves a substrate.
Substrate  The target improved by a campaign, such as a PriML Craftax recipe.
Benchmark  A fixed measurement suite, potentially composed of multiple
           external benchmarks and controlled task panels.
```

### Evals and treatments

```text
Eval       A reproducible protocol for evaluating a campaign, a benchmark, or both.
Treatment  A system variant compared within an eval.
```

An eval is a reproducible comparison. It can run a campaign, run a benchmark,
or run a campaign and score its result with a benchmark.

A benchmark is a fixed measurement suite. It may combine tasks from multiple
sources and define how their scores are combined.

The benchmark owns its tasks, sources, scorers, and aggregation. The eval owns
what is being compared and under which treatments.

## How it fits the Rekursiv AI stack

This repository composes native capabilities without replacing them:

- [PriML](https://github.com/rekursiv-ai/priml) runs individual ML experiments,
  including training, evaluation, checkpoints, metrics, and artifacts.
- [Sagent](https://github.com/rekursiv-ai/sagent) provides agents, teams,
  prompts, tools, and journals.
- [KnowOp](https://github.com/rekursiv-ai/knowop) places jobs and records source
  snapshots.
- [Trackinizer](https://github.com/rekursiv-ai/trackinizer) provides research
  memory, graphs, evidence, experiments, and System One.

`rekursiv` supplies the campaign protocols, evaluation definitions, provenance,
receipts, and reports that connect these native systems at the campaign level.

> [!NOTE]
> The core provides reusable contracts and native bindings. Concrete campaign
> instances, benchmarks, and evals are layered on top of it.

## What this enables

### Level 1: Objective campaigns

A campaign improves a target system or substrate, such as a Craftax training
recipe.

### Level 2: Research-system improvement

`rekursiv` makes it possible to compare the systems used to run those campaigns.
Evals can test questions such as:

- Does `<implementation idea>` improve Trackinizer?
- Is Sagent better than `<alternative harness>` for a task?
- Does a PriML change improve Craftax?

Campaigns and holistic benchmarks provide the measurements and evidence for
these comparisons.

### Level 3: Process improvement

The same machinery can compare the models, harnesses, tools, memory systems,
evaluators, and campaign configurations used to conduct research.

The resulting improvement loop is:

```text
objective campaign
  → evaluate research-system treatments
  → improve the Rekursiv AI stack
  → evaluate better research procedures
  → run better objective campaigns
```

## Repository layout

```text
campaigns/core/       Reusable campaign protocols, native bindings,
                      execution, provenance, receipts, and reports.
campaigns/instances/  Concrete declarative campaign packages.
benchmarks/           Reusable measurement suites and benchmark references.
inputs/               Shared immutable inputs and acquisition manifests.
evals/                Comparison protocols combining campaigns, benchmarks,
                      inputs, and treatments.
docs/                 Architecture, migration plans, and research protocols.
tests/                Core contract, integration, and eval tests.
```
