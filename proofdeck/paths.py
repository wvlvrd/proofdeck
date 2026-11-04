"""Blackboard path resolution — one function defines the layout for any project."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterable

#: Subdirectories every blackboard gets.
SUBDIRS: tuple[str, ...] = ("fixtures", "specs", "runs", "logs", "receipts")


def state_dirname() -> str:
    """Name of the state dir under the project and home (``PROOFDECK_STATE_DIR``).

    Defaults to ``.proofdeck``; set ``PROOFDECK_STATE_DIR`` to use another name
    without touching code.
    """
    return os.environ.get("PROOFDECK_STATE_DIR") or ".proofdeck"


def registry_path() -> Path:
    """Global append-only pointer file: discovery only, never payload.

    Overridable with ``PROOFDECK_REGISTRY`` so tests never touch the real one.
    """
    override = os.environ.get("PROOFDECK_REGISTRY")
    if override:
        return Path(override)
    return Path.home() / state_dirname() / "run_registry.jsonl"


def blackboard(project: str | Path, run_id: str) -> Path:
    """Return ``<project>/<state dir>/runs/<run_id>`` (not created)."""
    return Path(project) / state_dirname() / "runs" / run_id


def ensure(bb: str | Path) -> Path:
    """Create the blackboard and its subdirectories; return the blackboard path."""
    bb = Path(bb)
    for sub in SUBDIRS:
        (bb / sub).mkdir(parents=True, exist_ok=True)
    return bb


def register_run(
    run_id: str,
    project: str | Path,
    pack: str,
    created: str | None = None,
) -> None:
    """Append exactly one JSONL line to the registry.

    Append-only by design: a JSON array needs read-modify-write, and two
    concurrent runs would corrupt it. One ``os.write`` of one complete line.
    """
    from .state import now_iso

    record = {
        "run_id": run_id,
        "project": str(project),
        "pack": pack,
        "created": created or now_iso(),
    }
    path = registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o644)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)


def read_registry() -> list[dict]:
    """Every registry record, oldest first. Tolerates duplicate run ids."""
    path = registry_path()
    if not path.exists():
        return []
    out: list[dict] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            out.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return out


def iter_blackboards(project: str | Path) -> Iterable[Path]:
    """Existing run directories under a project, newest name first."""
    root = Path(project) / state_dirname() / "runs"
    if not root.is_dir():
        return []
    return sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True)