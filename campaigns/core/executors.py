"""Configgle-native executor wrappers over the real PriML, KnowOp, and Trackinizer adapters.

These classes contain zero reimplemented native logic: they translate a
prepared ``ExecutionPlan`` (built once by ``CampaignEval``) directly into the
existing native adapter calls (``campaigns.core.adapters.{priml,knowop,trackinizer}``,
``campaigns.core.runtime.execution``, and ``campaigns.core.runtime.preflight``).
"""

from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any

from configgle import Fig
import yaml

from campaigns.core.adapters.knowop import (
    NATIVE_SESSION_ENVIRONMENT_CAPABILITY,
    KnowOpHostConnection,
    KnowOpRunSpec,
    run_knowop,
)
from campaigns.core.adapters.priml import (
    NativeExperimentRef,
    NativeRunArtifacts,
    validate_native_factory,
)
from campaigns.core.adapters.trackinizer import (
    TrackinizerLifecycleAdapter,
    TrackinizerTarget as AdapterTrackinizerTarget,
)
from campaigns.core.campaign_configs import Campaign
from campaigns.core.definitions.native import FactoryReference
from campaigns.core.eval_config import CampaignEval, ExecutionPlan
from campaigns.core.runtime.execution import NativeRunOptions, run_native
from campaigns.core.runtime.native_runtime import require_capabilities
from campaigns.core.runtime.preflight import validate_knowop_topology
from campaigns.core.runtime.results import ExecutionResult
from campaigns.core.runtime_configs import TrackinizerTarget


def to_adapter_trackinizer_target(
    target: TrackinizerTarget,
) -> AdapterTrackinizerTarget:
    """Translate a Configgle TrackinizerTarget into the native adapter record."""
    cfg = target.config
    return AdapterTrackinizerTarget(
        command=cfg.command,
        trax_command=cfg.trax_command,
        trax_environment_unset=cfg.trax_environment_unset,
        database_args=cfg.database_args,
        profile=cfg.profile,
        url=cfg.url,
        graph=cfg.graph,
        auth_mode=cfg.auth_mode,
        repository=cfg.repository,
        revision=cfg.revision,
        source_branch=cfg.source_branch,
        capabilities=cfg.capabilities,
        config_home=cfg.config_home,
        service_key_name=cfg.service_key_name,
        service_key_dir=cfg.service_key_dir,
        allow_dirty=cfg.allow_dirty,
        start_server=cfg.start_server,
        isolate_datadir_per_run=cfg.isolate_datadir_per_run,
        readiness_kind=cfg.readiness_kind,
        readiness_min_rows=cfg.readiness_min_rows,
    )


def build_trackinizer_lifecycle(
    target: TrackinizerTarget,
) -> TrackinizerLifecycleAdapter:
    """Build the native TrackinizerLifecycleAdapter from a Configgle target."""
    return TrackinizerLifecycleAdapter(
        to_adapter_trackinizer_target(target),
        initial_export=target.config.initial_export,
        final_export=target.config.final_export,
    )


def _read_metrics(path: Path | None) -> dict[str, Any]:
    """Preserve a native metrics object without defining its schema here."""
    if path is None:
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {"native": value}


def _artifacts_to_dict(artifacts: NativeRunArtifacts) -> dict[str, str]:
    """Convert NativeRunArtifacts paths into a JSON-safe string mapping."""
    entries = {
        "run_dir": artifacts.run_dir,
        "log": artifacts.log,
        "config": artifacts.config,
        "metrics": artifacts.metrics,
        "results": artifacts.results,
        "checkpoints": artifacts.checkpoints,
    }
    return {name: str(path) for name, path in entries.items() if path is not None}


def _time_limit(seconds: float | None) -> str | None:
    """Render a normalized budget duration for KnowOp's native CLI."""
    if seconds is None:
        return None
    whole = int(seconds)
    if seconds != whole:
        raise ValueError("KnowOp time limits must be whole seconds")
    return str(whole)


def _declared_input_contract(campaign: Campaign) -> str:
    """Return the campaign's declarative input files for the remote coordinator."""
    manifest = campaign.config.input_manifest
    if manifest is None or not manifest.is_file():
        return ""
    paths = [manifest]
    try:
        data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    if isinstance(data, Mapping):
        raw_inputs = data.get("inputs", {})
        entries = raw_inputs.values() if isinstance(raw_inputs, Mapping) else raw_inputs
        if isinstance(entries, (list, tuple)) or hasattr(entries, "__iter__"):
            for value in entries:
                if isinstance(value, Mapping) and isinstance(value.get("acquisition"), str):
                    candidate = (manifest.parent / value["acquisition"]).resolve()
                    if candidate.is_file():
                        paths.append(candidate)
    chunks: list[str] = []
    for path in dict.fromkeys(paths):
        try:
            chunks.append(f"# {path}\n{path.read_text(encoding='utf-8').strip()}")
        except OSError:
            continue
    return "\n\n".join(chunks)


