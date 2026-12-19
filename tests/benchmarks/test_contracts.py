import pytest
import hashlib
from pathlib import Path

from campaigns.core.definitions import (
    EvalDefinition,
    InputRef,
    TreatmentDefinition,
)
from benchmarks.core import (
    BenchmarkCase,
    BenchmarkCategory,
    BenchmarkComponent,
    BenchmarkDefinition,
    BenchmarkSplit,
    CaseManifest,
    CaseSource,
    PanelRecipe,
    ProvenanceEntry,
    load_panel_recipe,
    load_provenance_manifest,
    load_split_manifest,
    load_case_manifest,
)
from benchmarks.core import (
    BenchmarkExecutionResult,
    CacheAsset,
    CaseEvaluationResult,
    build_benchmark_report,
    run_benchmark,
    verify_cache_asset,
)
from benchmarks.core import MetricDefinition, PanelDefinition, SubstrateReference
from campaigns.core.definitions.native import FactoryReference
from campaigns.core.adapters.priml import NativeExperimentRef, validate_native_factory
from campaigns.core.evaluation.reports import build_report
from campaigns.core.evidence import RunReceipt


def test_factory_reference_requires_importable_reference_shape() -> None:
    FactoryReference(owner="priml", name="priml.example:factory")
    with pytest.raises(ValueError, match="module:attribute"):
        FactoryReference(owner="priml", name="priml.example.factory")


def test_native_factory_preflight_checks_selected_interpreter(tmp_path) -> None:
    package = tmp_path / "native_pkg"
    package.mkdir()
    (package / "factory_mod.py").write_text("def create():\n    return {}\n", encoding="utf-8")
    reference = NativeExperimentRef(
        factory=FactoryReference(owner="native", name="factory_mod:create")
    )
    validate_native_factory(__import__("sys").executable, reference, source=package)


def test_benchmark_can_be_holistic() -> None:
    benchmark = BenchmarkDefinition(
        name="research-capability",
        objective="measure research capability",
        components=(
            BenchmarkComponent("retrieval", ("wesearch/retrieval:v1",)),
            BenchmarkComponent("investigation", ("wesearch/investigation:v1",)),
        ),
    )
    assert len(benchmark.components) == 2


def test_split_manifest_is_typed_and_preserves_protection_state(tmp_path: Path) -> None:
    path = tmp_path / "splits.json"
    path.write_text(
        '{"schema":"rekursiv.benchmark_splits.v1","splits":'
        '{"holdout":{"status":"pending_curator","protected":true,"target":3}}}',
        encoding="utf-8",
    )

    splits = load_split_manifest(path)

    assert splits == (BenchmarkSplit("holdout", "pending_curator", protected=True, target=3),)


