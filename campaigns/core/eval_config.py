"""Executable CampaignEval orchestration and the ExecutionPlan handoff contract."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
from typing import Any, Protocol, Self, override, runtime_checkable
import uuid

from configgle import Fig, Makeable
from treekle import to_plain

from campaigns.core.campaign_configs import Campaign, PromptProfile, TreatmentSpec
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.evidence.revisions import sha256
from campaigns.core.runtime.results import ExecutionResult
from campaigns.core.runtime_configs import (
    ExecutionBudget,
    RuntimeBinding,
    TrackinizerTarget,
)

PRE_RUN_LIFECYCLE_PHASES = frozenset({"preflight", "prepare", "restore"})
POST_RUN_LIFECYCLE_PHASES = frozenset(
    {"inspect", "collect_artifacts", "teardown", "cleanup", "close"}
)


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    """Prepared handoff passed from CampaignEval to executors and integrations.

    Built once per run so that rendered prompt bytes, SHA-256 provenance,
    resolved target, timeout bounds, and environments never diverge between
    ``CampaignEval.run()`` and the executor that invokes the native CLI.
    """

    eval_run: "CampaignEval"
    run_id: str
    output_dir: Path
    rendered_prompt: str
    prompt_sources: tuple[str, ...]
    prompt_sha256: str | None
    launcher_env: Mapping[str, str]
    session_env: Mapping[str, str]
    timeout_seconds: float | None
    native_revisions: Mapping[str, str]
    selected_target: TrackinizerTarget | None
    input_digests: Mapping[str, str] = field(default_factory=dict)


@runtime_checkable
class ExecutorProtocol(Protocol):
    """Injectable execution backend invoked by CampaignEval.run()."""

    def execute(self, eval_run: "CampaignEval", *, run_id: str) -> ExecutionResult: ...


@runtime_checkable
class CollectorProtocol(Protocol):
    """Injectable result collector invoked after execution."""

    def collect(
        self, eval_run: "CampaignEval", *, execution: ExecutionResult, run_id: str
    ) -> ExecutionResult: ...


class NoOpExecutor:
    """Default dry-run executor returning a skipped ExecutionResult."""

    class Config(Fig["NoOpExecutor"]):
        status: str = "dry_run"
        """Status written to the emitted ExecutionResult."""

        note: str = "No executor injected; dry-run only."
        """Diagnostic message recorded on the result."""

    def __init__(self, config: Config) -> None:
        self.status = config.status
        self.note = config.note

    def execute(
        self,
        eval_run: "CampaignEval",
        *,
        run_id: str,
        plan: ExecutionPlan | None = None,
    ) -> ExecutionResult:
        del plan
        return ExecutionResult(
            status=self.status,
            diagnostics={"note": self.note, "treatment": eval_run.treatment.name},
            run_id=run_id,
        )


class PassthroughCollector:
    """Default collector that leaves ExecutionResult unchanged."""

    class Config(Fig["PassthroughCollector"]):
        pass

    def __init__(self, config: Config) -> None:
        self.config = config

    def collect(
        self, eval_run: "CampaignEval", *, execution: ExecutionResult, run_id: str
    ) -> ExecutionResult:
        del eval_run, run_id
        return execution


class CampaignEval:
    """Executable evaluation protocol built around Configgle & Treekle."""

    class Config(Fig["CampaignEval"]):
        name: str = ""
        """Evaluation protocol identifier."""

        objective: str = ""
        """Controlled scientific question answered by this eval."""

        campaign: Makeable[Campaign] = field(default_factory=Campaign.Config)
        """Campaign being evaluated."""

        runtime: Makeable[RuntimeBinding] = field(default_factory=RuntimeBinding.Config)
        """Operator runtime topology and pinned native checkouts."""

        treatment: Makeable[TreatmentSpec] = field(default_factory=TreatmentSpec.Config)
        """Treatment arm executed by this configuration."""

        budget: Makeable[ExecutionBudget] = field(
            default_factory=ExecutionBudget.Config
        )
        """Wall-clock and cost limits enforced on this run."""

        executor: Makeable[ExecutorProtocol] = field(
            default_factory=NoOpExecutor.Config
        )
        """Injectable native or fake execution backend."""

        collector: Makeable[CollectorProtocol] = field(
            default_factory=PassthroughCollector.Config
        )
        """Injectable collector normalizing metrics into the receipt."""

        lifecycle: Makeable[Any] | None = None
        """Optional injectable target lifecycle adapter (preflight/prepare/restore/inspect/collect_artifacts)."""

        lifecycle_phases: tuple[str, ...] = ()
        """Ordered lifecycle phases executed around the executor."""

        primary_metric: str = "primary_score"
        """Metric key compared across treatments."""

        higher_is_better: bool = True
        """Whether larger values of primary_metric are better."""

        prompt_profile: Makeable[PromptProfile] | None = None
        """Optional base Configgle PromptProfile shared across arms."""

        prompts: tuple[Path, ...] = ()
        """Ordered eval-level prompt files."""

        skills: tuple[Path, ...] = ()
        """Ordered eval-level skill files."""

        inputs: tuple[Path, ...] = ()
        """Immutable input manifests referenced by this eval."""

        controls: MutableMapping[str, Any] = field(default_factory=dict)
        """Declared experimental controls held fixed across arms."""

        output_dir: Path | None = None
        """Optional directory where RunReceipt JSON is written."""

        @override
        def finalize(self) -> Self:
            return super().finalize()

    def __init__(self, config: Config) -> None:
        if not config.name.strip() or not config.objective.strip():
            raise ValueError("eval name and objective must not be empty")
        if not config.primary_metric.strip():
            raise ValueError("eval primary_metric must not be empty")
        self.config = config
        self.name = config.name
        self.objective = config.objective
        self.campaign = config.campaign.make()
        self.runtime = config.runtime.make()
        self.treatment = config.treatment.make()
        self.budget = config.budget.make()
        self.executor = config.executor.make()
        self.collector = config.collector.make()
        self.lifecycle = (
            config.lifecycle.make() if config.lifecycle is not None else None
        )
        self.lifecycle_phases = config.lifecycle_phases
        self.primary_metric = config.primary_metric
        self.higher_is_better = config.higher_is_better
        self.output_dir = config.output_dir

        if self.treatment.target_name is not None and self.runtime.targets:
            if self.treatment.target_name not in self.runtime.targets:
                raise ValueError(
                    f"treatment {self.treatment.name!r} selects unknown target "
                    f"{self.treatment.target_name!r}"
                )

    @property
    def selected_target(self) -> TrackinizerTarget | None:
        """Return the Trackinizer target selected by this treatment, if any."""
        if self.treatment.target_name is None:
            return None
        return self.runtime.targets.get(self.treatment.target_name)

    def render_prompt(self) -> tuple[str, tuple[str, ...], str | None]:
        """Compose ordered prompt sources and compute their SHA-256 digest."""
        chunks: list[str] = []
        sources: list[str] = []

        def _append(path: Path, separator: str = "\n\n") -> None:
            if not path.is_file():
                return
            text = path.read_text(encoding="utf-8")
            chunks.append((separator + text) if chunks else text)
            sources.append(str(path))

        if self.campaign.config.prompt is not None:
            _append(self.campaign.config.prompt)
        if self.config.prompt_profile is not None:
            profile = self.config.prompt_profile.make()
            for block in profile.blocks:
                _append(block.path, block.separator_before)
        for prompt_path in self.config.prompts:
            _append(prompt_path)
        if self.treatment.config.prompt_profile is not None:
            profile = self.treatment.config.prompt_profile.make()
            for block in profile.blocks:
                _append(block.path, block.separator_before)
        if self.treatment.config.prompt is not None:
            _append(self.treatment.config.prompt)

        if not chunks:
            return "", (), None
        rendered = "".join(chunks)
        digest = hashlib.sha256(rendered.encode("utf-8")).hexdigest()
        return rendered, tuple(sources), digest

    def compute_input_digests(self) -> dict[str, str]:
        """Hash all existing declared input files referenced by this eval."""
        digests: dict[str, str] = {}
        for path in self.config.inputs:
            if path.is_file():
                digests[path.name] = sha256(path)
        return digests

    def prepare_plan(
        self,
        *,
        run_id: str,
        native_revisions: Mapping[str, str] | None = None,
    ) -> ExecutionPlan:
        """Build the single ExecutionPlan shared by lifecycle, integrations, and executor."""
        rendered_prompt, prompt_sources, prompt_sha256 = self.render_prompt()
        computed_digests = self.compute_input_digests()
        output_root = self.output_dir or Path(".runs")
        run_output_dir = output_root / self.name / self.treatment.name / run_id
        session_env: dict[str, str] = {
            str(key): str(value)
            for key, value in self.runtime.config.knowop.session_environment.items()
        }
        launcher_env: dict[str, str] = {}
        try:
            launcher_env = self.runtime.local_launcher_environment()
        except ValueError:
            launcher_env = dict(self.runtime.config.launcher_environment)
        timeout_seconds = self.budget.bounded_duration(
            self.runtime.values.get("time_limit")
        )
        base_plan = ExecutionPlan(
            eval_run=self,
            run_id=run_id,
            output_dir=run_output_dir,
            rendered_prompt=rendered_prompt,
            prompt_sources=prompt_sources,
            prompt_sha256=prompt_sha256,
            launcher_env=launcher_env,
            session_env=session_env,
            timeout_seconds=timeout_seconds,
            native_revisions=dict(native_revisions or {}),
            selected_target=self.selected_target,
            input_digests=computed_digests,
        )
        merged_session_env = dict(session_env)
        for integration in self.treatment.integrations:
            if integration.session_env_builder is not None:
                extra = integration.session_env_builder(base_plan)
                merged_session_env.update(
                    {str(key): str(value) for key, value in extra.items()}
                )
        if merged_session_env == session_env:
            return base_plan
        return ExecutionPlan(
            eval_run=self,
            run_id=run_id,
            output_dir=run_output_dir,
            rendered_prompt=rendered_prompt,
            prompt_sources=prompt_sources,
            prompt_sha256=prompt_sha256,
            launcher_env=launcher_env,
            session_env=merged_session_env,
            timeout_seconds=timeout_seconds,
            native_revisions=dict(native_revisions or {}),
            selected_target=self.selected_target,
            input_digests=computed_digests,
        )

    def _split_lifecycle_phases(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Partition declared lifecycle phases into pre-run and post-run."""
        pre: list[str] = []
        post: list[str] = []
        for phase in self.lifecycle_phases:
            if phase in POST_RUN_LIFECYCLE_PHASES:
                post.append(phase)
            else:
                pre.append(phase)
        return tuple(pre), tuple(post)

    def _invoke_executor(self, plan: ExecutionPlan) -> ExecutionResult:
        """Invoke the injected executor, passing ``plan`` when supported."""
        execute = self.executor.execute
        try:
            return execute(self, run_id=plan.run_id, plan=plan)  # type: ignore[call-arg]
        except TypeError as error:
            if "unexpected keyword argument 'plan'" not in str(error):
                raise
            return execute(self, run_id=plan.run_id)

    def run(self, *, run_id: str | None = None) -> RunReceipt:
        """Execute the configured arm and emit a standard RunReceipt."""
        resolved_run_id = run_id or f"{self.treatment.name}-{uuid.uuid4().hex[:8]}"

        native_revisions: dict[str, str] = {}
        if self.runtime.require_native_runtimes and self.runtime.native_runtimes:
            from campaigns.core.definitions.native import (
                NativeRuntimeTarget as DefNativeRuntimeTarget,
            )
            from campaigns.core.runtime.native_runtime import validate_native_runtimes

            def_targets = {
                name: DefNativeRuntimeTarget(
                    owner=rt.owner,
                    repository=rt.repository,
                    revision=rt.revision,
                    python=rt.config.python,
                    executable=rt.config.executable,
                    source_paths=rt.config.source_paths,
                    imports=rt.config.imports,
                    capabilities=rt.config.capabilities,
                    source_branch=rt.config.source_branch,
                    allow_dirty=rt.config.allow_dirty,
                    approved_dirty_patch_sha256=rt.config.approved_dirty_patch_sha256,
                    allowed_untracked_prefixes=rt.config.allowed_untracked_prefixes,
                )
                for name, rt in self.runtime.native_runtimes.items()
            }
            native_revisions = dict(validate_native_runtimes(def_targets))

        plan = self.prepare_plan(
            run_id=resolved_run_id,
            native_revisions=native_revisions,
        )

        for integration in self.treatment.integrations:
            if integration.preflight_check is not None:
                integration.preflight_check(plan)

        pre_phases, post_phases = self._split_lifecycle_phases()
        if self.lifecycle is not None and pre_phases:
            for phase in pre_phases:
                hook = getattr(self.lifecycle, phase, None)
                if callable(hook):
                    hook()

        try:
            execution = self._invoke_executor(plan)
        finally:
            if self.lifecycle is not None and post_phases:
                for phase in post_phases:
                    hook = getattr(self.lifecycle, phase, None)
                    if callable(hook):
                        hook()

        collected = self.collector.collect(
            self, execution=execution, run_id=resolved_run_id
        )
        receipt = collected.to_receipt(
            campaign_id=self.campaign.name,
            evaluation_id=self.name,
            treatment=self.treatment.name,
            run_id=resolved_run_id,
        )
        merged_revisions = {**plan.native_revisions, **dict(receipt.native_revisions)}
        merged_digests = {**plan.input_digests, **dict(receipt.input_digests)}
        provenance = dict(receipt.provenance)
        provenance["config"] = to_plain(self.config, dialect="json")
        provenance["primary_metric"] = self.primary_metric
        provenance["higher_is_better"] = self.higher_is_better
        if plan.prompt_sources:
            provenance["prompt_sources"] = plan.prompt_sources
        if plan.prompt_sha256 is not None:
            provenance["prompt_sha256"] = plan.prompt_sha256
        if self.runtime.sagent.model_provider and self.runtime.sagent.model:
            provenance["sagent_model"] = (
                f"{self.runtime.sagent.model_provider}/{self.runtime.sagent.model}"
            )
        final_receipt = RunReceipt(
            campaign_id=receipt.campaign_id,
            run_id=receipt.run_id,
            status=receipt.status,
            native_revisions=merged_revisions,
            input_digests=merged_digests,
            treatment=receipt.treatment,
            native_ids=receipt.native_ids,
            artifacts=receipt.artifacts,
            metrics=receipt.metrics,
            failure_reason=receipt.failure_reason,
            eval_id=receipt.eval_id,
            provenance=provenance,
        )
        if self.output_dir is not None:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            final_receipt.write(self.output_dir / f"{resolved_run_id}.json")
        return final_receipt


__all__ = [
    "CampaignEval",
    "CollectorProtocol",
    "ExecutionPlan",
    "ExecutorProtocol",
    "NoOpExecutor",
    "POST_RUN_LIFECYCLE_PHASES",
    "PRE_RUN_LIFECYCLE_PHASES",
    "PassthroughCollector",
]
