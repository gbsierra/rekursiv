"""Lightweight validation for active Rekursiv packages."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from benchmarks.core import load_benchmark
from benchmarks.core.validation import validate_case_lineage
from campaigns.core.definitions.campaign_loaders import load_eval
from campaigns.core.definitions.manifest import load_campaign_manifest


@dataclass(frozen=True, slots=True)
class PackageValidation:
    kind: str
    name: str
    path: str
    status: str
    valid: bool
    error: str | None = None


def validate_repository(root: Path) -> tuple[PackageValidation, ...]:
    """Validate package manifests without launching native workloads."""
    root = root.expanduser().resolve()
    results: list[PackageValidation] = []
    for path in sorted((root / "campaigns" / "instances").glob("*/campaign.yaml")):
        results.append(_validate_campaign(path))
    for path in sorted((root / "benchmarks").rglob("benchmark.yaml")):
        if "_archive" in path.parts:
            continue
        results.append(_validate_benchmark(path))
    for path in sorted((root / "evals").glob("*/eval.yaml")):
        results.append(_validate_eval(path))
    return tuple(results)


def _validate_campaign(path: Path) -> PackageValidation:
    try:
        manifest = load_campaign_manifest(path)
        return PackageValidation("campaign", manifest.name, str(path), "active", True)
    except Exception as error:
        return PackageValidation("campaign", path.parent.name, str(path), "invalid", False, str(error))


def _validate_benchmark(path: Path) -> PackageValidation:
    try:
        benchmark = load_benchmark(path)
        validate_case_lineage(path, benchmark)
        return PackageValidation(
            "benchmark", benchmark.name, str(path), benchmark.status or "active", True
        )
    except Exception as error:
        return PackageValidation("benchmark", path.parent.name, str(path), "invalid", False, str(error))


def _validate_eval(path: Path) -> PackageValidation:
    try:
        evaluation = load_eval(path)
        name = evaluation.name
        status = "preflight" if "preflight" in name.lower() else (evaluation.status or "active")
        return PackageValidation("eval", name, str(path), status, True)
    except Exception as error:
        return PackageValidation("eval", path.parent.name, str(path), "invalid", False, str(error))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    results = validate_repository(args.root)
    if args.as_json:
        print(json.dumps([asdict(item) for item in results], indent=2, sort_keys=True))
    else:
        for item in results:
            marker = "OK" if item.valid else "ERROR"
            print(f"{marker:5} {item.status:10} {item.kind:10} {item.name} ({item.path})")
            if item.error:
                print(f"      {item.error}")
    return 0 if all(item.valid for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
