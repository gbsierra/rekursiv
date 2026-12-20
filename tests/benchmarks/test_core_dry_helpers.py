from pathlib import Path

from benchmarks.core import load_benchmark
from benchmarks.core.acquisition import (
    CacheAsset,
    resolve_data_root,
    summarize_verifications,
    verify_cache_asset,
)


def test_resolve_data_root_uses_env_and_default(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("REKURSIV_DATA_DIR", str(tmp_path))
    assert resolve_data_root("wesearch", "retrieval") == (tmp_path / "wesearch" / "retrieval").resolve()

    monkeypatch.delenv("REKURSIV_DATA_DIR", raising=False)
    assert resolve_data_root("sagent", "pruning") == (Path.home() / ".cache" / "rekursiv" / "sagent" / "pruning").resolve()


def test_summarize_verifications_counts_statuses(tmp_path: Path) -> None:
    present = tmp_path / "ok.txt"
    present.write_text("hello", encoding="utf-8")
    summary = summarize_verifications([
        verify_cache_asset(CacheAsset(name="present", path=present)),
        verify_cache_asset(CacheAsset(name="missing", path=tmp_path / "missing.txt")),
    ])
    assert summary["available"] == 1
    assert summary["missing"] == 1
    assert summary["mismatch"] == 0
    assert summary["complete"] is False


def test_load_benchmark_supports_top_level_panel_manifest_ref(tmp_path: Path) -> None:
    panel_dir = tmp_path / "panels" / "sample"
    panel_dir.mkdir(parents=True)
    (panel_dir / "panel.yaml").write_text(
        "schema: rekursiv.benchmark_panel.v1\n"
        "name: sample\n"
        "objective: Test panel loaded via manifest reference.\n",
        encoding="utf-8",
    )
    benchmark_path = tmp_path / "benchmark.yaml"
    benchmark_path.write_text(
        "schema: rekursiv.benchmark.v1\n"
        "name: flat-example\n"
        "objective: Test top-level panel manifest references.\n"
        "panels:\n"
        "  - manifest: panels/sample/panel.yaml\n",
        encoding="utf-8",
    )

    benchmark = load_benchmark(benchmark_path)
    assert [panel.name for panel in benchmark.panels] == ["sample"]
    assert benchmark.panels[0].identity == "sample"
