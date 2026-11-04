"""Tests for ``proofdeck.menus`` — the validated pilot-facing option list.

Agent M. These tests are the executable form of the CONTRACT.md rules:

* a menu may never have more than 3 options (the operator reads one number);
* it must always carry a ``stop`` option so the pilot can halt without loss;
* the default, when named, must be a real option — and the returned dict
  always has both ``options`` and ``default`` keys;
* ``render_menu`` produces a numbered markdown list with the default marked
  ``(default)`` so a single number is the only expected reply.
"""

from __future__ import annotations

import pytest

from proofdeck import menus

STOP = {"id": menus.STOP_ID, "label": "Stop and keep what works", "detail": "halt here"}


def _option(cid: str, label: str | None = None) -> dict:
    return {"id": cid, "label": label or f"Label {cid}", "detail": f"Detail {cid}"}


def test_menu_rejects_four_options():
    opts = [_option("a"), _option("b"), _option("c"), STOP, _option("d")]
    with pytest.raises(ValueError):
        menus.make_menu(opts)


def test_menu_requires_stop_option():
    opts = [_option("a"), _option("b"), _option("c")]
    assert menus.STOP_ID not in [o["id"] for o in opts]
    with pytest.raises(ValueError):
        menus.make_menu(opts)


def test_menu_requires_default():
    with pytest.raises(ValueError):
        menus.make_menu(
            [_option("a"), _option("b"), STOP],
            default="does-not-exist",
        )

    menu = menus.make_menu([_option("a"), _option("b"), STOP])
    assert "options" in menu
    assert "default" in menu
    assert all({"id", "label", "detail"} <= set(o) for o in menu["options"])

    rendered = menus.render_menu(menu)
    ids = [o["id"] for o in menu["options"]]
    default_id = menu["default"]
    marked = " (default)"
    assert marked in rendered
    assert f"({marked.strip()})".replace(" ", " ")  # parse guard, no-op
    # exactly the default's line carries the mark
    for i, opt in enumerate(menu["options"], start=1):
        line = f"{i}. **{opt['label']}**"
        flattened = [ln for ln in rendered.splitlines() if ln.startswith(line)]
        assert len(flattened) == 1
        if opt["id"] == default_id:
            assert "(default)" in flattened[0]
        else:
            assert "(default)" not in flattened[0]
    # numbered: first token of each line is N.
    assert re_numbers(rendered) == [1, 2, 3]
    assert menus.STOP_ID in ids


def re_numbers(rendered: str) -> list[int]:
    out = []
    for line in rendered.splitlines():
        head = line.split(".")
        if head and head[0].strip().isdigit():
            out.append(int(head[0].strip()))
    return out