def _compose_knowop_system_prompt(
    plan: ExecutionPlan,
    *,
    knowop_executable: Path,
    knowop_profile: str | None,
    knowop_host: str | None,
    result_path: str | None,
    native_time_limit: float | None,
    target_values: Mapping[str, str],
    session_environment: Mapping[str, str] | None = None,
    session_environment_mode: str = "prompt",
) -> str:
    """Assemble the authoritative system prompt passed to KnowOp."""
    if native_time_limit is not None:
        drain_seconds = (
            native_time_limit * 0.2
            if native_time_limit < 120
            else max(120, min(300, native_time_limit * 0.2))
        )
        child_deadline = native_time_limit - drain_seconds
        deadline_lines = (
            f"- Parent session limit: {int(native_time_limit)} seconds\n"
            f"- Reserve at least {int(drain_seconds)} seconds for result drain\n"
            f"- Child-work deadline: stop submitting work by {int(child_deadline)} seconds\n"
        )
    else:
        deadline_lines = (
            "- Parent session limit: provider-defined; reserve drain time explicitly\n"
        )
    target_lines = "".join(
        f"- {name}: {value}\n" for name, value in sorted(target_values.items())
    )
    target_instructions = (
        f"Resolved native target context (authoritative):\n{target_lines}"
        if target_lines
        else ""
    )
    trax_invocation = target_values.get("Trax executable")
    tool_instructions = (
        "When invoking the target's native tools, use the exact command "
        f"provided above: {trax_invocation}. Do not use a saved default "
        "or an unqualified executable.\n"
        if trax_invocation
        else ""
    )
    input_contract = _declared_input_contract(plan.eval_run.campaign)
    base_prompt = plan.rendered_prompt
    for key, value in plan.session_env.items():
        base_prompt = base_prompt.replace(f"{{{{{key}}}}}", value)
    session_env_section = ""
    if session_environment_mode == "prompt" and session_environment:
        env_lines = "".join(
            f"- {name}={value}\n" for name, value in sorted(session_environment.items())
        )
        session_env_section = (
            "Authoritative session environment (use these exact values):\n"
            f"{env_lines}"
        )
    parts = [
        base_prompt,
        "\n\nResolved native execution target for this run (authoritative):\n"
        f"- KnowOp executable: {knowop_executable}\n"
        f"- KnowOp profile: {knowop_profile or '<unspecified>'}\n"
        f"- KnowOp host: {knowop_host or '<unspecified>'}\n"
        f"- Campaign result JSON: {result_path or '<declare result_path>'}\n"
        f"{deadline_lines}"
        f"{target_instructions}"
        f"{session_env_section}"
        "When invoking native tools, use the authoritative values above; do "
        "not use saved defaults or another campaign.\n"
        f"{tool_instructions}",
    ]
    if input_contract:
        parts.append(
            "For native inputs, follow the input contract below exactly. Do not "
            "retype revisions from memory or invent a second acquisition recipe; "
            "record any acquisition failure before retrying.\n\n"
            "Authoritative campaign input contract:\n"
            f"{input_contract}\n"
        )
    return "".join(parts)


