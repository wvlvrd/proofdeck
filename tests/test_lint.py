"""Tests for the dependency-allowlist linter (proofdeck/lint.py)."""

from __future__ import annotations

from pathlib import Path

import yaml

from proofdeck import lint, paths, state


def _prim(name: str, version: str = "1.0") -> dict:
    return {"name": name, "version": version, "evidence": "shipped"}


def _write_spec(tmp_path: Path, rel: str, text: str) -> Path:
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_flags_unlisted_import(tmp_path):
    """`import numpy` with only yaml primitive -> import finding, rel path, 1-based line."""
    specs = _write_spec(
        tmp_path, "specs/foo.py", "import json\nimport numpy\nvalue = numpy.array([])\n"
    )
    findings = lint.lint_specs(specs.parent, [_prim("yaml")])

    assert len(findings) == 1, findings
    f = findings[0]
    assert f["kind"] == "import"
    assert f["symbol"] == "numpy"
    assert f["file"] == "foo.py"
    assert f["line"] == 2  # 1-based; `json` (stdlib) on line 1 is allowed


def test_allows_dossier_primitive(tmp_path):
    """A listed primitive import (yaml) produces no finding."""
    specs = _write_spec(tmp_path, "specs/foo.py", "import yaml\n")
    findings = lint.lint_specs(specs.parent, [_prim("yaml")])
    assert findings == []


def test_flags_unlisted_subprocess_call(tmp_path):
    """subprocess.run(['ffmpeg', ...]) flags 'ffmpeg' unless allowlisted."""
    specs = _write_spec(
        tmp_path,
        "specs/foo.py",
        "import subprocess\nsubprocess.run([\"ffmpeg\", \"-i\", \"in.mov\"])\n",
    )

    findings = lint.lint_specs(specs.parent, [_prim("yaml")])
    assert len(findings) == 1, findings
    f = findings[0]
    assert f["kind"] == "call"
    assert f["symbol"] == "ffmpeg"
    assert f["file"] == "foo.py"
    assert f["line"] == 2

    # Same spec, but ffmpeg allowlisted -> clean.
    assert lint.lint_specs(specs.parent, [_prim("yaml")], allowlist_extra=["ffmpeg"]) == []


def test_lint_run(tmp_path, monkeypatch):
    """lint_run reads dossier.yaml + harness.yaml and lints bb/specs."""
    monkeypatch.setenv("PROOFDECK_REGISTRY", str(tmp_path / "registry.jsonl"))

    bb = paths.ensure(tmp_path / "bb")
    state.new_state("run-1", str(tmp_path), "demo")  # build the blackboard lifecycle

    (bb / "dossier.yaml").write_text(
        yaml.safe_dump(
            {
                "primitives": [
                    {"name": "yaml", "version": "1.0", "evidence": "shipped"}
                ]
            }
        ),
        encoding="utf-8",
    )
    (bb / "harness.yaml").write_text(
        yaml.safe_dump({"pack": "demo", "autonomy": "max_gates", "allowlist_extra": []}),
        encoding="utf-8",
    )
    (bb / "specs").mkdir(parents=True, exist_ok=True)
    (bb / "specs" / "foo.py").write_text("import numpy\n", encoding="utf-8")

    findings = lint.lint_run(bb)
    assert len(findings) == 1, findings
    assert findings[0]["kind"] == "import"
    assert findings[0]["symbol"] == "numpy"

    # allowlist_extra in harness.yaml clears it.
    (bb / "harness.yaml").write_text(
        yaml.safe_dump(
            {"pack": "demo", "autonomy": "max_gates", "allowlist_extra": ["numpy"]}
        ),
        encoding="utf-8",
    )
    assert lint.lint_run(bb) == []