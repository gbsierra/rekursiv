"""Native adapter for the Oscillator campaign used by this eval."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import uuid
import hashlib
import os
import shlex
from collections.abc import Mapping

from campaigns.core import bind_runtime
from campaigns.core.definitions.eval import TreatmentDefinition
from campaigns.core.runtime.native import KnowOpExecutor
from campaigns.core.runtime.pipeline import (
    CampaignContext,
    CampaignPackage,
    EvalPackage,
    NativeExecutor,
    RuntimeBinding,
    require_target,
)
from campaigns.core.runtime.results import ExecutionResult


class OscillatorNativeAdapter(NativeExecutor):
    """Bind graph treatments to the shared KnowOp executor."""

    def execute(
        self,
        *,
        campaign: CampaignPackage | None,
        evaluation: EvalPackage,
        treatment: TreatmentDefinition,
        runtime: RuntimeBinding,
        context: CampaignContext,
    ) -> ExecutionResult:
        if campaign is None:
            raise ValueError("Oscillator execution requires a campaign package")
        target = require_target(context, treatment)
        assert context.execution is not None

        arm = treatment.binding.native.get("arm")
        if not isinstance(arm, str) or not arm.strip():
            raise ValueError(f"treatment {treatment.name!r} has no native arm binding")
        values = context.execution.runtime_values
        context_file = _required_path(values, "context_file")
        trax_override = str(values.get("trax", ""))
        trax_invocation = (
            target.trax_invocation()
            if hasattr(target, "trax_invocation")
            else "trax"
        )
        if trax_override and hasattr(target, "trax_command"):
            declared = tuple(getattr(target, "trax_command"))
            if declared and Path(trax_override).expanduser().resolve() != Path(declared[0]).expanduser().resolve():
                raise ValueError(
                    "--trax does not match the treatment runtime target: "
                    f"{trax_override} != {declared[0]}"
                )
        _validate_context_identity(context_file, target=target, trax_invocation=trax_invocation)
        output_root = (
            context.execution.artifact_root
            or Path(values.get("output_dir", ".runs")).expanduser().resolve()
        )
        run_id = str(values.get("run_id", uuid.uuid4().hex))
        arm_instruction = (
            "Use native `trax influence belief SEQ` immediately before a consequential "
            "decision based on a readable belief."
            if arm == "bounded"
            else "Use ordinary native Trackinizer evidence and confidence paths; do not "
            "call the bounded influence command."
        )
        oscillator_output = output_root / evaluation.definition.name / treatment.name / run_id / "oscillator"
        oscillator_logs = output_root / evaluation.definition.name / treatment.name / run_id / "oscillator-logs"
        oscillator_logs.mkdir(parents=True, exist_ok=True)
        priml_runner = _priml_result_runner(context)
        session_environment = {
            "CAMPAIGN_CONTEXT": str(context_file),
            "TRAX_EXECUTABLE": trax_invocation,
            "TRACKINIZER_ROOT": str(getattr(target, "repository", "")),
            "PRIML_RESULT_RUNNER": (
                priml_runner
            ),
            "OSCILLATOR_OUTPUT_DIR": str(oscillator_output),
            "OSCILLATOR_LOG_DIR": str(oscillator_logs),
            "ARM_INSTRUCTIONS": arm_instruction,
        }
        prompt = context.prompt
        for key, value in session_environment.items():
            prompt = prompt.replace(f"{{{{{key}}}}}", value)
        prompt = prompt.replace(
            "{{CAMPAIGN_CONTEXT_CONTENT}}",
            context_file.read_text(encoding="utf-8"),
        )
        if "{{ARM_INSTRUCTIONS}}" not in context.prompt:
            prompt += "\n\nArm-specific instruction:\n" + arm_instruction
        bound_runtime = bind_runtime(
            runtime,
            values={
                "run_id": run_id,
            },
            session_environment=session_environment,
        )
        receipt = KnowOpExecutor().execute(
            campaign=campaign,
            evaluation=evaluation,
            treatment=treatment,
            runtime=bound_runtime,
            context=replace(
                context,
                prompt=prompt,
                prompt_sha256=hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                session_environment={
                    **context.session_environment,
                    **session_environment,
                },
            ),
        )
        return ExecutionResult.from_receipt(receipt)


def _priml_result_runner(context: CampaignContext) -> str:
    """Build the result-runner command from the selected PriML runtime."""
    if context.execution is None:
        raise ValueError("DP execution requires resolved execution context")
    target = context.execution.native_runtimes.get("priml")
    if target is None:
        raise ValueError("DP execution runtime must declare a native 'priml' runtime")
    interpreter = target.python or target.executable
    if interpreter is None:
        raise ValueError("DP PriML runtime must declare python or executable")
    source_paths = target.source_paths or (target.repository,)
    pythonpath = os.pathsep.join(str(path) for path in source_paths)
    return shlex.join(
        [
            "env",
            f"PYTHONPATH={pythonpath}",
            str(interpreter),
            "-m",
            "priml",
        ]
    )
def _required_path(values: Mapping[str, str], name: str) -> Path:
    if not isinstance(values, Mapping):
        raise TypeError("runtime values must be a mapping")
    value = values.get(name)
    if not value:
        raise ValueError(f"runtime value {name!r} is required")
    path = Path(value).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(path)
    return path


def _validate_context_identity(context_file: Path, *, target: object, trax_invocation: str) -> None:
    """Reject a context bundle that points at a different native graph.

    The context bundle is operator-owned because it contains campaign protocol
    material. Its deployment identity must nevertheless agree with the
    treatment-selected runtime target. Otherwise an agent can obey an older
    path in the bundle and bypass the runtime manifest without any launcher
    error.
    """
    text = context_file.read_text(encoding="utf-8")
    expected = {
        "Trackinizer source": getattr(target, "repository", None),
        "active graph profile": getattr(target, "profile", None),
        "Trackinizer URL": getattr(target, "url", None),
        "graph target": getattr(target, "graph", None),
    }
    has_embedded_identity = any(f"{label}:" in text for label in expected)
    missing = []
    if has_embedded_identity:
        missing.extend(
            f"{label}: {value}"
            for label, value in expected.items()
            if value and f"{label}: `{value}`" not in text
        )
        expected_trax = f"`{trax_invocation}`"
        if expected_trax not in text:
            missing.append(f"exact trax invocation: {trax_invocation}")
    if missing:
        raise ValueError(
            "campaign context identity does not match the selected Trackinizer target: "
            + "; ".join(missing)
        )


__all__ = ["OscillatorNativeAdapter"]
