"""The operator's two sign-offs: the Mirror and the Verdict.

Proofdeck exists so that someone who does not read code can still trust that the
agents are working toward *their* goal. Two moments make that possible, and this
module turns both from etiquette into gates:

* **Mirror** (``mirror.md``) — before any research, the agent restates the goal in
  its own words, says what "done" will look like, and names what it will *not* do.
  The operator approves it or corrects it. Nothing past the ``mirror`` stage runs
  until they approve.
* **Verdict** (``verdict.md``) — after research, the agent gives an honest read of
  what is possible (``PROVEN`` / ``PLAUSIBLE`` / ``FANTASY``) and at most three
  options, each with its cost. The operator picks one by number. Nothing is built
  or graded until they do.

An approval is bound to the sha256 of the exact text the operator read. If the
agent edits ``mirror.md`` or ``verdict.md`` afterwards, the approval no longer
counts and the operator has to look again — an agent cannot quietly change the
plan it was given permission for.

Every message in this module is written for the operator, in plain language.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from . import state as _state

MIRROR = "mirror"
VERDICT = "verdict"
GATES: tuple[str, ...] = (MIRROR, VERDICT)

#: File the agent writes for each gate, inside the blackboard.
FILES: dict[str, str] = {MIRROR: "mirror.md", VERDICT: "verdict.md"}

#: Present in the stock templates; an unfilled template can never be approved.
UNFILLED_MARKER = "<!-- proofdeck:unfilled -->"

#: Honest-read labels a verdict must state exactly one of.
READS: tuple[str, ...] = ("PROVEN", "PLAUSIBLE", "FANTASY")

#: Most options a verdict may offer — the operator answers with one number.
MAX_OPTIONS = 3

#: Which approvals a run needs before it may *enter* each stage.
REQUIRED: dict[str, tuple[str, ...]] = {
    "mirror": (),
    "research": (MIRROR,),
    "verdict": (MIRROR,),
    "build": (MIRROR, VERDICT),
    "grade": (MIRROR, VERDICT),
    "done": (),  # stopping is always allowed — "stop and keep what works"
}

_OPTION_RE = re.compile(r"^\s*([1-9])[.)]\s+(.+?)\s*$")


class ApprovalMissing(RuntimeError):
    """A gate is closed: the operator has not approved (or the text changed since)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# ------------------------------------------------------------------------ parsing


def _section(text: str, title: str) -> str:
    """Body of the ``## <title>`` section (case-insensitive), or ``""``."""
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower().startswith(title.lower())
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def parse_verdict(text: str) -> dict:
    """Read ``verdict.md`` into ``{"read": str, "options": [str, ...]}``.

    Raises ``ValueError`` (plain language) when the honest read is missing or
    ambiguous, or the options are not a numbered list of 1..3 items.
    """
    read_body = _section(text, "Honest read")
    found = [r for r in READS if re.search(rf"\b{r}\b", read_body)]
    if len(found) != 1:
        raise ValueError(
            "the Verdict must state exactly one honest read under '## Honest read': "
            + " / ".join(READS)
        )
    options: list[str] = []
    for line in _section(text, "Options").splitlines():
        m = _OPTION_RE.match(line)
        if m:
            options.append(m.group(2))
    if not options:
        raise ValueError("the Verdict offers no numbered options under '## Options'")
    if len(options) > MAX_OPTIONS:
        raise ValueError(
            f"the Verdict offers {len(options)} options; at most {MAX_OPTIONS} are allowed"
        )
    return {"read": found[0], "options": options}


# ------------------------------------------------------------------------- status


def file_path(bb: str | Path, gate: str) -> Path:
    if gate not in FILES:
        raise ValueError(f"unknown gate {gate!r}; expected one of {GATES}")
    return Path(bb) / FILES[gate]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(bb: str | Path, st: dict, gate: str) -> tuple[bool, str]:
    """``(ok, reason)`` for one gate. ``reason`` is plain language when not ok."""
    path = file_path(bb, gate)
    name = "Mirror" if gate == MIRROR else "Verdict"
    rec = (st.get("approvals") or {}).get(gate)
    if not path.is_file() or UNFILLED_MARKER in path.read_text(encoding="utf-8"):
        return False, f"the agent has not written the {name} yet ({FILES[gate]})"
    if not rec:
        return False, f"you have not approved the {name} yet"
    if rec.get("sha256") != _sha(path):
        return False, (
            f"the {name} changed after you approved it, so read it again and re-approve"
        )
    return True, ""


