"""RDS medical appointment prototype.

Course project: a single intake form drives a fully simulated
"insurance verification -> hospital matching -> appointment confirmation"
flow. Everything runs offline against fictional data.

Design constraints (see ARCHITECTURE.md):
  * Python 3.12 standard library only - no third-party packages, ever.
  * Every path is derived from this package's location, so ``python -m app``
    works from any current working directory.
  * The SQLite database is disposable and rebuildable from ``seed.py``.
"""

from __future__ import annotations

__version__ = "0.1.0"

MIN_PYTHON = (3, 10)
