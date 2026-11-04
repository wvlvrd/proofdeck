"""Root conftest: guarantees the repo root is importable as ``proofdeck``.

Without this, pytest's prepend import mode inserts ``tests/`` (the test file's
basedir) instead of the repo root, and ``import proofdeck`` fails on a fresh clone.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))