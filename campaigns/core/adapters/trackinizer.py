"""Thin bindings to Trackinizer's native administrative commands.

This module does not model Trackinizer configuration, graphs, or processes.
It passes opaque database arguments to the pinned native Trackinizer command,
parses its JSON responses, and preserves those responses as campaign evidence.
Process placement and long-lived server lifecycle remain deployment concerns.
"""

from __future__ import annotations

import json
import shlex
import subprocess
from urllib.error import URLError
from urllib.request import urlopen
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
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
    """Explicit native Trackinizer environment and server identity."""

    command: tuple[str, ...]
    trax_command: tuple[str, ...] = ()
    trax_environment_unset: tuple[str, ...] = ()
    database_args: tuple[str, ...] = ()
    profile: str | None = None
    url: str | None = None
    graph: str | None = None
    repository: Path | None = None
    revision: str | None = None
    allow_dirty: bool = False

    def __post_init__(self) -> None:
        if not self.command:
            raise ValueError("Trackinizer command must not be empty")
        if "--engine" not in self.database_args:
            raise ValueError("Trackinizer target must declare --engine")
        if self.repository is not None and not self.repository.is_absolute():
            raise ValueError("Trackinizer repository path must be absolute")
        if self.revision is not None and not self.revision.strip():
            raise ValueError("Trackinizer revision must not be empty")
        if any(not item for item in self.trax_command):
            raise ValueError("Trackinizer trax command must not contain empty arguments")
        if any(not item or "=" in item for item in self.trax_environment_unset):
            raise ValueError("Trackinizer trax environment names must be non-empty names")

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
        return shlex.join([*prefix, *command])


def inspect_trackinizer_target(
    target: TrackinizerTarget,
    *,
    evidence_dir: Path,
    environment: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Inspect one explicit Trackinizer target and fail if it is uninitialized."""
    status = inspect_trackinizer_environment(
        target.command,
        database_args=target.database_args,
        evidence_dir=evidence_dir,
        environment=environment,
    )
    if not status.get("ready", False):
        raise RuntimeError("Trackinizer target is not initialized")
    if target.url:
        probe_trackinizer_server(target.url)
    identity = {
        "profile": target.profile,
        "url": target.url,
        "graph": target.graph,
        "environment": status,
    }
    _write_json(evidence_dir / "trackinizer-target.json", identity)
    return identity


def probe_trackinizer_server(url: str, *, timeout: float = 5.0) -> dict[str, Any]:
    """Confirm that the configured native Trackinizer HTTP server is reachable.

    The probe deliberately uses Trackinizer's public version route rather than
    duplicating its client or graph models.  A database can be initialized while
    the server is stopped; treating those as equivalent would let a campaign
    submit work to the wrong or missing graph.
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
    """Validate the selected checkout and executable before a campaign starts."""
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
    """Initialize one native Trackinizer database and save its JSON status."""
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
    """Inspect one native Trackinizer database and save its JSON status."""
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
    """Restore an export through Trackinizer's native restore boundary."""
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


def _run_json(
    command: Sequence[str],
    *arguments: str,
    environment: Mapping[str, str] | None,
) -> dict[str, Any]:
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
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
