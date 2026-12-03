#!/usr/bin/env python3
"""
guest_probe.py -- Superseded entry point (intentionally inert)
==============================================================
The guest-side evidence capability of this skill lives in
``scripts/guest_evidence.py``. This file only refuses to run, so that an old
reference to the previous name can never be mistaken for a live entry point.

Nothing here executes anything inside an instance. This skill has no in-guest
execution capability at all: every guest fact is read by the customer in their
own session and pasted back. See scripts/guest_evidence.py.
"""

import sys

MESSAGE = (
    "guest_probe.py is not part of this skill: the read-only guest evidence "
    "planner is scripts/guest_evidence.py"
)


def main(argv=None):
    print(f"[ERROR] {MESSAGE}", file=sys.stderr)
    print("\nSTATUS: FAIL")
    print("NEXT_ACTION: run python3 scripts/guest_evidence.py --list-checklist "
          "instead")
    return 1


if __name__ == "__main__":
    sys.exit(main())