def require(bb: str | Path, st: dict, gates) -> None:
    """Raise :class:`ApprovalMissing` naming the first closed gate in ``gates``."""
    for gate in gates:
        ok, reason = check(bb, st, gate)
        if not ok:
            raise ApprovalMissing(reason)


def require_for_stage(bb: str | Path, st: dict, stage: str) -> None:
    """Raise :class:`ApprovalMissing` unless ``stage`` may be entered."""
    require(bb, st, REQUIRED.get(stage, ()))


# ------------------------------------------------------------------------ approve


def approve(bb: str | Path, st: dict, gate: str, option: int | None = None) -> dict:
    """Record the operator's approval of ``gate``; save and return the new state.

    The Mirror needs no option. The Verdict needs ``option`` (1-based) naming one
    of its numbered options, and the Mirror must already be approved and unchanged.
    Raises ``ValueError`` (plain language) when there is nothing valid to approve.
    """
    path = file_path(bb, gate)
    name = "Mirror" if gate == MIRROR else "Verdict"
    if not path.is_file():
        raise ValueError(f"there is no {name} to approve yet ({FILES[gate]} is missing)")
    text = path.read_text(encoding="utf-8")
    if UNFILLED_MARKER in text:
        raise ValueError(
            f"the {name} is still the blank template — the agent has to write it first"
        )
    record: dict = {"sha256": _sha(path), "approved_at": _state.now_iso()}
    if gate == VERDICT:
        ok, reason = check(bb, st, MIRROR)
        if not ok:
            raise ValueError(f"approve the Mirror first: {reason}")
        parsed = parse_verdict(text)
        n = len(parsed["options"])
        if option is None or not (1 <= int(option) <= n):
            raise ValueError(f"pick one of the Verdict's options: a number from 1 to {n}")
        record["option"] = int(option)
        record["option_text"] = parsed["options"][int(option) - 1].replace("**", "")
        record["read"] = parsed["read"]
    elif option is not None:
        raise ValueError("the Mirror is approved as a whole; it takes no option number")
    new = dict(st)
    approvals = dict(new.get("approvals") or {})
    approvals[gate] = record
    new["approvals"] = approvals
    return _state.save_state(bb, new)


# -------------------------------------------------------------------- next step


def next_step(bb: str | Path, st: dict) -> str:
    """One plain-language sentence: where the run is and what can happen next."""
    stage = st.get("stage")
    status = st.get("status")
    # Guidance follows what the operator has signed, not the stage label: agents
    # move stages themselves, and the operator only ever needs to know whose turn it is.
    if status == "complete" or stage == "done":
        return "This run is finished. Nothing is waiting on you."
    if status == "halted":
        return "This run is halted. Read the latest receipt, then pick an option from its menu."
    ok_m, why_m = check(bb, st, MIRROR)
    if not ok_m:
        if "not written" in why_m:
            return "The agent is writing the Mirror — its restatement of your goal."
        return (
            f"Waiting on you: {why_m}. Read it with `proofdeck mirror`, then "
            "`proofdeck approve mirror` — or edit goal.md and ask the agent to try again."
        )
    ok_v, why_v = check(bb, st, VERDICT)
    if not ok_v:
        if "not written" in why_v:
            return (
                "You approved the Mirror. The agent is researching what is actually "
                "possible, and will come back with a Verdict: an honest read plus up to 3 options."
            )
        return (
            f"Waiting on you: {why_v}. Read it with `proofdeck verdict`, then "
            "`proofdeck approve verdict --option N`."
        )
    rec = (st.get("approvals") or {}).get(VERDICT) or {}
    chosen = f"option {rec.get('option')}" if rec.get("option") else "your option"
    return (
        f"You chose {chosen}. The agent is building it; nothing counts as done until "
        "it passes the grader."
    )
