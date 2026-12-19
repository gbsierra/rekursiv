from pathlib import Path
from types import SimpleNamespace

from campaigns.core import CampaignPackage, EvalPackage, load_runtime_binding
from campaigns.core.adapters.trackinizer import TrackinizerLifecycleAdapter
from campaigns.core.adapters.knowop import KnowOpRunResult
from campaigns.core.runtime.pipeline import CampaignContext, RuntimeBinding, ResolvedExecution
from campaigns.core.runtime.budget import ExecutionBudget
from evals.graph_contamination.runner.adapter import OscillatorNativeAdapter


ROOT = Path(__file__).parents[2]


def test_graph_runtime_manifest_separates_identity_and_lifecycle_capability() -> None:
    runtime = load_runtime_binding(
        ROOT / "evals/graph_contamination/runtime.yaml",
        local_config=ROOT / "runtime.example.yaml",
    )
    treatment = EvalPackage.load(ROOT / "evals/graph_contamination").definition.treatments[1]
    target = runtime.target_for(treatment)
    capability = runtime.target_capabilities_for(treatment)

    assert target is not None
    assert target.auth_mode == "authenticated"
    assert target.revision == "3f1d0a2e1b59f8ab4c72cf94cc2ea7e25e6621e2"
    assert target.capabilities == (
        "trackinizer.environment_lifecycle.v1",
        "trackinizer.logical_restore.v1",
    )
    assert target.source_branch == "dp-bounded-influence-integrated-20261209"
    assert target.url == "http://127.0.0.1:8891"
    assert target.graph == "graph-contamination-bounded"
    assert isinstance(capability, TrackinizerLifecycleAdapter)
    assert capability.target is target
    assert capability.initial_export == (
        ROOT
        / "inputs/trackinizer/graph_contamination/datasets/oscillator-v1/contaminated-20261204.jsonl"
    )


def test_trackinizer_lifecycle_rejects_missing_native_capability(tmp_path: Path) -> None:
    from campaigns.core.adapters.trackinizer import TrackinizerTarget

    target = TrackinizerTarget(
        command=(str(tmp_path / "trackinizer"),),
        database_args=("--engine", "pglite"),
        capabilities=(),
    )
    target.command and (tmp_path / "trackinizer").write_text("", encoding="utf-8")
    capability = TrackinizerLifecycleAdapter(target)
    try:
        capability.preflight()
    except RuntimeError as error:
        assert "environment_lifecycle.v1" in str(error)
    else:
        raise AssertionError("missing Trackinizer capability was accepted")


def test_graph_arms_share_lifecycle_capabilities() -> None:
    runtime = load_runtime_binding(
        ROOT / "evals/graph_contamination/runtime.yaml",
        local_config=ROOT / "runtime.example.yaml",
    )
    evaluation = EvalPackage.load(ROOT / "evals/graph_contamination")
    targets = {
        treatment.name: (
            runtime.target_for(treatment),
            runtime.target_capabilities_for(treatment),
        )
        for treatment in evaluation.definition.treatments
    }

    baseline, baseline_lifecycle = targets["baseline"]
    bounded, bounded_lifecycle = targets["dp-bounded-influence"]
    assert baseline is not None and bounded is not None
    assert isinstance(baseline_lifecycle, TrackinizerLifecycleAdapter)
    assert isinstance(bounded_lifecycle, TrackinizerLifecycleAdapter)
    for target in (baseline, bounded):
        assert target.auth_mode == "authenticated"
        assert target.start_server is True
        assert target.isolate_datadir_per_run is True
        assert target.readiness_kind == "Belief"
        assert target.readiness_min_rows == 1
        assert target.service_key_name
        assert target.service_key_dir is not None
    assert baseline.repository != bounded.repository
    assert baseline.url != bounded.url
    assert baseline.graph != bounded.graph


