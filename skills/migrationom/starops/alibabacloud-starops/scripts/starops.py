"""Command-line entrypoint for the STAROps CLI skill (five capability groups)."""
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.entrypoint import main

# Preserve a single CLI entrypoint for both package and direct script execution.
if __name__ == "__main__":
    raise SystemExit(main())