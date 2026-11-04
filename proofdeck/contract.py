"""Contract freeze and verification.

The plan's repo layout named this module but gave it no task, so it was the one hole
left in the frozen interface: ``state.new_state`` carried a ``contract_hash`` that
nothing filled. It is small enough to own inline.

The rule it exists to enforce: once a run's contract is frozen, any later edit is a
visible event, never a silent one.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .state import load_state, save_state


class ContractChanged(RuntimeError):
    """The frozen contract no longer matches what the run recorded."""

    def __init__(self, recorded: str, actual: str):
        super().__init__(
            f"contract changed after freeze: recorded {recorded or '(none)'}, "
            f"actual {actual}"
        )
        self.recorded = recorded
        self.actual = actual


def hash_contract(bb: str | Path) -> str:
    """sha256 of ``bb/contract.md`` bytes, or ``""`` when there is no contract yet."""
    path = Path(bb) / "contract.md"
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(bb: str | Path, state: dict | None = None) -> dict:
    """Record the contract hash in the run state and return the updated state."""
    current = dict(state) if state is not None else load_state(bb)
    current["contract_hash"] = hash_contract(bb)
    return save_state(bb, current)


def verify(bb: str | Path, state: dict | None = None) -> tuple[bool, str, str]:
    """``(ok, recorded, actual)`` — ok is False when the contract moved after freeze."""
    current = dict(state) if state is not None else load_state(bb)
    recorded = current.get("contract_hash", "")
    actual = hash_contract(bb)
    return (recorded == actual and recorded != "", recorded, actual)


def require_match(bb: str | Path, state: dict | None = None) -> None:
    """Raise :class:`ContractChanged` when the contract moved after freeze."""
    ok, recorded, actual = verify(bb, state)
    if not ok:
        raise ContractChanged(recorded, actual)