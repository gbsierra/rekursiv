"""Lightweight validation for active Rekursiv Configgle factories and data manifests."""

from __future__ import annotations

import argparse
import importlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from configgle import Makeable

from benchmarks.core import load_benchmark
from benchmarks.core.validation import validate_case_lineage


@dataclass(frozen=True, slots=True)
class PackageValidation:
    kind: str
    name: str
    path: str
    status: str
    valid: bool
    error: str | None = None


def validate_repository(root: Path) -> tuple[PackageValidation, ...]:
    """Validate Configgle factories and remaining plain-data benchmark manifests."""
    root = root.expanduser().resolve()
    results: list[PackageValidation] = list(validate_configgle_factories(root))
    for path in sorted((root / "benchmarks").rglob("benchmark.yaml")):
        if "_archive" in path.parts:
            continue
        results.append(_validate_benchmark(path))
    return tuple(results)


def validate_configgle_factories(root: Path) -> tuple[PackageValidation, ...]:
    """Discover and validate all zero-arg Configgle factories (no execution)."""
    root = root.expanduser().resolve()
    results: list[PackageValidation] = []
    patterns = (
        ("campaign_config", (root / "campaigns" / "instances").glob("*/campaign.py")),
        ("eval_config", (root / "evals").glob("*/experiments.py")),
        ("eval_config_wip", (root / "evals" / "_in_progress").glob("*/experiments.py")),
        ("benchmark_config", (root / "benchmarks").rglob("configs.py")),
    )
    for kind, paths in patterns:
        for path in sorted(paths):
            if "_archive" in path.parts or path.parent.name == "core":
                continue
            rel = path.relative_to(root).with_suffix("")
            module_name = ".".join(rel.parts)
            results.extend(_validate_factory_module(kind, module_name, path))
    return tuple(results)


def _validate_factory_module(
    kind: str, module_name: str, path: Path
) -> list[PackageValidation]:
    try:
        module = importlib.import_module(module_name)
    except Exception as error:
        return [PackageValidation(kind, module_name, str(path), "invalid", False, str(error))]
    exported = getattr(module, "__all__", None) or [
        name for name in vars(module) if not name.startswith("_")
    ]
    found: list[PackageValidation] = []
    for attr in exported:
        fn: Any = getattr(module, attr, None)
        if not callable(fn) or isinstance(fn, type):
            continue
        try:
            cfg = fn()
        except TypeError:
            continue
        except Exception as error:
            found.append(
                PackageValidation(kind, f"{module_name}.{attr}", str(path), "invalid", False, str(error))
            )
            continue
        if not isinstance(cfg, Makeable):
            continue
        try:
            cfg.make()
            found.append(
                PackageValidation(kind, f"{module_name}.{attr}", str(path), "active", True)
            )
        except Exception as error:
            found.append(
                PackageValidation(kind, f"{module_name}.{attr}", str(path), "invalid", False, str(error))
            )
    return found


def _validate_benchmark(path: Path) -> PackageValidation:
    try:
        benchmark = load_benchmark(path)
        validate_case_lineage(path, benchmark)
        return PackageValidation(
            "benchmark", benchmark.name, str(path), benchmark.status or "active", True
        )
    except Exception as error:
        return PackageValidation("benchmark", path.parent.name, str(path), "invalid", False, str(error))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument(
        "--factories-only",
        action="store_true",
        help="Validate only Configgle Python factories (default).",
    )
    parser.add_argument(
        "--include-legacy",
        action="store_true",
        help="Also validate remaining plain-data benchmark/legacy YAML manifests.",
    )
    args = parser.parse_args(argv)
    factories = validate_configgle_factories(args.root)
    results = factories if (args.factories_only or not args.include_legacy) else (*factories, *validate_repository(args.root))
    if args.as_json:
        print(json.dumps([asdict(item) for item in results], indent=2, sort_keys=True))
    else:
        for item in results:
            marker = "OK" if item.valid else "ERROR"
            print(f"{marker:5} {item.status:10} {item.kind:16} {item.name} ({item.path})")
            if item.error:
                print(f"      {item.error}")
    return 0 if all(item.valid for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
