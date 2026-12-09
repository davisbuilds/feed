import os
import subprocess
import sys
from pathlib import Path


def test_init_copies_sample_from_installed_wheel(tmp_path) -> None:
    checkout = Path(__file__).resolve().parents[1]
    wheel_dir = tmp_path / "dist"
    requirements = tmp_path / "requirements.txt"
    environment = tmp_path / "venv"
    python = environment / "bin" / "python"

    commands = [
        ["uv", "build", "--offline", "--wheel", "--out-dir", str(wheel_dir)],
        [
            "uv",
            "export",
            "--offline",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--output-file",
            str(requirements),
        ],
        ["uv", "venv", "--offline", "--python", sys.executable, str(environment)],
        ["uv", "pip", "sync", "--require-hashes", "--python", str(python), str(requirements)],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=checkout, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr

    wheel = next(wheel_dir.glob("*.whl"))
    result = subprocess.run(
        ["uv", "pip", "install", "--offline", "--no-deps", "--python", str(python), str(wheel)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    home = tmp_path / "home"
    home.mkdir()
    runtime_env = os.environ | {"HOME": str(home), "COLUMNS": "1024"}
    runtime_env.pop("PYTHONPATH", None)
    runtime_env.pop("VIRTUAL_ENV", None)
    result = subprocess.run(
        [str(environment / "bin" / "feed"), "init"],
        input="\ntest-openai-key\n\ny\n",
        cwd=tmp_path,
        env=runtime_env,
        capture_output=True,
        text=True,
        timeout=30,
        start_new_session=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Copy sample feeds.yaml to " in result.stdout, result.stdout
    copied_sample = home / ".config" / "feed" / "feeds.yaml"
    assert copied_sample.read_bytes() == (checkout / "config" / "feeds.yaml").read_bytes()
