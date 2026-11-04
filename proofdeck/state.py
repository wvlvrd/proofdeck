"""Run lifecycle: create / load / save / advance, with atomic writes and a
cross-platform exclusive lock that recovers from crashed runs.

One lock API, correct on Windows. The lock is a plain ``.lock`` file created with
``os.open(..., O_CREAT | O_EXCL)`` — never ``fcntl``/``msvcrt`` branching, which
behaves differently on the two platforms for no benefit here.

A crashed run must not lock its own run out forever, so a lock is *stale* when its
pid is dead **or** its heartbeat is older than ``stale_after_minutes``. Without
that recovery the watchdog would skip the run indefinitely.
"""

from __future__ import annotations

import ctypes
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

#: Ordered lifecycle stages. ``done`` is terminal.
STAGES: tuple[str, ...] = ("mirror", "research", "verdict", "build", "grade", "done")

#: Run statuses.
STATUSES: tuple[str, ...] = ("active", "halted", "complete")

#: Default stale threshold, in minutes. Two watchdog ticks at 15m.
STALE_AFTER_MINUTES = 20

#: Default budgets live in ``proofdeck.budgets``; this is the fallback for a bare state.
#: The spine deliberately does not import the leaf module — ``proofdeck.budgets``'s own
#: test asserts ``DEFAULT_BUDGETS == state.FALLBACK_BUDGETS``.
FALLBACK_BUDGETS: dict[str, Any] = {
    "max_retries_per_module": 3,
    "max_yields": 3,
    "wall_clock_hours": 8,
}


class RunLocked(RuntimeError):
    """Raised when a live lock is held by another run."""


def now_iso() -> str:
    """UTC timestamp, second precision, ``Z`` suffix."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    """Parse an ISO timestamp produced by :func:`now_iso` (or any tz-aware ISO)."""
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# --------------------------------------------------------------------------- lock


def lock_path(bb: str | Path) -> Path:
    return Path(bb) / ".lock"


def _pid_alive(pid: int) -> bool:
    """True if ``pid`` is a live process on this machine.

    ``os.kill(pid, 0)`` is NOT a liveness probe on Windows: CPython routes any
    signal other than CTRL_C/CTRL_BREAK to ``TerminateProcess``, so asking would
    kill the process it asked about. Use the Win32 API there.
    """
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by someone else
    return True


def read_lock(bb: str | Path) -> dict | None:
    """Lock payload, or ``None`` when absent or unreadable."""
    path = lock_path(bb)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def lock_is_stale(bb: str | Path, stale_after_minutes: float = STALE_AFTER_MINUTES) -> bool:
    """True when the lock's pid is dead, or its heartbeat is too old.

    An absent lock is not "stale" — it is simply not held; callers check that first.
    """
    payload = read_lock(bb)
    if payload is None:
        return True  # unreadable/absent: nothing live is defending it
    if not _pid_alive(int(payload.get("pid", -1))):
        return True
    heartbeat = payload.get("heartbeat")
    if not heartbeat:
        return True
    try:
        age_minutes = (time.time() - parse_iso(str(heartbeat)).timestamp()) / 60.0
    except (ValueError, TypeError):
        return True
    return age_minutes > stale_after_minutes


def acquire_lock(bb: str | Path, stale_after_minutes: float = STALE_AFTER_MINUTES) -> dict:
    """Take the run lock, or raise :class:`RunLocked`.

    On a live lock this writes nothing anywhere — the failed attempt must not
    disturb the run that owns it. A stale lock is reclaimed and retried once.
    """
    bb = Path(bb)
    bb.mkdir(parents=True, exist_ok=True)
    path = lock_path(bb)
    payload = {
        "pid": os.getpid(),
        "created": now_iso(),
        "heartbeat": now_iso(),
    }
    blob = json.dumps(payload, sort_keys=True).encode("utf-8")

    for attempt in (1, 2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            if attempt == 1 and lock_is_stale(bb, stale_after_minutes):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
                continue
            holder = read_lock(bb)
            raise RunLocked(
                f"run locked by pid={holder.get('pid') if holder else '?'} "
                f"(heartbeat {holder.get('heartbeat') if holder else '?'})"
            )
        try:
            os.write(fd, blob)
        finally:
            os.close(fd)
        return payload
    raise RunLocked("could not acquire lock")  # pragma: no cover


def refresh_heartbeat(bb: str | Path) -> None:
    """Rewrite the lock payload with a fresh heartbeat, atomically.

    Called on every state save and on sandbox start/end, so a long legitimate
    step never looks stale.
    """
    payload = read_lock(bb)
    if payload is None:
        return
    payload["pid"] = os.getpid()
    payload["heartbeat"] = now_iso()
    _atomic_write(lock_path(bb), json.dumps(payload, sort_keys=True))


def release_lock(bb: str | Path) -> bool:
    """Drop the lock. Returns True when something was removed."""
    path = lock_path(bb)
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def is_lock_live(bb: str | Path, stale_after_minutes: float = STALE_AFTER_MINUTES) -> bool:
    """True when the lock exists and is neither dead-pid nor heartbeat-stale."""
    if read_lock(bb) is None:
        return False
    return not lock_is_stale(bb, stale_after_minutes)


# -------------------------------------------------------------------------- state


def _atomic_write(path: Path, text: str) -> None:
    """Write via ``<name>.tmp`` + ``os.replace`` so a killed write cannot truncate."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def new_state(
    run_id: str,
    project: str | Path,
    pack: str,
    autonomy: str = "max_gates",
    budgets: dict | None = None,
    contract_hash: str = "",
) -> dict:
    """A fresh run state. ``mirror`` stage, ``active``, no retries, no yields.

    Uses the local ``FALLBACK_BUDGETS`` on purpose: the spine must not depend on a
    leaf module. ``proofdeck.budgets`` defines the same literal, and its test asserts
    the two agree.
    """
    stamp = now_iso()
    return {
        "run_id": run_id,
        "project": str(project),
        "pack": pack,
        "stage": "mirror",
        "autonomy": autonomy,
        "budgets": dict(budgets or FALLBACK_BUDGETS),
        "yield_count": 0,
        "retry_counts": {},
        "contract_hash": contract_hash,
        "created": stamp,
        "updated": stamp,
        "status": "active",
    }


