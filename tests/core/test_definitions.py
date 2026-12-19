import pytest
import hashlib
from pathlib import Path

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
