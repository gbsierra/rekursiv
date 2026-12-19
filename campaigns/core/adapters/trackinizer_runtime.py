"""Load Trackinizer targets from an operator runtime manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from campaigns.core.adapters.trackinizer import TrackinizerLifecycleAdapter, TrackinizerTarget


def load_trackinizer_targets(raw_targets: Any, *, path: Path) -> tuple[dict[str, TrackinizerTarget], dict[str, TrackinizerLifecycleAdapter]]:
    """Translate Trackinizer target YAML into typed adapter objects.

    Rekursiv needs this manifest boundary to select different native targets
    without changing campaign code. Trackinizer behavior remains in the
    selected native executable.
    """
    if not isinstance(raw_targets, dict) or not raw_targets:
        raise ValueError(f"runtime manifest has no Trackinizer targets: {path}")
    targets: dict[str, TrackinizerTarget] = {}
    capabilities: dict[str, TrackinizerLifecycleAdapter] = {}
    for name, raw in raw_targets.items():
        if not isinstance(raw, dict):
            raise ValueError(f"Trackinizer target {name!r} must be a mapping")
        target = TrackinizerTarget(
            command=_string_list(raw.get("command", []), f"Trackinizer target {name!r}.command"),
            trax_command=_string_list(raw.get("trax_command", []), f"Trackinizer target {name!r}.trax_command"),
            trax_environment_unset=_string_list(raw.get("trax_environment_unset", []), f"Trackinizer target {name!r}.trax_environment_unset"),
            database_args=_string_list(raw.get("database_args", []), f"Trackinizer target {name!r}.database_args"),
            profile=raw.get("profile"), url=raw.get("url"), graph=raw.get("graph"),
            auth_mode=raw.get("auth_mode"), repository=_path(raw.get("repository")),
            revision=raw.get("revision"),
            capabilities=_string_list(raw.get("capabilities", []), f"Trackinizer target {name!r}.capabilities"),
            source_branch=_optional_string(raw.get("source_branch"), f"Trackinizer target {name!r}.source_branch"),
            allow_dirty=bool(raw.get("allow_dirty", False)), config_home=_path(raw.get("config_home")),
            start_server=bool(raw.get("start_server", False)), service_key_name=raw.get("service_key_name"),
            service_key_dir=_path(raw.get("service_key_dir")),
            isolate_datadir_per_run=bool(raw.get("isolate_datadir_per_run", False)),
            readiness_kind=raw.get("readiness_kind"), readiness_min_rows=int(raw.get("readiness_min_rows", 0)),
        )
        lifecycle = raw.get("lifecycle", {}) or {}
        if not isinstance(lifecycle, dict):
            raise ValueError(f"Trackinizer target {name!r} lifecycle must be a mapping")
        unknown = set(lifecycle) - {"initial_export", "final_export"}
        if unknown:
            raise ValueError(f"unknown Trackinizer target {name!r} lifecycle fields: " + ", ".join(sorted(unknown)))
        initial_export = lifecycle.get("initial_export")
        if initial_export is not None:
            if not isinstance(initial_export, str) or not initial_export.strip():
                raise ValueError(f"Trackinizer target {name!r} lifecycle.initial_export must be a path")
            initial_export = Path(initial_export).expanduser()
            if not initial_export.is_absolute():
                initial_export = path.parent / initial_export
            initial_export = initial_export.resolve()
        final_export = lifecycle.get("final_export", False)
        if not isinstance(final_export, bool):
            raise ValueError(f"Trackinizer target {name!r} lifecycle.final_export must be boolean")
        key = str(name)
        targets[key] = target
        capabilities[key] = TrackinizerLifecycleAdapter(target, initial_export=initial_export, final_export=final_export)
    return targets, capabilities


def _path(value: Any) -> Path | None:
    """Resolve an optional manifest path for the adapter boundary."""
    return Path(value).expanduser().resolve() if isinstance(value, str) and value else None


def _string_list(value: Any, label: str) -> tuple[str, ...]:
    """Validate a command or environment-name list from the manifest."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{label} must be a list of non-empty strings")
    return tuple(value)


def _optional_string(value: Any, label: str) -> str | None:
    """Validate an optional string setting from the manifest."""
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise ValueError(f"{label} must be a non-empty string when provided")
    return value


__all__ = ["load_trackinizer_targets"]
