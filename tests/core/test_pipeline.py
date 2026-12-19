import hashlib
from pathlib import Path
from types import SimpleNamespace
import pytest

from campaigns.core.definitions.eval import TreatmentBinding, TreatmentDefinition
from campaigns.core.definitions.eval import EvalDefinition
from campaigns.core.evidence.receipts import RunReceipt
from campaigns.core.runtime.pipeline import CampaignPackage, EvalPackage, run_campaign
from campaigns.core.runtime.pipeline import RuntimeBinding
from campaigns.core.evidence.receipts import load_receipts
from campaigns.core.runtime.results import ExecutionResult


def test_native_input_contract_includes_nested_acquisition_manifest(tmp_path: Path) -> None:
    from campaigns.core.runtime.native import _declared_input_contract

    package = tmp_path / "campaign"
    package.mkdir()
    (package / "inputs.yaml").write_text(
        "inputs:\n  dataset:\n    acquisition: acquisition.yaml\n", encoding="utf-8"
    )
    (package / "acquisition.yaml").write_text(
        "revision: pinned-revision\nrequired_files: [manifest.json]\n", encoding="utf-8"
    )
    (package / "campaign.yaml").write_text(
        """schema: rekursiv.campaign.v1
name: example
description: example
substrate:
  owner: native
  factory: native:factory
prompt: prompt.md
skills: []
inputs:
  manifest: inputs.yaml
""",
        encoding="utf-8",
    )
    (package / "prompt.md").write_text("run", encoding="utf-8")

    text = _declared_input_contract(CampaignPackage.load(package))
    assert "revision: pinned-revision" in text
    assert "required_files: [manifest.json]" in text


class _Executor:
    def __init__(self) -> None:
        self.treatments: list[TreatmentDefinition] = []
        self.contexts = []

    def execute(self, *, campaign, evaluation, treatment, runtime, context):
        self.treatments.append(treatment)
        self.contexts.append(context)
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
    (eval_dir / "shared-block.md").write_text("Shared swarm block.\n", encoding="utf-8")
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
execution:
  prompts: [shared-block.md]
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
    assert executor.contexts[0].substrate_owner == "priml"
    assert executor.contexts[0].substrate_factory == "priml.example:exp"
    assert "starting factory: priml.example:exp" in executor.contexts[0].prompt
    assert "Shared swarm block." in executor.contexts[0].prompt
    assert executor.contexts[0].prompt_sha256
    assert executor.contexts[0].prompt_sources[-1] == eval_dir / "shared-block.md"
    assert executor.contexts[0].execution is not None
    assert executor.contexts[0].execution.evaluation_id == "example-eval"
    assert executor.contexts[0].execution.treatment_name == "candidate"
    assert executor.contexts[0].execution.runtime_target is None
    assert executor.contexts[0].execution.input_digests == {"fixture": digest}
    assert executor.contexts[0].execution.prompt_sha256 == executor.contexts[0].prompt_sha256
    assert result.receipts[0].input_digests == {"fixture": digest}
    assert executor.contexts[0].execution_budget.max_duration_seconds is None


def test_pipeline_resolves_opaque_runtime_target() -> None:
    target = object()
    treatment = TreatmentDefinition(
        name="baseline",
        description="baseline",
        binding=TreatmentBinding(runtime_target="baseline"),
    )
    assert RuntimeBinding(targets={"baseline": target}).target_for(treatment) is target


def test_pipeline_rejects_distinct_names_for_same_identifiable_target() -> None:
    from campaigns.core.adapters.trackinizer import TrackinizerTarget

    target = TrackinizerTarget(
        command=("trackinizer",),
        database_args=("--engine", "pglite"),
        graph="shared",
    )
    treatments = (
        TreatmentDefinition(
            "baseline",
            "baseline",
            binding=TreatmentBinding(runtime_target="baseline"),
        ),
        TreatmentDefinition(
            "treatment",
            "treatment",
            binding=TreatmentBinding(runtime_target="treatment"),
        ),
    )
    definition = EvalDefinition(
        name="target-identity",
        objective="reject accidental target aliasing",
        benchmark="benchmark",
        treatments=treatments,
    )
    evaluation = EvalPackage(root=Path("."), definition=definition)

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            return RunReceipt("campaign", treatment.name, "complete", treatment=treatment.name)

    with pytest.raises(ValueError, match="same native identity"):
        run_campaign(
            evaluation=evaluation,
            runtime=RuntimeBinding(targets={"baseline": target, "treatment": target}),
            executor=Executor(),
        )


