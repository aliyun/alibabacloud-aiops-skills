#!/usr/bin/env bash
# Stable shell entry point; orchestration lives in the Python runtime.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 >= 3.9 is required." >&2
    exit 1
fi
# Report prerequisite errors before loading Python 3.9+ syntax/types and POSIX dependencies.
python3 -c 'import os, sys; sys.exit(0 if sys.version_info >= (3, 9) and os.name == "posix" else 1)' || {
    echo "ERROR: Python >= 3.9 on a POSIX platform (macOS/Linux) is required." >&2
    exit 1
}
# exec preserves the entry-point PID and passes argv unchanged so SIGINT/SIGTERM reach the Python runtime responsible for cleanup.
exec python3 "$SCRIPT_DIR/starops_cli.py" "$@"
