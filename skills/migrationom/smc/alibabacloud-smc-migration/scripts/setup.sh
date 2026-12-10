#!/usr/bin/env bash
# Compatibility installer. bootstrap.py owns dependency installation.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "SMC Migration Skill - Dependency Installer"
SMC_BOOTSTRAP_FORCE_VENV=1 "${SCRIPT_DIR}/bootstrap.sh" ensure
"${SCRIPT_DIR}/smc.sh" diagnose_runtime '{}' >/dev/null

echo
echo "========================================="
echo "[SUCCESS] Installation complete!"
echo
echo "Next step: configure the SMC Activation Token, then run:"
echo "  scripts/smc.sh detect_credentials '{}'"
echo "========================================="
