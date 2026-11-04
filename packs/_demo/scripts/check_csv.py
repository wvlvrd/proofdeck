"""Deterministic CSV evaluator for the _demo pack.

Usage: check_csv.py <artifact> <fixture> <expected> [heldout]

Compares ``<artifact>`` to ``<expected>`` after normalizing CRLF -> LF, prints
exactly one JSON line ``{"passed", "failed", "failures"}``, and exits 0 when the
artifact matches the expected output, else 1. ``<fixture>`` and the optional
trailing ``heldout`` argv are informational only — the grader appends ``heldout``
for held-out checks, but this evaluator is content-agile and ignores both.

This script is read-only to builders: proofdeck/grade.py re-derives its sha256
and refuses to run it if it does not equal the pinned ``evaluator_sha256``.
"""

import json
import pathlib
import sys


def read_normalized(path):
    p = pathlib.Path(path)
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


def main():
    artifact, _fixture, expected = sys.argv[1], sys.argv[2], sys.argv[3]
    got, want = read_normalized(artifact), read_normalized(expected)
    if got == want:
        print(json.dumps({"passed": 1, "failed": 0, "failures": []}))
        return 0
    print(
        json.dumps(
            {
                "passed": 0,
                "failed": 1,
                "failures": [{"got": got[:200], "want": want[:200]}],
            }
        )
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())