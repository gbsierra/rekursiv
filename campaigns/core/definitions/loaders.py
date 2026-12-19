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
from campaigns.core.prompt_profile_loader import load_prompt_profile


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
        "schema", "name", "description", "native_references", "changes", "binding",
            "prompt", "prompt_profile", "integrations",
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
    prompt_value = data.get("prompt")
    prompt = (path.parent / str(prompt_value)).resolve() if prompt_value else None
    prompt_profile_value = data.get("prompt_profile")
    prompt_profile = (
        (path.parent / str(prompt_profile_value)).resolve()
        if prompt_profile_value else None
    )
    if prompt_profile is not None:
        load_prompt_profile(prompt_profile)
    integrations = tuple(_integration(item, path) for item in data.get("integrations", []))
    binding = TreatmentBinding.from_mapping(data.get("binding", {}))
    return TreatmentDefinition(
        name=str(data["name"]),
        description=str(data["description"]),
        native_references=refs,
        changes=dict(data.get("changes", {})),
        binding=binding,
        prompt=prompt,
        prompt_profile=prompt_profile,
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
    execution = dict(execution)
    profile_value = execution.get("prompt_profile")
    profile_prompts: tuple[Path, ...] = ()
    profile_path: Path | None = None
    if profile_value is not None:
        if not isinstance(profile_value, str) or not profile_value.strip():
            raise ValueError(f"eval execution.prompt_profile must be a path: {path}")
        profile_path = (path.parent / profile_value).resolve()
        if not profile_path.is_file():
            raise FileNotFoundError(f"eval prompt profile does not exist: {profile_path}")
        profile_prompts = load_prompt_profile(profile_path).sources
        execution["prompt_profile"] = profile_path
    for field in ("prompts", "skills"):
        values = execution.get(field, [])
        if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
            raise ValueError(f"eval execution.{field} must be a list of paths: {path}")
        resolved = tuple((path.parent / item).resolve() for item in values)
        missing = [item for item, candidate in zip(values, resolved) if not candidate.is_file()]
        if missing:
            raise FileNotFoundError(
                f"eval execution.{field} references missing files in {path}: {', '.join(missing)}"
            )
        execution[field] = (
            (*profile_prompts, *resolved) if field == "prompts" else resolved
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
    _reject_unknown(
        data,
        {
            "schema", "name", "version", "status", "objective", "runner", "acquisition",
            "source_lock", "source_locks", "source_manifest", "source_manifests",
            "generated_output", "smoke", "components", "panels", "suites",
            "scorer", "aggregation",
        },
        "benchmark",
        path,
    )
    if data.get("schema") != "rekursiv.benchmark.v1":
        raise ValueError(f"unsupported benchmark schema {data.get('schema')!r}: {path}")
    components = tuple(
        BenchmarkComponent(name=str(item["name"]), tasks=tuple(str(task) for task in item.get("tasks", [])))
        for item in data.get("components", [])
    )
    if not components:
        components = (BenchmarkComponent(name=str(data["name"]), tasks=(str(data.get("objective", data["name"])),)),)
    source_locks = data.get("source_locks", {})
    if not isinstance(source_locks, dict):
        raise ValueError(f"benchmark source_locks must be a mapping: {path}")
    metadata = {
        key: data[key]
        for key in ("source_lock", "source_manifest", "source_manifests", "generated_output", "smoke")
        if key in data
    }
    return BenchmarkDefinition(
        name=str(data["name"]), objective=str(data["objective"]), components=components,
        aggregation=str(data.get("aggregation", "mean")), source_locks=source_locks,
        schema=str(data["schema"]), version=data.get("version"), status=data.get("status"),
        runner=data.get("runner"), acquisition=data.get("acquisition"), metadata=metadata,
    )


__all__ = ["load_benchmark", "load_eval", "load_input_refs", "load_treatment"]
