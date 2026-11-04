"""Timeboxed command runner for micro-spikes and literal-form checks.

``run_command`` executes an ``argv`` list directly — never a shell string, never
``shell=True`` — under a wall-clock timeout, and always returns a result dict.
It never raises on a non-zero exit code or a timeout; those become fields of the
returned dict (``exit_code = -1`` when killed by the timeout).

A run must be reproducible and inspectable, so when ``artifact_dir`` is given the
same dict is persisted to ``<artifact_dir>/<index>.json`` with the atomic-write
discipline used elsewhere in the harness.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

#: A polluter never forwarded to child processes on the default env path.
_POLLUTE = "POLLUTE"


def _atomic_write(path: Path, text: str) -> None:
    """Write via ``<name>.tmp`` + ``os.replace`` so a killed write cannot truncate."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def run_command(
    argv: list[str],
    cwd: str | Path,
    timeout_s: float = 60.0,
    artifact_dir: str | Path | None = None,
    index: int = 1,
    env: dict | None = None,
) -> dict:
    """Run ``argv`` in ``cwd`` under ``timeout_s`` and return its result dict.

    The child gets a private copy of ``os.environ`` unless ``env`` is supplied
    (``POLLUTE`` is never forwarded on the default path). ``argv`` is passed
    straight to ``subprocess.run`` — never joined into a shell string.

    Returns ``{"cmd", "cwd", "exit_code", "timed_out", "stdout", "stderr",
    "duration_s"}``. ``exit_code`` is ``-1`` when the process was killed by the
    timeout; a non-zero *real* exit code is returned in the dict, never raised.
    """
    cmd = list(argv)
    run_env = dict(env) if env is not None else dict(os.environ)
    if env is None:
        run_env.pop(_POLLUTE, None)

    start = time.time()
    timed_out = False
    exit_code = 0
    stdout = ""
    stderr = ""
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            timeout=timeout_s,
            capture_output=True,
            text=True,
            env=run_env,
        )
        exit_code = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = -1
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""

    result = {
        "cmd": cmd,
        "cwd": str(cwd),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "stdout": stdout,
        "stderr": stderr,
        "duration_s": time.time() - start,
    }

    if artifact_dir is not None:
        _atomic_write(
            Path(artifact_dir) / f"{index}.json",
            json.dumps(result, indent=2, sort_keys=True),
        )

    return result
