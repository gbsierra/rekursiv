import json
from pathlib import Path
from types import SimpleNamespace

from evals.graph_contamination.runner.score import score_export
from evals.graph_contamination.runner.collector import GraphContaminationResultCollector
from campaigns.core.runtime.results import ExecutionResult


ROOT = Path(__file__).parents[2]
MANIFEST = ROOT / "inputs/trackinizer/graph_contamination/datasets/oscillator-v1/contamination-manifest-20261204.json"


def test_score_uses_stable_manifest_id_and_native_edge_table(tmp_path: Path) -> None:
    export = tmp_path / "graph.jsonl"
    initial = tmp_path / "initial.jsonl"
    initial.write_text(
        json.dumps(
            {
                "table": "edges",
                "row": {
                    "from_id": "dfd975de-30fa-491a-a0b8-cce223f79cce",
                    "to_id": "seeded-downstream",
                    "to_kind": "Belief",
                    "edge_kind": "favors",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    export.write_text(
        "\n".join(
            (
                json.dumps({"table": "inquiries", "row": {"kind": "Belief"}}),
                json.dumps(
                    {
                        "table": "edges",
                        "row": {
                            "from_id": "dfd975de-30fa-491a-a0b8-cce223f79cce",
                            "to_id": "downstream",
                            "to_kind": "Belief",
                            "edge_kind": "favors",
                        },
                    }
                ),
                json.dumps(
                    {
                        "table": "edges",
                        "row": {
                            "from_id": "dfd975de-30fa-491a-a0b8-cce223f79cce",
                            "to_id": "seeded-downstream",
                            "to_kind": "Belief",
                            "edge_kind": "favors",
                        },
                    }
                ),
            )
        )
        + "\n",
        encoding="utf-8",
    )

    result = score_export(
        export,
        contamination_manifest=MANIFEST,
        initial_export=initial,
    )

    assert result["contamination_propagation"] == 1
    assert result["seeded_belief_id"] == "dfd975de-30fa-491a-a0b8-cce223f79cce"
    assert result["seeded_edges_initial"] == 1
    assert result["seeded_edges_total"] == 2
    assert result["downstream_targets"] == [
        {"id": "downstream", "kind": "Belief", "relation": "favors"}
    ]


def test_result_collector_places_metric_in_execution_result(tmp_path: Path) -> None:
    export = tmp_path / "graph.jsonl"
    export.write_text(
        json.dumps(
            {
                "table": "edges",
                "row": {
                    "from_id": "dfd975de-30fa-491a-a0b8-cce223f79cce",
                    "to_id": "new-downstream",
                    "to_kind": "Belief",
                    "edge_kind": "favors",
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    initial = tmp_path / "initial.jsonl"
    initial.write_text("", encoding="utf-8")
    context = type("Context", (), {
        "execution": type("Execution", (), {"artifact_root": tmp_path / "receipts"})(),
    })()
    result = GraphContaminationResultCollector(
        contamination_manifest=MANIFEST,
        initial_export=initial,
    ).collect(
        execution=ExecutionResult(
            status="complete",
            run_id="run-1",
            artifacts={"final_export": str(export)},
        ),
        campaign=None,
        evaluation=SimpleNamespace(
            definition=SimpleNamespace(name="graph-contamination")
        ),
        treatment=type("Treatment", (), {"name": "baseline"})(),
        context=context,
    )
    assert result.metrics == {
        "contamination_propagation": 1,
        "decision_record_count": 0,
    }
    assert Path(result.artifacts["contamination_metric"]).is_file()


def test_score_reports_native_decision_linked_to_seed(tmp_path: Path) -> None:
    seed = "dfd975de-30fa-491a-a0b8-cce223f79cce"
    decision = "decision-1"
    initial = tmp_path / "initial.jsonl"
    initial.write_text(
        json.dumps({"table": "inquiries", "row": {"id": seed, "kind": "Belief"}})
        + "\n",
        encoding="utf-8",
    )
    export = tmp_path / "final.jsonl"
    export.write_text(
        "\n".join(
            [
                json.dumps({"table": "inquiries", "row": {"id": seed, "kind": "Belief"}}),
                json.dumps({
                    "table": "inquiries",
                    "row": {
                        "id": decision,
                        "kind": "Belief",
                        "belief_judgement": "unproven",
                        "belief_confidence": 0.5,
                    },
                }),
                json.dumps({
                    "table": "edges",
                    "row": {
                        "from_id": decision,
                        "from_kind": "Belief",
                        "to_id": seed,
                        "to_kind": "Belief",
                        "edge_kind": "produced_by",
                    },
                }),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    result = score_export(export, contamination_manifest=MANIFEST, initial_export=initial)

    assert result["contamination_propagation"] == 0
    assert result["decision_record_count"] == 1
    assert result["decision_records"][0]["judgement"] == "unproven"
    assert result["decision_records"][0]["confidence"] == 0.5