def test_pipeline_can_require_pinned_native_runtimes() -> None:
    import pytest

    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="runtime-required",
            objective="validate runtime policy",
            benchmark="fixture",
            treatments=(TreatmentDefinition("baseline", "baseline"),),
        ),
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            return RunReceipt("runtime-required", "run", "complete", treatment=treatment.name)

    with pytest.raises(ValueError, match="runtime manifest"):
        run_campaign(
            evaluation=evaluation,
            executor=Executor(),
            runtime=RuntimeBinding(require_native_runtimes=True),
        )


def test_pipeline_keeps_non_trackinizer_targets_opaque() -> None:
    treatment = TreatmentDefinition(
        name="native",
        description="native target",
        binding=TreatmentBinding(runtime_target="native"),
    )
    target = object()
    runtime = RuntimeBinding(targets={"native": target})
    assert runtime.target_for(treatment) is target


def test_pipeline_separates_native_target_from_lifecycle_capabilities() -> None:
    events: list[str] = []

    class Capabilities:
        def prepare(self, *, evidence_dir=None):
            events.append("prepare")
            return {"prepared": True}

    native_target = object()
    capabilities = Capabilities()
    treatment = TreatmentDefinition(
        "candidate",
        "candidate",
        binding=TreatmentBinding(runtime_target="native", lifecycle=("prepare",)),
    )
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="target-capabilities",
            objective="keep native target and optional capabilities separate",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            assert context.execution.native_target is native_target
            assert context.execution.runtime_target is native_target
            assert context.execution.target_capabilities is capabilities
            return ExecutionResult(status="complete", run_id="run-separated")

    result = run_campaign(
        evaluation=evaluation,
        runtime=RuntimeBinding(
            targets={"native": native_target},
            target_capabilities={"native": capabilities},
        ),
        executor=Executor(),
    )
    assert events == ["prepare"]
    assert result.receipts[0].status == "complete"


def test_pipeline_result_collector_receives_lifecycle_artifacts(tmp_path: Path) -> None:
    class Target:
        def collect_artifacts(self, *, evidence_dir=None):
            return {"export": "export.json"}

    treatment = TreatmentDefinition(
        "candidate",
        "candidate",
        binding=TreatmentBinding(
            runtime_target="target", lifecycle=("collect_artifacts",)
        ),
    )
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="collector",
            objective="collect and score opaque native output",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            return ExecutionResult(status="complete", run_id="run-collected")

    class Collector:
        def collect(self, *, execution, campaign, evaluation, treatment, context):
            assert execution.artifacts["export"] == "export.json"
            return ExecutionResult(
                status=execution.status,
                run_id=execution.run_id,
                artifacts=execution.artifacts,
                    metrics={"score": 0.25},
            )

    result = run_campaign(
        evaluation=evaluation,
        runtime=RuntimeBinding(targets={"target": Target()}),
        executor=Executor(),
        result_collector=Collector(),
        receipt_dir=tmp_path,
    )
    assert result.receipts[0].metrics == {"score": 0.25}
    assert result.receipts[0].artifacts == {"export": "export.json"}
    assert result.report.rows == (("candidate", 0.25, 1),)


