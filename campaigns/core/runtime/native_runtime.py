"""Preflight for pinned native runtime selections.

The native repositories own their behavior. Rekursiv only verifies that the
declared checkout, entrypoint, and required import capabilities are present
before a campaign can launch.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from campaigns.core.definitions.native import NativeRuntimeTarget


def validate_native_runtime(target: NativeRuntimeTarget) -> None:
    """Fail early when a manifest selects the wrong or incomplete checkout."""
    if not target.repository.is_dir():
        raise FileNotFoundError(f"native runtime repository does not exist: {target.repository}")
    try:
        head = subprocess.check_output(
            ["git", "-C", str(target.repository), "rev-parse", "HEAD"], text=True
        ).strip()
        dirty = subprocess.check_output(
            ["git", "-C", str(target.repository), "status", "--porcelain"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"could not inspect {target.owner} runtime: {error}") from error
    if head != target.revision:
        raise RuntimeError(f"{target.owner} revision mismatch: {head} != {target.revision}")
    if dirty and not target.allow_dirty:
        raise RuntimeError(f"{target.owner} runtime repository has unapproved changes")
    if target.executable is not None and not target.executable.is_file():
        raise FileNotFoundError(f"{target.owner} executable does not exist: {target.executable}")
    if target.python is not None and not target.python.is_file():
        raise FileNotFoundError(f"{target.owner} python does not exist: {target.python}")
    if not target.imports:
        return
    if target.python is None:
        raise ValueError(f"{target.owner} imports require a python entrypoint")
    code = "import " + ", ".join(target.imports)
    environment = dict(os.environ)
    source = os.pathsep.join(str(path) for path in target.source_paths)
    if source:
        environment["PYTHONPATH"] = os.pathsep.join(
            filter(None, (source, environment.get("PYTHONPATH", "")))
        )
    try:
        subprocess.run(
            [str(target.python), "-c", code],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        detail = error.stderr.strip() if isinstance(error, subprocess.CalledProcessError) else str(error)
        raise RuntimeError(f"{target.owner} runtime capability check failed: {detail}") from error


def validate_native_runtimes(targets: dict[str, NativeRuntimeTarget]) -> None:
    for name, target in targets.items():
        try:
            validate_native_runtime(target)
        except Exception as error:
            raise RuntimeError(f"native runtime {name!r} is invalid: {error}") from error


__all__ = ["validate_native_runtime", "validate_native_runtimes"]
