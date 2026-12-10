#!/usr/bin/env bash
# Compatibility entry point for the Linux/macOS dependency installer.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec bash "${SCRIPT_DIR}/setup.sh" "$@"
