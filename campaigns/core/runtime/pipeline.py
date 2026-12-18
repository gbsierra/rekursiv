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
from campaigns.core.definitions.native import NativeRuntimeTarget
from campaigns.core.definitions.manifest import CampaignManifest, load_campaign_manifest
from campaigns.core.definitions.loaders import load_eval, load_input_refs
from campaigns.core.evaluation.reports import EvalReport, build_report, write_report
from campaigns.core.evidence.receipts import RunReceipt, load_receipts, merge_receipts
from campaigns.core.evidence.inputs import InputResolver, resolve_input
from campaigns.core.runtime.integrations import validate_integrations
from campaigns.core.runtime.native_runtime import validate_native_runtimes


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
    """Operator-supplied runtime identity, separate from campaign metadata.

    Targets are opaque to the generic pipeline. Native adapters decide what a
    target object means; the core only selects it by the treatment binding.
    """

    values: Mapping[str, str] = field(default_factory=dict)
    session_environment: Mapping[str, str] = field(default_factory=dict)
    """Explicit non-secret variables sent to the remote native session."""
    launcher_environment: Mapping[str, str] = field(default_factory=dict)
    """Explicit non-secret variables set in the local launcher process."""
    launcher_environment_inherit: tuple[str, ...] = (
        "HOME", "PATH", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "USER", "LANG", "LC_ALL"
    )
    """Names allowed to pass from the operator shell to the local launcher."""
    launcher_environment_required: tuple[str, ...] = ("HOME", "PATH")
    """Names that must exist in the operator shell."""
    knowop_session_environment: str = "prompt"
    """How KnowOp receives non-secret session settings: ``prompt`` or ``native``."""
    native: Mapping[str, object] = field(default_factory=dict)
    targets: Mapping[str, object] = field(default_factory=dict)
    default_target: object | None = None
    native_runtimes: Mapping[str, NativeRuntimeTarget] = field(default_factory=dict)

    def local_launcher_environment(self, base: Mapping[str, str]) -> dict[str, str]:
        """Build the KnowOp launcher environment from an explicit allowlist.

        A campaign must opt into every inherited variable.  This keeps local
        credentials and unrelated shell state out of native launchers while
        still allowing an operator to pass stable paths such as ``HOME`` and
        ``PYTHONPATH`` when the native tool requires them.
        """
        missing = sorted(name for name in self.launcher_environment_required if name not in base)
        if missing:
            raise ValueError(
                "launcher environment is missing required inherited variables: "
                + ", ".join(missing)
            )
        result = {
            name: base[name]
            for name in self.launcher_environment_inherit
            if name in base
        }
        result.update({str(name): str(value) for name, value in self.launcher_environment.items()})
        return result

    def target_for(self, treatment: TreatmentDefinition) -> object | None:
        """Select an opaque runtime target for a treatment."""
        if treatment.binding.runtime_target is None:
            return self.default_target
        target = self.targets.get(treatment.binding.runtime_target)
        if target is None:
            raise ValueError(
                f"no runtime target named {treatment.binding.runtime_target!r} is configured"
            )
        return target


def bind_runtime(
    runtime: RuntimeBinding,
    *,
    values: Mapping[str, str] | None = None,
    session_environment: Mapping[str, str] | None = None,
    native: Mapping[str, object] | None = None,
) -> RuntimeBinding:
    """Return a runtime binding with extension-owned values merged in.

    Native adapters use this to add their treatment-specific invocation data
    without rebuilding or dropping unrelated operator/runtime settings.
    """
    merged_native = dict(runtime.native)
    for owner, value in (native or {}).items():
        previous = merged_native.get(owner)
        if isinstance(previous, Mapping) and isinstance(value, Mapping):
            merged_native[owner] = {**previous, **value}
        else:
            merged_native[owner] = value
    return replace(
        runtime,
        values={**runtime.values, **(values or {})},
        session_environment={
            **runtime.session_environment,
            **(session_environment or {}),
        },
        native=merged_native,
    )

