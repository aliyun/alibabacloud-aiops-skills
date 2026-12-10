#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILL_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PLATFORM_ROOT="$(cd "${SKILL_DIR}/../../.." 2>/dev/null && pwd || true)"

read_posix_mode() {
  local target="$1"
  local mode=""
  mode="$(stat -c '%a' "${target}" 2>/dev/null || true)"
  if [ -z "${mode}" ]; then
    mode="$(stat -f '%Lp' "${target}" 2>/dev/null || true)"
  fi
  case "${mode}" in
    ""|*[!0-7]*) return 1 ;;
  esac
  printf '%s' "${mode}"
}

require_safe_launcher_file() {
  local target="$1"
  local label="$2"
  local require_executable="${3:-1}"
  local mode=""
  if [ -L "${target}" ] || [ ! -f "${target}" ]; then
    echo "{\"status\":\"launcher_security_failed\",\"error_code\":\"wrapper_not_regular\",\"message\":\"${label} must be a regular non-symlink file.\"}" >&2
    exit 70
  fi
  if [ "${require_executable}" = "1" ] && [ ! -x "${target}" ]; then
    echo "{\"status\":\"launcher_security_failed\",\"error_code\":\"wrapper_not_executable\",\"message\":\"${label} must be executable.\"}" >&2
    exit 70
  fi
  mode="$(read_posix_mode "${target}")" || {
    echo "{\"status\":\"launcher_security_failed\",\"error_code\":\"wrapper_mode_unavailable\",\"message\":\"Unable to verify ${label} permissions.\"}" >&2
    exit 70
  }
  if [ $((0${mode} & 022)) -ne 0 ]; then
    echo "{\"status\":\"launcher_security_failed\",\"error_code\":\"wrapper_permissions_unsafe\",\"message\":\"${label} must not be group/world writable.\"}" >&2
    exit 70
  fi
}

require_safe_launcher_file "${SCRIPT_DIR}/bootstrap.sh" "bootstrap.sh" 1
if [ "${1:-}" = "run" ]; then
  WRAPPER_EXECUTABLE_REQUIRED=1
  if [ "${OPENCLAW_CLI:-0}" = "1" ]; then
    WRAPPER_EXECUTABLE_REQUIRED=0
  fi
  case "${2:-}" in
    smc) require_safe_launcher_file "${SCRIPT_DIR}/smc.sh" "smc.sh" "${WRAPPER_EXECUTABLE_REQUIRED}" ;;
    registry) require_safe_launcher_file "${SCRIPT_DIR}/registry.sh" "registry.sh" "${WRAPPER_EXECUTABLE_REQUIRED}" ;;
  esac
fi

PYTHON_EXE=""
ALLOW_CURRENT=0

is_python_compatible() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1
}

select_managed_runtime() {
  if [ -x "$1" ] && is_python_compatible "$1"; then
    PYTHON_EXE="$1"
    ALLOW_CURRENT=1
    return 0
  fi
  return 1
}

select_managed_runtime "${SKILL_DIR}/runtime/python/python" || true
if [ -z "${PYTHON_EXE}" ] && [ -n "${PLATFORM_ROOT}" ]; then
  select_managed_runtime "${PLATFORM_ROOT}/runtime/python/python" || true
fi
if [ -z "${PYTHON_EXE}" ]; then
  select_managed_runtime "${SKILL_DIR}/.venv/bin/python" || true
fi

if [ -z "${PYTHON_EXE}" ]; then
  for candidate in python3.13 python3.12 python3.11 python3.10 python3.9 python3 python; do
    if command -v "${candidate}" >/dev/null 2>&1; then
      resolved="$(command -v "${candidate}")"
      if is_python_compatible "${resolved}"; then
        PYTHON_EXE="${resolved}"
        break
      fi
    fi
  done
fi

if [ -z "${PYTHON_EXE}" ]; then
  if command -v python3 >/dev/null 2>&1 || command -v python >/dev/null 2>&1; then
    echo '{"status":"dependency_bootstrap_failed","error_code":"python_too_old","message":"Python 3.9+ is required; the available interpreter is older.","recovery":"Provide a Python 3.9+ runtime and retry."}' >&2
  else
    echo '{"status":"dependency_bootstrap_failed","error_code":"python_not_found","message":"Python 3.9+ is required.","recovery":"Install Python 3.9+ and retry."}' >&2
  fi
  exit 70
fi

if [ "${ALLOW_CURRENT}" = "1" ] && [ "${SMC_BOOTSTRAP_FORCE_VENV:-0}" != "1" ]; then
  exec "${PYTHON_EXE}" "${SCRIPT_DIR}/bootstrap.py" --allow-current-runtime "$@"
fi

exec "${PYTHON_EXE}" "${SCRIPT_DIR}/bootstrap.py" "$@"
