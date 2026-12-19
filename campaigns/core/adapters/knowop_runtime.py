"""Load KnowOp/session settings from an operator runtime manifest."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class KnowOpRuntimeSettings:
    """Validated KnowOp settings from a Rekursiv runtime manifest.

    Rekursiv needs a typed place for campaign launch policy. KnowOp still owns
    what these settings mean when they reach its CLI or native transport.
    """

    session_environment_mode: str = "prompt"
    session_environment: Mapping[str, str] = field(default_factory=dict)
    shutdown_grace_seconds: float = 0.0
    connection_check: bool = False
    manage_host: bool = False


def load_knowop_runtime(raw: Any, *, values: dict[str, str]) -> KnowOpRuntimeSettings:
    """Validate and translate the manifest's KnowOp section.

    Rekursiv needs this parser because runtime manifests are declarative and
    must be checked before launch. It does not start KnowOp or implement a
    session; it only returns launch settings and shared runtime values.
    """

    if raw is None:
        return KnowOpRuntimeSettings()
    if not isinstance(raw, dict):
        raise ValueError("runtime KnowOp target must be a mapping")
    unknown = set(raw) - {"profile", "host", "trackinizer", "session_environment", "session_environment_values", "shutdown_grace_seconds", "connection_check", "manage_host", "remote_cwd", "filesystem_scope", "network_scope"}
    if unknown:
        raise ValueError("unknown runtime KnowOp fields: " + ", ".join(sorted(unknown)))
    for field in ("profile", "host", "remote_cwd", "filesystem_scope", "network_scope"):
        value = raw.get(field)
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"runtime KnowOp {field} must be a non-empty string")
            values.setdefault(f"knowop_{field}", value)
    mode = raw.get("session_environment", "prompt")
    session_values = mode if isinstance(mode, dict) else raw.get("session_environment_values", {})
    if isinstance(mode, dict):
        mode = "native"
    if mode not in {"prompt", "native"}:
        raise ValueError("runtime KnowOp session_environment must be 'prompt' or 'native'")
    if not isinstance(session_values, dict) or any(not isinstance(k, str) or not k.strip() or not isinstance(v, str) for k, v in session_values.items()):
        raise ValueError("runtime KnowOp session_environment values must be a string mapping")
    wire = raw.get("trackinizer")
    if wire is not None:
        if not isinstance(wire, dict):
            raise ValueError("runtime KnowOp Trackinizer target must be a mapping")
        unknown_wire = set(wire) - {"repository", "revision"}
        if unknown_wire:
            raise ValueError("unknown runtime KnowOp Trackinizer fields: " + ", ".join(sorted(unknown_wire)))
        for field in ("repository", "revision"):
            value = wire.get(field)
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"runtime KnowOp Trackinizer {field} must be a non-empty string")
                values.setdefault(f"knowop_trackinizer_{field}", value)
    grace = raw.get("shutdown_grace_seconds", 0.0)
    if isinstance(grace, bool) or not isinstance(grace, (int, float)) or not math.isfinite(grace) or grace < 0:
        raise ValueError("runtime KnowOp shutdown_grace_seconds must be a non-negative number")
    connection_check = raw.get("connection_check", False)
    if not isinstance(connection_check, bool):
        raise ValueError("runtime KnowOp connection_check must be boolean")
    manage_host = raw.get("manage_host", False)
    if not isinstance(manage_host, bool):
        raise ValueError("runtime KnowOp manage_host must be boolean")
    values.setdefault("knowop_shutdown_grace_seconds", str(grace))
    values.setdefault("knowop_connection_check", str(connection_check).lower())
    values.setdefault("knowop_manage_host", str(manage_host).lower())
    return KnowOpRuntimeSettings(mode, {str(k): str(v) for k, v in session_values.items()}, float(grace), connection_check, manage_host)


__all__ = ["KnowOpRuntimeSettings", "load_knowop_runtime"]
