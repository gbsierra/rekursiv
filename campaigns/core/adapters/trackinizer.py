"""Thin bindings to Trackinizer's native administrative commands.

This module does not model Trackinizer configuration, graphs, or processes.
It passes opaque database arguments to the pinned native Trackinizer command,
parses its JSON responses, and preserves those responses as campaign evidence.
Process placement and long-lived server lifecycle remain deployment concerns.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from urllib.error import URLError
from urllib.request import urlopen
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from campaigns.core.runtime.native_runtime import require_capabilities
from campaigns.core.adapters.trackinizer_deployment import LocalTrackinizerDeployment

__all__ = [
    "TrackinizerLifecycleAdapter",
    "TrackinizerTarget",
    "inspect_trackinizer_target",
    "probe_trackinizer_server",
    "validate_trackinizer_target",
    "initialize_trackinizer_environment",
    "inspect_trackinizer_environment",
    "restore_trackinizer_export",
]


@dataclass(frozen=True, slots=True)
class TrackinizerTarget:
    """Explicit native Trackinizer environment and server identity.

    Rekursiv needs this object to keep target identity, command paths, and
    isolated connection settings together. Trackinizer owns the graph,
    database, and server behavior.
    """

    command: tuple[str, ...]
    trax_command: tuple[str, ...] = ()
    trax_environment_unset: tuple[str, ...] = ()
    database_args: tuple[str, ...] = ()
    profile: str | None = None
    url: str | None = None
    graph: str | None = None
    auth_mode: str | None = None
    repository: Path | None = None
    revision: str | None = None
    capabilities: tuple[str, ...] = ()
    source_branch: str | None = None
    allow_dirty: bool = False
    config_home: Path | None = None
    start_server: bool = False
    service_key_name: str | None = None
    service_key_dir: Path | None = None
    isolate_datadir_per_run: bool = False
    readiness_kind: str | None = None
    readiness_min_rows: int = 0

    def __post_init__(self) -> None:
        """Reject an incomplete target before any native command runs."""
        if not self.command:
            raise ValueError("Trackinizer command must not be empty")
        if "--engine" not in self.database_args:
            raise ValueError("Trackinizer target must declare --engine")
        if self.repository is not None and not self.repository.is_absolute():
            raise ValueError("Trackinizer repository path must be absolute")
        for name, path in (("config_home", self.config_home), ("service_key_dir", self.service_key_dir)):
            if path is not None and not path.is_absolute():
                raise ValueError(f"Trackinizer {name} path must be absolute")
        if self.revision is not None and not self.revision.strip():
            raise ValueError("Trackinizer revision must not be empty")
        if self.auth_mode is not None and self.auth_mode not in {"authenticated", "no-auth"}:
            raise ValueError(
                "Trackinizer auth_mode must be 'authenticated' or 'no-auth'"
            )
        if any(not item for item in self.trax_command):
            raise ValueError("Trackinizer trax command must not contain empty arguments")
        if any(not item or "=" in item for item in self.trax_environment_unset):
            raise ValueError("Trackinizer trax environment names must be non-empty names")
        if self.readiness_kind is not None and not self.readiness_kind.strip():
            raise ValueError("Trackinizer readiness_kind must not be empty")
        if self.readiness_min_rows < 0:
            raise ValueError("Trackinizer readiness_min_rows must be non-negative")

    def trax_invocation(self) -> str:
        """Return a shell-safe command for the selected native ``trax`` client.

        A remote Sagent host may need ``PYTHONPATH`` to import Sagent itself.
        That path must not select a different Trackinizer package when the
        agent invokes this target.  The target owns this small environment
        boundary; campaign packages do not need to know why it is required.
        """
        command = self.trax_command or self.command
        prefix = ["env"]
        for name in self.trax_environment_unset:
            prefix.extend(("-u", name))
        if self.config_home is not None:
            prefix.append(f"XDG_CONFIG_HOME={self.config_home}")
        # The native client resolves its server/profile from these environment
        # variables.  Include them in the authoritative invocation so a remote
        # Sagent cannot silently write to the operator's default graph.
        if self.url:
            prefix.append(f"TRACKINIZER_URL={self.url}")
        if self.profile:
            prefix.append(f"TRACKINIZER_PROFILE={self.profile}")
        if self.service_key_dir is not None and self.service_key_name:
            prefix.append(
                f"TRACKINIZER_TOKEN_FILE={self.service_key_dir / self.service_key_name}"
            )
        return shlex.join([*prefix, *command])

    def identity(self) -> tuple[object, ...]:
        """Return the durable identity used to distinguish graph targets.

        A URL alone is insufficient for local deployments: two graphs can be
        served by the same process.  Identify the epistemic environment rather
        than its executable path, so two different checkouts pointing at one
        graph are still rejected by a matched eval.
        """
        return (
            self.database_args,
            self.profile,
            self.url,
            self.graph,
            self.auth_mode,
        )

    def endpoint_url(self) -> str | None:
        """Expose the target endpoint through the generic endpoint capability.

        Rekursiv core needs one endpoint interface for different native
        targets; Trackinizer owns the URL's meaning.
        """
        return self.url

    def execution_context(self) -> dict[str, str]:
        """Return target values for instructions and receipts.

        Rekursiv needs to show the worker which native target it must use;
        this keeps those values tied to the selected target.
        """
        values: dict[str, str] = {}
        if self.repository is not None:
            values["Trackinizer source"] = str(self.repository)
        if self.profile:
            values["active graph profile"] = self.profile
        if self.url:
            values["Trackinizer URL"] = self.url
        if self.graph:
            values["graph target"] = self.graph
        if self.auth_mode:
            values["Trackinizer auth mode"] = self.auth_mode
        if self.config_home:
            values["Trackinizer config home"] = str(self.config_home)
        if self.readiness_kind:
            values["Trackinizer readiness probe"] = (
                f"{self.readiness_kind} >= {self.readiness_min_rows} rows"
            )
        values["Trax executable"] = self.trax_invocation()
        return values

    def execution_environment(self) -> dict[str, str]:
        """Return the selected target's non-secret client environment.

        The campaign runtime forwards this to the native KnowOp session. The
        target owns these values because they identify its profile and graph;
        campaign prompts must not reconstruct them from prose.
        """
        values: dict[str, str] = {}
        if self.config_home is not None:
            values["XDG_CONFIG_HOME"] = str(self.config_home)
        if self.url:
            values["TRACKINIZER_URL"] = self.url
        if self.profile:
            values["TRACKINIZER_PROFILE"] = self.profile
        if self.service_key_dir is not None and self.service_key_name:
            values["TRACKINIZER_TOKEN_FILE"] = str(
                self.service_key_dir / self.service_key_name
            )
        return values

    def secret_execution_environment(self) -> dict[str, str]:
        """Return secrets needed to connect a native worker, without logging them."""
        if self.service_key_dir is None or not self.service_key_name:
            return {}
        path = self.service_key_dir / self.service_key_name
        if not path.is_file():
            raise RuntimeError(f"Trackinizer service key was not created: {path}")
        token = path.read_text(encoding="utf-8").strip()
        if not token:
            raise RuntimeError(f"Trackinizer service key is empty: {path}")
        return {"TRACKINIZER_TOKEN": token}


@dataclass(slots=True)
class TrackinizerLifecycleAdapter:
    """Generic lifecycle facade over Trackinizer's native admin commands.

    This class owns Trackinizer mechanics only. An evaluation decides whether
    to request each phase and supplies the optional starting export.

    Rekursiv needs this adapter because the core lifecycle is generic while
    Trackinizer's commands and target identity are native-specific.
    """

    target: TrackinizerTarget
    initial_export: Path | None = None
    final_export: bool = False
    environment: Mapping[str, str] | None = None
    probe_timeout: float = 5.0
    required_capabilities = ("trackinizer.environment_lifecycle.v1",)
    _deployment: LocalTrackinizerDeployment = field(init=False, repr=False)
    _active_database_args: tuple[str, ...] = field(default=(), init=False, repr=False)

    def __post_init__(self) -> None:
        """Create the optional local deployment coordinator."""
        self._deployment = LocalTrackinizerDeployment(
            self.target,
            environment=self.environment,
            probe=probe_trackinizer_server,
            probe_timeout=self.probe_timeout,
        )

    def identity(self) -> tuple[object, ...]:
        """Return the target identity required by the generic lifecycle."""
        return self.target.identity()

    def endpoint_url(self) -> str | None:
        """Expose the Trackinizer endpoint through the generic lifecycle."""
        return self.target.endpoint_url()

    def execution_context(self) -> Mapping[str, str]:
        """Expose safe target facts to the generic campaign runtime."""
        return self.target.execution_context()

    def execution_environment(self) -> Mapping[str, str]:
        """Expose non-secret variables for the native worker process."""
        return self.target.execution_environment()

    def secret_execution_environment(self) -> Mapping[str, str]:
        """Expose the service token only to the process that needs it."""
        return self.target.secret_execution_environment()

    def preflight(self, *, evidence_dir: Path | None = None) -> Mapping[str, Any]:
        """Check the pinned target and native capabilities before launch."""
        validate_trackinizer_target(self.target)
        require_capabilities(
            self.target.capabilities,
            self.required_capabilities,
            owner="Trackinizer",
        )
        if self.initial_export is not None:
            require_capabilities(
                self.target.capabilities,
                ("trackinizer.logical_restore.v1",),
                owner="Trackinizer",
            )
        result: dict[str, Any] = {"target_identity": self.identity()}
        if self.target.url:
            try:
                result["server"] = probe_trackinizer_server(
                    self.target.url, timeout=self.probe_timeout
                )
            except RuntimeError:
                if not self.target.start_server:
                    raise
                result["server"] = {"status": "deferred", "url": self.target.url}
        return result

    def prepare(self, *, evidence_dir: Path | None = None) -> Mapping[str, Any]:
        """Initialize the native environment and optionally start its server."""
        if evidence_dir is None:
            raise ValueError("Trackinizer preparation requires an evidence directory")
        self._active_database_args = self._deployment.database_args_for_run(evidence_dir)
        status = initialize_trackinizer_environment(
            self.target.command,
            database_args=self._active_database_args,
            evidence_dir=evidence_dir,
            environment=self._command_environment(),
        )
        if not status.get("ready", False):
            raise RuntimeError("Trackinizer environment did not initialize")
        # A PGlite restore opens the database natively. Do not start a second
        # server process against the same datadir before restore completes: the
        # server can retain an older in-process database view and make a
        # successful restore appear empty to authenticated clients.
        if self.initial_export is None:
            self._deployment.ensure_server(
                evidence_dir=evidence_dir,
                database_args=self._active_database_args,
            )
            self._deployment.configure_profile()
        return status

    def restore(self, *, evidence_dir: Path | None = None) -> Mapping[str, Any]:
        """Restore the selected export through Trackinizer's native command."""
        if self.initial_export is None:
            raise ValueError("Trackinizer restoration requires an initial export")
        if evidence_dir is None:
            raise ValueError("Trackinizer restoration requires an evidence directory")
        report = restore_trackinizer_export(
            self.target.command,
            self.initial_export,
            database_args=self._active_database_args or self.target.database_args,
            evidence_dir=evidence_dir,
            environment=self._command_environment(),
        )
        self._deployment.ensure_server(
            evidence_dir=evidence_dir,
            database_args=self._active_database_args or self.target.database_args,
        )
        self._deployment.configure_profile()
        return report

    def inspect(self, *, evidence_dir: Path | None = None) -> Mapping[str, Any]:
        """Inspect the target and record Trackinizer-specific readiness evidence."""
        if evidence_dir is None:
            raise ValueError("Trackinizer inspection requires an evidence directory")
        return inspect_trackinizer_target(
            self.target,
            evidence_dir=evidence_dir,
            environment=self._command_environment(),
        )

    def collect_artifacts(self, *, evidence_dir: Path | None = None) -> Mapping[str, Any]:
        """Collect native exports and campaign evidence, then clean up locally."""
        if evidence_dir is None:
            return {}
        artifacts: dict[str, Any] = {}
        if self.final_export:
            destination = evidence_dir / "final-graph.jsonl"
            export_trackinizer_graph(
                self.target,
                destination,
                environment=self._command_environment(),
            )
            artifacts["final_export"] = str(destination)
        if self._deployment.stop():
            artifacts["server_stopped"] = True
        artifacts.update({
            path.name: str(path)
            for path in sorted(evidence_dir.iterdir())
            if path.is_file()
        })
        return artifacts

    def _command_environment(self) -> Mapping[str, str] | None:
        """Apply target isolation to every native admin command.

        Rekursiv needs this boundary to prevent a command from using a stale
        local profile; Trackinizer interprets the environment variables.
        """
        if self.environment is not None:
            environment = dict(self.environment)
        else:
            environment = dict(os.environ)
        for name in self.target.trax_environment_unset:
            environment.pop(name, None)
        # Use the same target-owned URL/profile/token-file boundary for every
        # native lifecycle command. In particular, readiness and export must
        # not fall back to a stale saved profile while Sagent uses the current
        # per-deployment service key.
        environment.update(self.target.execution_environment())
        return environment

