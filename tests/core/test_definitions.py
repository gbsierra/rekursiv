from campaigns.core.definitions import (
    BenchmarkComponent,
    BenchmarkDefinition,
    EvalDefinition,
    InputRef,
    TreatmentDefinition,
)
from campaigns.core.evaluation.reports import build_report
from campaigns.core.evidence import RunReceipt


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


def test_benchmark_loader_preserves_contract_metadata_and_rejects_unknown_fields(tmp_path) -> None:
    from campaigns.core import load_benchmark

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
