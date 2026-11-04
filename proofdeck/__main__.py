"""``python -m proofdeck`` — thin bootstrap over :mod:`proofdeck.cli`.

Kept deliberately tiny; all parsing/logic lives in ``cli.main``.
"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())