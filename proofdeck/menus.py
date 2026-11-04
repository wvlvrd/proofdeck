"""Pilot-facing menus: a small, validated option list with a marked default.

The operator replies with a single number, so a menu is deliberately tiny:
at most 3 options, and it must always carry a ``stop`` option so the pilot
can halt without losing anything already built.
"""

from __future__ import annotations

from typing import Any

#: The id every menu must carry so the pilot can always stop cleanly.
STOP_ID = "stop"


def _stop_option() -> dict[str, str]:
    return {
        "id": STOP_ID,
        "label": "Stop and keep what works",
        "detail": "halt here; nothing built so far is discarded",
    }


#: The default menu offered at the end of a failure receipt.
DEFAULT_MENU: list[dict[str, str]] = [
    {
        "id": "fix",
        "label": "Fix the claim",
        "detail": "run this claim for real, then resume",
    },
    {
        "id": "narrow",
        "label": "Narrow the goal",
        "detail": "drop the part that depends on the unproven claim and ship the rest",
    },
    _stop_option(),
]


def make_menu(options: list[dict], default: str | None = None) -> dict:
    """Validate and normalize a menu.

    Returns ``{"options": [...], "default": str}`` where each option is
    ``{"id", "label", "detail"}``. Raises ``ValueError`` when there are more
    than 3 options, when no option has id ``STOP_ID``, or when ``default``
    names an option that is not present. A ``None`` default falls back to the
    ``stop`` option.
    """
    options = [dict(o) for o in options]
    if len(options) > 3:
        raise ValueError(f"menu cannot have more than 3 options, got {len(options)}")
    ids = [o.get("id") for o in options]
    if STOP_ID not in ids:
        raise ValueError(f"menu must include a {STOP_ID!r} option")
    if default is None:
        default = STOP_ID
    if default not in ids:
        raise ValueError(f"default {default!r} is not an option in this menu")
    return {"options": options, "default": default}


def render_menu(menu: dict) -> str:
    """Render a menu as a numbered markdown list, default marked ``(default)``."""
    options = menu["options"]
    default = menu["default"]
    lines = []
    for i, opt in enumerate(options, start=1):
        marker = " (default)" if opt.get("id") == default else ""
        lines.append(f"{i}. **{opt['label']}** — {opt['detail']}{marker}")
    return "\n".join(lines)


# Re-exported for callers that want the raw option shape without importing menus.
__all__: list[str] = ["STOP_ID", "DEFAULT_MENU", "make_menu", "render_menu"]
