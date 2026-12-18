from pathlib import Path

from campaigns.core.adapters import knowop


def test_knowop_passes_sagent_args_to_native_cli(tmp_path: Path, monkeypatch) -> None:
    seen = {}

    class Completed:
        returncode = 0
        stdout = "123e4567-e89b-12d3-a456-426614174000\n"
        stderr = ""

    def fake_run(command, **kwargs):
        seen["command"] = command
        seen["kwargs"] = kwargs
        return Completed()

    monkeypatch.setattr(knowop.subprocess, "run", fake_run)
    result = knowop.run_knowop(
        knowop.KnowOpRunSpec(
            knowop=Path("/usr/bin/knowop"),
            profile="alpha.knowop.ai",
            host="research-box",
            cwd=tmp_path,
            remote_cwd="/workspace/campaign",
            sagent_args=("--model", "openai/sol", "--max-budget-usd", "1"),
            system_prompt="Use the verified campaign instructions.",
            time_limit="480",
            log_path=tmp_path / "knowop.log",
        )
    )

    assert seen["command"] == [
        "/usr/bin/knowop",
        "--profile",
        "alpha.knowop.ai",
        "run",
        "--headless",
        "--time",
        "480",
        "--on",
        "research-box",
        "--cwd",
        "/workspace/campaign",
        "--",
        "--append-system-prompt",
        "Use the verified campaign instructions.",
        "--model",
        "openai/sol",
        "--max-budget-usd",
        "1",
    ]
    assert result.session_id == "123e4567-e89b-12d3-a456-426614174000"
    assert result.log_path.read_text(encoding="utf-8").startswith(result.session_id)
