"""Load Trackinizer deployment targets from an operator runtime manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import yaml

from campaigns.core.adapters.trackinizer import TrackinizerTarget
from campaigns.core.definitions.native import NativeRuntimeTarget
from campaigns.core.runtime.pipeline import RuntimeBinding


def load_runtime_binding(
    path: Path, *, values: Mapping[str, str] | None = None
) -> RuntimeBinding:
    """Load Trackinizer targets and operator environment from a runtime manifest."""
    path = path.expanduser().resolve()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("schema") != "rekursiv.runtime.v1":
        raise ValueError(f"unsupported runtime schema: {path}")
    raw_targets = data.get("trackinizer_targets", {})
    if not isinstance(raw_targets, dict) or not raw_targets:
        raise ValueError(f"runtime manifest has no Trackinizer targets: {path}")
    targets: dict[str, TrackinizerTarget] = {}
    for name, raw in raw_targets.items():
        if not isinstance(raw, dict):
            raise ValueError(f"Trackinizer target {name!r} must be a mapping")
        command = raw.get("command")
        if isinstance(command, str):
            command = [command]
        if not isinstance(command, list) or any(not isinstance(item, str) for item in command):
            raise ValueError(f"Trackinizer target {name!r} command must be a string list")
        trax_command = raw.get("trax_command", [])
        if isinstance(trax_command, str):
            trax_command = [trax_command]
        if not isinstance(trax_command, list) or any(
            not isinstance(item, str) for item in trax_command
        ):
            raise ValueError(f"Trackinizer target {name!r} trax_command must be a string list")
        trax_environment_unset = raw.get("trax_environment_unset", [])
        if not isinstance(trax_environment_unset, list) or any(
            not isinstance(item, str) for item in trax_environment_unset
        ):
            raise ValueError(
                f"Trackinizer target {name!r} trax_environment_unset must be a string list"
            )
        database_args = raw.get("database_args", [])
        if not isinstance(database_args, list) or any(
            not isinstance(item, str) for item in database_args
        ):
            raise ValueError(f"Trackinizer target {name!r} database_args must be a string list")
        targets[str(name)] = TrackinizerTarget(
            command=tuple(command),
            trax_command=tuple(trax_command),
            trax_environment_unset=tuple(trax_environment_unset),
            database_args=tuple(database_args),
            profile=raw.get("profile"),
            url=raw.get("url"),
            graph=raw.get("graph"),
            repository=Path(raw["repository"]).expanduser().resolve()
            if raw.get("repository")
            else None,
            revision=raw.get("revision"),
            allow_dirty=bool(raw.get("allow_dirty", False)),
        )
    native_runtimes = _native_runtimes(data.get("native_runtimes", {}), path)
    merged_values = dict(values or {})
    launcher_environment, launcher_inherit, launcher_required = _launcher_environment(data, path)
    raw_knowop = data.get("knowop", {})
    if raw_knowop is not None:
        if not isinstance(raw_knowop, dict):
            raise ValueError(f"runtime KnowOp target must be a mapping: {path}")
        unknown = set(raw_knowop) - {
            "profile",
            "host",
            "trackinizer",
            "session_environment",
            "remote_cwd",
            "filesystem_scope",
            "network_scope",
        }
        if unknown:
            raise ValueError("unknown runtime KnowOp fields: " + ", ".join(sorted(unknown)))
        for field in ("profile", "host"):
            value = raw_knowop.get(field)
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"runtime KnowOp {field} must be a non-empty string")
                merged_values.setdefault(f"knowop_{field}", value)
        for field in ("remote_cwd", "filesystem_scope", "network_scope"):
            value = raw_knowop.get(field)
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(f"runtime KnowOp {field} must be a non-empty string")
                merged_values.setdefault(f"knowop_{field}", value)
        session_mode = raw_knowop.get("session_environment", "prompt")
        if session_mode not in {"prompt", "native"}:
            raise ValueError(
                "runtime KnowOp session_environment must be 'prompt' or 'native'"
            )
        raw_wire = raw_knowop.get("trackinizer")
        if raw_wire is not None:
            if not isinstance(raw_wire, dict):
                raise ValueError(f"runtime KnowOp Trackinizer target must be a mapping: {path}")
            wire_unknown = set(raw_wire) - {"repository", "revision"}
            if wire_unknown:
                raise ValueError(
                    "unknown runtime KnowOp Trackinizer fields: "
                    + ", ".join(sorted(wire_unknown))
                )
            for field in ("repository", "revision"):
                value = raw_wire.get(field)
                if value is not None:
                    if not isinstance(value, str) or not value.strip():
                        raise ValueError(
                            f"runtime KnowOp Trackinizer {field} must be a non-empty string"
                        )
                    merged_values.setdefault(f"knowop_trackinizer_{field}", value)
    return RuntimeBinding(
        values=merged_values,
        launcher_environment=launcher_environment,
        launcher_environment_inherit=launcher_inherit,
        launcher_environment_required=launcher_required,
        knowop_session_environment=session_mode,
        targets=targets,
        native_runtimes=native_runtimes,
    )


def _native_runtimes(raw: Any, path: Path) -> dict[str, NativeRuntimeTarget]:
    if not isinstance(raw, dict):
        raise ValueError(f"runtime native_runtimes must be a mapping: {path}")
    result: dict[str, NativeRuntimeTarget] = {}
    for name, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"native runtime {name!r} must be a mapping: {path}")
        repository = value.get("repository")
        revision = value.get("revision")
        if not isinstance(repository, str) or not isinstance(revision, str):
            raise ValueError(f"native runtime {name!r} needs repository and revision: {path}")
        source_paths = value.get("source_paths", [])
        imports = value.get("imports", [])
        if not isinstance(source_paths, list) or any(not isinstance(item, str) for item in source_paths):
            raise ValueError(f"native runtime {name!r}.source_paths must be a string list")
        if not isinstance(imports, list) or any(not isinstance(item, str) for item in imports):
            raise ValueError(f"native runtime {name!r}.imports must be a string list")
        result[str(name)] = NativeRuntimeTarget(
            owner=str(value.get("owner", name)),
            repository=Path(repository).expanduser().resolve(),
            revision=revision,
            # Preserve venv symlinks. Resolving ``.venv/bin/python`` can turn
            # it into the base interpreter and silently lose the venv's site
            # packages.
            python=Path(value["python"]).expanduser() if value.get("python") else None,
            executable=Path(value["executable"]).expanduser()
            if value.get("executable") else None,
            source_paths=tuple(Path(item).expanduser().resolve() for item in source_paths),
            imports=tuple(imports),
            allow_dirty=bool(value.get("allow_dirty", False)),
        )
    return result


def _launcher_environment(
    data: Mapping[str, Any], path: Path
) -> tuple[dict[str, str], tuple[str, ...], tuple[str, ...]]:
    raw = data.get("launcher_environment", {}) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"runtime launcher_environment must be a mapping: {path}")
    unknown = set(raw) - {"inherit", "required", "values"}
    if unknown:
        raise ValueError(
            "unknown runtime launcher_environment fields: " + ", ".join(sorted(unknown))
        )
    inherit = raw.get("inherit", [])
    required = raw.get("required", [])
    configured = raw.get("values", {})
    if not isinstance(inherit, list) or any(
        not isinstance(item, str) or not item.strip() for item in inherit
    ):
        raise ValueError(f"runtime launcher_environment.inherit must be a list of names: {path}")
    if not isinstance(required, list) or any(
        not isinstance(item, str) or not item.strip() for item in required
    ):
        raise ValueError(f"runtime launcher_environment.required must be a list of names: {path}")
    if len(set(required)) != len(required) or not set(required).issubset(inherit):
        raise ValueError(
            f"runtime launcher_environment.required must be unique and included in inherit: {path}"
        )
    if not isinstance(configured, dict) or any(
        not isinstance(key, str) or not key.strip() or not isinstance(value, str)
        for key, value in configured.items()
    ):
        raise ValueError(f"runtime launcher_environment.values must be a string mapping: {path}")
    return {str(key): value for key, value in configured.items()}, tuple(inherit), tuple(required)


__all__ = ["load_runtime_binding"]
