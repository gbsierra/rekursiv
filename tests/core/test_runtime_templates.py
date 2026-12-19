from pathlib import Path

import pytest

from campaigns.core.adapters.runtime_manifest import load_runtime_binding


def test_runtime_manifest_expands_rekursiv_root_and_local_config(tmp_path: Path) -> None:
    local_config = tmp_path / "runtime.local.yaml"
    local_config.write_text(
        f"SCRATCH_DIR: {tmp_path / 'scratch'}\nCUSTOM_HOST: test-host\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "runtime.yaml"
    manifest.write_text(
        """schema: rekursiv.runtime.v1
input_paths:
  repo_input: ${REKURSIV_ROOT}/inputs/example.json
  scratch_output: ${SCRATCH_DIR}/run
knowop:
  host: ${CUSTOM_HOST}
trackinizer_targets:
  baseline:
    command: [trackinizer]
    database_args: [--engine, pglite]
""",
        encoding="utf-8",
    )
    binding = load_runtime_binding(manifest, local_config=local_config)
    repo_root = Path(__file__).resolve().parents[2]
    assert binding.values["repo_input"] == str(repo_root / "inputs/example.json")
    assert binding.values["scratch_output"] == str(tmp_path / "scratch/run")
    assert binding.values["knowop_host"] == "test-host"


def test_runtime_manifest_fails_fast_on_unresolved_placeholder(tmp_path: Path) -> None:
    local_config = tmp_path / "runtime.local.yaml"
    local_config.write_text("{}\n", encoding="utf-8")
    manifest = tmp_path / "runtime.yaml"
    manifest.write_text(
        """schema: rekursiv.runtime.v1
input_paths:
  missing_path: ${MISSING_REPO_PATH}/data
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="MISSING_REPO_PATH"):
        load_runtime_binding(manifest, local_config=local_config)
