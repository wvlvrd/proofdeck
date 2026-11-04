"""Failure receipts for the pilot seat: one named culprit, then one number.

The receipt is read by a non-technical operator, so it names a single unproven
claim (never \"something went wrong\") and ends with a rendered menu where a
lone number is the only expected reply. It follows ``templates/receipt.md``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import menus


class NoCulprit(RuntimeError):
    """Raised when no unproven claim is reachable from this artifact."""


#: Human note for each non-RUN status, mirroring templates/receipt.md.
_STATUS_NOTE: dict[str, str] = {
    "SOURCED": "executed nowhere, or read from a source that was never re-run",
    "ASSUMED": "assumed without ever being executed",
    "DEAD": "previously true, but no longer",
}


def _load_chain(bb: Path, failing_artifact: str | Path) -> list[str] | None:
    """The dependency chain at ``bb/logs/<artifact stem>.chain.json``, or None."""
    path = Path(bb) / "logs" / f"{Path(failing_artifact).stem}.chain.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, list):
        return None
    return [str(x) for x in data]


def _unproven(claims: list[dict]) -> list[dict]:
    return [c for c in claims if c.get("status") != "RUN"]


def _status_note(status: str) -> str:
    return _STATUS_NOTE.get(status, "was never proven")


def build_receipt(
    bb: str | Path,
    failing_artifact: str | Path,
    ledger: dict,
    menu: dict | None = None,
) -> str:
    """Build a markdown receipt naming the culprit claim and offering a menu.

    The culprit is the last claim in ``ledger[\"claims\"]`` whose status is not
    ``RUN`` and which is named in the chain at ``bb/logs/<stem>.chain.json``.
    When that file is absent or names no unproven claim, fall back to the
    ledger's last non-``RUN`` claim; raise ``NoCulprit`` only when the ledger
    has no non-``RUN`` claim at all.
    """
    bb = Path(bb)
    artifact = str(failing_artifact)
    claims = list(ledger.get("claims") or [])

    chain_ids = _load_chain(bb, failing_artifact) or []
    chain_set = set(chain_ids)

    culprit: dict[str, Any] | None = None
    for claim in claims:
        if claim.get("status") != "RUN" and claim.get("id") in chain_set:
            culprit = claim
    if culprit is None:
        unproven = _unproven(claims)
        if not unproven:
            raise NoCulprit("no unproven claim exists to name")
        culprit = unproven[-1]

    cid = str(culprit.get("id", "?"))
    text = str(culprit.get("text", ""))
    status = str(culprit.get("status", "RUN"))
    evidence = str(culprit.get("evidence", ""))

    if menu is None:
        menu_dict = menus.make_menu(menus.DEFAULT_MENU)
    elif isinstance(menu, dict):
        menu_dict = menu
    else:
        menu_dict = menus.make_menu(menu)

    if chain_ids:
        chain_str = " → ".join(chain_ids) + " → " + artifact
    else:
        chain_str = f"{cid} → " + artifact

    run_id = ""
    stage = ""
    state_path = bb / "state.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            run_id = str(state.get("run_id", ""))
            stage = str(state.get("stage", ""))
        except (json.JSONDecodeError, OSError):
            pass

    header_bits = " · ".join(
        bit
        for bit in (
            f"**Run:** `{run_id}`" if run_id else "",
            f"**Stage:** `{stage}`" if stage else "",
            f"**Artifact:** `{artifact}`",
        )
        if bit
    )

    evidence_line = (
        f"- evidence: `{evidence}`" if evidence else "- evidence: _none recorded_"
    )

    lines = [
        "# Failure receipt",
        "",
        header_bits,
        "",
        "## What died",
        "",
        (
            f"This artifact depends on claim `{cid}`, which is {_status_note(status)}, "
            "so it was never proven and the build could not continue."
        ),
        "",
        "## The claim it died on",
        "",
        f"- `{cid}` — \"{text}\"",
        f"- status: `{status}` ({_status_note(status)})",
        evidence_line,
        f"- chain: `{chain_str}`",
        "",
        "## Menu",
        "",
        menus.render_menu(menu_dict),
        "",
        "Reply with a number. Nothing else is required of you.",
    ]
    return "\n".join(lines)
