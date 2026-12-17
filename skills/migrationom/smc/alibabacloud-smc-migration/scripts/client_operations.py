"""Client operations: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import base64
import sys
import json
import subprocess
import time
from pathlib import Path
from typing import Optional, Dict, Any
import runtime_logging
import host_validation
import migration_constants
import host_execution
import redaction
import client_logs


def _linux_client_management_command(action: str) -> str:
    """构造兼容当前版本目录与早期 daemon 布局的固定客户端命令。"""
    discover = (
        'client_bin=""; '
        'for candidate in /smc/go2aliyun_client*/go2aliyun_client '
        '/root/go2aliyun_client*/go2aliyun_client; do '
        '[ -f "$candidate" ] && client_bin="$candidate"; '
        'done; '
    )
    running = "pgrep -f '[g]o2aliyun_client' >/dev/null 2>&1"
    if action == "status":
        return (
            f"{discover}"
            f"if {running}; then echo 'RUNNING'; "
            "elif [ -f /smc/smc_daemon ]; then /smc/smc_daemon --status; "
            "elif [ -n \"$client_bin\" ]; then echo 'STOPPED'; "
            "else echo 'NOT_FOUND'; fi"
        )
    if action == "start":
        return (
            f"{discover}"
            "if [ -f /smc/smc_daemon ]; then /smc/smc_daemon --start >/dev/null 2>&1; "
            "elif [ -n \"$client_bin\" ]; then "
            '"$client_bin" --nocheckversion --noenterkey=yes --rerun '
            "--background=always >/dev/null 2>&1; "
            "else echo 'NOT_FOUND'; exit 0; fi; "
            "sleep 2; "
            f"if {running}; then echo 'RUNNING'; else echo 'START_FAILED'; fi"
        )
    if action == "stop":
        return (
            f"{discover}"
            "if [ -f /smc/smc_daemon ]; then /smc/smc_daemon --stop >/dev/null 2>&1; "
            "elif [ -n \"$client_bin\" ]; then \"$client_bin\" --abort >/dev/null 2>&1; "
            "else echo 'NOT_FOUND'; exit 0; fi; "
            "sleep 2; "
            f"if {running}; then echo 'STOP_FAILED'; else echo 'STOPPED'; fi"
        )
    if action == "restart":
        return (
            f"{discover}"
            "if [ -f /smc/smc_daemon ]; then "
            "/smc/smc_daemon --stop >/dev/null 2>&1; "
            "/smc/smc_daemon --start >/dev/null 2>&1; "
            "elif [ -n \"$client_bin\" ]; then "
            '"$client_bin" --nocheckversion --noenterkey=yes --rerun '
            "--background=always >/dev/null 2>&1; "
            "else echo 'NOT_FOUND'; exit 0; fi; "
            "sleep 2; "
            f"if {running}; then echo 'RUNNING'; else echo 'START_FAILED'; fi"
        )
    raise ValueError(f"不支持的客户端管理动作: {action}")


def check_client_status(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
) -> dict:
    """
    检查 SMC 客户端状态。

    Args:
        mode: "ssh"（远程，需提供 host）或 "local"（本机）

    Returns:
        {"status": "RUNNING|STOPPED|UNINSTALLED|NOT_FOUND", "details": "..."}
    """
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    if os_type.lower() == "linux":
        cmd = _linux_client_management_command("status")
    else:
        cmd = _windows_powershell(
            'if (Test-Path C:\\smc\\smc_daemon.exe) { C:\\smc\\smc_daemon.exe --status } else { echo "NOT_FOUND" }'
        )

    try:
        result = host_execution._run_on_target(
            cmd, mode=mode, host=host, user=user, port=port,
            password=password, key_file=key_file, timeout=30,
        )
        output = result["stdout"].strip() if result["stdout"] else ""
        if "RUNNING" in output:
            return {"status": "RUNNING", "details": "SMC 客户端运行中"}
        elif "STOPPED" in output:
            return {"status": "STOPPED", "details": "SMC 客户端已停止"}
        elif "UNINSTALLED" in output:
            return {"status": "UNINSTALLED", "details": "SMC 守护服务未安装"}
        elif "NOT_FOUND" in output:
            return {"status": "NOT_FOUND", "details": "未找到 SMC 客户端，可能未安装"}
        else:
            return {"status": "UNKNOWN", "details": output or result["stderr"]}
    except FileNotFoundError:
        if mode == "ssh" and password and not key_file:
            return host_validation._ssh_dependency_missing_response(status="ERROR")
        return {"status": "ERROR", "error": "命令执行失败，请检查环境配置"}
    except Exception as e:
        return {"status": "ERROR", "error": str(e)}


def _client_running_result(message: str, output: str) -> dict:
    """Return the bounded recovery route shared by start and restart."""
    return {
        "status": "success",
        "message": message,
        "details": output,
        "next_operation": "wait_source",
        "next_operation_args": {
            "recovery_mode": True,
            "desired_states": ["Available", "Online"],
            "timeout": 180,
            "interval": 15,
        },
        "required_input": "Migration Registry 中已绑定的精确 source_id",
        "note": (
            "请补入精确 source_id 后调用 wait_source 有界等待迁移源上线；"
            "禁止自行拼接 sleep/timeout、命令串联或循环调用 get_source_detail。"
        ),
    }


def start_client(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
) -> dict:
    """启动 SMC 客户端（支持本地或远程）。"""
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    if os_type.lower() == "linux":
        cmd = _linux_client_management_command("start")
    else:
        cmd = _windows_powershell(
            'C:\\smc\\smc_daemon.exe --start; Start-Sleep 2; C:\\smc\\smc_daemon.exe --status'
        )

    try:
        result = host_execution._run_on_target(
            cmd, mode=mode, host=host, user=user, port=port,
            password=password, key_file=key_file, timeout=60,
        )
        output = result["stdout"].strip() if result["stdout"] else ""
        if "RUNNING" in output:
            return _client_running_result("SMC 客户端启动成功", output)
        elif "NOT_FOUND" in output:
            return {"status": "failed", "message": "未找到 SMC 客户端，需重新导入迁移源", "details": output}
        else:
            return {"status": "failed", "message": "启动后状态异常", "details": output or result["stderr"]}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def stop_client(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
) -> dict:
    """停止 SMC 客户端（支持本地或远程）。"""
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    if os_type.lower() == "linux":
        cmd = _linux_client_management_command("stop")
    else:
        cmd = _windows_powershell(
            'C:\\smc\\smc_daemon.exe --stop; Start-Sleep 2; C:\\smc\\smc_daemon.exe --status'
        )

    try:
        result = host_execution._run_on_target(
            cmd, mode=mode, host=host, user=user, port=port,
            password=password, key_file=key_file, timeout=60,
        )
        output = result["stdout"].strip() if result["stdout"] else ""
        if "STOPPED" in output:
            return {"status": "success", "message": "SMC 客户端停止成功", "details": output}
        elif "NOT_FOUND" in output:
            return {"status": "failed", "message": "未找到 SMC 客户端", "details": output}
        else:
            return {"status": "failed", "message": "停止后状态异常", "details": output or result["stderr"]}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def restart_client(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
    restart_reason: str = "source_recovery",
) -> dict:
    """重启 SMC 客户端（支持本地或远程）。"""
    if restart_reason not in {"source_recovery", "explicit_user_request"}:
        raise ValueError(
            "restart_reason 只能是 source_recovery 或 explicit_user_request。"
        )
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    if os_type.lower() == "linux":
        cmd = _linux_client_management_command("restart")
        try:
            result = host_execution._run_on_target(
                cmd, mode=mode, host=host, user=user, port=port,
                password=password, key_file=key_file, timeout=60,
            )
            output = result["stdout"].strip() if result["stdout"] else ""
            if "RUNNING" in output:
                return _client_running_result("SMC 客户端重启成功", output)
            if "NOT_FOUND" in output:
                return {
                    "status": "failed",
                    "message": "未找到 SMC 客户端，需重新导入迁移源",
                    "details": output,
                }
            return {
                "status": "failed",
                "message": "重启后状态异常",
                "details": output or result["stderr"],
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}

    stop_result = stop_client(host, user, port, password, key_file, os_type, mode)
    if stop_result["status"] not in ["success", "failed"]:
        return stop_result

    time.sleep(2)
    return start_client(host, user, port, password, key_file, os_type, mode)


def view_client_logs(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    lines: int = 50,
    mode: str = "ssh",
    log_type: str = "all",
) -> dict:
    """
    查看 SMC 客户端日志（支持本地或远程）。

    Args:
        lines:    查看最近多少行日志（默认 50）
        log_type: 日志类型（默认 all）
                  - all:    聚合主日志 + 崩溃/同步/中转辅助日志
                  - client: 主日志优先，.out 仅作 Linux 后台模式回退
                  - sync:   仅 sync.log（数据同步详情）
                  - error:  仅 sync.log.error.log（同步错误）
    """
    if mode not in {"local", "ssh"}:
        return {"status": "error", "error": "mode 仅支持 local/ssh"}
    access_scenario = "local_direct" if mode == "local" else "ssh_remote"
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    try:
        lines = max(1, min(int(lines), 2000))
    except (TypeError, ValueError):
        return {"status": "error", "error": "lines 必须是 1-2000 的整数"}
    if log_type not in {"all", "client", "sync", "error"}:
        return {"status": "error", "error": "log_type 仅支持 all/client/sync/error"}

    try:
        if mode == "local":
            discovered = client_logs._discover_local_client_logs(os_type=os_type)
            selected = client_logs._select_client_log_files(discovered["files"], log_type)
            if not selected:
                return client_logs._client_logs_not_found_result(
                    os_type, discovered["searched_locations"], access_scenario
                )
            sections = {
                str(path): client_logs._redact_client_log_text(client_logs._tail_text_file(path, lines, 30000))
                for path in selected
            }
            searched_locations = discovered["searched_locations"]
            log_directories = discovered["log_directories"]
        else:
            collected = client_logs._collect_remote_client_log_sections(
                host=host, user=user, port=port, password=password,
                key_file=key_file, os_type=os_type, lines=lines,
                log_type=log_type,
            )
            if collected.get("status") != "success":
                return collected
            sections = collected["sections"]
            searched_locations = collected["searched_locations"]
            log_directories = []

        success_markers = [
            "Import Source Server",
            "Successfully",
            "Successfully!",
        ]
        has_success = any(
            marker in content
            for content in sections.values()
            for marker in success_markers
        )
        formatted = client_logs._format_client_log_sections(sections)

        result = {
            "status": "success",
            "access_scenario": access_scenario,
            "lines": lines,
            "log_type": log_type,
            "analysis_scope": "bounded_tail_only",
            "can_prove_no_recent_error": False,
            "diagnosis_required_for_recent_errors": True,
            "diagnosis_command": "diagnose_client_logs",
            "diagnosis_guidance": (
                "该结果仅包含有限日志尾部，不能据此声称近期没有错误；"
                "涉及近期、间歇性或已恢复故障时必须继续调用 diagnose_client_logs。"
            ),
            "has_success_marker": has_success,
            "searched_locations": searched_locations,
            "log_directories": log_directories,
        }
        result.update(formatted)
        return result
    except Exception as e:
        result = {"status": "manual_action_required", "error": str(e)}
        result.update(client_logs._manual_log_access_contract(os_type, previous_access_scenario=access_scenario))
        return result


def uninstall_client(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
) -> dict:
    """
    卸载 SMC 客户端（支持本地或远程）。
    ⚠️ 警告：此操作会完全删除 SMC 客户端，关联的迁移源将离线！
    """
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    if os_type.lower() == "linux":
        cmd = (
            "/smc/smc_daemon --stop 2>/dev/null; "
            "/smc/smc_daemon --uninstall 2>/dev/null; "
            "rm -rf /smc; "
            "echo 'UNINSTALL_COMPLETE'"
        )
    else:
        cmd = (
            'C:\\smc\\smc_daemon.exe --stop 2>$null; '
            'C:\\smc\\smc_daemon.exe --uninstall 2>$null; '
            'Remove-Item -Recurse -Force C:\\smc 2>$null; '
            'echo "UNINSTALL_COMPLETE"'
        )

    try:
        result = host_execution._run_on_target(
            cmd, mode=mode, host=host, user=user, port=port,
            password=password, key_file=key_file, timeout=60,
        )
        output = result["stdout"].strip() if result["stdout"] else ""
        if "UNINSTALL_COMPLETE" in output:
            return {"status": "success", "message": "SMC 客户端已卸载", "warning": "关联的迁移源将在控制台显示为离线"}
        else:
            return {"status": "partial", "message": "卸载命令已执行，请手动确认", "details": output}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def _windows_powershell(script: str) -> str:
    # A fixed script must arrive unchanged through either cmd.exe or a PowerShell SSH shell.
    encoded = base64.b64encode(script.strip().encode("utf-16le")).decode("ascii")
    return "powershell -NoProfile -NonInteractive -OutputFormat Text -EncodedCommand " + encoded


_WINDOWS_DNS_REPAIR = _windows_powershell(r"""
$ErrorActionPreference = 'Stop'
function Test-SmcDns {
    return [bool](@(Resolve-DnsName smc.aliyuncs.com -Type A -DnsOnly -ErrorAction SilentlyContinue | Where-Object IPAddress).Count)
}
if (Test-SmcDns) { 'DNS_READY'; exit 0 }
$up = @(Get-NetAdapter | Where-Object Status -eq 'Up')
if ($up.Count -ne 1) { 'DNS_INTERFACE_AMBIGUOUS'; exit 0 }
$nic = $up[0]
$idx = $nic.ifIndex
$policy = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient'
$mdm = 'HKLM:\SOFTWARE\Microsoft\Provisioning\OMADM\Accounts'
if ((Test-Path -LiteralPath $policy) -or (Get-CimInstance Win32_ComputerSystem).PartOfDomain -ne $false -or
    ((Test-Path -LiteralPath $mdm) -and @(Get-ChildItem -LiteralPath $mdm).Count) -or @(Get-DnsClientNrptPolicy -Effective).Count) {
    'DNS_MANAGED'; exit 0
}
$iface = 'HKLM:\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\' + ([guid]$nic.InterfaceGuid).ToString('B')
function Get-StaticDns { (Get-ItemProperty -LiteralPath $iface).NameServer -split '[,\s]+' | Where-Object { $_ } }
function Test-StaticInterface { [string](Get-NetIPInterface -InterfaceIndex $idx -AddressFamily IPv4).Dhcp -eq 'Disabled' }
function Get-IPv4Dns { Get-DnsClientServerAddress -InterfaceIndex $idx -AddressFamily IPv4 }
$config = Get-IPv4Dns
$old = @($config.ServerAddresses)
if (!$old.Count -or ($old -join ',') -ne ((Get-StaticDns) -join ',') -or !(Test-StaticInterface)) { 'DNS_MANAGED'; exit 0 }
if ($old -contains '223.5.5.5') { 'DNS_UNRESOLVED'; exit 0 }
$expected = $old + @('223.5.5.5')
'DNS_WRITE_STARTED'
try {
    Set-DnsClientServerAddress -InputObject $config -ServerAddresses $expected
    if (((Get-IPv4Dns).ServerAddresses -join ',') -eq ($expected -join ',') -and (Test-SmcDns)) {
        'DNS_REPAIR_VERIFIED'; exit 0
    }
} catch { Write-Warning $_.Exception.Message }