def state_path(bb: str | Path) -> Path:
    return Path(bb) / "state.json"


def save_state(bb: str | Path, state: dict) -> dict:
    """Persist state atomically and refresh the lock heartbeat.

    Every save refreshes the heartbeat: a run that keeps writing state is alive
    by definition, and this is what keeps ``stale_after_minutes`` honest.
    """
    bb = Path(bb)
    payload = dict(state)
    payload["updated"] = now_iso()
    _atomic_write(state_path(bb), json.dumps(payload, indent=2, sort_keys=True))
    refresh_heartbeat(bb)
    return payload


def load_state(bb: str | Path) -> dict:
    """Read ``state.json``. Raises ``FileNotFoundError`` when the run has none."""
    return json.loads(state_path(bb).read_text(encoding="utf-8"))


def advance(bb: str | Path, state: dict, stage: str, status: str | None = None) -> dict:
    """Move to ``stage`` (and optionally ``status``), save, and return the new state.

    Operator gates: entering ``research``/``verdict`` needs an approved Mirror, and
    entering ``build``/``grade`` also needs an approved Verdict — each bound to the
    exact text the operator read. Raises
    :class:`proofdeck.approvals.ApprovalMissing` otherwise. ``mirror`` and ``done``
    are always reachable, so a run can always be stopped.
    """
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}; expected one of {STAGES}")
    if status is not None and status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {STATUSES}")
    from .approvals import require_for_stage  # local: approvals imports this module

    require_for_stage(bb, state, stage)
    new = dict(state)
    new["stage"] = stage
    if status is not None:
        new["status"] = status
    return save_state(bb, new)


def set_budget_key(bb: str | Path, state: dict, key: str, value: Any) -> dict:
    """Patch a single budget value and persist."""
    new = dict(state)
    budgets = dict(new.get("budgets") or {})
    budgets[key] = value
    new["budgets"] = budgets
    return save_state(bb, new)