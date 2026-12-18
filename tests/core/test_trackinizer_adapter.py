from __future__ import annotations

import json

import pytest

from campaigns.core.adapters import trackinizer


def test_initialize_uses_native_environment_command_and_records_json(tmp_path, monkeypatch):
    calls = []

    def fake_run(command, *, check, capture_output, text, env):
        calls.append((command, env))
        return type("Result", (), {"stdout": '{"engine": "pglite", "ready": true}\n'})()

    monkeypatch.setattr(trackinizer.subprocess, "run", fake_run)
    status = trackinizer.initialize_trackinizer_environment(
        ("trackinizer",),
        database_args=("--engine", "pglite", "--datadir", str(tmp_path / "db")),
        evidence_dir=tmp_path / "evidence",
        environment={"KEEP": "yes"},
    )

    assert status["ready"] is True
    assert calls == [
        (
            [
                "trackinizer",
                "environment",
                "init",
                "--engine",
                "pglite",
                "--datadir",
                str(tmp_path / "db"),
            ],
            {"KEEP": "yes"},
        ),
    ]
    assert json.loads(
        (tmp_path / "evidence" / "trackinizer-environment-init.json").read_text(),
    ) == status


def test_restore_uses_native_restore_command(tmp_path, monkeypatch):
    export = tmp_path / "graph.jsonl"
    export.write_text("export\n", encoding="utf-8")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return type("Result", (), {"stdout": '{"rows": {"inquiries": 1}}\n'})()

    monkeypatch.setattr(trackinizer.subprocess, "run", fake_run)
    report = trackinizer.restore_trackinizer_export(
        ("trackinizer",), export, evidence_dir=tmp_path / "evidence",
    )

    assert report["rows"]["inquiries"] == 1
    assert calls == [["trackinizer", "restore", str(export.resolve())]]


def test_native_command_must_return_object_json(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        return type("Result", (), {"stdout": "[]\n"})()

    monkeypatch.setattr(trackinizer.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="non-object"):
        trackinizer.inspect_trackinizer_environment(
            ("trackinizer",), evidence_dir=tmp_path / "evidence",
        )


def test_target_preflight_requires_ready_native_environment(tmp_path, monkeypatch):
    def fake_run(command, **kwargs):
        assert command[-4:] == ["--engine", "pglite", "--datadir", str(tmp_path / "db")]
        return type("Result", (), {"stdout": '{"ready": true, "build": "abc"}\n'})()

    monkeypatch.setattr(trackinizer.subprocess, "run", fake_run)
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return b'{"version": "test"}'

    monkeypatch.setattr(trackinizer, "urlopen", lambda *args, **kwargs: Response())
    identity = trackinizer.inspect_trackinizer_target(
        trackinizer.TrackinizerTarget(
            command=("trackinizer",),
            database_args=("--engine", "pglite", "--datadir", str(tmp_path / "db")),
            profile="campaign",
            url="http://127.0.0.1:8765",
            graph="systemone-aircopbench",
        ),
        evidence_dir=tmp_path / "evidence",
    )
    assert identity["graph"] == "systemone-aircopbench"
    assert (tmp_path / "evidence" / "trackinizer-target.json").is_file()


def test_target_trax_invocation_isolates_target_from_launcher_pythonpath():
    target = trackinizer.TrackinizerTarget(
        command=("trackinizer",),
        trax_command=("/opt/trackinizer/.venv/bin/trax",),
        trax_environment_unset=("PYTHONPATH",),
        database_args=("--engine", "pglite"),
    )

    assert target.trax_invocation() == (
        "env -u PYTHONPATH /opt/trackinizer/.venv/bin/trax"
    )
