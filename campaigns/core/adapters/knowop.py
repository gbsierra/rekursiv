"""Thin binding to KnowOp's native Sagent launcher.

KnowOp owns session creation, host placement, time limits, identity, and
stopping. This module only constructs the documented ``knowop run`` command,
passes Sagent arguments through unchanged, and captures the native session id.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


_SESSION_ID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}\b"
)


@dataclass(frozen=True, slots=True)
class KnowOpRunSpec:
    """Inputs for one native ``knowop run`` invocation.

    ``sagent_args`` are deliberately opaque. Sagent parses them; Rekursiv does
    not duplicate Sagent's provider, model, tool, or budget configuration.
    """

    knowop: Path
    sagent_args: tuple[str, ...] = ()
    cwd: Path | None = None
    profile: str | None = None
    host: str | None = None
    remote_cwd: str | None = None
    environment: Mapping[str, str] | None = None
    """Environment for the local KnowOp launcher, not the remote session."""
    session_environment: Mapping[str, str] = field(default_factory=dict)
    """Explicit non-secret environment to carry into the remote session."""
    session_environment_mode: str = "prompt"
    """Whether to use native ``--env`` or the system-prompt channel."""
    system_prompt: str = ""
    """Campaign instructions appended through KnowOp's native Sagent flag."""
    time_limit: str | None = None
    """KnowOp's native wall-clock limit, passed before the ``--`` separator."""
    timeout_seconds: float | None = None
    log_path: Path | None = None


@dataclass(frozen=True, slots=True)
class KnowOpRunResult:
    """Native KnowOp identity and process facts, not a duplicate session model."""

    session_id: str | None
    command: tuple[str, ...]
    returncode: int
    log_path: Path


def run_knowop(spec: KnowOpRunSpec) -> KnowOpRunResult:
    """Run Sagent through KnowOp's documented CLI boundary.

    KnowOp remains responsible for session lifecycle and remote execution. This
    function waits only for the launcher process and records its output; it
    never supervises the agent session itself.
    """

    command = [str(spec.knowop)]
    if spec.profile:
        command.extend(("--profile", spec.profile))
    command.extend(("run", "--headless"))
    if spec.time_limit:
        command.extend(("--time", spec.time_limit))
    if spec.session_environment_mode not in {"prompt", "native"}:
        raise ValueError("session_environment_mode must be 'prompt' or 'native'")
    if spec.session_environment_mode == "native":
        for name, value in sorted(spec.session_environment.items()):
            command.extend(("--env", f"{name}={value}"))
    if spec.host:
        command.extend(("--on", spec.host))
    if spec.remote_cwd:
        command.extend(("--cwd", spec.remote_cwd))
    sagent_args = list(spec.sagent_args)
    if spec.system_prompt:
        sagent_args[0:0] = ["--append-system-prompt", spec.system_prompt]
    command.extend(("--", *sagent_args))

    log_path = (spec.log_path or Path("knowop-run.log")).expanduser().resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    environment = dict(spec.environment or os.environ)
    completed = subprocess.run(
        command,
        cwd=str(spec.cwd) if spec.cwd else None,
        env=environment,
        capture_output=True,
        text=True,
        timeout=spec.timeout_seconds,
        check=False,
    )
    output = completed.stdout + completed.stderr
    log_path.write_text(output, encoding="utf-8")
    session_id = next((match.group(0) for match in _SESSION_ID.finditer(output)), None)
    if completed.returncode:
        raise subprocess.CalledProcessError(completed.returncode, command, output=output)
    return KnowOpRunResult(session_id, tuple(command), completed.returncode, log_path)


__all__ = ["KnowOpRunResult", "KnowOpRunSpec", "run_knowop"]
