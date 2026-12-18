"""Native execution binding for campaign packages.

The executor translates a campaign's native reference into a PriML launch and
records the resulting native artifacts.  It contains no substrate-specific
implementation.
"""

from __future__ import annotations

import sys
import uuid
import os
import json
from pathlib import Path

from campaigns.core.adapters.knowop import KnowOpRunSpec, run_knowop
from campaigns.core.adapters.priml import NativeExperimentRef
from campaigns.core.definitions.native import FactoryReference
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.runtime.execution import NativeRunOptions, run_native
from campaigns.core.runtime.pipeline import CampaignContext, CampaignPackage, EvalPackage, NativeExecutor, RuntimeBinding
from campaigns.core.runtime.preflight import validate_knowop_topology
from campaigns.core.definitions.eval import TreatmentDefinition


def native_sequence(source: object, owner: str, key: str) -> tuple[str, ...]:
    """Read one adapter-owned argument sequence from opaque native data."""
    if not isinstance(source, dict):
        return ()
    section = source.get(owner, {})
    if not isinstance(section, dict):
        return ()
    values = section.get(key, ())
    if not isinstance(values, (list, tuple)) or any(not isinstance(value, str) for value in values):
        raise ValueError(f"native.{owner}.{key} must be a sequence of strings")
    return tuple(values)


class PriMLExecutor(NativeExecutor):
    """Execute a campaign's declared PriML factory through PriML's CLI."""

    def execute(
        self,
        *,
        campaign: CampaignPackage | None,
        evaluation: EvalPackage,
        treatment: TreatmentDefinition,
        runtime: RuntimeBinding,
        context: CampaignContext,
    ) -> RunReceipt:
        if campaign is None:
            raise ValueError("PriML execution requires a campaign package")

        values = runtime.values
        run_id = str(values.get("run_id", uuid.uuid4().hex))
        output_root = Path(values.get("output_dir", ".runs"))
        output_dir = output_root / evaluation.definition.name / treatment.name / run_id
        python = Path(values.get("python", sys.executable))
        priml_source = values.get("priml_source")
        experiment = NativeExperimentRef(
            factory=FactoryReference(owner=campaign.manifest.substrate_owner, name=campaign.manifest.substrate_factory),
            overrides=native_sequence(runtime.native, "priml", "overrides")
            + native_sequence(treatment.binding.native, "priml", "overrides"),
        )

        try:
            artifacts = run_native(
                NativeRunOptions(
                    experiment=experiment,
                    python=python,
                    output_dir=output_dir,
                    timeout_seconds=float(values.get("timeout_seconds", "300")),
                    environment={**os.environ, **values, **context.environment},
                    priml_source=Path(priml_source) if priml_source else None,
                )
            )
        except Exception as error:
            return RunReceipt(
                campaign_id=campaign.manifest.name,
                run_id=run_id,
                status="failed",
                treatment=treatment.name,
                eval_id=evaluation.definition.name,
                failure_reason=f"{type(error).__name__}: {error}",
            )

        artifact_paths = {
            name: str(path)
            for name, path in {
                "run_dir": artifacts.run_dir,
                "log": artifacts.log,
                "config": artifacts.config,
                "metrics": artifacts.metrics,
                "results": artifacts.results,
                "checkpoints": artifacts.checkpoints,
            }.items()
            if path is not None
        }
        metrics = _read_metrics(artifacts.metrics)
        return RunReceipt(
            campaign_id=campaign.manifest.name,
            run_id=run_id,
            status="complete",
            treatment=treatment.name,
            eval_id=evaluation.definition.name,
            native_revisions={key.removeprefix("revision."): value for key, value in values.items() if key.startswith("revision.")},
            artifacts=artifact_paths,
            metrics=metrics,
        )


class KnowOpExecutor(NativeExecutor):
    """Run Sagent through KnowOp without reimplementing either lifecycle."""

    def execute(
        self,
        *,
        campaign: CampaignPackage | None,
        evaluation: EvalPackage,
        treatment: TreatmentDefinition,
        runtime: RuntimeBinding,
        context: CampaignContext,
    ) -> RunReceipt:
        if campaign is None:
            raise ValueError("KnowOp execution requires a campaign package")
        values = runtime.values
        validate_knowop_topology(runtime=runtime, target=runtime.target_for(treatment))
        run_id = str(values.get("run_id", uuid.uuid4().hex))
        output_dir = (
            Path(values.get("output_dir", ".runs"))
            / evaluation.definition.name
            / treatment.name
            / run_id
        )
        args = native_sequence(runtime.native, "sagent", "args") + native_sequence(
            treatment.binding.native, "sagent", "args"
        )
        try:
            environment = runtime.local_launcher_environment(os.environ)
            session_environment = dict(context.session_environment)
            remote = bool(values.get("knowop_host"))
            result = run_knowop(
                KnowOpRunSpec(
                    knowop=Path(values.get("knowop", "knowop")),
                    sagent_args=args,
                    cwd=(
                        Path(values["launcher_cwd"])
                        if values.get("launcher_cwd")
                        else (Path(values["cwd"]) if not remote and values.get("cwd") else None)
                    ),
                    remote_cwd=(
                        str(values["knowop_remote_cwd"])
                        if values.get("knowop_remote_cwd")
                        else (str(values["cwd"]) if not remote and values.get("cwd") else None)
                    ),
                    profile=values.get("knowop_profile"),
                    host=values.get("knowop_host"),
                    environment=environment,
                    session_environment=session_environment,
                    session_environment_mode=runtime.knowop_session_environment,
                    system_prompt=context.prompt,
                    time_limit=(
                        str(values["time_limit"])
                        if values.get("time_limit")
                        else None
                    ),
                    timeout_seconds=(
                        float(values["timeout_seconds"])
                        if values.get("timeout_seconds")
                        else None
                    ),
                    log_path=output_dir / "knowop.log",
                )
            )
        except Exception as error:
            return RunReceipt(
                campaign_id=campaign.manifest.name,
                run_id=run_id,
                status="failed",
                treatment=treatment.name,
                eval_id=evaluation.definition.name,
                failure_reason=f"{type(error).__name__}: {error}",
            )
        if result.session_id is None:
            return RunReceipt(
                campaign_id=campaign.manifest.name,
                run_id=run_id,
                status="failed",
                treatment=treatment.name,
                eval_id=evaluation.definition.name,
                failure_reason="KnowOp completed without returning a session id",
                artifacts={"log": str(result.log_path)},
            )
        return RunReceipt(
            campaign_id=campaign.manifest.name,
            run_id=run_id,
            status="submitted",
            treatment=treatment.name,
            eval_id=evaluation.definition.name,
            native_ids={"knowop_session": result.session_id},
            artifacts={"log": str(result.log_path)},
        )


def _read_metrics(path: Path | None) -> dict[str, object]:
    """Preserve a native metrics object without defining its schema here."""
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {"native": value}


__all__ = ["KnowOpExecutor", "PriMLExecutor", "native_sequence"]
