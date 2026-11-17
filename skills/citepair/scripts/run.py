#!/usr/bin/env python3
"""Run CitePair from the skill folder, with no install step.

    python3 <skill-dir>/scripts/run.py PAPER_DIR [options]

The only dependency is pypdf. When it is missing, run through uv instead,
which fetches pypdf for this one run and installs nothing:

    uv run --with pypdf python3 <skill-dir>/scripts/run.py PAPER_DIR [options]
"""

import sys
from pathlib import Path

# The package sits next to this file. This file is not named citepair.py,
# so it cannot shadow the package.
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import pypdf  # noqa: F401
except ImportError:
    here = Path(__file__).resolve()
    sys.stderr.write(
        "CitePair needs pypdf, which is not installed for this Python.\n"
        f"Run it through uv (installs nothing):  uv run --with pypdf python3 {here} ...\n"
        "or install it:                         python3 -m pip install --user pypdf\n"
    )
    sys.exit(3)

from citepair.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
