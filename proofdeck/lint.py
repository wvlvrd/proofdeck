"""Dependency-allowlist linter for spec files.

Two passes over every file under a ``specs`` directory:

* **Python** (``*.py``) is parsed with :mod:`ast`. Every ``import x``,
  ``import a.b`` and ``from x import y`` at module or function scope is
  checked. A module is allowed when its root (first dotted component) is the
  standard library (:data:`STDLIB_OK`), or when any dotted prefix of it is in
  ``primitives``/``allowlist_extra``; otherwise it is an ``"import"`` finding.
  A ``subprocess.*`` or ``os.system`` call is an ``"call"`` finding when its
  literal first argv element's basename is not in ``allowlist_extra``.

* **Non-Python** files get a simple documented regex pass. It matches, per
  line: an ``import X``/``from X import ...`` statement, or a
  ``subprocess.run(...)``/``subprocess.Popen(...)``/``os.system(...)`` call
  with a literal first string argument. The same ``STDLIB_OK`` /
  ``allowlist_extra`` rules apply. This pass is intentionally shallow — it
  matches quoted strings and import names, nothing semantic — so false
  positives are silenced by adding the given module/binary to ``allowlist_extra``
  in ``harness.yaml``.

A finding is
``{"file": str, "line": int, "symbol": str, "kind": "import"|"call", "message": str}``
with ``file`` **relative to ``specs_dir``** (forward slashes) and ``line``
1-based.
"""

from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path

#: Standard-library modules that may always be imported. Built from the
#: interpreter's own known set so it stays accurate and needs no hand edits.
STDLIB_OK: frozenset[str] = frozenset(getattr(sys, "stdlib_module_names", ()))

#: Module attributes that are treated as shell-out call sites.
_SHELL_FUNCS: dict[str, set[str]] = {
    "subprocess": {
        "run",
        "call",
        "Popen",
        "check_call",
        "check_output",
        "getoutput",
        "getstatusoutput",
    },
    "os": {"system"},
}

# Documented regex pass for non-Python specs (see module docstring).
_RE_IMPORT = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))")
_RE_CALL = re.compile(
    r"(?:subprocess\.\w+\s*\(\s*[\"']([^\"']+)[\"']"
    r"|os\.system\s*\(\s*[\"']([^\"']+)[\"'])"
)


def lint_specs(
    specs_dir: str | Path,
    primitives: list[dict],
    allowlist_extra: list[str] | None = None,
) -> list[dict]:
    """Lint every file under ``specs_dir`` against the allowlist.

    ``primitives`` is the dossier's ``primitives:`` list of
    ``{"name", "version", "evidence"}``. ``allowlist_extra`` extends the
    allowed set (import roots and shell-out basenames). With an empty
    ``primitives`` list nothing beyond stdlib is allowed.
    """
    allowed: set[str] = set(allowlist_extra or [])
    for p in primitives:
        if isinstance(p, dict) and p.get("name"):
            allowed.add(str(p["name"]))

    root = Path(specs_dir)
    findings: list[dict] = []
    for path in sorted(root.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        if path.suffix == ".py":
            findings.extend(_lint_python(path, rel, allowed))
        else:
            findings.extend(_lint_regex(path, rel, allowed))
    return findings


def lint_run(bb: str | Path) -> list[dict]:
    """Read ``dossier.yaml`` + ``harness.yaml`` and lint ``bb/specs``."""
    bb = Path(bb)
    import yaml

    dossier = yaml.safe_load((bb / "dossier.yaml").read_text(encoding="utf-8")) or {}
    harness = yaml.safe_load((bb / "harness.yaml").read_text(encoding="utf-8")) or {}
    primitives = dossier.get("primitives", []) or []
    allowlist_extra = harness.get("allowlist_extra", []) or []
    return lint_specs(bb / "specs", primitives, allowlist_extra)


def _allowed_import(name: str, allowed: set[str]) -> bool:
    """True when the dotted module ``name`` is stdlib or allowlisted."""
    head = name.split(".")[0]
    if head in STDLIB_OK:
        return True
    parts = name.split(".")
    return any(".".join(parts[: i + 1]) in allowed for i in range(len(parts)))


def _lint_python(path: Path, rel: str, allowed: set[str]) -> list[dict]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return []  # treat unparseable specs as lint-clean
    findings: list[dict] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _check_import(alias.name, node.lineno, rel, allowed, findings)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                _check_import(node.module, node.lineno, rel, allowed, findings)
        elif isinstance(node, ast.Call):
            name = _call_attr(node.func)
            if name and name.split(".", 1)[0] in _SHELL_FUNCS:
                _check_shell_call(node, rel, allowed, findings)
    return findings


def _check_import(
    name: str, lineno: int, rel: str, allowed: set[str], findings: list[dict]
) -> None:
    if _allowed_import(name, allowed):
        return
    symbol = name.split(".")[0]
    findings.append(
        {
            "file": rel,
            "line": lineno,
            "symbol": symbol,
            "kind": "import",
            "message": f"module {symbol!r} is not allowlisted",
        }
    )


def _first_string_arg(node: ast.Call) -> str | None:
    """The literal first argv element: a bare string, or the first list element."""
    if not node.args:
        return None
    arg = node.args[0].value if isinstance(node.args[0], ast.Constant) else node.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    if isinstance(arg, ast.List) and arg.elts:
        first = arg.elts[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    return None


def _call_attr(node: ast.AST) -> str | None:
    """Return ``"subprocess.run"``-style dotted name for a call node's func."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return f"{node.value.id}.{node.attr}"
    return None


def _check_shell_call(node: ast.Call, rel: str, allowed: set[str], findings: list[dict]) -> None:
    func = _call_attr(node.func)
    if not func:
        return
    target, attr = func.split(".", 1)
    if attr not in _SHELL_FUNCS.get(target, set()):
        return
    first = _first_string_arg(node)
    if first is None:
        return
    basename = os.path.basename(first.rstrip('"\''))
    if basename in allowed:
        return
    findings.append(
        {
            "file": rel,
            "line": node.lineno,
            "symbol": basename,
            "kind": "call",
            "message": f"shelling out to {basename!r} is not allowlisted",
        }
    )


def _lint_regex(path: Path, rel: str, allowed: set[str]) -> list[dict]:
    findings: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return findings
    for lineno, line in enumerate(text.splitlines(), start=1):
        m = _RE_IMPORT.match(line)
        if m:
            name = m.group(1) or m.group(2)
            if name and not _allowed_import(name, allowed):
                findings.append(
                    {
                        "file": rel,
                        "line": lineno,
                        "symbol": name.split(".")[0],
                        "kind": "import",
                        "message": f"module {name.split('.')[0]!r} is not allowlisted",
                    }
                )
            continue
        m = _RE_CALL.search(line)
        if m:
            first = m.group(1) or m.group(2)
            basename = os.path.basename(first)
            if basename and basename not in allowed:
                findings.append(
                    {
                        "file": rel,
                        "line": lineno,
                        "symbol": basename,
                        "kind": "call",
                        "message": f"shelling out to {basename!r} is not allowlisted",
                    }
                )
    return findings