class PriMLNativeExecutor:
    """Execute a CampaignEval's PriML substrate factory via PriML's CLI."""

    class Config(Fig["PriMLNativeExecutor"]):
        python: Path | None = None
        """Python interpreter running PriML (None = current sys.executable)."""

        priml_source: Path | None = None
        """Optional local PriML source checkout."""

        overrides: tuple[str, ...] = ()
        """Native PriML Configgle overrides forwarded as --override KEY=VALUE."""

        timeout_seconds: float | None = None
        """Optional per-run timeout bounded by eval_run.budget (default 300s)."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.python = config.python or Path(sys.executable)
        self.priml_source = config.priml_source
        self.overrides = config.overrides
        self.timeout_seconds = config.timeout_seconds

    def execute(
        self,
        eval_run: CampaignEval,
        *,
        run_id: str,
        plan: ExecutionPlan | None = None,
    ) -> ExecutionResult:
        resolved_plan = plan or eval_run.prepare_plan(run_id=run_id)
        output_dir = resolved_plan.output_dir
        raw_source = self.priml_source or eval_run.runtime.values.get("priml_source")
        priml_source = Path(raw_source) if raw_source is not None else None
        experiment = NativeExperimentRef(
            factory=FactoryReference(
                owner=eval_run.campaign.substrate_owner,
                name=eval_run.campaign.substrate_factory,
            ),
            overrides=self.overrides,
        )
        try:
            validate_native_factory(self.python, experiment, source=priml_source)
            timeout = eval_run.budget.bounded_duration(self.timeout_seconds)
            if timeout is None:
                timeout = 300.0
            environment = {
                **resolved_plan.launcher_env,
                **eval_run.runtime.values,
            }
            artifacts = run_native(
                NativeRunOptions(
                    experiment=experiment,
                    python=self.python,
                    output_dir=output_dir,
                    timeout_seconds=timeout,
                    environment=environment,
                    priml_source=priml_source,
                )
            )
        except Exception as error:
            return ExecutionResult(
                status="failed",
                failure_reason=f"{type(error).__name__}: {error}",
                artifacts={"log": str(output_dir / "priml.log")},
                run_id=run_id,
            )

        return ExecutionResult(
            status="complete",
            artifacts=_artifacts_to_dict(artifacts),
            metrics=_read_metrics(artifacts.metrics),
            native_revisions=dict(resolved_plan.native_revisions),
            run_id=run_id,
        )


class KnowOpNativeExecutor:
    """Submit a CampaignEval to KnowOp using Configgle-native runtime settings."""

    class Config(Fig["KnowOpNativeExecutor"]):
        knowop: Path | None = None
        """Path to the KnowOp CLI executable (None = runtime value 'knowop' or 'knowop')."""

        submit_only: bool = False
        """If True, return immediately after session submission."""

        connection_check: bool | None = None
        """Verify approved KnowOp host connectivity (None = inherit from KnowOpRuntime)."""

        initial_prompt: str | None = None
        """Optional first user task delivered through KnowOp's session relay."""

        sagent_args: tuple[str, ...] = ()
        """Additional opaque Sagent CLI args appended after runtime.sagent settings."""

        cwd: Path | None = None
        """Optional local working directory for KnowOp launcher."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.knowop = config.knowop
        self.submit_only = config.submit_only
        self.connection_check = config.connection_check
        self.initial_prompt = config.initial_prompt
        self.sagent_args = tuple(config.sagent_args)
        self.cwd = config.cwd

    def execute(
        self,
        eval_run: CampaignEval,
        *,
        run_id: str,
        plan: ExecutionPlan | None = None,
    ) -> ExecutionResult:
        resolved_plan = plan or eval_run.prepare_plan(run_id=run_id)
        knowop_cfg = eval_run.runtime.knowop.config
        values = eval_run.runtime.values
        knowop_exec = self.knowop or Path(values.get("knowop", "knowop"))
        profile = knowop_cfg.profile or values.get("knowop_profile")
        host = knowop_cfg.host or values.get("knowop_host")
        remote_cwd = knowop_cfg.remote_cwd or values.get("knowop_remote_cwd")
        check_connection = (
            knowop_cfg.connection_check
            if self.connection_check is None
            else self.connection_check
        )

        adapter_target = (
            to_adapter_trackinizer_target(resolved_plan.selected_target)
            if resolved_plan.selected_target is not None
            and resolved_plan.selected_target.config.command
            else None
        )
        session_environment = dict(resolved_plan.session_env)
        if adapter_target is not None:
            session_environment.update(adapter_target.execution_environment())
        elif resolved_plan.selected_target is not None:
            tcfg = resolved_plan.selected_target.config
            if tcfg.profile:
                session_environment.setdefault("TRACKINIZER_PROFILE", tcfg.profile)
            if tcfg.url:
                session_environment.setdefault("TRACKINIZER_URL", tcfg.url)
            if tcfg.graph:
                session_environment.setdefault("TRACKINIZER_GRAPH", tcfg.graph)

        preflight_values = {
            **values,
            **({"knowop_host": host} if host else {}),
            **({"knowop_remote_cwd": remote_cwd} if remote_cwd else {}),
            **(
                {"knowop_network_scope": knowop_cfg.network_scope}
                if knowop_cfg.network_scope
                else {}
            ),
            **(
                {"knowop_filesystem_scope": knowop_cfg.filesystem_scope}
                if knowop_cfg.filesystem_scope
                else {}
            ),
        }
        preflight_runtime = SimpleNamespace(
            values=preflight_values,
            session_environment=session_environment,
        )
        validate_knowop_topology(runtime=preflight_runtime, target=adapter_target)

        placement = preflight_values.get(
            "knowop_placement", "host" if host else "current"
        )
        if placement not in {"current", "host"}:
            raise ValueError("KnowOp placement must be 'current' or 'host'")
        remote = placement == "host"

        host_connection: KnowOpHostConnection | None = None
        try:
            environment = dict(resolved_plan.launcher_env)
            if knowop_cfg.manage_host:
                if not host or not profile:
                    raise ValueError(
                        "managed KnowOp host requires knowop_host and knowop_profile"
                    )
                host_environment = dict(environment)
                if adapter_target is not None:
                    host_environment.update(adapter_target.secret_execution_environment())
                    host_environment.update(adapter_target.execution_environment())
                host_connection = KnowOpHostConnection.start(
                    knowop=knowop_exec,
                    profile=profile,
                    host=host,
                    environment=host_environment,
                    log_path=resolved_plan.output_dir / "knowop-host.log",
                    timeout_seconds=300.0,
                )

            if knowop_cfg.session_environment_mode == "native":
                knowop_runtime = eval_run.runtime.native_runtimes.get("knowop")
                if knowop_runtime is None:
                    raise RuntimeError(
                        "native session environment requires a pinned KnowOp runtime"
                    )
                require_capabilities(
                    knowop_runtime.config.capabilities,
                    (NATIVE_SESSION_ENVIRONMENT_CAPABILITY,),
                    owner="KnowOp",
                )

            native_time_limit = resolved_plan.timeout_seconds
            wait_timeout = eval_run.budget.bounded_duration(
                values.get("timeout_seconds")
            )
            if wait_timeout is None and native_time_limit is not None:
                wait_timeout = native_time_limit + knowop_cfg.shutdown_grace_seconds

            target_values = (
                adapter_target.execution_context() if adapter_target is not None else {}
            )
            system_prompt = _compose_knowop_system_prompt(
                resolved_plan,
                knowop_executable=knowop_exec,
                knowop_profile=profile,
                knowop_host=host if remote else None,
                result_path=values.get("result_path"),
                native_time_limit=native_time_limit,
                target_values=target_values,
                session_environment=session_environment,
                session_environment_mode=knowop_cfg.session_environment_mode,
            )

            sagent_args = (
                eval_run.runtime.sagent.as_cli_args() + self.sagent_args
            )
            trax_path = Path(values["trax"]) if values.get("trax") else None
            cwd = (
                self.cwd
                or (
                    Path(values["launcher_cwd"])
                    if values.get("launcher_cwd")
                    else (
                        Path(values["cwd"])
                        if not remote and values.get("cwd")
                        else None
                    )
                )
            )
            resolved_remote_cwd = remote_cwd or (
                str(values["cwd"]) if not remote and values.get("cwd") else None
            )
            wait = not self.submit_only and (
                str(values.get("submit_only", "")).strip().lower()
                not in {"1", "true", "yes"}
            )

            result = run_knowop(
                KnowOpRunSpec(
                    knowop=knowop_exec,
                    sagent_args=sagent_args,
                    cwd=cwd,
                    profile=profile,
                    host=host if remote else None,
                    check_connection=check_connection,
                    remote_cwd=resolved_remote_cwd,
                    environment=environment,
                    session_environment=session_environment,
                    session_environment_mode=knowop_cfg.session_environment_mode,
                    system_prompt=system_prompt,
                    initial_prompt=self.initial_prompt,
                    session_name=(
                        f"{eval_run.campaign.name}-{eval_run.treatment.name}-{run_id[:8]}"
                    ),
                    trax=trax_path,
                    time_limit=_time_limit(native_time_limit),
                    timeout_seconds=wait_timeout,
                    wait=wait,
                    log_path=resolved_plan.output_dir / "knowop.log",
                )
            )
        except Exception as error:
            return ExecutionResult(
                status="failed",
                failure_reason=f"{type(error).__name__}: {error}",
                run_id=run_id,
            )
        finally:
            if host_connection is not None:
                host_connection.stop()

        if result.session_id is None:
            return ExecutionResult(
                status="failed",
                failure_reason="KnowOp completed without returning a session id",
                artifacts={"log": str(result.log_path)},
                run_id=run_id,
            )

        artifacts: dict[str, Any] = {"log": str(result.log_path)}
        if resolved_plan.prompt_sha256 is not None:
            artifacts["prompt_sha256"] = resolved_plan.prompt_sha256
        if resolved_plan.prompt_sources:
            artifacts["prompt_sources"] = list(resolved_plan.prompt_sources)
        if values.get("result_path"):
            artifacts["campaign_result"] = str(values["result_path"])

        return ExecutionResult(
            status=("complete" if result.waited else "submitted"),
            native_ids={"knowop_session": result.session_id},
            artifacts=artifacts,
            diagnostics={"returncode": result.returncode, "waited": result.waited},
            native_revisions=dict(resolved_plan.native_revisions),
            run_id=run_id,
        )


__all__ = [
    "KnowOpNativeExecutor",
    "PriMLNativeExecutor",
    "build_trackinizer_lifecycle",
    "to_adapter_trackinizer_target",
]
