"""Generic campaign/eval composition primitives.

This module deliberately knows nothing about a particular substrate or agent
system.  Campaign instances and evals are declarative packages; native
repositories are invoked through an injected executor.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from campaigns.core.definitions.eval import EvalDefinition, TreatmentDefinition
from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.manifest import CampaignManifest, load_campaign_manifest
from campaigns.core.definitions.loaders import load_eval, load_input_refs
from campaigns.core.evaluation.reports import EvalReport, build_report
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.evidence.inputs import InputResolver, resolve_input
from campaigns.core.runtime.integrations import validate_integrations
from campaigns.core.adapters.trackinizer import (
    TrackinizerTarget,
    validate_trackinizer_target,
)


@dataclass(frozen=True, slots=True)
class CampaignPackage:
    """A loaded campaign instance and its package location."""

    root: Path
    manifest: CampaignManifest

    @classmethod
    def load(cls, path: Path) -> "CampaignPackage":
        path = path.expanduser().resolve()
        manifest_path = path / "campaign.yaml" if path.is_dir() else path
        return cls(manifest_path.parent, load_campaign_manifest(manifest_path))


@dataclass(frozen=True, slots=True)
class EvalPackage:
    """A loaded eval protocol and its package location."""

    root: Path
    definition: EvalDefinition

    @classmethod
    def load(cls, path: Path) -> "EvalPackage":
        path = path.expanduser().resolve()
        eval_path = path / "eval.yaml" if path.is_dir() else path
        return cls(eval_path.parent, load_eval(eval_path))


@dataclass(frozen=True, slots=True)
class RuntimeBinding:
    """Operator-supplied runtime identity, separate from campaign metadata."""

    values: Mapping[str, str] = field(default_factory=dict)
    native_overrides: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    native_args: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    trackinizer: TrackinizerTarget | None = None
    trackinizer_targets: Mapping[str, TrackinizerTarget] = field(default_factory=dict)

    def trackinizer_for(self, treatment: TreatmentDefinition) -> TrackinizerTarget | None:
        """Resolve the treatment's Trackinizer deployment, failing closed."""
        if treatment.trackinizer_target is None:
            return self.trackinizer
        target = self.trackinizer_targets.get(treatment.trackinizer_target)
        if target is None:
            raise ValueError(
                f"no Trackinizer target named {treatment.trackinizer_target!r} is configured"
            )
        return target


@dataclass(frozen=True, slots=True)
class CampaignContext:
    """Resolved campaign instructions passed to a native executor."""

    prompt: str
    skills: tuple[Path, ...]
    changes: Mapping[str, object]
    integrations: tuple[IntegrationSpec, ...] = ()
    trackinizer: TrackinizerTarget | None = None
    environment: Mapping[str, str] = field(default_factory=dict)


class NativeExecutor(Protocol):
    """Boundary implemented by a native-stack launcher or integration."""

    def execute(
        self,
        *,
        campaign: CampaignPackage | None,
        evaluation: EvalPackage,
        treatment: TreatmentDefinition,
        runtime: RuntimeBinding,
        context: CampaignContext,
    ) -> RunReceipt: ...


@dataclass(frozen=True, slots=True)
class CampaignExecution:
    """Receipts and the deterministic report for one eval invocation."""

    evaluation: EvalPackage
    receipts: tuple[RunReceipt, ...]
    report: EvalReport


def run_campaign(
    *,
    evaluation: EvalPackage,
    executor: NativeExecutor,
    campaign: CampaignPackage | None = None,
    runtime: RuntimeBinding | None = None,
    treatments: Sequence[TreatmentDefinition] | None = None,
    receipt_dir: Path | None = None,
    input_resolver: InputResolver | None = None,
    treatment_environment: Callable[[TreatmentDefinition], Mapping[str, str]] | None = None,
    require_all_treatments: bool = True,
) -> CampaignExecution:
    """Run an eval through an injected native executor.

    The function only composes declarations, treatments, and receipts.  It
    does not know how PriML, Sagent, KnowOp, Trackinizer, or a benchmark runs.
    A campaign is optional so benchmark-only evals use the same pipeline.
    """
    definition = evaluation.definition
    selected = tuple(treatments or definition.treatments)
    if not selected:
        selected = (TreatmentDefinition("default", "Default evaluation treatment"),)
    if campaign is None and definition.campaign is not None:
        raise ValueError("campaign package is required for an eval that references a campaign")
    binding = runtime or RuntimeBinding()
    input_digests = _verify_declared_inputs(campaign, evaluation, input_resolver)
    receipts_list: list[RunReceipt] = []
    for treatment in selected:
        target = binding.trackinizer_for(treatment)
        if target is not None:
            validate_trackinizer_target(target)
        context = _context_for(campaign, treatment, target, treatment_environment)
        receipt = executor.execute(
            campaign=campaign,
            evaluation=evaluation,
            treatment=treatment,
            runtime=binding,
            context=context,
        )
        receipt = replace(
            receipt,
            input_digests={**input_digests, **dict(receipt.input_digests)},
        )
        if receipt_dir is not None:
            destination = receipt_dir.expanduser().resolve()
            destination.mkdir(parents=True, exist_ok=True)
            receipt.write(destination / f"{treatment.name}.json")
        receipts_list.append(receipt)
    receipts = tuple(receipts_list)
    return CampaignExecution(
        evaluation=evaluation,
        receipts=receipts,
        report=build_report(
            definition, receipts, require_all_treatments=require_all_treatments
        ),
    )


def _verify_declared_inputs(
    campaign: CampaignPackage | None,
    evaluation: EvalPackage,
    resolver: InputResolver | None,
) -> dict[str, str]:
    """Verify campaign/eval inputs before any native treatment runs."""
    refs = list(evaluation.definition.inputs)
    if campaign is not None:
        refs.extend(load_input_refs(campaign.manifest.input_manifest))
    digests: dict[str, str] = {}
    for ref in refs:
        if not ref.required and not Path(ref.source).expanduser().is_file():
            continue
        observed = resolve_input(ref, resolver)
        previous = digests.get(ref.name)
        if previous is not None and previous != observed:
            raise ValueError(f"input name is used for different content: {ref.name}")
        digests[ref.name] = observed
    return digests


def _context_for(
    campaign: CampaignPackage | None,
    treatment: TreatmentDefinition,
    trackinizer: TrackinizerTarget | None,
    treatment_environment: Callable[[TreatmentDefinition], Mapping[str, str]] | None,
) -> CampaignContext:
    if campaign is None:
        prompt = ""
        skills: tuple[Path, ...] = ()
    else:
        prompt = campaign.manifest.prompt.read_text(encoding="utf-8")
        skills = campaign.manifest.skills
    if treatment.prompt is not None:
        prompt += "\n\n" + treatment.prompt.read_text(encoding="utf-8")
    prompt += "\n\nCampaign skills (read these before acting):\n" + "\n".join(
        f"- {path}" for path in skills
    )
    environment = dict(treatment_environment(treatment) if treatment_environment else {})
    validate_integrations(treatment.integrations)
    return CampaignContext(
        prompt=prompt,
        skills=skills,
        changes=treatment.changes,
        integrations=treatment.integrations,
        trackinizer=trackinizer,
        environment=environment,
    )


__all__ = [
    "CampaignExecution",
    "CampaignContext",
    "CampaignPackage",
    "EvalPackage",
    "NativeExecutor",
    "RuntimeBinding",
    "run_campaign",
]
