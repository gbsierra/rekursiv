"""Load declarative benchmark, category, panel, case, and provenance manifests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from benchmarks.core.definitions.benchmark import (
    BenchmarkCase, BenchmarkCategory, BenchmarkComponent, BenchmarkDefinition,
    BenchmarkSplit, CaseManifest, CaseSource, MetricDefinition, PanelDefinition,
    PanelRecipe, ProvenanceEntry, SubstrateReference, SuiteDefinition,
)


def _read(path: Path) -> tuple[Path, dict[str, Any]]:
    path = path.expanduser().resolve()
    value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(value, dict):
        raise ValueError(f"manifest root must be a mapping: {path}")
    return path, value


def _reject_unknown(data: dict[str, Any], allowed: set[str], kind: str, path: Path) -> None:
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"unknown {kind} fields in {path}: {', '.join(unknown)}")


def load_benchmark(path: Path) -> BenchmarkDefinition:
    path, data = _read(path)
    _reject_unknown(data, {"schema", "name", "version", "status", "objective", "runner", "acquisition", "source_lock", "source_locks", "source_manifest", "source_manifests", "generated_output", "smoke", "components", "panels", "suites", "categories", "provenance_manifest", "scorer", "aggregation"}, "benchmark", path)
    if data.get("schema") != "rekursiv.benchmark.v1":
        raise ValueError(f"unsupported benchmark schema {data.get('schema')!r}: {path}")
    components = tuple(BenchmarkComponent(name=str(item["name"]), tasks=tuple(str(task) for task in item.get("tasks", []))) for item in data.get("components", []))
    if not components:
        components = (BenchmarkComponent(name=str(data["name"]), tasks=(str(data.get("objective", data["name"])),)),)
    legacy_panels = tuple(_panel_from_data(item, path) for item in data.get("panels", []))
    categories = tuple(_category_from_data(item, path) for item in data.get("categories", []))
    source_locks = data.get("source_locks", {})
    if not isinstance(source_locks, dict):
        raise ValueError(f"benchmark source_locks must be a mapping: {path}")
    metadata = {key: data[key] for key in ("source_lock", "source_manifest", "source_manifests", "provenance_manifest", "generated_output", "smoke") if key in data}
    provenance_ref = data.get("provenance_manifest")
    provenance = load_provenance_manifest((path.parent / str(provenance_ref)).resolve()) if provenance_ref else ()
    return BenchmarkDefinition(name=str(data["name"]), objective=str(data["objective"]), components=components, aggregation=str(data.get("aggregation", "mean")), source_locks=source_locks, schema=str(data["schema"]), version=data.get("version"), status=data.get("status"), runner=data.get("runner"), acquisition=data.get("acquisition"), metadata=metadata, panels=legacy_panels or tuple(panel for category in categories for panel in category.panels), suites=_suites_from_data(data.get("suites", {}), path), categories=categories, provenance=provenance)


def load_provenance_manifest(path: Path) -> tuple[ProvenanceEntry, ...]:
    path, data = _read(path)
    if data.get("schema") != "rekursiv.provenance.v1":
        raise ValueError(f"unsupported provenance schema {data.get('schema')!r}: {path}")
    raw = data.get("entries", [])
    if isinstance(raw, dict):
        raw = [dict(value, id=entry_id) for entry_id, value in raw.items()]
    if not isinstance(raw, list):
        raise ValueError(f"provenance entries must be a list or mapping: {path}")
    entries = []
    for value in raw:
        if not isinstance(value, dict):
            raise ValueError(f"provenance entries must be mappings: {path}")
        _reject_unknown(value, {"id", "kind", "name", "uri", "revision", "license", "digest", "parents", "generator", "transformation", "status", "metadata"}, "provenance entry", path)
        parents, metadata = value.get("parents", []), value.get("metadata", {})
        if not isinstance(parents, list) or not isinstance(metadata, dict):
            raise ValueError(f"provenance parents must be a list and metadata a mapping: {path}")
        entries.append(ProvenanceEntry(id=str(value["id"]), kind=str(value["kind"]), name=str(value["name"]), uri=value.get("uri"), revision=value.get("revision"), license=value.get("license"), digest=value.get("digest"), parents=tuple(map(str, parents)), generator=value.get("generator"), transformation=value.get("transformation"), status=str(value.get("status", "declared")), metadata=metadata))
    return tuple(entries)


def load_panel_recipe(path: Path) -> PanelRecipe:
    path, data = _read(path)
    if data.get("schema") != "rekursiv.panel_recipe.v1":
        raise ValueError(f"unsupported panel recipe schema {data.get('schema')!r}: {path}")
    _reject_unknown(data, {"schema", "name", "inputs", "steps", "output"}, "panel recipe", path)
    inputs, steps = data.get("inputs", []), data.get("steps", [])
    if not isinstance(inputs, list) or not isinstance(steps, list):
        raise ValueError(f"panel recipe inputs and steps must be lists: {path}")
    return PanelRecipe(name=str(data["name"]), inputs=tuple(map(str, inputs)), steps=tuple(map(str, steps)), output=data.get("output"))


def load_panel_manifest(path: Path, *, category: str | None = None) -> PanelDefinition:
    path, data = _read(path)
    if data.get("schema") != "rekursiv.benchmark_panel.v1":
        raise ValueError(f"unsupported panel schema {data.get('schema')!r}: {path}")
    return _panel_from_data(data, path, category=category or data.get("category"))


def load_category_manifest(path: Path) -> BenchmarkCategory:
    path, data = _read(path)
    if data.get("schema") != "rekursiv.benchmark_category.v1":
        raise ValueError(f"unsupported category schema {data.get('schema')!r}: {path}")
    _reject_unknown(data, {"schema", "name", "objective", "panels", "provenance_refs", "provenance_manifest", "metadata"}, "benchmark category", path)
    raw_panels = data.get("panels", [])
    if not isinstance(raw_panels, list):
        raise ValueError(f"category panels must be a list: {path}")
    panels = []
    for item in raw_panels:
        panel_path = (path.parent / str(item)).resolve() if isinstance(item, str) else None
        if panel_path is None or not panel_path.is_file():
            raise FileNotFoundError(f"category panel manifest does not exist: {item}")
        panels.append(load_panel_manifest(panel_path, category=str(data["name"])))
    refs, metadata = data.get("provenance_refs", []), data.get("metadata", {})
    if not isinstance(refs, list) or not isinstance(metadata, dict):
        raise ValueError(f"category provenance_refs must be a list and metadata a mapping: {path}")
    if data.get("provenance_manifest"):
        metadata = {**metadata, "provenance_manifest": str(data["provenance_manifest"])}
    return BenchmarkCategory(name=str(data["name"]), objective=str(data["objective"]), panels=tuple(panels), provenance_refs=tuple(map(str, refs)), metadata=metadata)


def load_split_manifest(path: Path) -> tuple[BenchmarkSplit, ...]:
    path, data = _read(path)
    if data.get("schema") != "rekursiv.benchmark_splits.v1":
        raise ValueError(f"unsupported benchmark split schema {data.get('schema')!r}: {path}")
    raw = data.get("splits", {})
    if not isinstance(raw, dict):
        raise ValueError(f"benchmark split manifest splits must be a mapping: {path}")
    result = []
    for name, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"benchmark split entries must be mappings: {path}")
        result.append(BenchmarkSplit(name=str(name), status=str(value.get("status", "ready")), source=value.get("source"), suite=value.get("suite"), protected=bool(value.get("protected", False)), target=int(value["target"]) if value.get("target") is not None else None))
    return tuple(result)


def load_case_manifest(path: Path) -> CaseManifest:
    path, data = _read(path)
    if data.get("schema") != "rekursiv.case_manifest.v1":
        raise ValueError(f"unsupported case manifest schema {data.get('schema')!r}: {path}")
    raw = data.get("sources", [])
    if not isinstance(raw, list):
        raise ValueError(f"case manifest sources must be a list: {path}")
    sources = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"case manifest source entries must be mappings: {path}")
        refs = item.get("provenance_refs", [])
        if not isinstance(refs, list):
            raise ValueError(f"case source provenance_refs must be a list: {path}")
        sources.append(CaseSource(path=str(item["path"]), id_field=str(item.get("id_field", "case_id")), split=str(item["split"]), expected_count=int(item["expected_count"]), protected=bool(item.get("protected", False)), provenance_refs=tuple(map(str, refs)), selector=item.get("selector")))
    refs = data.get("provenance_refs", [])
    if not isinstance(refs, list):
        raise ValueError(f"case manifest provenance_refs must be a list: {path}")
    return CaseManifest(name=str(data["name"]), benchmark=str(data["benchmark"]), revision=str(data["revision"]), sources=tuple(sources), granularity=str(data.get("granularity", "case")), provenance_refs=tuple(map(str, refs)))


def _panel_from_data(value: Any, path: Path, *, category: str | None = None) -> PanelDefinition:
    if not isinstance(value, dict):
        raise ValueError(f"benchmark panels must be mappings: {path}")
    if "manifest" in value:
        manifest = (path.parent / str(value["manifest"])).resolve()
        if not manifest.is_file():
            raise FileNotFoundError(f"benchmark panel manifest does not exist: {manifest}")
        return load_panel_manifest(manifest, category=category)
    _reject_unknown(value, {"schema", "category", "name", "objective", "substrate", "cases", "case_manifests", "executor", "evaluator", "acquisition", "substrates", "recipe", "provenance_refs", "metrics", "suites", "resource_limits", "metadata", "selection"}, "benchmark panel", path)
    substrate = _substrate_from_data(value["substrate"], path) if value.get("substrate") is not None else None
    raw_substrates = value.get("substrates", [])
    if not isinstance(raw_substrates, list):
        raise ValueError(f"benchmark panel substrates must be a list: {path}")
    substrates = tuple(_substrate_from_data(item, path) for item in raw_substrates)
    if substrate is not None and not substrates:
        substrates = (substrate,)
    raw_cases, raw_metrics = value.get("cases", []), value.get("metrics", [])
    if not isinstance(raw_cases, list) or not isinstance(raw_metrics, list):
        raise ValueError(f"benchmark panel cases and metrics must be lists: {path}")
    raw_manifests = value.get("case_manifests", [])
    if not isinstance(raw_manifests, list) or any(not isinstance(item, str) or not item.strip() for item in raw_manifests):
        raise ValueError(f"benchmark panel case_manifests must be a list of non-empty paths: {path}")
    recipe_value = value.get("recipe")
    if isinstance(recipe_value, str):
        recipe = load_panel_recipe((path.parent / recipe_value).resolve())
    elif isinstance(recipe_value, dict):
        recipe = PanelRecipe(name=str(recipe_value["name"]), inputs=tuple(map(str, recipe_value.get("inputs", []))), steps=tuple(map(str, recipe_value.get("steps", []))), output=recipe_value.get("output"))
    elif recipe_value is None:
        recipe = None
    else:
        raise ValueError(f"benchmark panel recipe must be a path or mapping: {path}")
    refs, selection = value.get("provenance_refs", []), value.get("selection", {})
    if not isinstance(refs, list) or not isinstance(selection, dict):
        raise ValueError(f"benchmark panel provenance_refs must be a list and selection a mapping: {path}")
    return PanelDefinition(name=str(value["name"]), objective=str(value["objective"]), substrate=substrate, cases=tuple(_case_from_data(item, str(value.get("name", "")), path) for item in raw_cases), case_manifests=tuple(raw_manifests), executor=value.get("executor"), evaluator=value.get("evaluator"), acquisition=value.get("acquisition"), metrics=tuple(_metric_from_data(item, path) for item in raw_metrics), suites=_suites_from_data(value.get("suites", {}), path), resource_limits=dict(value.get("resource_limits", {})), metadata=dict(value.get("metadata", {})), substrates=substrates, recipe=recipe, provenance_refs=tuple(map(str, refs)), category=category, selection=dict(selection))


def _substrate_from_data(value: Any, path: Path) -> SubstrateReference:
    if not isinstance(value, dict):
        raise ValueError(f"benchmark panel substrates must contain mappings: {path}")
    _reject_unknown(value, {"owner", "name", "revision", "kind", "provenance_refs"}, "panel substrate", path)
    refs = value.get("provenance_refs", [])
    if not isinstance(refs, list):
        raise ValueError(f"panel substrate provenance_refs must be a list: {path}")
    return SubstrateReference(owner=str(value["owner"]), name=str(value["name"]), revision=value.get("revision"), kind=str(value.get("kind", "environment")), provenance_refs=tuple(map(str, refs)))


def _category_from_data(value: Any, path: Path) -> BenchmarkCategory:
    if not isinstance(value, dict):
        raise ValueError(f"benchmark categories must be mappings: {path}")
    if "manifest" in value:
        manifest = (path.parent / str(value["manifest"])).resolve()
        if not manifest.is_file():
            raise FileNotFoundError(f"benchmark category manifest does not exist: {manifest}")
        return load_category_manifest(manifest)
    _reject_unknown(value, {"name", "objective", "panels", "provenance_refs", "metadata", "manifest"}, "benchmark category", path)
    raw, refs, metadata = value.get("panels", []), value.get("provenance_refs", []), value.get("metadata", {})
    if not isinstance(raw, list) or not isinstance(refs, list) or not isinstance(metadata, dict):
        raise ValueError(f"benchmark category panels, provenance_refs, and metadata have invalid types: {path}")
    return BenchmarkCategory(name=str(value["name"]), objective=str(value["objective"]), panels=tuple(_panel_from_data(item, path, category=str(value["name"])) for item in raw), provenance_refs=tuple(map(str, refs)), metadata=metadata)


def _case_from_data(value: Any, panel: str, path: Path) -> BenchmarkCase:
    if isinstance(value, str):
        return BenchmarkCase(case_id=value, panel=panel)
    if not isinstance(value, dict):
        raise ValueError(f"benchmark panel cases must contain strings or mappings: {path}")
    _reject_unknown(value, {"case_id", "id", "split", "input", "input_ref", "metadata", "substrate_refs", "provenance_refs"}, "benchmark case", path)
    case_id = value.get("case_id", value.get("id"))
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError(f"benchmark case requires a non-empty case_id: {path}")
    return BenchmarkCase(case_id=case_id, panel=panel, split=str(value.get("split", "development")), input_ref=value.get("input_ref", value.get("input")), metadata=dict(value.get("metadata", {})), substrate_refs=tuple(map(str, value.get("substrate_refs", []))), provenance_refs=tuple(map(str, value.get("provenance_refs", []))))


def _metric_from_data(value: Any, path: Path) -> MetricDefinition:
    if isinstance(value, str):
        return MetricDefinition(name=value)
    if not isinstance(value, dict):
        raise ValueError(f"benchmark panel metrics must contain strings or mappings: {path}")
    _reject_unknown(value, {"name", "direction", "required"}, "benchmark metric", path)
    return MetricDefinition(name=str(value["name"]), direction=str(value.get("direction", "higher_is_better")), required=bool(value.get("required", True)))


def _suites_from_data(value: Any, path: Path) -> tuple[SuiteDefinition, ...]:
    if value in (None, {}):
        return ()
    if isinstance(value, list):
        raw = value
    elif isinstance(value, dict):
        raw = [dict(item, name=name) if isinstance(item, dict) else {"name": name, "cases": item} for name, item in value.items()]
    else:
        raise ValueError(f"benchmark suites must be a mapping or list: {path}")
    result = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"benchmark suite entries must be mappings: {path}")
        _reject_unknown(item, {"name", "tier", "panels", "cases", "protected"}, "benchmark suite", path)
        panels, cases = item.get("panels", []), item.get("cases", [])
        if not isinstance(panels, list) or not isinstance(cases, list):
            raise ValueError(f"benchmark suite panels and cases must be lists: {path}")
        result.append(SuiteDefinition(name=str(item["name"]), tier=str(item["tier"]) if item.get("tier") is not None else None, panels=tuple(map(str, panels)), cases=tuple(map(str, cases)), protected=bool(item.get("protected", False))))
    return tuple(result)


__all__ = ["load_benchmark", "load_case_manifest", "load_category_manifest", "load_panel_manifest", "load_panel_recipe", "load_provenance_manifest", "load_split_manifest"]