def test_pipeline_runs_only_declared_target_lifecycle_phases() -> None:
    events: list[str] = []

    class Target:
        def prepare(self, *, evidence_dir=None):
            events.append("prepare")
            return {"prepared": True}

        def collect_artifacts(self, *, evidence_dir=None):
            events.append("collect")
            return {"artifact": "native-result"}

        def restore(self, *, evidence_dir=None):
            raise AssertionError("undeclared lifecycle phases must not run")

    treatment = TreatmentDefinition(
        "candidate",
        "candidate",
        binding=TreatmentBinding(
            runtime_target="target", lifecycle=("prepare", "collect_artifacts")
        ),
    )
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="lifecycle",
            objective="test lifecycle",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            return ExecutionResult(
                status="complete",
                run_id="run-lifecycle",
                metrics={"score": 1},
            )

    result = run_campaign(
        evaluation=evaluation,
        runtime=RuntimeBinding(targets={"target": Target()}),
        executor=Executor(),
    )
    assert events == ["prepare", "collect"]
    assert result.receipts[0].run_id == "run-lifecycle"
    assert result.receipts[0].provenance["diagnostics"]["target_lifecycle"]


def test_required_lifecycle_failure_is_receipted_and_not_scored(tmp_path: Path) -> None:
    treatment = TreatmentDefinition(
        "candidate",
        "candidate",
        binding=TreatmentBinding(runtime_target="target", lifecycle=("prepare",)),
    )
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="lifecycle-failure",
            objective="test lifecycle failure",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )

    class Target:
        def prepare(self, *, evidence_dir=None):
            raise RuntimeError("native target is not ready")

    class Executor:
        def execute(self, **kwargs):
            raise AssertionError("native execution must not start")

    result = run_campaign(
        evaluation=evaluation,
        runtime=RuntimeBinding(targets={"target": Target()}),
        executor=Executor(),
        receipt_dir=tmp_path,
    )
    receipt = result.receipts[0]
    assert receipt.status == "failed"
    assert "native target is not ready" in (receipt.failure_reason or "")
    assert receipt.metrics == {}
    assert list(tmp_path.glob("candidate-*.json"))


def test_lifecycle_evidence_is_isolated_per_run(tmp_path: Path) -> None:
    evidence_dirs: list[Path] = []

    class Target:
        def prepare(self, *, evidence_dir=None):
            evidence_dirs.append(evidence_dir)
            return {"evidence_dir": str(evidence_dir)}

    treatment = TreatmentDefinition(
        "candidate",
        "candidate",
        binding=TreatmentBinding(runtime_target="target", lifecycle=("prepare",)),
    )
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="lifecycle-isolation",
            objective="keep repeated run evidence separate",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )

    class Executor:
        def execute(self, **kwargs):
            return ExecutionResult(status="complete", metrics={"score": 1})

    runtime = RuntimeBinding(targets={"target": Target()})
    run_campaign(
        evaluation=evaluation,
        runtime=runtime,
        executor=Executor(),
        receipt_dir=tmp_path,
    )
    run_campaign(
        evaluation=evaluation,
        runtime=runtime,
        executor=Executor(),
        receipt_dir=tmp_path,
    )

    assert len(evidence_dirs) == 2
    assert evidence_dirs[0] != evidence_dirs[1]
    assert all(path is not None and path.is_dir() for path in evidence_dirs)


def test_pipeline_resolves_non_trackinizer_target_into_execution_context() -> None:
    treatment = TreatmentDefinition(
        name="native",
        description="native target",
        binding=TreatmentBinding(runtime_target="native"),
    )
    target = object()
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="opaque-target",
            objective="preserve target opacity",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            assert context.execution is not None
            assert context.execution.runtime_target is target
            return RunReceipt("opaque-target", "run", "complete", treatment=treatment.name)

    run_campaign(
        evaluation=evaluation,
        runtime=RuntimeBinding(targets={"native": target}),
        executor=Executor(),
    )


