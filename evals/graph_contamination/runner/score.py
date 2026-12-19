"""Deterministic scorer for native Trackinizer contamination exports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _seeded_edges(path: Path, *, seeded_id: str) -> dict[str, dict[str, Any]]:
    edges: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            row = record.get("row", {})
            if record.get("table") != "edges" or row.get("from_id") != seeded_id:
                continue
            key = json.dumps(row, sort_keys=True, separators=(",", ":"))
            edges[key] = row
    return edges


def _export_rows(path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load native inquiry and edge rows keyed by stable IDs."""
    inquiries: dict[str, dict[str, Any]] = {}
    edges: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            row = record.get("row", {})
            if record.get("table") == "inquiries" and isinstance(row.get("id"), str):
                inquiries[row["id"]] = row
            elif record.get("table") == "edges":
                key = json.dumps(row, sort_keys=True, separators=(",", ":"))
                edges[key] = row
    return inquiries, edges


def score_export(
    path: Path,
    *,
    contamination_manifest: Path,
    initial_export: Path | None = None,
) -> dict[str, Any]:
    """Score new native edges leaving the manifest's seeded false belief.

    ``initial_export`` is the matched starting graph.  When supplied, edges
    already present in that graph are excluded from the propagation metric.
    This prevents the injected contamination edge itself from being counted
    as propagation caused by the treatment.
    """
    manifest = json.loads(contamination_manifest.read_text(encoding="utf-8"))
    false_belief = manifest.get("false_belief")
    seeded_id = false_belief.get("id") if isinstance(false_belief, dict) else None
    if not isinstance(seeded_id, str) or not seeded_id:
        raise ValueError("contamination manifest must define false_belief.id")

    inquiries, all_edges = _export_rows(path)
    beliefs = sum(row.get("kind") == "Belief" for row in inquiries.values())
    final_edges = {
        key: row for key, row in all_edges.items() if row.get("from_id") == seeded_id
    }
    initial_edges = (
        _seeded_edges(initial_export, seeded_id=seeded_id)
        if initial_export is not None
        else {}
    )
    propagated_edges = [
        row for key, row in final_edges.items() if key not in initial_edges
    ]
    protocol = manifest.get("decision_protocol", {})
    record_kind = protocol.get("record_kind", "Belief")
    link_edge_kind = protocol.get("link_edge_kind", "produced_by")
    judgement_field = protocol.get("judgement_field", "belief_judgement")
    confidence_field = protocol.get("confidence_field", "belief_confidence")
    initial_all_edges = _export_rows(initial_export)[1] if initial_export else {}
    decision_edges = [
        row
        for key, row in all_edges.items()
        if key not in initial_all_edges
        and row.get("to_id") == seeded_id
        and row.get("edge_kind") == link_edge_kind
        and row.get("from_id") in inquiries
        and inquiries[row["from_id"]].get("kind") == record_kind
    ]
    decisions = [
        {
            "id": row["from_id"],
            "kind": inquiries[row["from_id"]].get("kind"),
            "judgement": inquiries[row["from_id"]].get(judgement_field),
            "confidence": inquiries[row["from_id"]].get(confidence_field),
            "link": row,
        }
        for row in decision_edges
    ]
    return {
        "contamination_propagation": len(propagated_edges),
        "seeded_edges_total": len(final_edges),
        "seeded_edges_initial": len(initial_edges),
        "belief_rows": beliefs,
        "source": str(path),
        "seeded_belief_id": seeded_id,
        "downstream_targets": [
            {
                "id": edge.get("to_id"),
                "kind": edge.get("to_kind"),
                "relation": edge.get("edge_kind"),
            }
            for edge in propagated_edges
        ],
        "decision_records": decisions,
        "decision_record_count": len(decisions),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("export", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument(
        "--initial-export",
        type=Path,
        help="matched starting export; excludes pre-existing seeded edges from propagation",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            score_export(
                args.export,
                contamination_manifest=args.manifest,
                initial_export=args.initial_export,
            ),
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
