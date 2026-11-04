"""Claim ledger — the buildable-only gate.

A claim is a single dependency of the build. Statuses are ``RUN`` | ``SOURCED``
| ``ASSUMED`` | ``DEAD``. ``RUN`` and ``DEAD`` require ``evidence`` (a path or
URL); ``SOURCED``/``ASSUMED`` never do. Nothing is ever silently deleted: a
claim is only downgraded to ``DEAD`` (with evidence) so a receipt can still
name it.

``buildable`` is the gate the orchestrator consults before building: only
``RUN`` claims are buildable. ``require_proven`` is the hard check — it raises
:class:`UnprovenClaim` naming *every* offending id, so the caller can show each
culprit rather than just the first.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from .state import now_iso

#: Claim statuses. ``RUN`` and ``DEAD`` require ``evidence``.
STATUSES: tuple[str, ...] = ("RUN", "SOURCED", "ASSUMED", "DEAD")

#: Statuses that require ``evidence`` on add and on downgrade.
EVIDENCE_REQUIRED: frozenset[str] = frozenset({"RUN", "DEAD"})

#: File name of the ledger inside a blackboard.
LEDGER_FILE = "claim_ledger.yaml"


class UnprovenClaim(RuntimeError):
    """Raised when a named claim is not buildable (its status is not ``RUN``).

    ``.offenders`` holds every offending claim id; the message names them all.
    """

    def __init__(self, offenders: list[str]) -> None:
        self.offenders = list(offenders)
        super().__init__(
            "unproven claim(s) block the build: " + ", ".join(self.offenders)
        )


def new_ledger() -> dict:
    """A fresh, empty ledger: ``{"claims": []}``."""
    return {"claims": []}


def _claim(ledger: dict, cid: str) -> dict:
    for claim in ledger.get("claims", []):
        if claim.get("id") == cid:
            return claim
    raise KeyError(f"no claim with id {cid!r} in ledger")


def _check_evidence(status: str, evidence: str | None) -> None:
    if status in EVIDENCE_REQUIRED and not evidence:
        raise ValueError(
            f"claim status {status!r} requires evidence, got {evidence!r}"
        )


def add_claim(
    ledger: dict,
    cid: str,
    text: str,
    status: str,
    evidence: str | None = None,
    created: str | None = None,
) -> dict:
    """Append a claim (mutating ``ledger``) and return the ledger.

    Raises ``ValueError`` when ``status`` is ``RUN``/``DEAD`` and ``evidence``
    is missing or empty. ``SOURCED``/``ASSUMED`` never require evidence.
    """
    if status not in STATUSES:
        raise ValueError(
            f"unknown claim status {status!r}; expected one of {STATUSES}"
        )
    _check_evidence(status, evidence)
    ledger.setdefault("claims", []).append(
        {
            "id": cid,
            "text": text,
            "status": status,
            "created": created or now_iso(),
            **({"evidence": evidence} if evidence is not None else {}),
        }
    )
    return ledger


def set_status(
    ledger: dict,
    cid: str,
    status: str,
    evidence: str | None = None,
) -> dict:
    """Downgrade a claim's status (mutating ``ledger``) and return the ledger.

    A claim is never deleted — only its status changes. Setting ``RUN``/``DEAD``
    without evidence raises ``ValueError``. Unknown statuses raise ``ValueError``.
    """
    if status not in STATUSES:
        raise ValueError(
            f"unknown claim status {status!r}; expected one of {STATUSES}"
        )
    _check_evidence(status, evidence)
    claim = _claim(ledger, cid)
    claim["status"] = status
    if evidence is not None:
        claim["evidence"] = evidence
    return ledger


def get_claim(ledger: dict, cid: str) -> dict:
    """Return the claim dict for ``cid``. Raises ``KeyError`` when absent."""
    return _claim(ledger, cid)


def buildable(ledger: dict) -> list[dict]:
    """Only ``RUN`` claims — the buildable set, in ledger order."""
    return [c for c in ledger.get("claims", []) if c.get("status") == "RUN"]


def require_proven(ledger: dict, ids: list[str]) -> None:
    """Raise :class:`UnprovenClaim` if any named id is not ``RUN``.

    The exception's message and ``.offenders`` contain *every* offending id.
    """
    offenders = [cid for cid in ids if get_claim(ledger, cid).get("status") != "RUN"]
    if offenders:
        raise UnprovenClaim(offenders)


# ---------------------------------------------------------------- persistence


def _atomic_write(path: Path, text: str) -> None:
    """Write via ``<name>.tmp`` + ``os.replace`` so a killed write cannot truncate.

    Same discipline as ``proofdeck.state._atomic_write``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def ledger_path(bb: str | Path) -> Path:
    return Path(bb) / LEDGER_FILE


def save_ledger(bb: str | Path, ledger: dict) -> None:
    """Persist the ledger atomically to ``bb/claim_ledger.yaml``."""
    _atomic_write(ledger_path(bb), yaml.safe_dump(ledger, sort_keys=False))


def load_ledger(bb: str | Path) -> dict:
    """Read ``bb/claim_ledger.yaml``, or ``{"claims": []}`` when absent."""
    path = ledger_path(bb)
    if not path.exists():
        return new_ledger()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a YAML mapping")
    data.setdefault("claims", [])
    return data