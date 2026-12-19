"""Generic campaign/eval composition primitives.

This module deliberately knows nothing about a particular substrate or agent
system.  Campaign instances and evals are declarative packages; native
repositories are invoked through an injected executor.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol
import hashlib
import uuid

from campaigns.core.definitions.eval import EvalDefinition, TreatmentDefinition
from campaigns.core.definitions.integrations import IntegrationSpec
from campaigns.core.definitions.native import NativeRuntimeTarget
from campaigns.core.definitions.manifest import CampaignManifest, load_campaign_manifest
from campaigns.core.definitions.campaign_loaders import load_eval, load_input_refs
from campaigns.core.evaluation.reports import EvalReport, build_report, write_report
from campaigns.core.evidence.receipts import RunReceipt, load_receipts, merge_receipts
from campaigns.core.evidence.inputs import InputResolver, resolve_input
from campaigns.core.evidence.revisions import sha256
from campaigns.core.runtime.integrations import validate_integrations
from campaigns.core.runtime.native_runtime import validate_native_runtimes
from campaigns.core.runtime.budget import ExecutionBudget
from campaigns.core.runtime.lifecycle import run_target_phases
from campaigns.core.runtime.results import (
    ExecutionResult,
    ResultCollector,
    normalize_execution_result,
)
from campaigns.core.definitions.prompt_profiles import load_prompt_profile


@dataclass(frozen=True, slots=True)
class CampaignPackage:
    """A loaded campaign instance and its package location."""

    root: Path
    manifest: CampaignManifest
    manifest_path: Path | None = None

    @classmethod
    def load(cls, path: Path) -> "CampaignPackage":
        path = path.expanduser().resolve()
        manifest_path = path / "campaign.yaml" if path.is_dir() else path
        return cls(manifest_path.parent, load_campaign_manifest(manifest_path), manifest_path)


@dataclass(frozen=True, slots=True)
class EvalPackage:
    """A loaded eval protocol and its package location."""

    root: Path
    definition: EvalDefinition
    manifest_path: Path | None = None

    @classmethod
    def load(cls, path: Path) -> "EvalPackage":
        path = path.expanduser().resolve()
        eval_path = path / "eval.yaml" if path.is_dir() else path
        return cls(eval_path.parent, load_eval(eval_path), eval_path)

    def load_campaign(self, repository_root: Path | None = None) -> CampaignPackage:
        """Load the campaign declared by this eval.

        Campaign references are package declarations, not launcher-specific
        paths.  Resolve a relative reference against the eval package first,
        then an explicitly supplied repository root, and finally the common
        repository layout.  This keeps concrete eval entrypoints thin and
        prevents them from silently selecting a different campaign.
        """
        reference = self.definition.campaign
        if not reference:
            raise ValueError("eval does not declare a campaign")
        declared = Path(reference).expanduser()
        if declared.is_absolute():
            candidates = (declared,)
        else:
            roots = [self.root]
            if repository_root is not None:
                roots.append(repository_root.expanduser().resolve())
            # An eval normally lives at <repo>/evals/<name>.
            roots.append(self.root.parent.parent)
            candidates = tuple(root / declared for root in dict.fromkeys(roots))
        for candidate in candidates:
            if candidate.is_dir() and (candidate / "campaign.yaml").is_file():
                return CampaignPackage.load(candidate)
            if candidate.is_file() and candidate.name == "campaign.yaml":
                return CampaignPackage.load(candidate)
        attempted = ", ".join(str(path) for path in candidates)
        raise FileNotFoundError(
            f"campaign declared by eval {self.definition.name!r} was not found; "
            f"tried: {attempted}"
        )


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
    knowop_connection_check: bool = False
    knowop_manage_host: bool = False
    knowop_shutdown_grace_seconds: float = 0.0
    """Extra native wall-clock time reserved for final evidence bookkeeping."""
    native: Mapping[str, object] = field(default_factory=dict)
    targets: Mapping[str, object] = field(default_factory=dict)
    default_target: object | None = None
    native_runtimes: Mapping[str, NativeRuntimeTarget] = field(default_factory=dict)
    require_native_runtimes: bool = False
    target_capabilities: Mapping[str, object] = field(default_factory=dict)
    default_target_capabilities: object | None = None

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

    def target_capabilities_for(self, treatment: TreatmentDefinition) -> object | None:
        """Select optional capabilities separately from the native target."""
        name = treatment.binding.runtime_target
        if name is None:
            return self.default_target_capabilities
        return self.target_capabilities.get(name)


def bind_runtime(
    runtime: RuntimeBinding,
    *,
    values: Mapping[str, str] | None = None,
    session_environment: Mapping[str, str] | None = None,
    native: Mapping[str, object] | None = None,
    target_capabilities: Mapping[str, object] | None = None,
    default_target_capabilities: object | None = None,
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
        target_capabilities={
            **runtime.target_capabilities,
            **dict(target_capabilities or {}),
        },
        default_target_capabilities=(
            default_target_capabilities
            if default_target_capabilities is not None
            else runtime.default_target_capabilities
        ),
    )

@dataclass(frozen=True, slots=True)
class CampaignContext:
    """Resolved campaign instructions passed to a native executor."""

    prompt: str
    skills: tuple[Path, ...]
    changes: Mapping[str, object]
    initial_prompt: str = (
        "Begin the campaign now. Follow the campaign instructions and continue "
        "working until the run ends."
    )
    integrations: tuple[IntegrationSpec, ...] = ()
    environment: Mapping[str, str] = field(default_factory=dict)
    session_environment: Mapping[str, str] = field(default_factory=dict)
    substrate_owner: str | None = None
    substrate_factory: str | None = None
    prompt_sources: tuple[Path, ...] = ()
    prompt_sha256: str = ""
    execution_budget: ExecutionBudget = field(default_factory=ExecutionBudget)
    execution: "ResolvedExecution | None" = None


@dataclass(frozen=True, slots=True)
class ResolvedExecution:
    """The generic, fully resolved inputs for one treatment execution.

    This object deliberately contains no DP, System One, Trackinizer, or
    substrate semantics.  Native adapters receive it through
    :class:`CampaignContext` and may interpret the selected opaque target or
    their namespaced native bindings.  Resolution happens once in the shared
    pipeline so adapters do not independently rediscover inputs, runtimes, or
    provenance.
    """

    campaign_id: str | None
    evaluation_id: str
    treatment_name: str
    runtime_target: object | None
    input_digests: Mapping[str, str]
    native_runtimes: Mapping[str, NativeRuntimeTarget]
    runtime_values: Mapping[str, str]
    native_bindings: Mapping[str, object]
    session_environment: Mapping[str, str]
    artifact_root: Path | None
    prompt_sources: tuple[Path, ...]
    prompt_sha256: str
    execution_budget: ExecutionBudget
    provenance: Mapping[str, object] = field(default_factory=dict)
    # These are optional for compatibility with callers that construct this
    # value directly. New resolution always populates both fields.
    native_target: object | None = None
    target_capabilities: object | None = None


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
    ) -> RunReceipt | ExecutionResult: ...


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
    result_collector: ResultCollector | None = None,
    require_all_treatments: bool = False,
) -> CampaignExecution:
    """Run an eval through an injected native executor.

    The function only composes declarations, treatments, and receipts.  It
    does not know how PriML, Sagent, KnowOp, Trackinizer, or a benchmark runs.
    A campaign is optional so benchmark-only evals use the same pipeline.  Eval
    entrypoints should opt into strict completion; exploratory callers may use
    this composition function for asynchronous submission.
    """
    definition = evaluation.definition
    selected = tuple(treatments or definition.treatments)
    if not selected:
        selected = (TreatmentDefinition("default", "Default evaluation treatment"),)
    if campaign is None and definition.campaign is not None:
        raise ValueError("campaign package is required for an eval that references a campaign")
    binding = runtime or RuntimeBinding()
    if binding.require_native_runtimes and not binding.native_runtimes:
        raise ValueError(
            "this native execution requires an operator runtime manifest with "
            "pinned repository revisions and entrypoints"
        )
    validate_native_runtimes(dict(binding.native_runtimes))
    _validate_runtime_targets(selected, binding)
    budget = ExecutionBudget.from_controls(
        definition.controls,
        budget_usd=definition.budget_usd,
    )
    previous_receipts = load_receipts(receipt_dir) if receipt_dir is not None else ()
    input_digests = _verify_declared_inputs(campaign, evaluation, input_resolver)
    receipts_list: list[RunReceipt] = []
    for treatment in selected:
        # Allocate the run identity before any lifecycle phase. Native
        # preparation and artifact collection must write into the same unique
        # run directory as the executor, even when the executor fails before
        # it can allocate its own native session id.
        run_id = str(binding.values.get("run_id", uuid.uuid4().hex))
        treatment_runtime = bind_runtime(binding, values={"run_id": run_id})
        context = _context_for(
            campaign,
            evaluation,
            treatment,
            treatment_environment,
            runtime_environment=treatment_runtime.session_environment,
            execution_budget=budget,
            runtime=treatment_runtime,
            input_digests=input_digests,
            artifact_root=receipt_dir,
        )
        target = context.execution.native_target if context.execution else None
        capability_target = (
            context.execution.target_capabilities
            if context.execution else None
        )
        lifecycle_target = (
            capability_target if capability_target is not None else target
        )
        requested_phases = treatment.binding.lifecycle
        before_phases = tuple(
            phase for phase in requested_phases if phase != "collect_artifacts"
        )
        lifecycle_dir = (
            (
                receipt_dir.expanduser().resolve()
                / evaluation.definition.name
                / treatment.name
                / run_id
                / "lifecycle"
            )
            if receipt_dir is not None and requested_phases
            else None
        )
        before_evidence: dict[str, Any] = {}
        after_evidence: dict[str, Any] = {}
        try:
            before_evidence = run_target_phases(
                lifecycle_target,
                before_phases,
                evidence_dir=lifecycle_dir,
            )
            execution_value = executor.execute(
                campaign=campaign,
                evaluation=evaluation,
                treatment=treatment,
                runtime=treatment_runtime,
                context=context,
            )
            execution_result = normalize_execution_result(execution_value)
            if execution_result.run_id is None:
                execution_result = replace(execution_result, run_id=run_id)
        except Exception as error:
            execution_result = ExecutionResult(
                status="failed",
                run_id=run_id,
                failure_reason=f"{type(error).__name__}: {error}",
            )
        else:
            try:
                after_evidence = run_target_phases(
                    lifecycle_target,
                    ("collect_artifacts",) if "collect_artifacts" in requested_phases else (),
                    evidence_dir=lifecycle_dir,
                )
            except Exception as error:
                execution_result = replace(
                    execution_result,
                    status="failed",
                    failure_reason=f"{type(error).__name__}: {error}",
                )
        diagnostics = dict(execution_result.diagnostics)
        if before_evidence or after_evidence:
            diagnostics["target_lifecycle"] = {
                "before_execution": before_evidence,
                "after_execution": after_evidence,
            }
        collected_artifacts = after_evidence.get("collect_artifacts", {})
        artifacts = dict(execution_result.artifacts)
        if isinstance(collected_artifacts, Mapping):
            artifacts.update(collected_artifacts)
        execution_result = replace(
            execution_result,
            diagnostics=diagnostics,
            artifacts=artifacts,
        )
        if result_collector is not None and execution_result.status != "failed":
            try:
                collected = normalize_execution_result(
                    result_collector.collect(
                        execution=execution_result,
                        campaign=campaign,
                        evaluation=evaluation,
                        treatment=treatment,
                        context=context,
                    )
                )
                execution_result = replace(
                    collected,
                    artifacts={**artifacts, **dict(collected.artifacts)},
                    native_ids={
                        **dict(execution_result.native_ids),
                        **dict(collected.native_ids),
                    },
                    metrics={
                        **dict(execution_result.metrics),
                        **dict(collected.metrics),
                    },
                    diagnostics={
                        **dict(diagnostics),
                        **dict(collected.diagnostics),
                    },
                    native_revisions={
                        **dict(execution_result.native_revisions),
                        **dict(collected.native_revisions),
                    },
                    input_digests={
                        **dict(execution_result.input_digests),
                        **dict(collected.input_digests),
                    },
                    provenance={
                        **dict(execution_result.provenance),
                        **dict(collected.provenance),
                    },
                )
            except Exception as error:
                execution_result = replace(
                    execution_result,
                    status="failed",
                    failure_reason=f"{type(error).__name__}: {error}",
                )
        receipt = execution_result.to_receipt(
            campaign_id=campaign.manifest.name if campaign is not None else evaluation.definition.name,
            evaluation_id=evaluation.definition.name,
            treatment=treatment.name,
            run_id=execution_result.run_id or run_id,
        )
        receipt = replace(
            receipt,
            input_digests={**input_digests, **dict(receipt.input_digests)},
            native_revisions={
                **{
                    name: target.revision
                    for name, target in treatment_runtime.native_runtimes.items()
                },
                **dict(receipt.native_revisions),
            },
            provenance={
                **dict(context.execution.provenance if context.execution else {}),
                **dict(receipt.provenance),
            },
        )
        if receipt_dir is not None:
            destination = receipt_dir.expanduser().resolve()
            destination.mkdir(parents=True, exist_ok=True)
            receipt.write(destination / _receipt_filename(treatment.name, receipt.run_id))
        receipts_list.append(receipt)
        if require_all_treatments and receipt.status != "complete":
            raise RuntimeError(
                f"native treatment {treatment.name!r} did not reach a terminal "
                f"completed result (status={receipt.status!r}); collect the "
                "native run before producing an evaluation report"
            )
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
    # Input declarations are authored relative to their package, not relative
    # to whichever directory happens to launch the process.  Resolve local
    # paths at this reusable boundary so every campaign entrypoint has the
    # same behavior from any working directory.  Native inputs retain their
    # symbolic source and are resolved by their owner-specific adapter.
    refs = [
        _resolve_input_ref(ref, evaluation.root)
        for ref in evaluation.definition.inputs
    ]
    if campaign is not None:
        refs.extend(
            _resolve_input_ref(ref, campaign.manifest.input_manifest.parent)
            for ref in load_input_refs(campaign.manifest.input_manifest)
        )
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


def _resolve_input_ref(ref, root: Path):
    """Resolve package- or repository-relative local inputs.

    Package manifests commonly use paths relative to their own directory while
    eval manifests may refer to a sibling campaign with a repository-root
    path.  Try those declared roots in a fixed order; native symbolic inputs
    are left untouched.
    """
    source = Path(ref.source).expanduser()
    if not source.is_absolute():
        for candidate_root in (root, root.parent, root.parent.parent):
            candidate = candidate_root / source
            if candidate.is_file():
                return replace(ref, source=str(candidate.resolve()))
    return ref


def _context_for(
    campaign: CampaignPackage | None,
    evaluation: EvalPackage,
    treatment: TreatmentDefinition,
    treatment_environment: Callable[[TreatmentDefinition], Mapping[str, str]] | None,
    runtime_environment: Mapping[str, str] | None = None,
    execution_budget: ExecutionBudget | None = None,
    runtime: RuntimeBinding | None = None,
    input_digests: Mapping[str, str] | None = None,
    artifact_root: Path | None = None,
) -> CampaignContext:
    session_environment: dict[str, str] = dict(runtime_environment or {})
    if treatment_environment:
        session_environment.update(treatment_environment(treatment))
    environment = dict(session_environment)
    prompt_sources: list[Path] = []
    prompt_profile = evaluation.definition.execution.get("prompt_profile")
    resolved_eval_profile = (
        load_prompt_profile(Path(prompt_profile))
        if prompt_profile else None
    )
    resolved_treatment_profile = (
        load_prompt_profile(treatment.prompt_profile)
        if treatment.prompt_profile else None
    )
    if campaign is None:
        prompt = ""
        skills: tuple[Path, ...] = ()
        substrate_owner = None
        substrate_factory = None
    else:
        prompt_sources.append(campaign.manifest.prompt)
        prompt = campaign.manifest.prompt.read_text(encoding="utf-8")
        skills = campaign.manifest.skills
        substrate_owner = campaign.manifest.substrate_owner
        substrate_factory = campaign.manifest.substrate_factory
        for artifact in campaign.manifest.authoritative_artifacts:
            prompt_sources.append(artifact)
            prompt += (
                "\n\nAuthoritative campaign artifact (campaign-owned):\n"
                "Follow the artifact's domain-specific instructions and preserve "
                "the required evidence.\n\n"
                + artifact.read_text(encoding="utf-8")
            )
    eval_prompts = tuple(
        Path(source) for source in evaluation.definition.execution.get("prompts", ())
    )
    # ``load_eval`` keeps profile sources in ``execution.prompts`` for
    # compatibility with callers that inspect the expanded manifest.  The
    # runtime nevertheless composes them through the profile here so each
    # block's declared separator is authoritative.  Manually constructed
    # EvalDefinitions may omit the expanded prefix, so only remove it when it
    # is actually present.
    if resolved_eval_profile is not None:
        profile_sources = resolved_eval_profile.sources
        if eval_prompts[: len(profile_sources)] == profile_sources:
            eval_prompts = eval_prompts[len(profile_sources) :]
        for source_path, separator in zip(
            resolved_eval_profile.sources, resolved_eval_profile.separators
        ):
            prompt_sources.append(source_path)
            prompt += separator + source_path.read_text(encoding="utf-8")
    for source_path in eval_prompts:
        prompt_sources.append(source_path)
        prompt += "\n\n" + source_path.read_text(encoding="utf-8")
    treatment_profile_path = treatment.prompt_profile
    if treatment_profile_path is not None:
        profile = load_prompt_profile(treatment_profile_path)
        for source, separator in zip(profile.sources, profile.separators):
            prompt_sources.append(source)
            prompt += separator + source.read_text(encoding="utf-8")
    eval_skills = tuple(
        Path(source)
        for source in evaluation.definition.execution.get("skills", ())
    )
    skills = tuple(dict.fromkeys((*skills, *eval_skills)))
    if treatment.prompt is not None:
        prompt_sources.append(treatment.prompt)
        prompt += "\n\n" + treatment.prompt.read_text(encoding="utf-8")
    # Campaigns may use a small, generic prompt-template surface.  The core
    # performs substitution; it does not define the meaning of any campaign
    # variable such as DP, Oscillator, or Free Idea.
    variables = {str(key): str(value) for key, value in treatment.changes.items()}
    variables.update({str(key): str(value) for key, value in environment.items()})
    for name, value in variables.items():
        prompt = prompt.replace("{{" + name + "}}", value)
    if skills:
        prompt += "\n\nCampaign skills (provided inline; do not rediscover them):\n"
        for path in skills:
            prompt += f"\n--- {path} ---\n{path.read_text(encoding='utf-8')}\n"
    if substrate_owner is not None and substrate_factory is not None:
        # The manifest is the source of truth for the native starting recipe.
        # Render it into the agent context so the agent cannot silently drift
        # to a different native experiment while the generic executor remains
        # agnostic about any native configuration tree.
        prompt += (
            "\n\nNative substrate contract (do not replace it):\n"
            f"- owner: {substrate_owner}\n"
            f"- starting factory: {substrate_factory}\n"
            "Use the declared native starting recipe and record any native "
            "override in the campaign's required evidence."
        )
        execution = campaign.manifest.execution
        supported = execution.get("supported_overrides", ())
        prompt += (
            "\n\nNative execution contract (from the campaign manifest):\n"
            f"- mode: {execution.get('mode', 'native_cli')}\n"
            f"- artifact policy: {execution.get('artifact_policy', 'log')}\n"
            f"- supported native overrides: {', '.join(supported) if supported else 'none'}\n"
            "Do not invent native override fields. If an override is not listed, "
            "do not pass it to the native launcher."
        )
    validate_integrations(treatment.integrations)
    prompt_sha256 = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    selected_runtime = runtime or RuntimeBinding()
    selected_target = selected_runtime.target_for(treatment)
    target_capabilities = selected_runtime.target_capabilities_for(treatment)
    identity_method = getattr(selected_target, "identity", None)
    target_identity = (
        repr(identity_method()) if callable(identity_method) else None
    )
    resolved = ResolvedExecution(
        campaign_id=campaign.manifest.name if campaign is not None else None,
        evaluation_id=evaluation.definition.name,
        treatment_name=treatment.name,
        runtime_target=selected_target,
        native_target=selected_target,
        target_capabilities=target_capabilities,
        input_digests=dict(input_digests or {}),
        native_runtimes=dict(selected_runtime.native_runtimes),
        runtime_values=dict(selected_runtime.values),
        native_bindings={
            "runtime": dict(selected_runtime.native),
            "treatment": dict(treatment.binding.native),
        },
        session_environment=dict(session_environment),
        artifact_root=artifact_root.expanduser().resolve() if artifact_root else None,
        prompt_sources=tuple(prompt_sources),
        prompt_sha256=prompt_sha256,
        execution_budget=execution_budget or ExecutionBudget(),
        provenance={
            "campaign_manifest_sha256": (
                sha256(campaign.manifest_path)
                if campaign is not None and campaign.manifest_path is not None
                else None
            ),
            "eval_manifest_sha256": (
                sha256(evaluation.manifest_path)
                if evaluation.manifest_path is not None
                else None
            ),
            "authoritative_artifacts": {
                str(path): sha256(path)
                for path in (
                    campaign.manifest.authoritative_artifacts
                    if campaign is not None else ()
                )
            },
            "prompt_source_digests": {
                str(path): sha256(path)
                for path in prompt_sources
                if path.is_file()
            },
            "prompt_sha256": prompt_sha256,
            "prompt_profile": str(prompt_profile) if prompt_profile else None,
            "prompt_profile_sha256": (
                sha256(Path(prompt_profile))
                if prompt_profile and Path(prompt_profile).is_file()
                else None
            ),
            "prompt_profile_blocks": (
                list(resolved_eval_profile.block_ids)
                if resolved_eval_profile else []
            ),
            "prompt_profile_block_kinds": (
                list(resolved_eval_profile.block_kinds)
                if resolved_eval_profile else []
            ),
            "prompt_profile_block_owners": (
                list(resolved_eval_profile.block_owners)
                if resolved_eval_profile else []
            ),
            "treatment_prompt_profile": (
                str(treatment.prompt_profile) if treatment.prompt_profile else None
            ),
            "treatment_prompt_profile_sha256": (
                sha256(treatment.prompt_profile)
                if treatment.prompt_profile and treatment.prompt_profile.is_file()
                else None
            ),
            "treatment_prompt_profile_blocks": (
                list(resolved_treatment_profile.block_ids)
                if resolved_treatment_profile else []
            ),
            "treatment_prompt_profile_block_kinds": (
                list(resolved_treatment_profile.block_kinds)
                if resolved_treatment_profile else []
            ),
            "treatment_prompt_profile_block_owners": (
                list(resolved_treatment_profile.block_owners)
                if resolved_treatment_profile else []
            ),
            "target_identity": target_identity,
            "runtime_values": dict(selected_runtime.values),
            "native_runtime_config": {
                name: {
                    "owner": getattr(target, "owner", name),
                    "repository": str(getattr(target, "repository", "")),
                    "revision": getattr(target, "revision", None),
                    "python": (
                        str(target.python) if getattr(target, "python", None) else None
                    ),
                    "executable": (
                        str(target.executable)
                        if getattr(target, "executable", None) else None
                    ),
                    "source_paths": [
                        str(path) for path in getattr(target, "source_paths", ())
                    ],
                    "capabilities": list(getattr(target, "capabilities", ())),
                    "source_branch": getattr(target, "source_branch", None),
                    "allow_dirty": bool(getattr(target, "allow_dirty", False)),
                    "approved_dirty_patch_sha256": getattr(
                        target, "approved_dirty_patch_sha256", None
                    ),
                }
                for name, target in selected_runtime.native_runtimes.items()
            },
        },
    )
    return CampaignContext(
        prompt=prompt,
        skills=skills,
        changes=treatment.changes,
        substrate_owner=substrate_owner,
        substrate_factory=substrate_factory,
        integrations=treatment.integrations,
        environment=environment,
        session_environment=session_environment,
        prompt_sources=tuple(prompt_sources),
        prompt_sha256=prompt_sha256,
        execution_budget=execution_budget or ExecutionBudget(),
        execution=resolved,
    )


def _validate_runtime_targets(
    treatments: Sequence[TreatmentDefinition], runtime: RuntimeBinding
) -> None:
    """Reject treatment aliases that resolve to the same identifiable target.

    Runtime targets remain opaque to the core.  Adapters may expose an
    ``identity()`` method when two deployments must be distinct (Trackinizer
    graphs do); targets without that capability are left to their native
    adapter.  This prevents a common matched-eval failure without duplicating
    any native deployment model here.
    """
    selected: list[tuple[str, object, object]] = []
    for treatment in treatments:
        name = treatment.binding.runtime_target
        if name is None:
            continue
        target = runtime.target_for(treatment)
        identity = getattr(target, "identity", None)
        if callable(identity):
            selected.append((name, target, identity()))
    identities: dict[object, str] = {}
    for name, _target, value in selected:
        previous = identities.get(value)
        if previous is not None and previous != name:
            raise ValueError(
                "distinct treatment runtime targets resolve to the same native "
                f"identity: {previous!r} and {name!r}"
            )
        identities[value] = name


def require_target(
    context: "CampaignContext | None",
    treatment: TreatmentDefinition,
) -> object:
    """Return the resolved runtime target for a treatment or raise ValueError."""
    if context is None or context.execution is None:
        raise ValueError(
            f"treatment {treatment.name!r} requires resolved execution context"
        )
    target = (
        context.execution.native_target
        if context.execution.native_target is not None
        else context.execution.runtime_target
    )
    if target is None:
        raise ValueError(f"treatment {treatment.name!r} has no runtime target")
    return target


__all__ = [
    "CampaignExecution",
    "CampaignContext",
    "ResolvedExecution",
    "CampaignPackage",
    "EvalPackage",
    "NativeExecutor",
    "RuntimeBinding",
    "bind_runtime",
    "require_target",
    "run_campaign",
]
