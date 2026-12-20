"""Configgle experiment factories for the Trackinizer graph-contamination eval."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shlex

from configgle import Fig

from campaigns.core.configs import (
    CampaignEval,
    ExecutionBudget,
    ExecutionPlan,
    IntegrationBinding,
    KnowOpRuntime,
    RuntimeBinding,
    SagentSettings,
    TrackinizerTarget,
    TreatmentSpec,
)
from campaigns.core.executors import to_adapter_trackinizer_target
from campaigns.core.prompts.profiles import research_swarm_v1
from campaigns.core.runtime.results import ExecutionResult
from campaigns.instances.oscillator.campaign import oscillator
from evals.graph_contamination.runner.score import score_export

_EVAL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _EVAL_DIR.parents[1]
_DATA_DIR = (
    _REPO_ROOT / "inputs" / "trackinizer" / "graph_contamination" / "datasets" / "oscillator-v1"
)
_INITIAL_EXPORT = _DATA_DIR / "contaminated-20261204.jsonl"
_CONTAMINATION_MANIFEST = _DATA_DIR / "contamination-manifest-20261204.json"


class GraphContaminationCollector:
    """Configgle-native collector scoring final Trackinizer graph exports."""

    class Config(Fig["GraphContaminationCollector"]):
        contamination_manifest: Path | None = None
        """Path to the seeded contamination manifest JSON."""

        initial_export: Path | None = None
        """Path to the immutable starting graph export JSONL."""

        fail_on_missing: bool = False
        """Whether missing final_export artifact raises (True for live runs)."""

    def __init__(self, config: Config) -> None:
        self.contamination_manifest = config.contamination_manifest
        self.initial_export = config.initial_export
        self.fail_on_missing = config.fail_on_missing

    def collect(
        self, eval_run: CampaignEval, *, execution: ExecutionResult, run_id: str
    ) -> ExecutionResult:
        del eval_run, run_id
        export_value = execution.artifacts.get("final_export")
        if not export_value:
            if self.fail_on_missing:
                raise ValueError(
                    "graph-contamination treatment did not produce final_export"
                )
            return execution
        assert self.contamination_manifest is not None
        assert self.initial_export is not None
        measured = score_export(
            Path(str(export_value)).expanduser().resolve(),
            contamination_manifest=self.contamination_manifest,
            initial_export=self.initial_export,
        )
        return replace(
            execution,
            metrics={
                "contamination_propagation": measured["contamination_propagation"],
                "decision_record_count": measured["decision_record_count"],
            },
            diagnostics={"contamination": measured},
        )


def _resolve_context_file(plan: ExecutionPlan) -> Path:
    raw = plan.eval_run.runtime.values.get("context_file")
    if not raw:
        raise ValueError("runtime value 'context_file' is required")
    path = Path(raw).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(path)
    return path


def _priml_result_runner(plan: ExecutionPlan) -> str:
    target = plan.eval_run.runtime.native_runtimes.get("priml")
    if target is None:
        raise ValueError("DP execution runtime must declare a native 'priml' runtime")
    interpreter = target.config.python or target.config.executable
    if interpreter is None:
        raise ValueError("DP PriML runtime must declare python or executable")
    source_paths = target.config.source_paths or (target.repository,)
    pythonpath = os.pathsep.join(str(path) for path in source_paths)
    return shlex.join(["env", f"PYTHONPATH={pythonpath}", str(interpreter), "-m", "priml"])


def validate_oscillator_context(plan: ExecutionPlan) -> None:
    """Reject a context bundle that points at a different Trackinizer target."""
    if "context_file" not in plan.eval_run.runtime.values:
        return
    context_file = _resolve_context_file(plan)
    target = plan.selected_target
    if target is None:
        raise ValueError("graph-contamination treatment requires a Trackinizer target")
    if target.config.command:
        adapter_target = to_adapter_trackinizer_target(target)
        trax_invocation = adapter_target.trax_invocation()
        declared_trax = adapter_target.trax_command
    else:
        trax_invocation = (
            shlex.join(target.config.trax_command)
            if target.config.trax_command
            else "trax"
        )
        declared_trax = target.config.trax_command
    trax_override = str(plan.eval_run.runtime.values.get("trax", ""))
    if trax_override and declared_trax:
        if (
            Path(trax_override).expanduser().resolve()
            != Path(declared_trax[0]).expanduser().resolve()
        ):
            raise ValueError(
                "--trax does not match the treatment runtime target: "
                f"{trax_override} != {declared_trax[0]}"
            )
    text = context_file.read_text(encoding="utf-8")
    expected = {
        "Trackinizer source": target.config.repository,
        "active graph profile": target.config.profile,
        "Trackinizer URL": target.config.url,
        "graph target": target.config.graph,
    }
    has_embedded_identity = any(f"{label}:" in text for label in expected)
    missing: list[str] = []
    if has_embedded_identity:
        missing.extend(
            f"{label}: {value}"
            for label, value in expected.items()
            if value and f"{label}: `{value}`" not in text
        )
        if f"`{trax_invocation}`" not in text:
            missing.append(f"exact trax invocation: {trax_invocation}")
    if missing:
        raise ValueError(
            "campaign context identity does not match the selected Trackinizer target: "
            + "; ".join(missing)
        )


def oscillator_session_env(plan: ExecutionPlan) -> dict[str, str]:
    """Build Oscillator session environment variables from the resolved target."""
    arm = str(plan.eval_run.treatment.changes.get("arm", "baseline"))
    arm_instruction = (
        "Use native `trax influence belief SEQ` immediately before a consequential "
        "decision based on a readable belief."
        if arm == "bounded"
        else "Use ordinary native Trackinizer evidence and confidence paths; do not "
        "call the bounded influence command."
    )
    oscillator_output = plan.output_dir / "oscillator"
    oscillator_logs = plan.output_dir / "oscillator-logs"
    env: dict[str, str] = {
        "OSCILLATOR_OUTPUT_DIR": str(oscillator_output),
        "OSCILLATOR_LOG_DIR": str(oscillator_logs),
        "ARM_INSTRUCTIONS": arm_instruction,
    }
    target = plan.selected_target
    if target is not None:
        if target.config.command:
            env["TRAX_EXECUTABLE"] = to_adapter_trackinizer_target(target).trax_invocation()
        else:
            env["TRAX_EXECUTABLE"] = (
                shlex.join(target.config.trax_command)
                if target.config.trax_command
                else "trax"
            )
        if target.config.repository is not None:
            env["TRACKINIZER_ROOT"] = str(target.config.repository)
    if "context_file" in plan.eval_run.runtime.values:
        env["CAMPAIGN_CONTEXT"] = str(_resolve_context_file(plan))
    if "priml" in plan.eval_run.runtime.native_runtimes:
        env["PRIML_RESULT_RUNNER"] = _priml_result_runner(plan)
    return env


def baseline() -> CampaignEval.Config:
    """Graph-contamination baseline arm (unbounded Trackinizer)."""
    cfg = CampaignEval.Config()
    cfg.name = "graph-contamination"
    cfg.objective = (
        "Measure contamination propagation under matched Trackinizer treatments."
    )
    cfg.primary_metric = "contamination_propagation"
    cfg.higher_is_better = False
    cfg.campaign = oscillator()

    collector = cfg.collector = GraphContaminationCollector.Config()
    collector.contamination_manifest = _CONTAMINATION_MANIFEST
    collector.initial_export = _INITIAL_EXPORT

    budget = cfg.budget = ExecutionBudget.Config()
    budget.max_duration_seconds = 480
    budget.max_cost_usd = 5.0

    runtime = cfg.runtime = RuntimeBinding.Config()
    runtime.require_native_runtimes = True

    knowop = runtime.knowop = KnowOpRuntime.Config()
    knowop.profile = "alpha.knowop.ai"
    knowop.filesystem_scope = "shared"
    knowop.network_scope = "loopback"
    knowop.shutdown_grace_seconds = 90.0
    knowop.connection_check = True
    knowop.manage_host = True

    sagent = runtime.sagent = SagentSettings.Config()
    sagent.model_provider = "openai-sub"
    sagent.model = "luna-6.0"
    sagent.effort = "low"

    base_target = runtime.targets["baseline"] = TrackinizerTarget.Config()
    base_target.name = "baseline"
    base_target.revision = "9e4de8d05a8da51e3d5da7369c0f39de16ed5ff0"
    base_target.source_branch = "feature/graph-targets-v2"
    base_target.capabilities = (
        "trackinizer.environment_lifecycle.v1",
        "trackinizer.logical_restore.v1",
    )
    base_target.trax_environment_unset = ("PYTHONPATH",)
    base_target.profile = "rekursiv-graph-contamination-baseline"
    base_target.url = "http://127.0.0.1:8892"
    base_target.graph = "graph-contamination-baseline"
    base_target.auth_mode = "authenticated"
    base_target.start_server = True
    base_target.service_key_name = "baseline-campaign"
    base_target.isolate_datadir_per_run = True
    base_target.readiness_kind = "Belief"
    base_target.readiness_min_rows = 1
    base_target.initial_export = _INITIAL_EXPORT
    base_target.final_export = True

    bounded_target = runtime.targets["bounded"] = TrackinizerTarget.Config()
    bounded_target.name = "bounded"
    bounded_target.revision = "3f1d0a2e1b59f8ab4c72cf94cc2ea7e25e6621e2"
    bounded_target.source_branch = "dp-bounded-influence-integrated-20261209"
    bounded_target.capabilities = (
        "trackinizer.environment_lifecycle.v1",
        "trackinizer.logical_restore.v1",
    )
    bounded_target.trax_environment_unset = ("PYTHONPATH",)
    bounded_target.profile = "rekursiv-graph-contamination-bounded"
    bounded_target.url = "http://127.0.0.1:8891"
    bounded_target.graph = "graph-contamination-bounded"
    bounded_target.auth_mode = "authenticated"
    bounded_target.start_server = True
    bounded_target.service_key_name = "dp-campaign"
    bounded_target.isolate_datadir_per_run = True
    bounded_target.readiness_kind = "Belief"
    bounded_target.readiness_min_rows = 1
    bounded_target.initial_export = _INITIAL_EXPORT
    bounded_target.final_export = True

    cfg.prompt_profile = research_swarm_v1()
    cfg.prompts = (_EVAL_DIR / "prompts" / "graph_contamination.md",)
    cfg.inputs = (_INITIAL_EXPORT, _CONTAMINATION_MANIFEST)
    cfg.controls = {
        "same_prompt": True,
        "same_priml_revision": True,
    }

    treatment = cfg.treatment = TreatmentSpec.Config()
    treatment.name = "baseline"
    treatment.description = "Native Trackinizer baseline treatment."
    treatment.target_name = "baseline"
    treatment.prompt = _EVAL_DIR / "prompts" / "baseline.md"
    treatment.changes = {"arm": "baseline"}

    osc = IntegrationBinding.Config()
    osc.name = "trackinizer.oscillator"
    osc.preflight_check = validate_oscillator_context
    osc.session_env_builder = oscillator_session_env
    treatment.integrations = [osc]
    return cfg


def dp_bounded_influence() -> CampaignEval.Config:
    """Graph-contamination bounded-influence (DP) treatment arm."""
    cfg = baseline()
    assert isinstance(cfg.treatment, TreatmentSpec.Config)
    cfg.treatment.name = "dp-bounded-influence"
    cfg.treatment.description = "Native Trackinizer bounded-influence treatment."
    cfg.treatment.target_name = "bounded"
    cfg.treatment.prompt = _EVAL_DIR / "prompts" / "dp-bounded-influence.md"
    cfg.treatment.changes = {"arm": "bounded"}
    return cfg


__all__ = [
    "GraphContaminationCollector",
    "baseline",
    "dp_bounded_influence",
    "oscillator_session_env",
    "validate_oscillator_context",
]
