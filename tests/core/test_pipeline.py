import hashlib
from pathlib import Path

from campaigns.core.definitions.eval import TreatmentBinding, TreatmentDefinition
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.runtime.pipeline import CampaignPackage, EvalPackage, run_campaign
from campaigns.core.runtime.pipeline import RuntimeBinding
from campaigns.core.evidence.receipts import load_receipts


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
        """schema: rekursiv.treatment.v1
name: candidate
description: Candidate treatment
binding:
  native:
    priml:
      overrides: ["optimizer.lr=0.1"]
    sagent:
      args: ["--model", "openai/sol"]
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

    assert executor.treatments[0].binding.native["priml"]["overrides"] == ["optimizer.lr=0.1"]
    assert executor.treatments[0].binding.native["sagent"]["args"] == ["--model", "openai/sol"]
    assert result.receipts[0].input_digests == {"fixture": digest}


def test_pipeline_resolves_opaque_runtime_target() -> None:
    target = object()
    treatment = TreatmentDefinition(
        name="baseline",
        description="baseline",
        binding=TreatmentBinding(runtime_target="baseline"),
    )
    assert RuntimeBinding(targets={"baseline": target}).target_for(treatment) is target


def test_pipeline_keeps_non_trackinizer_targets_opaque() -> None:
    treatment = TreatmentDefinition(
        name="native",
        description="native target",
        binding=TreatmentBinding(runtime_target="native"),
    )
    target = object()
    runtime = RuntimeBinding(targets={"native": target})
    assert runtime.target_for(treatment) is target


def test_runtime_binding_allowlists_local_launcher_environment() -> None:
    runtime = RuntimeBinding(
        launcher_environment={"PYTHONPATH": "/opt/sagent"},
        launcher_environment_inherit=("HOME", "PATH"),
        launcher_environment_required=("HOME", "PATH"),
    )

    environment = runtime.local_launcher_environment(
        {"HOME": "/home/test", "PATH": "/usr/bin", "SECRET_TOKEN": "do-not-pass"}
    )

    assert environment == {
        "HOME": "/home/test",
        "PATH": "/usr/bin",
        "PYTHONPATH": "/opt/sagent",
    }


def test_pipeline_stages_selected_treatments_and_reuses_prior_receipts(tmp_path: Path) -> None:
    campaign_dir = tmp_path / "campaign"
    campaign_dir.mkdir()
    (campaign_dir / "prompt.md").write_text("Prompt\n", encoding="utf-8")
    (campaign_dir / "skill.md").write_text("Skill\n", encoding="utf-8")
    (campaign_dir / "inputs.yaml").write_text("inputs: []\n", encoding="utf-8")
    (campaign_dir / "campaign.yaml").write_text(
        """schema: rekursiv.campaign.v1
name: staged
description: Staged campaign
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
    (eval_dir / "eval.yaml").write_text(
        """schema: rekursiv.eval.v1
name: staged-eval
objective: Compare staged arms
campaign: ../campaign
treatments:
  - schema: rekursiv.treatment.v1
    name: baseline
    description: Baseline
  - schema: rekursiv.treatment.v1
    name: candidate
    description: Candidate
""",
        encoding="utf-8",
    )

    class Executor(_Executor):
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            self.treatments.append(treatment)
            return RunReceipt(
                campaign_id=campaign.manifest.name,
                run_id=treatment.name,
                status="complete",
                treatment=treatment.name,
                metrics={"score": 1 if treatment.name == "baseline" else 2},
            )

    output = tmp_path / "receipts"
    first = Executor()
    first_result = run_campaign(
        campaign=CampaignPackage.load(campaign_dir),
        evaluation=EvalPackage.load(eval_dir),
        executor=first,
        treatments=(EvalPackage.load(eval_dir).definition.treatments[0],),
        receipt_dir=output,
    )
    assert first_result.report.complete is False
    assert first_result.report.winner is None
    assert (output / "report.json").is_file()

    second = Executor()
    second_result = run_campaign(
        campaign=CampaignPackage.load(campaign_dir),
        evaluation=EvalPackage.load(eval_dir),
        executor=second,
        treatments=(EvalPackage.load(eval_dir).definition.treatments[1],),
        receipt_dir=output,
    )
    assert {receipt.treatment for receipt in load_receipts(output)} == {"baseline", "candidate"}
    assert second_result.report.complete is True
    assert second_result.report.winner == "candidate"
    assert (output / "report.json").is_file()