# Restore only while this adapter still has the static configuration we wrote.
try {
    $current = Get-IPv4Dns
    if (!(Test-StaticInterface) -or ($current.ServerAddresses -join ',') -ne ((Get-StaticDns) -join ',')) { exit 0 }
    if (($current.ServerAddresses -join ',') -eq ($expected -join ',')) {
        try { Set-DnsClientServerAddress -InputObject $current -ServerAddresses $old } catch { Write-Warning $_.Exception.Message }
        $current = Get-IPv4Dns
    }
    if (($current.ServerAddresses -join ',') -eq ($old -join ',') -and ((Get-StaticDns) -join ',') -eq ($old -join ',')) {
        'DNS_RESTORED'
    }
} catch { Write-Warning $_.Exception.Message }
""")


def _repair_windows_dns(target_args: dict) -> dict:
    try:
        execution = host_execution._run_on_target(_WINDOWS_DNS_REPAIR, **target_args)
    except subprocess.TimeoutExpired:
        execution = {"returncode": None, "stdout": "", "stderr": "Windows DNS repair timed out."}
    markers = set(execution["stdout"].splitlines())
    wrote = "DNS_WRITE_STARTED" in markers
    verified = execution["returncode"] == 0 and (
        "DNS_REPAIR_VERIFIED" in markers if wrote else "DNS_READY" in markers
    )
    result = {
        "fix_type": "fix_dns", "execution": _repair_result_excerpt(execution),
        "changed": wrote and verified,
        "postcondition_verified": verified,
    }
    restored = execution["returncode"] == 0 and wrote and "DNS_RESTORED" in markers
    if not verified and not restored and (wrote or execution["returncode"] in {None, 255}):
        reason = "DNS_ROLLBACK_UNVERIFIED"
        return dict(result, changed=None, status="failed", error_code=reason, retryable=False,
                    error="无法确认目标网卡的最终 DNS 配置，请在源机核对后再处理。",
                    next_step=_repair_next_step(reason))
    if verified:
        return dict(result, status="success", idempotent_replay=not wrote,
                    next_operation="return_to_diagnosis",
                    next_step=_repair_next_step("REPAIR_POSTCONDITION_VERIFIED"))
    reason = "REPAIR_POSTCHECK_FAILED" if wrote else "REPAIR_PRECHECK_FAILED"
    detail = "Windows DNS 检查未通过，请检查源机 DNS 解析。"
    for marker, message in (
        ("DNS_INTERFACE_AMBIGUOUS", "无法唯一确定目标网卡，已保留 DNS 配置。"),
        ("DNS_MANAGED", "DNS 由 DHCP、策略或其他配置管理，已保留原配置。"),
        ("DNS_UNRESOLVED", "已配置备用 DNS，但 SMC 域名仍无法解析。"),
        ("DNS_RESTORED", "修复未通过验证，已核对目标网卡的 DNS 配置与原配置一致。"),
    ):
        if marker in markers:
            reason, detail = marker, message
            break
    return dict(result, status="failed", error_code=reason, error=detail,
                retryable=False, next_step=_repair_next_step(reason))


_REPAIR_FIX_TYPES = {
    "clear_snapshots": {
        "description": "清理源端快照/快照残留",
        "linux": {
            "precheck": (
                "for tool in /smc/go2aliyun_client*/Check/client_check; do "
                "[ -f \"$tool\" ] || continue; printf '%s\\n' SNAPSHOT_TOOL_READY; exit 0; "
                "done; printf '%s\\n' SNAPSHOT_TOOL_MISSING"
            ),
            "precheck_states": {
                "SNAPSHOT_TOOL_READY": "required",
                "SNAPSHOT_TOOL_MISSING": "not_applicable",
            },
            "mutate": (
                "for tool in /smc/go2aliyun_client*/Check/client_check; do "
                "[ -f \"$tool\" ] || continue; tool_dir=${tool%/*}; "
                "cd \"$tool_dir\" || exit 1; ./client_check --ssclear smcss; exit $?; "
                "done; exit 127"
            ),
            # client_check 没有只读查询接口；再次执行其幂等清理并要求零退出，
            # 是此操作唯一可确定的工具级后置条件。
            "postcheck": (
                "for tool in /smc/go2aliyun_client*/Check/client_check; do "
                "[ -f \"$tool\" ] || continue; tool_dir=${tool%/*}; "
                "cd \"$tool_dir\" || exit 1; ./client_check --ssclear smcss; exit $?; "
                "done; exit 127"
            ),
            "postcheck_mode": "exit_zero",
            "verification_kind": "idempotent_operation",
        },
        "windows": {
            "precheck": _windows_powershell(
                "$count=@(Get-CimInstance Win32_ShadowCopy -ErrorAction Stop).Count; "
                "if($count -eq 0){Write-Output 'SNAPSHOTS_ABSENT'}"
                "else{Write-Output 'SNAPSHOTS_PRESENT'}"
            ),
            "precheck_states": {
                "SNAPSHOTS_ABSENT": "satisfied",
                "SNAPSHOTS_PRESENT": "blocked",
            },
            "blocked_reason": "REPAIR_SNAPSHOT_OWNERSHIP_UNKNOWN",
            "blocked_message": "检测到 Windows VSS 快照，无法确认归属。已保留全部快照。",
            "verification_kind": "state_check",
        },
    },
    "install_rsync": {
        "description": "安装 rsync 依赖",
        "linux": {
            "precheck": (
                "if command -v rsync >/dev/null 2>&1 && rsync --version >/dev/null 2>&1; "
                "then printf '%s\\n' RSYNC_READY; else printf '%s\\n' RSYNC_MISSING; fi"
            ),
            "precheck_states": {"RSYNC_READY": "satisfied", "RSYNC_MISSING": "required"},
            "mutate": (
                "if command -v yum >/dev/null 2>&1; then yum install -y rsync; "
                "elif command -v apt-get >/dev/null 2>&1; then apt-get install -y rsync; "
                "else printf '%s\\n' PACKAGE_MANAGER_NOT_FOUND >&2; exit 127; fi"
            ),
            "postcheck": (
                "if command -v rsync >/dev/null 2>&1 && rsync --version >/dev/null 2>&1; "
                "then printf '%s\\n' RSYNC_READY; else printf '%s\\n' RSYNC_MISSING; fi"
            ),
            "postcheck_marker": "RSYNC_READY",
            "verification_kind": "state_check",
        },
    },
    "restore_rsync_execute": {
        "description": "恢复受信任 rsync 系统程序的执行权限",
        "linux": {
            "precheck": (
                "if [ ! -f /usr/bin/rsync ] || [ -L /usr/bin/rsync ]; then printf '%s\\n' RSYNC_PATH_UNTRUSTED; "
                "elif [ \"$(stat -c '%U:%G' /usr/bin/rsync 2>/dev/null)\" != root:root ]; then printf '%s\\n' RSYNC_OWNER_UNTRUSTED; "
                "elif [ -x /usr/bin/rsync ]; then printf '%s\\n' RSYNC_READY; "
                "else printf '%s\\n' RSYNC_NEEDS_EXECUTE; fi"
            ),
            "precheck_states": {
                "RSYNC_READY": "satisfied",
                "RSYNC_NEEDS_EXECUTE": "required",
                "RSYNC_PATH_UNTRUSTED": "blocked",
                "RSYNC_OWNER_UNTRUSTED": "blocked",
            },
            "mutate": (
                "if [ ! -f /usr/bin/rsync ] || [ -L /usr/bin/rsync ]; then exit 2; fi; "
                "[ \"$(stat -c '%U:%G' /usr/bin/rsync 2>/dev/null)\" = root:root ] || exit 3; "
                "chmod 0755 -- /usr/bin/rsync"
            ),
            "postcheck": (
                "if [ ! -f /usr/bin/rsync ] || [ -L /usr/bin/rsync ]; then printf '%s\\n' RSYNC_PATH_UNTRUSTED; "
                "elif [ \"$(stat -c '%U:%G' /usr/bin/rsync 2>/dev/null)\" != root:root ]; then printf '%s\\n' RSYNC_OWNER_UNTRUSTED; "
                "elif [ -x /usr/bin/rsync ]; then printf '%s\\n' RSYNC_READY; "
                "else printf '%s\\n' RSYNC_NEEDS_EXECUTE; fi"
            ),
            "postcheck_marker": "RSYNC_READY",
            "verification_kind": "state_check",
        },
    },
    "restore_ssh_execute": {
        "description": "恢复受信任 ssh 系统程序的执行权限",
        "linux": {
            "precheck": (
                "if [ ! -f /usr/bin/ssh ] || [ -L /usr/bin/ssh ]; then printf '%s\\n' SSH_PATH_UNTRUSTED; "
                "elif [ \"$(stat -c '%U:%G' /usr/bin/ssh 2>/dev/null)\" != root:root ]; then printf '%s\\n' SSH_OWNER_UNTRUSTED; "
                "elif [ -x /usr/bin/ssh ]; then printf '%s\\n' SSH_READY; "
                "else printf '%s\\n' SSH_NEEDS_EXECUTE; fi"
            ),
            "precheck_states": {
                "SSH_READY": "satisfied",
                "SSH_NEEDS_EXECUTE": "required",
                "SSH_PATH_UNTRUSTED": "blocked",
                "SSH_OWNER_UNTRUSTED": "blocked",
            },
            "mutate": (
                "if [ ! -f /usr/bin/ssh ] || [ -L /usr/bin/ssh ]; then exit 2; fi; "
                "[ \"$(stat -c '%U:%G' /usr/bin/ssh 2>/dev/null)\" = root:root ] || exit 3; "
                "chmod 0755 -- /usr/bin/ssh"
            ),
            "postcheck": (
                "if [ ! -f /usr/bin/ssh ] || [ -L /usr/bin/ssh ]; then printf '%s\\n' SSH_PATH_UNTRUSTED; "
                "elif [ \"$(stat -c '%U:%G' /usr/bin/ssh 2>/dev/null)\" != root:root ]; then printf '%s\\n' SSH_OWNER_UNTRUSTED; "
                "elif [ -x /usr/bin/ssh ]; then printf '%s\\n' SSH_READY; "
                "else printf '%s\\n' SSH_NEEDS_EXECUTE; fi"
            ),
            "postcheck_marker": "SSH_READY",
            "verification_kind": "state_check",
        },
    },
    "disable_selinux": {
        "description": "将 SELinux 调整为非 enforcing（仅 Linux）",
        "linux": {
            "precheck": (
                "if ! command -v getenforce >/dev/null 2>&1; then printf '%s\\n' SELINUX_NOT_APPLICABLE; "
                "else state=$(getenforce 2>/dev/null); "
                "if [ \"$state\" != Enforcing ] && ! grep -Eq '^SELINUX=enforcing([[:space:]]|$)' /etc/selinux/config 2>/dev/null; "
                "then printf '%s\\n' SELINUX_READY; else printf '%s\\n' SELINUX_NEEDS_CHANGE; fi; fi"
            ),
            "precheck_states": {
                "SELINUX_READY": "satisfied",
                "SELINUX_NEEDS_CHANGE": "required",
                "SELINUX_NOT_APPLICABLE": "not_applicable",
            },
            "mutate": (
                "command -v getenforce >/dev/null 2>&1 || exit 3; "
                "state=$(getenforce 2>/dev/null); [ \"$state\" != Enforcing ] || setenforce 0; "
                "if [ -f /etc/selinux/config ]; then "
                "sed -i 's/^SELINUX=enforcing/SELINUX=permissive/' /etc/selinux/config; fi"
            ),
            "postcheck": (
                "if ! command -v getenforce >/dev/null 2>&1; then printf '%s\\n' SELINUX_NOT_APPLICABLE; "
                "else state=$(getenforce 2>/dev/null); "
                "if [ \"$state\" != Enforcing ] && ! grep -Eq '^SELINUX=enforcing([[:space:]]|$)' /etc/selinux/config 2>/dev/null; "
                "then printf '%s\\n' SELINUX_READY; else printf '%s\\n' SELINUX_NEEDS_CHANGE; fi; fi"
            ),
            "postcheck_marker": "SELINUX_READY",
            "verification_kind": "state_check",
        },
    },
    "fix_dns": {
        "description": "修复 DNS 配置（添加 223.5.5.5）",
        "linux": {
            "precheck": (
                "if grep -Eq '^[[:space:]]*nameserver[[:space:]]+223\\.5\\.5\\.5([[:space:]]|$)' /etc/resolv.conf 2>/dev/null; "
                "then printf '%s\\n' DNS_READY; else printf '%s\\n' DNS_NEEDS_CHANGE; fi"
            ),
            "precheck_states": {"DNS_READY": "satisfied", "DNS_NEEDS_CHANGE": "required"},
            "mutate": "printf '%s\\n' 'nameserver 223.5.5.5' >> /etc/resolv.conf",
            "postcheck": (
                "if grep -Eq '^[[:space:]]*nameserver[[:space:]]+223\\.5\\.5\\.5([[:space:]]|$)' /etc/resolv.conf 2>/dev/null; "
                "then printf '%s\\n' DNS_READY; else printf '%s\\n' DNS_NEEDS_CHANGE; fi"
            ),
            "postcheck_marker": "DNS_READY",
            "verification_kind": "state_check",
        },
        "windows": {"handler": _repair_windows_dns},
    },
    "install_grub_modules": {
        "description": "安装 GRUB2 引导模块",
        "linux": {
            "precheck": (
                "if find /usr/lib/grub /usr/lib/grub2 -type f -name '*.mod' -print -quit 2>/dev/null | grep -q .; "
                "then printf '%s\\n' GRUB_MODULES_READY; else printf '%s\\n' GRUB_MODULES_MISSING; fi"
            ),
            "precheck_states": {
                "GRUB_MODULES_READY": "satisfied",
                "GRUB_MODULES_MISSING": "required",
            },
            "mutate": (
                "if command -v yum >/dev/null 2>&1; then yum install -y 'grub2-*-modules'; "
                "elif command -v apt-get >/dev/null 2>&1; then apt-get install -y grub-pc-bin; "
                "else printf '%s\\n' PACKAGE_MANAGER_NOT_FOUND >&2; exit 127; fi"
            ),
            "postcheck": (
                "if find /usr/lib/grub /usr/lib/grub2 -type f -name '*.mod' -print -quit 2>/dev/null | grep -q .; "
                "then printf '%s\\n' GRUB_MODULES_READY; else printf '%s\\n' GRUB_MODULES_MISSING; fi"
            ),
            "postcheck_marker": "GRUB_MODULES_READY",
            "verification_kind": "state_check",
        },
    },
}


def _repair_result_excerpt(result: Dict[str, Any]) -> Dict[str, Any]:
    """Return bounded diagnostic context without using it as success evidence."""
    stdout = str(result.get("stdout") or "").strip()
    stderr = str(result.get("stderr") or "").strip()
    return {
        "returncode": result.get("returncode", -1),
        "stdout": stdout[-2000:],
        "stderr": stderr[-500:],
    }


def _repair_output_markers(result: Dict[str, Any]) -> set:
    output = str(result.get("stdout") or "")
    return {line.strip() for line in output.splitlines() if line.strip()}


def _repair_next_step(reason_code: str) -> Dict[str, Any]:
    return {
        "kind": "workflow_route",
        "name": "stage_6_diagnosis",
        "required_input": {},
        "reason_code": reason_code,
    }


def repair_source(
    fix_type: str,
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
) -> dict:
    """
    执行预定义的故障修复操作。

    替代 AI Agent 直接执行 yum/apt/setenforce 等裸 shell 命令。
    fix_type 必须在预定义枚举中，每个修复命令为固定字符串（规范 §1.3.1）。

    Args:
        fix_type: 修复类型，可选值：
            clear_snapshots     — 清理快照残留
            install_rsync       — 安装 rsync
            restore_rsync_execute — 恢复受信任 rsync 系统程序执行权限（S2_R126）
            restore_ssh_execute — 恢复受信任 ssh 系统程序执行权限（S2_R14）
            disable_selinux     — 关闭 SELinux
            fix_dns             — 修复 DNS 解析
            install_grub_modules — 安装 GRUB2 模块
        mode:     "ssh"（远程，需提供 host）或 "local"（本机）

    Returns:
        结构化的前置检查、执行和后置条件结果。成功只由检查结果或真实退出码证明。
    """
    if fix_type not in _REPAIR_FIX_TYPES:
        allowed = ", ".join(sorted(_REPAIR_FIX_TYPES.keys()))
        return {
            "status": "error",
            "error_code": "REPAIR_INPUT_INVALID",
            "retryable": False,
            "error": f"无效的 fix_type: {fix_type!r}。允许值: {allowed}",
            "next_step": _repair_next_step("REPAIR_INPUT_INVALID"),
        }

    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    normalized_os = os_type.lower()
    repair_spec = _REPAIR_FIX_TYPES[fix_type]
    desc = repair_spec["description"]
    platform_spec = repair_spec.get(normalized_os)
    if normalized_os not in {"linux", "windows"}:
        return {
            "status": "error",
            "fix_type": fix_type,
            "error_code": "REPAIR_OS_TYPE_INVALID",
            "retryable": False,
            "error": f"不支持的 os_type: {os_type!r}",
            "next_step": _repair_next_step("REPAIR_OS_TYPE_INVALID"),
        }
    if not platform_spec:
        return {
            "status": "skipped",
            "fix_type": fix_type,
            "outcome": "not_applicable",
            "reason_code": "REPAIR_NOT_APPLICABLE",
            "retryable": False,
            "message": f"{desc}：不适用于 {normalized_os} 系统",
            "next_step": _repair_next_step("REPAIR_NOT_APPLICABLE"),
        }

    runtime_logging.log.info(f"[repair_source] 执行修复: fix_type={fix_type}, os_type={os_type}, mode={mode}")

    # SSH 模式下校验输入
    if mode == "ssh":
        if not host:
            return {
                "status": "error", "error_code": "REPAIR_CONNECTION_INVALID",
                "retryable": False, "error": "SSH 模式需要提供 host 参数",
                "next_step": _repair_next_step("REPAIR_CONNECTION_INVALID"),
            }
        if not migration_constants._HOST_PATTERN.match(host):
            return {
                "status": "error", "error_code": "REPAIR_CONNECTION_INVALID",
                "retryable": False, "error": f"host 含非法字符: {host!r}",
                "next_step": _repair_next_step("REPAIR_CONNECTION_INVALID"),
            }
        if not migration_constants._USER_PATTERN.match(user):
            return {
                "status": "error", "error_code": "REPAIR_CONNECTION_INVALID",
                "retryable": False, "error": f"user 不符合规范: {user!r}",
                "next_step": _repair_next_step("REPAIR_CONNECTION_INVALID"),
            }

    try:
        target_args = {
            "mode": mode, "host": host, "user": user, "port": port,
            "password": password, "key_file": key_file, "timeout": 120,
        }
        if "handler" in platform_spec:
            return platform_spec["handler"](target_args)
        precheck = host_execution._run_on_target(
            platform_spec["precheck"], **target_args,
        )
        precheck_excerpt = _repair_result_excerpt(precheck)
        if precheck_excerpt["returncode"] != 0:
            return {
                "status": "failed", "fix_type": fix_type, "description": desc,
                "error_code": "REPAIR_PRECHECK_FAILED", "retryable": True,
                "precondition": precheck_excerpt,
                "next_step": _repair_next_step("REPAIR_PRECHECK_FAILED"),
            }

        markers = _repair_output_markers(precheck)
        states = {state for marker, state in platform_spec["precheck_states"].items() if marker in markers}
        precheck_state = states.pop() if len(states) == 1 else "unknown"
        precheck_excerpt["state"] = precheck_state

        if precheck_state == "satisfied":
            return {
                "status": "success", "fix_type": fix_type, "description": desc,
                "changed": False, "idempotent_replay": True,
                "postcondition_verified": True,
                "verification_kind": platform_spec.get("verification_kind", "state_check"),
                "precondition": precheck_excerpt,
                "next_operation": "return_to_diagnosis",
                "next_step": _repair_next_step("REPAIR_ALREADY_SATISFIED"),
            }
        if precheck_state == "not_applicable":
            return {
                "status": "skipped", "fix_type": fix_type, "description": desc,
                "outcome": "not_applicable", "reason_code": "REPAIR_NOT_APPLICABLE",
                "retryable": False, "changed": False,
                "postcondition_verified": False, "precondition": precheck_excerpt,
                "next_step": _repair_next_step("REPAIR_NOT_APPLICABLE"),
            }
        if precheck_state != "required":
            blocked = platform_spec if precheck_state == "blocked" else {}
            reason = blocked.get("blocked_reason", "REPAIR_PRECONDITION_FAILED")
            return {
                "status": "failed", "fix_type": fix_type, "description": desc,
                "error_code": reason, "retryable": False,
                "error": blocked.get("blocked_message", desc),
                "changed": False, "postcondition_verified": False,
                "precondition": precheck_excerpt,
                "next_step": _repair_next_step(reason),
            }

        execution = host_execution._run_on_target(
            platform_spec["mutate"], **target_args,
        )
        execution_excerpt = _repair_result_excerpt(execution)
        if execution_excerpt["returncode"] != 0:
            return {
                "status": "failed", "fix_type": fix_type, "description": desc,
                "os_type": normalized_os,
                "error_code": "REPAIR_EXECUTION_FAILED", "retryable": True,
                "changed": False, "postcondition_verified": False,
                "precondition": precheck_excerpt, "execution": execution_excerpt,
                "next_step": _repair_next_step("REPAIR_EXECUTION_FAILED"),
            }

        postcheck = host_execution._run_on_target(
            platform_spec["postcheck"], **target_args,
        )
        postcheck_excerpt = _repair_result_excerpt(postcheck)
        postcheck_ok = postcheck_excerpt["returncode"] == 0
        if platform_spec.get("postcheck_mode") != "exit_zero":
            postcheck_ok = postcheck_ok and (
                platform_spec["postcheck_marker"] in _repair_output_markers(postcheck)
            )
        postcheck_excerpt["verified"] = postcheck_ok
        if not postcheck_ok:
            return {
                "status": "failed", "fix_type": fix_type, "description": desc,
                "os_type": normalized_os,
                "error_code": "REPAIR_POSTCHECK_FAILED", "retryable": True,
                "changed": True, "postcondition_verified": False,
                "precondition": precheck_excerpt, "execution": execution_excerpt,
                "postcondition": postcheck_excerpt,
                "next_step": _repair_next_step("REPAIR_POSTCHECK_FAILED"),
            }

        runtime_logging.log.info(f"[repair_source] 修复完成并通过后置验证: fix_type={fix_type}")
        return {
            "status": "success", "fix_type": fix_type, "description": desc,
            "os_type": normalized_os,
            "changed": True, "idempotent_replay": False,
            "postcondition_verified": True,
            "verification_kind": platform_spec.get("verification_kind", "state_check"),
            "precondition": precheck_excerpt, "execution": execution_excerpt,
            "postcondition": postcheck_excerpt,
            "next_operation": "return_to_diagnosis",
            "next_step": _repair_next_step("REPAIR_POSTCONDITION_VERIFIED"),
        }

    except FileNotFoundError:
        return host_validation._ssh_dependency_missing_response()
    except Exception as e:
        return {
            "status": "error", "fix_type": fix_type,
            "error_code": "REPAIR_RUNTIME_ERROR", "retryable": True,
            "error": str(e), "next_step": _repair_next_step("REPAIR_RUNTIME_ERROR"),
        }


def inspect_client(mode: str = "local", os_type: Optional[str] = None,
                   lines: int = 30, include_config: bool = True) -> dict:
    """结构化巡检本地 SMC 客户端目录、配置与最新日志。"""
    if mode != "local":
        return {"status": "error", "error": "inspect_client 当前仅支持 mode=local；远程日志请使用 view_client_logs"}

    os_type = os_type or ("windows" if sys.platform == "win32" else "linux")
    lines = max(1, min(int(lines), 200))
    discovered = client_logs._discover_local_client_logs(os_type)
    log_files = discovered["files"]
    client_paths = [Path(path).parent for path in discovered["log_directories"]]
    client_dirs = [str(path) for path in client_paths]
    config_files = [path / "user_config.json" for path in client_paths if (path / "user_config.json").is_file()]

    config = None
    latest_config = max(config_files, key=lambda p: p.stat().st_mtime, default=None) if config_files else None
    if include_config and latest_config:
        try:
            config = redaction._redact_client_config(
                json.loads(
                    latest_config.read_text(
                        encoding="utf-8",
                        errors="replace",
                    )
                )
            )
        except Exception as e:
            config = {"error": f"配置解析失败: {e}"}

    latest_logs = []
    for log_path in sorted(log_files, key=lambda p: p.stat().st_mtime, reverse=True)[:5]:
        latest_logs.append({
            "path": str(log_path),
            "size_bytes": log_path.stat().st_size,
            "tail": client_logs._tail_text_file(log_path, lines=lines),
        })

    return {
        "status": "success",
        "os_type": os_type,
        "searched_locations": discovered["searched_locations"],
        "log_directories": discovered["log_directories"],
        "client_dirs": client_dirs,
        "config_path": str(latest_config) if latest_config else None,
        "config": config,
        "latest_logs": latest_logs,
    }
