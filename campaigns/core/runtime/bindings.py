"""Load operator-owned native deployment bindings from a local manifest."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import yaml

from campaigns.core.adapters.trackinizer import TrackinizerTarget
from campaigns.core.runtime.pipeline import RuntimeBinding


def load_runtime_binding(path: Path, *, values: Mapping[str, str] | None = None) -> RuntimeBinding:
    """Load named Trackinizer deployments without importing native code."""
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
        database_args = raw.get("database_args", [])
        if not isinstance(database_args, list) or any(not isinstance(item, str) for item in database_args):
            raise ValueError(f"Trackinizer target {name!r} database_args must be a string list")
        targets[str(name)] = TrackinizerTarget(
            command=tuple(command),
            database_args=tuple(database_args),
            profile=raw.get("profile"),
            url=raw.get("url"),
            graph=raw.get("graph"),
            repository=Path(raw["repository"]).expanduser().resolve() if raw.get("repository") else None,
            revision=raw.get("revision"),
            allow_dirty=bool(raw.get("allow_dirty", False)),
        )
    return RuntimeBinding(
        values=dict(values or {}),
        trackinizer_targets=targets,
    )


__all__ = ["load_runtime_binding"]
