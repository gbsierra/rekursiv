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