@dataclass(frozen=True, slots=True)
class CampaignContext:
    """Resolved campaign instructions passed to a native executor."""

    prompt: str
    skills: tuple[Path, ...]
    changes: Mapping[str, object]
    integrations: tuple[IntegrationSpec, ...] = ()
    environment: Mapping[str, str] = field(default_factory=dict)
    session_environment: Mapping[str, str] = field(default_factory=dict)


class NativeExecutor(Protocol):
    """Adapter boundary implemented by one native-stack launcher.

    Implementations translate the typed treatment, campaign context, and
    opaque runtime target into a native invocation, then return one standard
    ``RunReceipt``. They do not own treatment iteration or report aggregation.
    """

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
    require_all_treatments: bool = False,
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
    validate_native_runtimes(dict(binding.native_runtimes))
    previous_receipts = load_receipts(receipt_dir) if receipt_dir is not None else ()
    input_digests = _verify_declared_inputs(campaign, evaluation, input_resolver)
    receipts_list: list[RunReceipt] = []
    for treatment in selected:
        context = _context_for(
            campaign,
            treatment,
            treatment_environment,
            runtime_environment=binding.session_environment,
        )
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
            receipt.write(destination / _receipt_filename(treatment.name, receipt.run_id))
        receipts_list.append(receipt)
    receipts = merge_receipts(previous_receipts, receipts_list)
    report = build_report(
        definition, receipts, require_all_treatments=require_all_treatments
    )
    if receipt_dir is not None:
        write_report(report, receipt_dir.expanduser().resolve() / "report.json")
    return CampaignExecution(
        evaluation=evaluation,
        receipts=receipts,
        report=report,
    )


def _receipt_filename(treatment: str, run_id: str) -> str:
    """Return a filesystem-safe unique filename for one native receipt."""
    safe_treatment = "".join(
        character if character.isalnum() or character in "-_" else "_"
        for character in treatment
    )
    safe_run = "".join(
        character if character.isalnum() or character in "-_" else "_"
        for character in run_id
    )
    return f"{safe_treatment}-{safe_run}.json"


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
    treatment_environment: Callable[[TreatmentDefinition], Mapping[str, str]] | None,
    runtime_environment: Mapping[str, str] | None = None,
) -> CampaignContext:
    session_environment: dict[str, str] = dict(runtime_environment or {})
    if treatment_environment:
        session_environment.update(treatment_environment(treatment))
    environment = dict(session_environment)
    if campaign is None:
        prompt = ""
        skills: tuple[Path, ...] = ()
    else:
        prompt = campaign.manifest.prompt.read_text(encoding="utf-8")
        skills = campaign.manifest.skills
    if treatment.prompt is not None:
        prompt += "\n\n" + treatment.prompt.read_text(encoding="utf-8")
    # Campaigns may use a small, generic prompt-template surface.  The core
    # performs substitution; it does not define the meaning of any campaign
    # variable such as DP, Oscillator, or Free Idea.
    variables = {str(key): str(value) for key, value in treatment.changes.items()}
    variables.update({str(key): str(value) for key, value in environment.items()})
    for name, value in variables.items():
        prompt = prompt.replace("{{" + name + "}}", value)
    prompt += "\n\nCampaign skills (read these before acting):\n" + "\n".join(
        f"- {path}" for path in skills
    )
    validate_integrations(treatment.integrations)
    return CampaignContext(
        prompt=prompt,
        skills=skills,
        changes=treatment.changes,
        integrations=treatment.integrations,
        environment=environment,
        session_environment=session_environment,
    )


__all__ = [
    "CampaignExecution",
    "CampaignContext",
    "CampaignPackage",
    "EvalPackage",
    "NativeExecutor",
    "RuntimeBinding",
    "bind_runtime",
    "run_campaign",
]
