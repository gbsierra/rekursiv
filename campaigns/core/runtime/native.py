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

import yaml

from campaigns.core.adapters.knowop import (
    NATIVE_SESSION_ENVIRONMENT_CAPABILITY,
    KnowOpRunSpec,
    run_knowop,
    KnowOpHostConnection,
)
from campaigns.core.adapters.priml import NativeExperimentRef, validate_native_factory
from campaigns.core.definitions.native import FactoryReference
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.runtime.execution import NativeRunOptions, run_native
from campaigns.core.runtime.pipeline import CampaignContext, CampaignPackage, EvalPackage, NativeExecutor, RuntimeBinding
from campaigns.core.runtime.preflight import validate_knowop_topology
from campaigns.core.runtime.native_runtime import require_capabilities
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


def _declared_input_contract(campaign: CampaignPackage) -> str:
    """Return the campaign's input declarations for the native coordinator.

    Input acquisition is owned by the concrete campaign, not by this generic
    runtime.  The runtime nevertheless must show the coordinator the exact
    declaration it is expected to follow.  Previously the prompt contained
    only prose, so an agent reconstructed a pinned revision by hand and
    submitted a malformed dataset download command.  Passing the declarative
    files through unchanged preserves ownership while removing that ambiguity.
    """
    paths = [campaign.manifest.input_manifest]
    try:
        data = yaml.safe_load(paths[0].read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    if isinstance(data, dict):
        for value in data.get("inputs", {}).values() if isinstance(data.get("inputs"), dict) else ():
            if isinstance(value, dict) and isinstance(value.get("acquisition"), str):
                candidate = (paths[0].parent / value["acquisition"]).resolve()
                if candidate.is_file():
                    paths.append(candidate)
        for item in data.get("inputs", []) if isinstance(data.get("inputs"), list) else ():
            if isinstance(item, dict) and isinstance(item.get("acquisition"), str):
                candidate = (paths[0].parent / item["acquisition"]).resolve()
                if candidate.is_file():
                    paths.append(candidate)
    chunks = []
    for path in dict.fromkeys(paths):
        try:
            chunks.append(f"# {path}\n{path.read_text(encoding='utf-8').strip()}")
        except OSError:
            continue
    return "\n\n".join(chunks)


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
            validate_native_factory(
                python,
                experiment,
                source=Path(priml_source) if priml_source else None,
            )
            timeout = context.execution_budget.bounded_duration(
                values.get("timeout_seconds")
            )
            artifacts = run_native(
                NativeRunOptions(
                    experiment=experiment,
                    python=python,
                    output_dir=output_dir,
                    timeout_seconds=timeout if timeout is not None else 300.0,
                    environment={**os.environ, **values, **context.environment},
                    priml_source=Path(priml_source) if priml_source else None,
                )
            )
        except Exception as error:
            artifacts = {"log": str(output_dir / "knowop.log")}
            native_ids = {}
            if isinstance(error, TimeoutError):
                session_id = getattr(error, "session_id", None)
                session_log = getattr(error, "session_log", None)
                if session_id:
                    native_ids["knowop_session"] = session_id
                if session_log:
                    artifacts["session_log"] = str(session_log)
            return RunReceipt(
                campaign_id=campaign.manifest.name,
                run_id=run_id,
                status="failed",
                treatment=treatment.name,
                eval_id=evaluation.definition.name,
                failure_reason=f"{type(error).__name__}: {error}",
                native_ids=native_ids,
                artifacts=artifacts,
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
            target = context.execution.runtime_target if context.execution else runtime.target_for(treatment)
            target_environment = getattr(target, "execution_environment", None)
            if callable(target_environment):
                session_environment.update(
                    {str(name): str(value) for name, value in target_environment().items()}
                )
            host_connection = None
            if runtime.values.get("knowop_manage_host") == "true":
                if not values.get("knowop_host") or not values.get("knowop_profile"):
                    raise ValueError("managed KnowOp host requires knowop_host and knowop_profile")
                secret_environment = getattr(target, "secret_execution_environment", None)
                if not callable(secret_environment):
                    raise ValueError("managed KnowOp host requires a target secret environment")
                host_environment = dict(environment)
                host_environment.update(secret_environment())
                if target_environment := getattr(target, "execution_environment", None):
                    host_environment.update(
                        {str(name): str(value) for name, value in target_environment().items()}
                    )
                host_connection = KnowOpHostConnection.start(
                    knowop=Path(values["knowop"]),
                    profile=str(values["knowop_profile"]),
                    host=str(values["knowop_host"]),
                    environment=host_environment,
                    log_path=output_dir / "knowop-host.log",
                    timeout_seconds=300.0,
                )
            placement = values.get(
                "knowop_placement",
                "host" if values.get("knowop_host") else "current",
            )
            if placement not in {"current", "host"}:
                raise ValueError("KnowOp placement must be 'current' or 'host'")
            remote = placement == "host"
            if runtime.knowop_session_environment == "native":
                knowop_runtime = runtime.native_runtimes.get("knowop")
                if knowop_runtime is None:
                    raise RuntimeError(
                        "native session environment requires a pinned KnowOp runtime"
                    )
                require_capabilities(
                    knowop_runtime.capabilities,
                    (NATIVE_SESSION_ENVIRONMENT_CAPABILITY,),
                    owner="KnowOp",
                )
            native_time_limit = context.execution_budget.bounded_duration(
                values.get("time_limit")
            )
            wait_timeout = context.execution_budget.bounded_duration(
                values.get("timeout_seconds")
            )
            if wait_timeout is None and native_time_limit is not None:
                # The remote native limit remains the hard protocol bound. A
                # small operator-declared grace only keeps the local waiter
                # alive long enough to receive the terminal receipt.
                wait_timeout = native_time_limit + runtime.knowop_shutdown_grace_seconds
            # The Sagent process has its own native tools and can otherwise
            # fall back to a saved KnowOp/Trax profile.  Give those tools the
            # same resolved target that the launcher uses, so an agent cannot
            # silently escape this campaign's host or graph.
            target_context = getattr(target, "execution_context", None)
            target_values = target_context() if callable(target_context) else {}
            target_lines = "".join(
                f"- {name}: {value}\n" for name, value in sorted(target_values.items())
            )
            input_contract = _declared_input_contract(campaign)
            if native_time_limit is not None:
                # Make the drain requirement concrete for the coordinator.
                # The generic runtime cannot inspect arbitrary child jobs, but
                # it can prevent the recurring mistake of spending the entire
                # parent session on a child and losing its terminal receipt.
                drain_seconds = max(120, min(300, native_time_limit * 0.2))
                child_deadline = max(60, native_time_limit - drain_seconds)
                deadline_lines = (
                    f"- Parent session limit: {int(native_time_limit)} seconds\n"
                    f"- Reserve at least {int(drain_seconds)} seconds for result drain\n"
                    f"- Child-work deadline: stop submitting work by {int(child_deadline)} seconds\n"
                )
            else:
                deadline_lines = "- Parent session limit: provider-defined; reserve drain time explicitly\n"
            trax_invocation = target_values.get("Trax executable")
            target_instructions = (
                "Resolved native target context (authoritative):\n"
                f"{target_lines}"
                if target_lines
                else ""
            )
            tool_instructions = (
                "When invoking the target's native tools, use the exact command "
                f"provided above: {trax_invocation}. Do not use a saved default "
                "or an unqualified executable.\n"
                if trax_invocation
                else ""
            )
            system_prompt = (
                f"{context.prompt}\n\n"
                "Resolved native execution target for this run (authoritative):\n"
                f"- KnowOp executable: {values.get('knowop', '<unspecified>')}\n"
                f"- KnowOp profile: {values.get('knowop_profile', '<unspecified>')}\n"
                f"- KnowOp host: {values.get('knowop_host', '<unspecified>')}\n"
                f"- Campaign result JSON: {values.get('result_path', '<declare result_path>')}\n"
                f"{deadline_lines}"
                f"{target_instructions}"
                "When invoking native tools, use the authoritative values above; do "
                "not use saved defaults or another campaign.\n"
                f"{tool_instructions}"
                "For native inputs, follow the input contract below exactly. Do not "
                "retype revisions from memory or invent a second acquisition recipe; "
                "record any acquisition failure before retrying.\n\n"
                "Authoritative campaign input contract:\n"
                f"{input_contract}\n"
            )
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
                    host=values.get("knowop_host") if remote else None,
                    check_connection=runtime.knowop_connection_check,
                    environment=environment,
                    session_environment=session_environment,
                    session_environment_mode=runtime.knowop_session_environment,
                    system_prompt=system_prompt,
                    initial_prompt=context.initial_prompt,
                    session_name=(
                        f"{campaign.manifest.name}-{treatment.name}-{run_id[:8]}"
                    ),
                    wait=not bool(values.get("submit_only")),
                    time_limit=_time_limit(native_time_limit),
                    timeout_seconds=wait_timeout,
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
        finally:
            if host_connection is not None:
                host_connection.stop()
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
            # ``run_knowop`` waits when this is not a submit-only launch, so
            # the native session has reached its terminal state here.  Keep
            # asynchronous launches distinguishable for callers that opt out
            # of waiting.
            status=("complete" if result.waited else "submitted"),
            treatment=treatment.name,
            eval_id=evaluation.definition.name,
            native_ids={"knowop_session": result.session_id},
            artifacts={
                "log": str(result.log_path),
                "prompt_sha256": context.prompt_sha256,
                "prompt_sources": [str(path) for path in context.prompt_sources],
                **({"campaign_result": str(values["result_path"])} if values.get("result_path") else {}),
            },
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


def _time_limit(seconds: float | None) -> str | None:
    """Render a normalized budget duration for KnowOp's native CLI."""
    if seconds is None:
        return None
    whole = int(seconds)
    if seconds != whole:
        raise ValueError("KnowOp time limits must be whole seconds")
    return str(whole)


__all__ = ["KnowOpExecutor", "PriMLExecutor", "native_sequence"]
