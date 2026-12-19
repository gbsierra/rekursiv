"""Compose operator runtime sections into the generic RuntimeBinding.

This is composition only. Trackinizer and KnowOp sections are parsed by their
own adapters; the core receives their typed values and combines them.
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Mapping

import yaml

from campaigns.core.adapters.knowop_runtime import load_knowop_runtime
from campaigns.core.adapters.trackinizer_runtime import load_trackinizer_targets
from campaigns.core.definitions.native import NativeRuntimeTarget
from campaigns.core.runtime.pipeline import RuntimeBinding

_TEMPLATE_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_REPO_ROOT = Path(__file__).resolve().parents[3]


def load_runtime_binding(
    path: Path,
    *,
    values: Mapping[str, str] | None = None,
    local_config: Path | None = None,
) -> RuntimeBinding:
    path = path.expanduser().resolve()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("schema") != "rekursiv.runtime.v1":
        raise ValueError(f"unsupported runtime schema: {path}")
    template_values = _resolve_template_values(
        path=path,
        local_config=local_config,
        overrides=values,
    )
    data = _expand_templates(data, template_values, path=path)
    targets, target_capabilities = load_trackinizer_targets(data.get("trackinizer_targets", {}), path=path)
    merged_values = dict(values or {})
    raw_values = data.get("values", {}) or {}
    if not isinstance(raw_values, dict) or any(not isinstance(k, str) or not isinstance(v, (str, int, float, bool)) for k, v in raw_values.items()):
        raise ValueError(f"runtime values must be a scalar mapping: {path}")
    for name, value in raw_values.items():
        merged_values.setdefault(str(name), str(value))
    input_paths = data.get("input_paths", {}) or {}
    if not isinstance(input_paths, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in input_paths.items()):
        raise ValueError(f"runtime input_paths must be a string mapping: {path}")
    for name, value in input_paths.items():
        merged_values.setdefault(str(name), value)
    launcher, inherit, required = _launcher_environment(data, path)
    knowop = load_knowop_runtime(data.get("knowop", {}), values=merged_values)
    return RuntimeBinding(
        values=merged_values,
        launcher_environment=launcher,
        launcher_environment_inherit=inherit,
        launcher_environment_required=required,
        knowop_session_environment=knowop.session_environment_mode,
        session_environment=knowop.session_environment,
        knowop_shutdown_grace_seconds=knowop.shutdown_grace_seconds,
        knowop_connection_check=knowop.connection_check,
        knowop_manage_host=knowop.manage_host,
        targets=targets,
        target_capabilities=target_capabilities,
        native_runtimes=_native_runtimes(data.get("native_runtimes", {}), path),
        require_native_runtimes=bool(data.get("require_native_runtimes", False)),
    )


def _resolve_template_values(
    *,
    path: Path,
    local_config: Path | None,
    overrides: Mapping[str, str] | None,
) -> dict[str, str]:
    resolved: dict[str, str] = {"REKURSIV_ROOT": str(_REPO_ROOT)}
    candidates = (
        (local_config.expanduser().resolve(),)
        if local_config is not None
        else (_REPO_ROOT / "runtime.local.yaml", path.parent / "runtime.local.yaml")
    )
    for candidate in dict.fromkeys(candidates):
        if not candidate.is_file():
            if local_config is not None:
                raise FileNotFoundError(f"local runtime config not found: {candidate}")
            continue
        raw = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"local runtime config must be a mapping: {candidate}")
        for key, value in raw.items():
            if not isinstance(key, str) or not isinstance(value, (str, int, float, bool)):
                raise ValueError(f"local runtime config must map strings to scalars: {candidate}")
            resolved[key] = str(value)
    if overrides:
        for key, value in overrides.items():
            resolved[str(key)] = str(value)
    return resolved


def _expand_templates(node: Any, template_values: Mapping[str, str], *, path: Path) -> Any:
    if isinstance(node, str):
        def _replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in template_values:
                raise ValueError(
                    f"unresolved runtime placeholder ${{{name}}} in {path}; "
                    f"set {name} in runtime.local.yaml (see runtime.example.yaml)"
                )
            return template_values[name]

        return _TEMPLATE_VAR.sub(_replace, node)
    if isinstance(node, list):
        return [_expand_templates(item, template_values, path=path) for item in node]
    if isinstance(node, dict):
        return {
            key: _expand_templates(value, template_values, path=path)
            for key, value in node.items()
        }
    return node


def _native_runtimes(raw: Any, path: Path) -> dict[str, NativeRuntimeTarget]:
    if not isinstance(raw, dict):
        raise ValueError(f"runtime native_runtimes must be a mapping: {path}")
    result: dict[str, NativeRuntimeTarget] = {}
    for name, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"native runtime {name!r} must be a mapping: {path}")
        repository, revision = value.get("repository"), value.get("revision")
        if not isinstance(repository, str) or not isinstance(revision, str):
            raise ValueError(f"native runtime {name!r} needs repository and revision: {path}")
        source_paths = _strings(value.get("source_paths", []), f"native runtime {name!r}.source_paths")
        imports = _strings(value.get("imports", []), f"native runtime {name!r}.imports")
        allowed = _strings(value.get("allowed_untracked_prefixes", []), f"native runtime {name!r}.allowed_untracked_prefixes")
        result[str(name)] = NativeRuntimeTarget(
            owner=str(value.get("owner", name)), repository=Path(repository).expanduser().resolve(), revision=revision,
            python=Path(value["python"]).expanduser() if value.get("python") else None,
            executable=Path(value["executable"]).expanduser() if value.get("executable") else None,
            source_paths=tuple(Path(item).expanduser().resolve() for item in source_paths), imports=imports,
            capabilities=_strings(value.get("capabilities", []), f"native runtime {name!r}.capabilities"),
            source_branch=value.get("source_branch"), allow_dirty=bool(value.get("allow_dirty", False)),
            approved_dirty_patch_sha256=value.get("approved_dirty_patch_sha256"), allowed_untracked_prefixes=allowed,
        )
    return result


def _strings(value: Any, label: str) -> tuple[str, ...]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{label} must be a list of non-empty strings")
    return tuple(value)


def _launcher_environment(data: Mapping[str, Any], path: Path) -> tuple[dict[str, str], tuple[str, ...], tuple[str, ...]]:
    raw = data.get("launcher_environment", {}) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"runtime launcher_environment must be a mapping: {path}")
    unknown = set(raw) - {"inherit", "required", "values"}
    if unknown:
        raise ValueError("unknown runtime launcher_environment fields: " + ", ".join(sorted(unknown)))
    inherit, required, configured = raw.get("inherit", []), raw.get("required", []), raw.get("values", {})
    if not isinstance(inherit, list) or not isinstance(required, list) or not isinstance(configured, dict):
        raise ValueError(f"runtime launcher_environment has invalid fields: {path}")
    if any(not isinstance(item, str) or not item.strip() for item in inherit + required) or len(set(required)) != len(required) or not set(required).issubset(inherit):
        raise ValueError(f"runtime launcher_environment.required must be unique and included in inherit: {path}")
    if any(not isinstance(k, str) or not k.strip() or not isinstance(v, str) for k, v in configured.items()):
        raise ValueError(f"runtime launcher_environment.values must be a string mapping: {path}")
    return dict(configured), tuple(inherit), tuple(required)


__all__ = ["load_runtime_binding"]
