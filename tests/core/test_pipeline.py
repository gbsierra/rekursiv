import hashlib
from pathlib import Path

from campaigns.core.definitions.eval import TreatmentDefinition
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.runtime.pipeline import CampaignPackage, EvalPackage, run_campaign
from campaigns.core.adapters.trackinizer import TrackinizerTarget
from campaigns.core.runtime.pipeline import RuntimeBinding


class _Executor:
    def __init__(self) -> None:
        self.treatments: list[TreatmentDefinition] = []

    def execute(self, *, campaign, evaluation, treatment, runtime, context):
        self.treatments.append(treatment)
        return RunReceipt(
            campaign_id=campaign.manifest.name,
            run_id="run-1",
            status="complete",
            treatment=treatment.name,
            metrics={"score": 1},
        )


def test_pipeline_verifies_campaign_inputs_and_preserves_native_ownership(tmp_path: Path) -> None:
    campaign_dir = tmp_path / "campaign"
    campaign_dir.mkdir()
    fixture = campaign_dir / "fixture.txt"
    fixture.write_text("fixture\n", encoding="utf-8")
    digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
    (campaign_dir / "prompt.md").write_text("Improve the target.\n", encoding="utf-8")
    (campaign_dir / "skill.md").write_text("Record evidence.\n", encoding="utf-8")
    (campaign_dir / "inputs.yaml").write_text(
        f"inputs:\n  - name: fixture\n    source: fixture.txt\n    digest: {digest}\n",
        encoding="utf-8",
    )
    (campaign_dir / "campaign.yaml").write_text(
        """schema: rekursiv.campaign.v1
name: example
description: Example campaign
substrate:
  owner: priml
  factory: priml.example:exp
prompt: prompt.md
skills: [skill.md]
inputs:
  manifest: inputs.yaml
""",
        encoding="utf-8",
    )
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    (eval_dir / "treatment.yaml").write_text(
        """name: candidate
description: Candidate treatment
native_overrides:
  priml: ["optimizer.lr=0.1"]
native_args:
  sagent: ["--model", "openai/sol"]
""",
        encoding="utf-8",
    )
    (eval_dir / "eval.yaml").write_text(
        """schema: rekursiv.eval.v1
name: example-eval
objective: Compare candidates
campaign: ../campaign
treatments: [treatment.yaml]
""",
        encoding="utf-8",
    )

    executor = _Executor()
    result = run_campaign(
        campaign=CampaignPackage.load(campaign_dir),
        evaluation=EvalPackage.load(eval_dir),
        executor=executor,
    )

    assert executor.treatments[0].native_overrides["priml"] == ("optimizer.lr=0.1",)
    assert executor.treatments[0].native_args["sagent"] == ("--model", "openai/sol")
    assert result.receipts[0].input_digests == {"fixture": digest}


def test_pipeline_resolves_treatment_trackinizer_target(tmp_path: Path) -> None:
    target = TrackinizerTarget(
        command=("trackinizer",),
        database_args=("--engine", "pglite"),
        profile="baseline",
        graph="graph-a",
    )
    treatment = TreatmentDefinition(
        name="baseline",
        description="baseline",
        trackinizer_target="baseline",
    )
    assert RuntimeBinding(trackinizer_targets={"baseline": target}).trackinizer_for(treatment) is target