def inspect_trackinizer_target(
    target: TrackinizerTarget,
    *,
    evidence_dir: Path,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Inspect one target and save its identity and readiness evidence.

    Rekursiv needs a generic inspection result; the HTTP probe and graph row
    check use Trackinizer's native boundaries.
    """
    validate_trackinizer_target(target)
    # Current Trackinizer exposes readiness through its HTTP API; it does not
    # have a `trackinizer environment status` subcommand. Use the native
    # server boundary for live targets and retain the command fallback for
    # older/offline targets that have no URL.
    if target.url:
        status = {"ready": True, "server": probe_trackinizer_server(target.url)}
    else:
        status = inspect_trackinizer_environment(
            target.command,
            database_args=target.database_args,
            evidence_dir=evidence_dir,
            environment=environment,
        )
        if not status.get("ready", False):
            raise RuntimeError("Trackinizer target is not initialized")
    identity = {
        "profile": target.profile,
        "url": target.url,
        "graph": target.graph,
        "environment": status,
    }
    if target.readiness_kind is not None:
        command = [
            *(target.trax_command or target.command),
            target.readiness_kind.lower(),
            "--format",
            "ids",
            "--limit",
            str(max(target.readiness_min_rows, 1)),
        ]
        probe_environment = dict(environment) if environment is not None else dict(os.environ)
        for name in target.trax_environment_unset:
            probe_environment.pop(name, None)
        probe_environment.update(target.execution_environment())
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            env=probe_environment,
        )
        rows = [line for line in result.stdout.splitlines() if line.strip()]
        if len(rows) < target.readiness_min_rows:
            raise RuntimeError(
                "Trackinizer authenticated readiness probe found "
                f"{len(rows)} {target.readiness_kind} rows; expected at least "
                f"{target.readiness_min_rows}"
            )
        identity["readiness_probe"] = {
            "kind": target.readiness_kind,
            "rows": len(rows),
        }
    _write_json(evidence_dir / "trackinizer-target.json", identity)
    return identity


def probe_trackinizer_server(url: str, *, timeout: float = 5.0) -> dict[str, Any]:
    """Confirm that the configured native Trackinizer HTTP server is reachable.

    The probe deliberately uses Trackinizer's public version route rather than
    duplicating its client or graph models.  A database can be initialized while
    the server is stopped; treating those as equivalent would let a campaign
    submit work to the wrong or missing graph.

    Rekursiv needs this reachability check before sending work; it does not
    replace Trackinizer's client or server.
    """
    endpoint = url.rstrip("/") + "/api/version"
    try:
        with urlopen(endpoint, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Trackinizer server is not reachable at {endpoint}: {error}") from error
    if not isinstance(payload, dict):
        raise RuntimeError("Trackinizer version route returned a non-object JSON value")
    return payload


def validate_trackinizer_target(target: TrackinizerTarget) -> None:
    """Validate the selected executable and pinned checkout before launch.

    Rekursiv owns this provenance check because the campaign must prove which
    native revision it used. Trackinizer owns the executable's behavior.
    """
    executable = Path(target.command[0])
    if not executable.is_file():
        raise FileNotFoundError(f"Trackinizer executable does not exist: {executable}")
    if target.repository is None or target.revision is None:
        return
    if not target.repository.is_dir():
        raise FileNotFoundError(f"Trackinizer repository does not exist: {target.repository}")
    try:
        head = subprocess.check_output(
            ["git", "-C", str(target.repository), "rev-parse", "HEAD"],
            text=True,
        ).strip()
        dirty = subprocess.check_output(
            ["git", "-C", str(target.repository), "status", "--porcelain"],
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"could not inspect Trackinizer repository: {error}") from error
    if head != target.revision:
        raise RuntimeError(
            f"Trackinizer revision mismatch: {head} != {target.revision}"
        )
    if dirty and not target.allow_dirty:
        raise RuntimeError("Trackinizer repository has unapproved changes")


def initialize_trackinizer_environment(
    command: Sequence[str],
    *,
    database_args: Sequence[str] = (),
    evidence_dir: Path,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Call native environment initialization and save its JSON status.

    Rekursiv needs the native response as evidence; Trackinizer performs the
    initialization.
    """
    status = _run_json(
        command,
        "environment",
        "init",
        *database_args,
        environment=environment,
    )
    _write_json(evidence_dir / "trackinizer-environment-init.json", status)
    return status


def inspect_trackinizer_environment(
    command: Sequence[str],
    *,
    database_args: Sequence[str] = (),
    evidence_dir: Path,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Call native environment inspection and save its JSON status.

    The adapter preserves the response for the campaign; Trackinizer defines
    what the status means.
    """
    status = _run_json(
        command,
        "environment",
        "status",
        *database_args,
        environment=environment,
    )
    _write_json(evidence_dir / "trackinizer-environment-status.json", status)
    return status


def restore_trackinizer_export(
    command: Sequence[str],
    export_path: Path,
    *,
    database_args: Sequence[str] = (),
    evidence_dir: Path,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Restore an export through Trackinizer's native restore boundary.

    Rekursiv supplies the input and records the report; Trackinizer owns the
    actual graph restore.
    """
    export = export_path.expanduser().resolve()
    if not export.is_file():
        raise FileNotFoundError(export)
    report = _run_json(
        command,
        "restore",
        str(export),
        *database_args,
        environment=environment,
    )
    _write_json(evidence_dir / "trackinizer-restore.json", report)
    return report


def export_trackinizer_graph(
    target: TrackinizerTarget,
    destination: Path,
    *,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Export the complete graph through Trackinizer's native ``trax`` CLI.

    The native client creates the export bytes; Rekursiv places them in the
    campaign evidence directory.
    """
    command = target.trax_command
    if not command:
        raise ValueError("Trackinizer graph export requires a trax command")
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [*command, "export"],
            check=True,
            capture_output=True,
            text=True,
            env=dict(environment) if environment is not None else None,
        )
    except subprocess.CalledProcessError as error:
        stderr = (error.stderr or "").strip()
        raise RuntimeError(
            f"Trackinizer export failed: {command!r}; stderr={stderr}"
        ) from error
    destination.write_text(result.stdout, encoding="utf-8")
    return {"final_export": str(destination)}


def _run_json(
    command: Sequence[str],
    *arguments: str,
    environment: Mapping[str, str] | None,
) -> dict[str, Any]:
    """Run a native command and parse its JSON response."""
    if not command:
        raise ValueError("Trackinizer command must not be empty")
    argv = [*command, *arguments]
    try:
        result = subprocess.run(
            argv,
            check=True,
            capture_output=True,
            text=True,
            env=dict(environment) if environment is not None else None,
        )
    except subprocess.CalledProcessError as error:
        stderr = (error.stderr or "").strip()
        stdout = (error.stdout or "").strip()
        details = f"; stderr={stderr}" if stderr else ""
        if stdout:
            details += f"; stdout={stdout}"
        raise RuntimeError(
            f"Trackinizer command failed with exit code {error.returncode}: {argv}{details}"
        ) from error
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("Trackinizer command did not return JSON") from error
    if not isinstance(payload, dict):
        raise RuntimeError("Trackinizer command returned a non-object JSON value")
    return payload


def _write_json(destination: Path, payload: Mapping[str, Any]) -> None:
    """Write native status as stable campaign evidence."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
