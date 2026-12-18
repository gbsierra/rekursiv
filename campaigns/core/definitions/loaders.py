"""Load the declarative campaign, benchmark, eval, and input contracts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from campaigns.core.definitions.benchmark import BenchmarkComponent, BenchmarkDefinition
from campaigns.core.definitions.eval import EvalDefinition, TreatmentBinding, TreatmentDefinition
from campaigns.core.definitions.inputs import InputRef
from campaigns.core.definitions.native import NativeReference
from campaigns.core.definitions.integrations import IntegrationSpec


def _read(path: Path) -> tuple[Path, dict[str, Any]]:
    path = path.expanduser().resolve()
    value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(value, dict):
        raise ValueError(f"manifest root must be a mapping: {path}")
    return path, value


def _ref(root: Path, value: str) -> str:
    candidate = (root / value).resolve()
    return str(candidate) if candidate.exists() else value


def load_input_refs(path: Path) -> tuple[InputRef, ...]:
    path, data = _read(path)
    items = data.get("inputs", data.get("sources", []))
    if isinstance(items, dict):
        items = [dict(value, name=name) for name, value in items.items()]
    if not isinstance(items, list):
        raise ValueError(f"inputs must be a list: {path}")
    return tuple(
        InputRef(
            name=str(item.get("name", Path(str(item.get("source", "input"))).stem)),
            kind=str(item.get("kind", "fixture")),
            source=_ref(path.parent, str(item["source"])),
            digest=item.get("digest") or item.get("sha256"),
            owner=item.get("owner"),
            required=bool(item.get("required", True)),
        )
        for item in items
    )


def load_treatment(path: Path) -> TreatmentDefinition:
    path, data = _read(path)
    return _treatment_from_data(data, path)


def _treatment_from_data(data: dict[str, Any], path: Path) -> TreatmentDefinition:
    _reject_unknown(
        data,
        {
            "schema", "name", "description", "native_references", "native_overrides",
            "native_args", "changes", "binding", "prompt", "integrations",
        },
        "treatment",
        path,
    )
    schema = data.get("schema")
    if schema != "rekursiv.treatment.v1":
        raise ValueError(f"unsupported treatment schema {schema!r}: {path}")
    refs = tuple(
        NativeReference(
            owner=str(ref["owner"]),
            name=str(ref["name"]),
            revision=ref.get("revision"),
        )
        for ref in data.get("native_references", [])
    )
    overrides = _native_sequences(data.get("native_overrides", {}), "native_overrides", path)
    native_args = _native_sequences(data.get("native_args", {}), "native_args", path)
    prompt_value = data.get("prompt")
    prompt = (path.parent / str(prompt_value)).resolve() if prompt_value else None
    integrations = tuple(_integration(item, path) for item in data.get("integrations", []))
    binding = TreatmentBinding.from_mapping(data.get("binding", {}))
    return TreatmentDefinition(
        name=str(data["name"]),
        description=str(data["description"]),
        native_references=refs,
        native_overrides=overrides,
        native_args=native_args,
        changes=dict(data.get("changes", {})),
        binding=binding,
        prompt=prompt,
        integrations=integrations,
    )


def _integration(value: Any, path: Path) -> IntegrationSpec:
    """Load both the compact string and expanded integration forms."""
    if isinstance(value, str):
        return IntegrationSpec(name=value)
    if not isinstance(value, dict) or "name" not in value:
        raise ValueError(f"treatment integrations must name each integration: {path}")
    return IntegrationSpec(
        name=str(value["name"]),
        settings=value.get("settings", {}),
        secret_names=tuple(str(item) for item in value.get("secret_names", [])),
    )


def _native_sequences(value: Any, field: str, path: Path) -> dict[str, tuple[str, ...]]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be a mapping of native owner to argument lists: {path}")
    result: dict[str, tuple[str, ...]] = {}
    for owner, args in value.items():
        if not isinstance(args, list) or any(not isinstance(arg, str) for arg in args):
            raise ValueError(f"{field}.{owner} must be a list of strings: {path}")
        result[str(owner)] = tuple(args)
    return result


def load_eval(path: Path) -> EvalDefinition:
    path, data = _read(path)
    _reject_unknown(
        data,
        {
            "schema", "name", "version", "status", "objective", "campaign", "benchmark",
            "runtime", "inputs", "treatments", "primary_metric",
            "higher_is_better", "budget_usd", "controls", "runner", "execution",
        },
        "eval",
        path,
    )
    if data.get("schema") != "rekursiv.eval.v1":
        raise ValueError(f"unsupported eval schema {data.get('schema')!r}: {path}")
    execution = data.get("execution", {})
    if not isinstance(execution, dict):
        raise ValueError(f"eval execution must be a mapping: {path}")
    for field in ("prompts", "skills"):
        values = execution.get(field, [])
        if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
            raise ValueError(f"eval execution.{field} must be a list of paths: {path}")
        missing = [item for item in values if not (path.parent / item).resolve().is_file()]
        if missing:
            raise FileNotFoundError(
                f"eval execution.{field} references missing files in {path}: {', '.join(missing)}"
            )
    for field in ("runtime", "runner"):
        value = data.get(field)
        if value and not (path.parent / str(value)).resolve().is_file():
            raise FileNotFoundError(f"eval {field} does not exist: {path.parent / str(value)}")
    raw_treatments = data.get("treatments", [])
    treatments = []
    for item in raw_treatments:
        if isinstance(item, str):
            treatment_path = (path.parent / item).resolve()
            if not treatment_path.is_file():
                raise FileNotFoundError(f"treatment manifest does not exist: {treatment_path}")
            treatments.append(load_treatment(treatment_path))
        elif isinstance(item, dict):
            treatments.append(_treatment_from_data(item, path))
        else:
            raise ValueError(f"eval treatments must be paths or mappings: {path}")
    raw_inputs = data.get("inputs", [])
    inputs = tuple(InputRef(name=Path(str(item)).stem, kind="manifest", source=_ref(path.parent, str(item))) for item in raw_inputs)
    return EvalDefinition(
        name=str(data["name"]), objective=str(data["objective"]),
        schema=str(data["schema"]), version=data.get("version"), status=data.get("status"),
        runner=data.get("runner"),
        campaign=data.get("campaign"), benchmark=data.get("benchmark"), inputs=inputs,
        runtime=data.get("runtime"),
        treatments=tuple(treatments), primary_metric=str(data.get("primary_metric", "score")),
        higher_is_better=bool(data.get("higher_is_better", True)), budget_usd=data.get("budget_usd"),
        controls=dict(data.get("controls", {})),
        execution=dict(execution),
    )


def _reject_unknown(
    data: dict[str, Any], allowed: set[str], kind: str, path: Path
) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"unknown {kind} fields in {path}: {', '.join(unknown)}")


def load_benchmark(path: Path) -> BenchmarkDefinition:
    path, data = _read(path)
    components = tuple(
        BenchmarkComponent(name=str(item["name"]), tasks=tuple(str(task) for task in item.get("tasks", [])))
        for item in data.get("components", [])
    )
    if not components:
        components = (BenchmarkComponent(name=str(data["name"]), tasks=(str(data.get("objective", data["name"])),)),)
    return BenchmarkDefinition(
        name=str(data["name"]), objective=str(data["objective"]), components=components,
        aggregation=str(data.get("aggregation", "mean")), source_locks=data.get("source_locks", {}),
    )


__all__ = ["load_benchmark", "load_eval", "load_input_refs", "load_treatment"]