def test_case_manifest_preserves_stable_denominator(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    path.write_text(
        '{"schema":"rekursiv.case_manifest.v1","name":"cases",'
        '"benchmark":"example","revision":"v1",'
        '"sources":[{"path":"tasks.jsonl","id_field":"task_id",'
        '"split":"development","expected_count":4}]}',
        encoding="utf-8",
    )

    manifest = load_case_manifest(path)

    assert manifest == CaseManifest(
        "cases", "example", "v1",
        (CaseSource("tasks.jsonl", "task_id", "development", 4),),
    )
    assert manifest.expected_count("development") == 4


def test_case_manifest_preserves_provenance_references(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    path.write_text(
        '{"schema":"rekursiv.case_manifest.v1","name":"cases",'
        '"benchmark":"example","revision":"v1",'
        '"provenance_refs":["source-a"],"sources":['
        '{"path":"tasks.jsonl","id_field":"task_id",'
        '"split":"development","expected_count":4,'
        '"provenance_refs":["source-a"]}]}',
        encoding="utf-8",
    )

    manifest = load_case_manifest(path)

    assert manifest.provenance_refs == ("source-a",)
    assert manifest.sources[0].provenance_refs == ("source-a",)


def test_panel_rejects_non_list_case_manifest_references(tmp_path: Path) -> None:
    path = tmp_path / "benchmark.yaml"
    path.write_text(
        "schema: rekursiv.benchmark.v1\n"
        "name: invalid\nobjective: test\n"
        "panels:\n  - name: p\n    objective: test\n    case_manifests: manifest.json\n",
        encoding="utf-8",
    )

    from benchmarks.core import load_benchmark

    with pytest.raises(ValueError, match="case_manifests"):
        load_benchmark(path)


def test_benchmark_report_exposes_expected_and_observed_case_counts() -> None:
    benchmark = BenchmarkDefinition(
        name="report-test",
        objective="test reporting",
        components=(BenchmarkComponent("panel", ("case-1",)),),
    )
    report = build_benchmark_report(
        benchmark,
        (CaseEvaluationResult("report-test", "panel", "case-1", "development", "complete"),),
        expected_cases=("case-1", "case-2"),
    )

    assert report.expected_cases == 2
    assert report.observed_cases == 1
    assert report.unavailable_cases == ("case-2",)
    assert not report.complete


def test_eval_can_combine_campaign_benchmark_and_inputs() -> None:
    evaluation = EvalDefinition(
        name="substrate-treatment",
        objective="compare two campaign treatments",
        campaign="campaigns/example",
        benchmark="research-capability",
        inputs=(InputRef("clean-start", "checkpoint", "inputs/craftax/v1"),),
        treatments=(
            TreatmentDefinition("baseline", "native baseline"),
            TreatmentDefinition("candidate", "new implementation"),
        ),
    )
    report = build_report(
        evaluation,
        (
            RunReceipt("substrate-treatment", "a", "complete", treatment="baseline", metrics={"score": 2}),
            RunReceipt("substrate-treatment", "b", "complete", treatment="candidate", metrics={"score": 3}),
        ),
    )
    assert report.winner == "candidate"


def test_treatment_binding_is_preserved_as_declarative_data(tmp_path) -> None:
    from campaigns.core import load_treatment

    path = tmp_path / "treatment.yaml"
    path.write_text(
        """schema: rekursiv.treatment.v1
name: bounded
description: Bounded arm
binding:
  native:
    arm: bounded
  runtime:
    target: bounded
""",
        encoding="utf-8",
    )
    treatment = load_treatment(path)
    assert treatment.binding.native["arm"] == "bounded"
    assert treatment.binding.runtime_target == "bounded"


def test_eval_prompt_profile_expands_before_eval_prompts(tmp_path) -> None:
    from campaigns.core import load_eval

    (tmp_path / "shared.md").write_text("shared\n", encoding="utf-8")
    (tmp_path / "specific.md").write_text("specific\n", encoding="utf-8")
    (tmp_path / "profile.yaml").write_text(
        "schema: rekursiv.prompt_profile.v1\n"
        "name: test.v1\n"
        "blocks:\n"
        "  - id: shared.v1\n"
        "    kind: policy\n"
        "    separator_before: \"\\n\"\n"
        "    path: shared.md\n",
        encoding="utf-8",
    )
    (tmp_path / "eval.yaml").write_text(
        "schema: rekursiv.eval.v1\n"
        "name: profile-test\n"
        "objective: test\n"
        "benchmark: fixture\n"
        "execution:\n"
        "  prompt_profile: profile.yaml\n"
        "  prompts: [specific.md]\n"
        "treatments: []\n",
        encoding="utf-8",
    )

    evaluation = load_eval(tmp_path / "eval.yaml")

    assert tuple(path.name for path in evaluation.execution["prompts"]) == (
        "shared.md",
        "specific.md",
    )
    assert evaluation.execution["prompt_profile"].name == "profile.yaml"

    from campaigns.core.runtime.pipeline import EvalPackage, _context_for

    context = _context_for(
        None,
        EvalPackage(tmp_path, evaluation),
        TreatmentDefinition("treatment", "test"),
        None,
    )
    legacy_prompt = "\nshared\n\n\nspecific\n"
    assert context.prompt == legacy_prompt
    assert context.prompt_sha256 == hashlib.sha256(
        legacy_prompt.encode("utf-8")
    ).hexdigest()
    assert context.execution is not None
    assert context.execution.provenance["prompt_profile_block_owners"] == [None]

    (tmp_path / "profile.yaml").write_text(
        "schema: rekursiv.prompt_profile.v1\n"
        "name: invalid.v1\n"
        "blocks:\n"
        "  - id: shared.v1\n"
        "    kind: policy\n"
        "    owner: []\n"
        "    path: shared.md\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="owner"):
        load_eval(tmp_path / "eval.yaml")


def test_benchmark_loader_preserves_contract_metadata_and_rejects_unknown_fields(tmp_path) -> None:
    from benchmarks.core import load_benchmark

    path = tmp_path / "benchmark.yaml"
    path.write_text(
        """schema: rekursiv.benchmark.v1
name: example-benchmark
version: 0.1
status: experimental
objective: Measure the example
runner: runner.py
acquisition: acquisition.yaml
source_manifest: manifest.json
""",
        encoding="utf-8",
    )

    benchmark = load_benchmark(path)

    assert benchmark.schema == "rekursiv.benchmark.v1"
    assert benchmark.runner == "runner.py"
    assert benchmark.metadata["source_manifest"] == "manifest.json"

    path.write_text(path.read_text(encoding="utf-8") + "unknown: true\n", encoding="utf-8")
    try:
        load_benchmark(path)
    except ValueError as error:
        assert "unknown benchmark fields" in str(error)
    else:
        raise AssertionError("unknown benchmark fields should be rejected")


def test_benchmark_loader_normalizes_panels_cases_metrics_and_suites(tmp_path) -> None:
    from benchmarks.core import load_benchmark

    path = tmp_path / "benchmark.yaml"
    path.write_text(
        """schema: rekursiv.benchmark.v1
name: holistic
objective: measure research capability
panels:
  - name: retrieval
    objective: retrieve evidence
    substrate:
      owner: wesearch
      name: retrieval
      revision: source-v1
      kind: research_substrate
    cases:
      - id: retrieval-001
        split: validation
        input: corpus/item-001
    metrics:
      - name: recall
        direction: higher_is_better
suites:
  smoke:
    panels: [retrieval]
    cases: [retrieval-001]
    protected: false
""",
        encoding="utf-8",
    )

    benchmark = load_benchmark(path)

    assert benchmark.panels[0].substrate == SubstrateReference(
        "wesearch", "retrieval", "source-v1", "research_substrate"
    )
    assert benchmark.panels[0].cases == (
        BenchmarkCase("retrieval-001", "retrieval", "validation", "corpus/item-001"),
    )
    assert benchmark.panels[0].metrics == (MetricDefinition("recall"),)
    assert benchmark.suites[0].name == "smoke"


def test_benchmark_loader_supports_categories_and_provenance(tmp_path: Path) -> None:
    (tmp_path / "provenance.yaml").write_text(
        """schema: rekursiv.provenance.v1
name: fixture-provenance
entries:
  - id: source-a
    kind: external_dataset
    name: Source A
    uri: https://example.test/source-a
  - id: generated-a
    kind: synthetic
    name: Generated fixture
    generator: build.py
    parents: [source-a]
""",
        encoding="utf-8",
    )
    path = tmp_path / "benchmark.yaml"
    path.write_text(
        """schema: rekursiv.benchmark.v1
name: categorized
objective: measure categorized research
provenance_manifest: provenance.yaml
categories:
  - name: research
    objective: research category
    provenance_refs: [source-a]
    panels:
      - name: source-a-panel
        objective: evaluate source a
        substrates:
          - owner: fixture
            name: source-a
            kind: paper_corpus
            provenance_refs: [source-a]
        provenance_refs: [generated-a]
        recipe:
          name: source-a-recipe
          inputs: [source-a]
          steps: [normalize]
          output: generated-a
""",
        encoding="utf-8",
    )

    from benchmarks.core import load_benchmark

    benchmark = load_benchmark(path)

    assert benchmark.categories == (
        BenchmarkCategory(
            "research",
            "research category",
            panels=(
                PanelDefinition(
                    "source-a-panel",
                    "evaluate source a",
                    substrates=(SubstrateReference(
                        "fixture", "source-a", kind="paper_corpus", provenance_refs=("source-a",)
                    ),),
                    recipe=PanelRecipe(
                        "source-a-recipe", ("source-a",), ("normalize",), "generated-a"
                    ),
                    provenance_refs=("generated-a",),
                    category="research",
                ),
            ),
            provenance_refs=("source-a",),
        ),
    )
    assert benchmark.panels[0].name == "source-a-panel"
    assert [entry.id for entry in benchmark.provenance] == ["source-a", "generated-a"]


def test_provenance_loader_rejects_invalid_digest(tmp_path: Path) -> None:
    path = tmp_path / "provenance.yaml"
    path.write_text(
        """schema: rekursiv.provenance.v1
name: invalid
entries:
  - id: source
    kind: external_dataset
    name: source
    digest: not-a-sha256
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="SHA-256"):
        load_provenance_manifest(path)


class _FixtureExecutor:
    def execute(self, *, panel, case, candidate, runtime):
        return BenchmarkExecutionResult(
            status="complete",
            output={"answer": candidate.get("answer", "")},
            provenance={"fixture": "deterministic"},
        )


class _FixtureEvaluator:
    def evaluate(self, *, panel, case, execution):
        return CaseEvaluationResult(
            benchmark="fixture-benchmark",
            panel=panel.identity,
            case_id=case.case_id,
            split=case.split,
            status="complete",
            metrics={"score": 1.0 if execution.output["answer"] == "expected" else 0.0},
        )


def test_benchmark_runner_is_adapter_driven_and_reports_valid_cases() -> None:
    panel = PanelDefinition(
        name="retrieval",
        objective="retrieve evidence",
        cases=(BenchmarkCase("case-1", "retrieval"), BenchmarkCase("case-2", "retrieval")),
    )
    definition = BenchmarkDefinition(
        name="fixture-benchmark",
        objective="test the reusable benchmark boundary",
        components=(BenchmarkComponent("retrieval", ("fixture/retrieval:v1",)),),
        panels=(panel,),
    )

    run = run_benchmark(
        definition,
        executors={"retrieval": _FixtureExecutor()},
        evaluators={"retrieval": _FixtureEvaluator()},
        candidate={"answer": "expected"},
    )

    assert run.report.complete is True
    assert run.report.panels[0].metrics["score"] == {"mean": 1.0, "count": 2}


def test_benchmark_runner_preserves_missing_adapter_as_invalid_case() -> None:
    panel = PanelDefinition(
        name="retrieval",
        objective="retrieve evidence",
        cases=(BenchmarkCase("case-1", "retrieval"),),
    )
    definition = BenchmarkDefinition(
        name="incomplete-benchmark",
        objective="show explicit unavailability",
        components=(BenchmarkComponent("retrieval", ("fixture/retrieval:v1",)),),
        panels=(panel,),
    )

    run = run_benchmark(definition, executors={}, evaluators={})

    assert run.report.complete is False
    assert run.results[0].validity == "invalid"
    assert run.report.panels[0].invalid_cases == 1


def test_benchmark_runner_uses_qualified_panel_identity_and_reports_provenance() -> None:
    panel = PanelDefinition(
        name="shared-name",
        category="investigation",
        objective="evaluate a source-backed panel",
        provenance_refs=("source-a",),
        cases=(BenchmarkCase("case-1", "shared-name"),),
    )
    definition = BenchmarkDefinition(
        name="qualified-benchmark",
        objective="test qualified panel ownership",
        components=(BenchmarkComponent("investigation", ("fixture:v1",)),),
        panels=(panel,),
        provenance=(ProvenanceEntry("source-a", "external_dataset", "Source A"),),
    )

    run = run_benchmark(
        definition,
        executors={"investigation/shared-name": _FixtureExecutor()},
        evaluators={"investigation/shared-name": _FixtureEvaluator()},
        candidate={"answer": "expected"},
    )

    assert run.report.panels[0].panel == "investigation/shared-name"
    assert run.report.panels[0].provenance_refs == ("source-a",)


def test_cache_asset_verification_is_explicit_and_does_not_download(tmp_path) -> None:
    asset_path = tmp_path / "panel.json"
    asset_path.write_text("{}\n", encoding="utf-8")

    available = verify_cache_asset(CacheAsset("panel", asset_path, expected_bytes=3))
    missing = verify_cache_asset(CacheAsset("missing", tmp_path / "missing.json"))
    mismatch = verify_cache_asset(CacheAsset("wrong", asset_path, expected_bytes=99))

    assert available.status == "available"
    assert missing.status == "missing"
    assert mismatch.status == "mismatch"
