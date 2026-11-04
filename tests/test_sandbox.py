"""Tests for proofdeck.sandbox.run_command — the timeboxed micro-spike runner."""

import json
import sys
import time
import os
from pathlib import Path

from proofdeck.sandbox import run_command


def test_captures_exit_and_output(tmp_path):
    result = run_command(
        [sys.executable, "-c", "print('ok')"],
        cwd=tmp_path,
    )
    assert result["exit_code"] == 0
    assert "ok" in result["stdout"]
    assert result["timed_out"] is False
    assert isinstance(result["duration_s"], float)
    assert result["cwd"] == str(tmp_path)
    assert result["cmd"] == [sys.executable, "-c", "print('ok')"]


def test_kills_on_timeout(tmp_path):
    code = "import time; time.sleep(60)"
    start = time.time()
    result = run_command(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        timeout_s=1,
    )
    elapsed = time.time() - start
    assert result["timed_out"] is True
    assert isinstance(result["exit_code"], int)
    assert result["exit_code"] != 0
    assert elapsed < 10


def test_writes_run_artifact(tmp_path):
    artifact_dir = tmp_path / "artifacts"
    result = run_command(
        [sys.executable, "-c", "print('logged')"],
        cwd=tmp_path,
        artifact_dir=artifact_dir,
        index=1,
    )
    path = artifact_dir / "1.json"
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {
        "cmd", "cwd", "exit_code", "timed_out", "stdout", "stderr", "duration_s",
    }
    assert data["cmd"] == result["cmd"]
    assert data["cwd"] == result["cwd"]
    assert data["exit_code"] == result["exit_code"]
    assert data["timed_out"] == result["timed_out"]
    assert data["stdout"] == result["stdout"]
    assert data["stderr"] == result["stderr"]
    assert isinstance(data["duration_s"], float)


def test_nonzero_exit_returns_data_not_raise(tmp_path):
    result = run_command(
        [sys.executable, "-c", "import sys; sys.exit(3)"],
        cwd=tmp_path,
    )
    assert result["exit_code"] == 3
    assert result["timed_out"] is False


def test_stderr_captured(tmp_path):
    result = run_command(
        [sys.executable, "-c", "import sys; print('boom', file=sys.stderr)"],
        cwd=tmp_path,
    )
    assert "boom" in result["stderr"]
    assert result["exit_code"] == 0


def test_no_shell_interpretation(tmp_path):
    argv = [sys.executable, "-c", "print('marker')", ">", "redirect_me.txt"]
    result = run_command(argv, cwd=tmp_path)
    assert result["exit_code"] == 0
    assert "marker" in result["stdout"]
    assert not (tmp_path / "redirect_me.txt").exists()
    assert result["cmd"] == argv