def test_pipeline_records_resolved_native_revisions_on_receipt(monkeypatch) -> None:
    treatment = TreatmentDefinition("baseline", "baseline")
    evaluation = EvalPackage(
        root=Path("."),
        definition=EvalDefinition(
            name="provenance",
            objective="record native revisions",
            benchmark="fixture",
            treatments=(treatment,),
        ),
    )
    runtime_target = SimpleNamespace(revision="sagent-revision")
    monkeypatch.setattr(
        "campaigns.core.runtime.pipeline.validate_native_runtimes",
        lambda _targets: None,
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            assert context.execution is not None
            assert context.execution.native_runtimes["sagent"] is runtime_target
            return RunReceipt("provenance", "run", "complete", treatment=treatment.name)

    result = run_campaign(
        evaluation=evaluation,
        runtime=RuntimeBinding(native_runtimes={"sagent": runtime_target}),
        executor=Executor(),
    )
    assert result.receipts[0].native_revisions == {"sagent": "sagent-revision"}
    assert result.receipts[0].provenance["runtime_values"]["run_id"]
    assert result.receipts[0].provenance["native_runtime_config"]["sagent"]["revision"] == "sagent-revision"


def test_pipeline_resolves_declared_execution_budget(tmp_path: Path) -> None:
    campaign_dir = tmp_path / "campaign"
    campaign_dir.mkdir()
    (campaign_dir / "prompt.md").write_text("Prompt\n", encoding="utf-8")
    (campaign_dir / "inputs.yaml").write_text("inputs: []\n", encoding="utf-8")
    (campaign_dir / "campaign.yaml").write_text(
        """schema: rekursiv.campaign.v1
name: budget-campaign
description: Budget campaign
substrate:
  owner: priml
  factory: priml.example:exp
prompt: prompt.md
inputs:
  manifest: inputs.yaml
""",
        encoding="utf-8",
    )
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    (eval_dir / "eval.yaml").write_text(
        """schema: rekursiv.eval.v1
name: budget-eval
objective: Check budget propagation
campaign: ../campaign
controls:
  resource_budget:
    max_duration_seconds: 120
    max_cost_usd: 2
treatments:
  - schema: rekursiv.treatment.v1
    name: baseline
    description: Baseline
""",
        encoding="utf-8",
    )

    executor = _Executor()
    run_campaign(
        campaign=CampaignPackage.load(campaign_dir),
        evaluation=EvalPackage.load(eval_dir),
        executor=executor,
    )
    assert executor.contexts[0].execution_budget.max_duration_seconds == 120
    assert executor.contexts[0].execution_budget.max_cost_usd == 2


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


def test_authoritative_campaign_artifact_is_opaque_and_recorded(tmp_path: Path) -> None:
    campaign_dir = tmp_path / "campaign"
    campaign_dir.mkdir()
    (campaign_dir / "prompt.md").write_text("Use the artifact.\n", encoding="utf-8")
    (campaign_dir / "artifact.yaml").write_text(
        "schema: domain-specific.v1\nrule: preserve-evidence\n", encoding="utf-8"
    )
    (campaign_dir / "inputs.yaml").write_text("inputs: []\n", encoding="utf-8")
    (campaign_dir / "campaign.yaml").write_text(
        """schema: rekursiv.campaign.v1
name: artifact-campaign
description: Artifact campaign
substrate:
  owner: opaque
  factory: opaque.factory:make
prompt: prompt.md
authoritative_artifacts: [artifact.yaml]
inputs:
  manifest: inputs.yaml
""",
        encoding="utf-8",
    )
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()
    (eval_dir / "eval.yaml").write_text(
        """schema: rekursiv.eval.v1
name: artifact-eval
objective: Check artifact provenance
campaign: ../campaign
treatments:
  - schema: rekursiv.treatment.v1
    name: baseline
    description: baseline
""",
        encoding="utf-8",
    )

    class Executor:
        def execute(self, *, campaign, evaluation, treatment, runtime, context):
            assert "domain-specific.v1" in context.prompt
            assert "PriML" not in context.prompt
            return RunReceipt("artifact-campaign", "run", "complete", treatment=treatment.name)

    result = run_campaign(
        campaign=CampaignPackage.load(campaign_dir),
        evaluation=EvalPackage.load(eval_dir),
        executor=Executor(),
    )
    provenance = result.receipts[0].provenance
    assert provenance["authoritative_artifacts"]
    assert provenance["prompt_sha256"]
