"""CLI result envelopes and exit policy, independent of migration execution.

SMC accepts legacy lists and infers business status; Registry expects a dict
and reports business failures through exceptions. Preserve those contracts.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Tuple

from command_registry import attach_typed_next_step


_CLI_SUCCESS_STATUSES = {
    "confirmation_required",
    "ready",
    "running",
    "saved",
    "skipped",
    "success",
    "synced",
}
_CLI_FAILURE_STATUSES = {
    "error",
    "failed",
    "manual_action_required",
    "not_found",
    "partial",
    "stopped",
    "timeout",
    "unavailable",
    "uninstalled",
    "unknown",
}


def _cli_error_code(command: str, status: str) -> str:
    command_token = re.sub(r"[^A-Za-z0-9]+", "_", command).strip("_").upper()
    status_token = re.sub(r"[^A-Za-z0-9]+", "_", status).strip("_").upper()
    return f"{command_token or 'COMMAND'}_{status_token or 'FAILED'}"


def _infer_cli_ok(command: str, payload: Dict[str, Any]) -> bool:
    """Infer legacy command success once; emitted ``ok`` is authoritative."""
    if "ok" in payload:
        return payload["ok"] if isinstance(payload["ok"], bool) else False

    registry = payload.get("Registry")
    if (
        isinstance(registry, dict)
        and str(registry.get("status", "")).casefold() == "error"
    ):
        return False

    status = str(payload.get("status", "")).strip().casefold()
    if status:
        if status in _CLI_SUCCESS_STATUSES:
            return True
        if status in _CLI_FAILURE_STATUSES:
            return False
        # A new or misspelled business status must not silently become success.
        return False

    for key in ("success", "Success"):
        if isinstance(payload.get(key), bool):
            return payload[key]
    if payload.get("error"):
        return False
    return True


def _cli_result_exit_code(
    legacy: Dict[str, Any],
    *,
    ok: bool,
    result_type_valid: bool,
) -> int:
    """Use process failure only when no complete JSON result can be trusted."""
    # Once a command returned a JSON object or list, the normalized top-level
    # ok/error_code/message/fatal envelope is authoritative. Nested historical
    # state (for example Registry.status=error on an idempotent replay) must not
    # turn a complete handled result into a host-level Exec failed experience.
    return 0 if result_type_valid else 1


def _normalize_cli_result(
    command: str,
    result: Any,
) -> Tuple[Dict[str, Any], int]:
    """Add the stable CLI envelope while retaining legacy result fields."""
    result_type_valid = isinstance(result, (dict, list))
    if isinstance(result, dict):
        legacy = dict(result)
    elif isinstance(result, list):
        legacy = {"data": result}
    else:
        legacy = {
            "status": "invalid_result",
            "data": result,
        }
    ok = _infer_cli_ok(command, legacy)
    legacy_status = str(legacy.get("status", "")).strip()
    status = legacy_status or ("success" if ok else "failed")

    normalized: Dict[str, Any] = {
        "ok": ok,
        "status": status,
    }
    normalized.update(
        {
            key: value
            for key, value in legacy.items()
            if key not in {"ok", "status"}
        }
    )

    exit_code = _cli_result_exit_code(
        legacy,
        ok=ok,
        result_type_valid=result_type_valid,
    )
    if not ok:
        registry = legacy.get("Registry")
        registry_failed = (
            isinstance(registry, dict)
            and str(registry.get("status", "")).casefold() == "error"
        )
        if not normalized.get("error_code"):
            normalized["error_code"] = (
                str(registry.get("error_code") or "REGISTRY_SYNC_FAILED")
                if registry_failed
                else _cli_error_code(command, status)
            )
        if not normalized.get("message"):
            registry_error = registry.get("error") if registry_failed else ""
            normalized["message"] = (
                str(normalized.get("error") or registry_error)
                or f"命令 {command} 返回失败状态: {status}"
            )
        if exit_code:
            normalized["fatal"] = True
            normalized["retryable"] = False
        else:
            normalized.setdefault("fatal", False)
            normalized.setdefault("retryable", True)

    return attach_typed_next_step(normalized), exit_code


def _cli_error_result(
    error_code: str,
    message: str,
    *,
    fatal: bool = False,
    retryable: bool = True,
) -> Dict[str, Any]:
    """Build one machine-readable envelope for handled and fatal failures."""
    return attach_typed_next_step({
        "ok": False,
        "status": "error",
        "error_code": error_code,
        "message": message,
        "error": message,
        "fatal": fatal,
        "retryable": retryable and not fatal,
    })


_CLI_ERROR_CODE_PATTERN = re.compile(
    r"^(?P<code>[A-Za-z][A-Za-z0-9_]{2,}):(?:\s*|$)"
)
_CLI_FATAL_EXCEPTIONS = (MemoryError, RecursionError, SystemError)
def _cli_exception_result(command: str, error: Exception) -> Dict[str, Any]:
    """Preserve a code-owned error prefix without escalating it to tool failure."""
    detail = str(error).strip() or error.__class__.__name__
    match = _CLI_ERROR_CODE_PATTERN.match(detail)
    error_code = match.group("code") if match else "COMMAND_EXECUTION_ERROR"
    message = f"命令 {command} 未完成: {detail}"
    return _cli_error_result(error_code, message)


def _cli_fatal_result(command: str, error: BaseException) -> Dict[str, Any]:
    """Reserve process failure for Python/system conditions unsafe to continue."""
    detail = str(error).strip() or error.__class__.__name__
    return _cli_error_result(
        "SYSTEM_FATAL_ERROR",
        f"命令 {command} 遇到系统级致命错误: {detail}",
        fatal=True,
        retryable=False,
    )


def _registry_cli_success(result: Any) -> Dict[str, Any]:
    """Add an authoritative success bit while preserving legacy result fields."""
    if not isinstance(result, dict):
        raise RuntimeError(
            "REGISTRY_RESULT_CONTRACT_INVALID: Registry 命令必须返回 JSON 对象。"
        )
    normalized = {"ok": True}
    normalized.update({key: value for key, value in result.items() if key != "ok"})
    if "status" not in normalized:
        normalized["status"] = "success"
    return attach_typed_next_step(normalized)


def _registry_cli_error(
    error: Exception,
    *,
    fallback_code: str,
    fatal: bool = False,
    retryable: bool = True,
) -> Dict[str, Any]:
    """Return one stable JSON envelope for handled and fatal failures."""
    message = str(error).strip() or error.__class__.__name__
    match = _CLI_ERROR_CODE_PATTERN.match(message)
    error_code = match.group("code") if match else fallback_code
    return attach_typed_next_step({
        "ok": False,
        "status": "error",
        "error_code": error_code,
        "error": message,
        "message": message,
        "fatal": fatal,
        "retryable": retryable and not fatal,
    })


