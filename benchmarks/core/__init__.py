"""Reusable, domain-neutral benchmark infrastructure."""

from benchmarks.core.definitions import (
    BenchmarkCase,
    BenchmarkCategory,
    BenchmarkComponent,
    BenchmarkDefinition,
    BenchmarkSplit,
    CaseManifest,
    CaseSource,
    MetricDefinition,
    PanelDefinition,
    PanelRecipe,
    ProvenanceEntry,
    SubstrateReference,
    SuiteDefinition,
    load_benchmark,
    load_case_manifest,
    load_category_manifest,
    load_panel_manifest,
    load_panel_recipe,
    load_provenance_manifest,
    load_split_manifest,
)
from benchmarks.core.execution import (
    BenchmarkEvaluator,
    BenchmarkExecutor,
    BenchmarkExecutionResult,
    BenchmarkReport,
    BenchmarkRun,
    CaseEvaluationResult,
    PanelReport,
    ProvenanceRecord,
    build_benchmark_report,
    run_benchmark,
)
from benchmarks.core.acquisition import (
    AcquisitionSource,
    CacheAsset,
    CacheVerification,
    resolve_data_root,
    summarize_verifications,
    verify_cache_asset,
)

__all__ = [
    "AcquisitionSource", "BenchmarkCase", "BenchmarkCategory", "BenchmarkComponent",
    "BenchmarkDefinition", "BenchmarkEvaluator", "BenchmarkExecutionResult",
    "BenchmarkExecutor", "BenchmarkReport", "BenchmarkRun", "BenchmarkSplit",
    "CacheAsset", "CacheVerification", "CaseEvaluationResult", "CaseManifest",
    "CaseSource", "MetricDefinition", "PanelDefinition", "PanelRecipe", "PanelReport",
    "ProvenanceEntry", "ProvenanceRecord", "SubstrateReference", "SuiteDefinition",
    "build_benchmark_report", "load_benchmark", "load_case_manifest",
    "load_category_manifest", "load_panel_manifest", "load_panel_recipe",
    "load_provenance_manifest", "load_split_manifest", "resolve_data_root",
    "run_benchmark", "summarize_verifications", "verify_cache_asset",
]