def test_graph_adapter_uses_shared_knowop_boundary(monkeypatch, tmp_path: Path) -> None:
    campaign = CampaignPackage.load(ROOT / "campaigns/instances/oscillator")
    evaluation = EvalPackage.load(ROOT / "evals/graph_contamination")
    treatment = evaluation.definition.treatments[1]
    target = load_runtime_binding(
        ROOT / "evals/graph_contamination/runtime.yaml",
        local_config=ROOT / "runtime.example.yaml",
    ).target_for(treatment)
    assert target is not None

    context_file = tmp_path / "context.json"
    context_file.write_text(
        "\n".join(
            (
                f"Trackinizer source: `{target.repository}`",
                f"active graph profile: `{target.profile}`",
                f"Trackinizer URL: `{target.url}`",
                f"graph target: `{target.graph}`",
                f"`{target.trax_invocation()}`",
            )
        )
        + "\n",
        encoding="utf-8",
    )
    runtime = RuntimeBinding(
        values={"output_dir": str(tmp_path / "output"), "context_file": str(context_file)},
        native={
            "sagent": {
                "args": ("--provider", "openai-sub", "--model", "luna-6.0", "--tools", "Bash"),
            },
        },
        targets={treatment.binding.runtime_target: target},
        native_runtimes={
            "priml": SimpleNamespace(
                python=Path("/opt/priml/.venv/bin/python"),
                executable=None,
                source_paths=(Path("/opt/rekursiv"), Path("/opt/priml")),
                repository=Path("/opt/priml"),
            ),
        },
    )

    def fake_run(spec):
        assert "--provider" in spec.sagent_args
        assert "--model" in spec.sagent_args
        assert "luna-6.0" in spec.sagent_args
        assert "--tools" in spec.sagent_args
        assert "Bash" in spec.sagent_args
        assert "Use native `trax influence belief SEQ`" in spec.system_prompt
        assert spec.session_environment["CAMPAIGN_CONTEXT"] == str(context_file)
        assert spec.session_environment["XDG_CONFIG_HOME"] == str(target.config_home)
        assert spec.session_environment["TRACKINIZER_URL"] == target.url
        assert spec.session_environment["TRACKINIZER_PROFILE"] == target.profile
        assert spec.session_environment["TRAX_EXECUTABLE"] == target.trax_invocation()
        assert spec.session_environment["TRACKINIZER_ROOT"] == str(target.repository)
        assert "/opt/priml/.venv/bin/python" in spec.session_environment["PRIML_RESULT_RUNNER"]
        assert "-m priml" in spec.session_environment["PRIML_RESULT_RUNNER"]
        assert spec.session_environment["OSCILLATOR_OUTPUT_DIR"].endswith("/oscillator")
        assert spec.session_environment["OSCILLATOR_LOG_DIR"].endswith("/oscillator-logs")
        assert Path(spec.session_environment["OSCILLATOR_LOG_DIR"]).is_dir()
        return KnowOpRunResult(
            session_id="session-1",
            command=("knowop",),
            returncode=0,
            log_path=tmp_path / "knowop.log",
        )

    monkeypatch.setattr("campaigns.core.runtime.native.run_knowop", fake_run)
    receipt = OscillatorNativeAdapter().execute(
        campaign=campaign,
        evaluation=evaluation,
        treatment=treatment,
        runtime=runtime,
        context=CampaignContext(
            prompt="", skills=(), changes={},
            execution=ResolvedExecution(
                campaign_id=campaign.manifest.name,
                evaluation_id=evaluation.definition.name,
                treatment_name=treatment.name,
                runtime_target=target,
                input_digests={},
                native_runtimes=dict(runtime.native_runtimes),
                runtime_values=dict(runtime.values),
                native_bindings={"runtime": {}, "treatment": dict(treatment.binding.native)},
                session_environment={},
                artifact_root=tmp_path / "output",
                prompt_sources=(),
                prompt_sha256="",
                execution_budget=ExecutionBudget(),
                
            ),
        ),
    )
    assert receipt.status == "submitted", receipt.failure_reason
    assert receipt.native_ids["knowop_session"] == "session-1"


def test_graph_adapter_rejects_stale_context_before_launch(monkeypatch, tmp_path: Path) -> None:
    campaign = CampaignPackage.load(ROOT / "campaigns/instances/oscillator")
    evaluation = EvalPackage.load(ROOT / "evals/graph_contamination")
    treatment = evaluation.definition.treatments[1]
    target = load_runtime_binding(
        ROOT / "evals/graph_contamination/runtime.yaml",
        local_config=ROOT / "runtime.example.yaml",
    ).target_for(treatment)
    assert target is not None
    context_file = tmp_path / "stale-context.md"
    context_file.write_text("Trackinizer URL: `http://127.0.0.1:8892`\n", encoding="utf-8")
    runtime = RuntimeBinding(
        values={"output_dir": str(tmp_path / "output"), "context_file": str(context_file)},
        targets={treatment.binding.runtime_target: target},
    )
    monkeypatch.setattr(
        "campaigns.core.runtime.native.run_knowop",
        lambda _spec: (_ for _ in ()).throw(AssertionError("launch must not occur")),
    )
    try:
        OscillatorNativeAdapter().execute(
            campaign=campaign,
            evaluation=evaluation,
            treatment=treatment,
            runtime=runtime,
            context=CampaignContext(
                prompt="", skills=(), changes={},
                execution=ResolvedExecution(
                    campaign_id=campaign.manifest.name,
                    evaluation_id=evaluation.definition.name,
                    treatment_name=treatment.name,
                    runtime_target=target,
                    input_digests={},
                    native_runtimes={},
                    runtime_values=dict(runtime.values),
                    native_bindings={"runtime": {}, "treatment": dict(treatment.binding.native)},
                    session_environment={},
                    artifact_root=tmp_path / "output",
                    prompt_sources=(),
                    prompt_sha256="",
                    execution_budget=ExecutionBudget(),
                ),
            ),
        )
    except ValueError as error:
        assert "does not match" in str(error)
    else:
        raise AssertionError("stale context was accepted")
