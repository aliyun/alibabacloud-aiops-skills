"""Source analysis: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import sys
import math
import subprocess
from typing import Optional, Dict, Any
import runtime_logging
import host_validation
import host_execution
import display_helpers
import registry_bridge
import migration_common
import source_api


def _classify_ssh_failure(returncode: int, stderr: str) -> dict:
    """Classify SSH failures without exposing credentials or suggesting raw commands."""
    stderr_lower = stderr.lower()
    if "connection refused" in stderr_lower:
        reason_code = "ssh_connection_refused"
        category = "connection_refused"
        message = "目标主机拒绝了当前 SSH 端口的连接，尚未进入身份认证阶段，不能据此判断密码错误。"
        checks = [
            "确认保存的 SSH 端口是否正确",
            "通过源服务器控制台确认 SSH 服务已启动并监听该端口",
            "确认安全组和主机防火墙允许来自 SMCClaw 主机的访问",
        ]
        authentication_attempted = False
    elif "timed out" in stderr_lower or "timeout" in stderr_lower:
        reason_code = "ssh_connection_timeout"
        category = "connection_timeout"
        message = "SSH 连接在超时前没有收到响应，尚未进入身份认证阶段。"
        checks = [
            "确认目标地址和 SSH 端口是否正确",
            "确认安全组、路由和主机防火墙允许访问",
            "若网络暂时无法打通，改用手工执行统一导入脚本",
        ]
        authentication_attempted = False
    elif "no route to host" in stderr_lower or "network is unreachable" in stderr_lower:
        reason_code = "ssh_network_unreachable"
        category = "network_unreachable"
        message = "SMCClaw 主机当前没有到目标服务器的可用网络路径。"
        checks = [
            "确认目标地址、VPC 路由和网络互通配置",
            "确认安全组和主机防火墙策略",
            "若网络无法打通，改用手工执行统一导入脚本",
        ]
        authentication_attempted = False
    elif "could not resolve hostname" in stderr_lower or "name or service not known" in stderr_lower:
        reason_code = "ssh_host_resolution_failed"
        category = "host_resolution_failed"
        message = "目标主机名无法解析，尚未发起 SSH 身份认证。"
        checks = ["确认保存的主机名或 IP 地址是否正确", "必要时改用可达的 IP 地址"]
        authentication_attempted = False
    elif (
        "permission denied" in stderr_lower
        or "authentication failed" in stderr_lower
    ):
        reason_code = "ssh_authentication_failed"
        category = "authentication_failed"
        message = "已连接到 SSH 服务，但用户名、密码或私钥未通过身份认证。"
        checks = [
            "确认保存的 SSH 用户名是否正确",
            "确认密码或私钥仍然有效",
            "更新凭据后仅重试原始 launcher 操作一次",
        ]
        authentication_attempted = True
    elif "host key verification failed" in stderr_lower:
        reason_code = "ssh_host_key_verification_failed"
        category = "host_key_verification_failed"
        message = "目标服务器的 SSH 主机密钥校验未通过。"
        checks = ["通过可信渠道核对目标服务器身份和主机密钥变更"]
        authentication_attempted = False
    elif "connection closed" in stderr_lower or "connection reset" in stderr_lower:
        reason_code = "ssh_connection_closed"
        category = "connection_closed"
        message = "SSH 连接建立过程中被远端关闭。"
        checks = ["确认 SSH 服务策略、并发限制和来源访问限制"]
        authentication_attempted = False
    else:
        reason_code = "ssh_connection_failed"
        category = "unknown"
        message = "SSH 连接失败，未能可靠判断失败阶段。"
        checks = ["确认目标地址、端口、用户名和网络策略", "必要时改用手工执行统一导入脚本"]
        authentication_attempted = None

    return {
        "error_code": "ssh_connection_failed",
        "reason_code": reason_code,
        "failure_category": category,
        "message": message,
        "authentication_attempted": authentication_attempted,
        "recommended_checks": checks,
    }


def _ssh_diagnosis_terminal_result(
    result: Dict[str, Any],
    *,
    language: str,
    retry_exhausted: bool,
) -> Dict[str, Any]:
    """Attach the sole user-visible SSH diagnosis message to safe evidence."""
    status = str(result.get("status") or "error")
    connection = result.get("connection")
    connection = connection if isinstance(connection, dict) else {}
    context = result.get("smcclaw_context")
    context = context if isinstance(context, dict) else {}
    missing = "未采集" if language == "zh-CN" else "Not captured"
    record_id = display_helpers._sanitize_markdown_cell(
        result.get("connection_record_id"),
        missing,
    )
    address = (
        f"{display_helpers._sanitize_markdown_cell(connection.get('host'), missing)}:"
        f"{display_helpers._sanitize_markdown_cell(connection.get('port'), missing)}"
    )
    user = display_helpers._sanitize_markdown_cell(connection.get("user"), missing)
    source_address = display_helpers._sanitize_markdown_cell(
        context.get("private_ipv4"),
        missing,
    )
    authentication_attempted = result.get("authentication_attempted")
    if authentication_attempted is True:
        auth_reached = "是" if language == "zh-CN" else "Yes"
    elif authentication_attempted is False:
        auth_reached = "否" if language == "zh-CN" else "No"
    else:
        auth_reached = "未知" if language == "zh-CN" else "Unknown"

    if status == "unsupported":
        agent_platform = display_helpers._sanitize_markdown_cell(
            result.get("agent_platform"),
            missing,
        )
        source_os = display_helpers._sanitize_markdown_cell(result.get("source_os"), missing)
        unsupported_reason_code = str(result.get("reason_code") or "")
        if language == "zh-CN":
            reason = (
                "Windows Agent 没有受支持的自动 SSH 路径。"
                if unsupported_reason_code == "windows_agent_unsupported"
                else "Windows 迁移源没有受支持的默认 SSH 导入路径。"
            )
        else:
            reason = (
                "A Windows Agent has no supported automatic SSH path."
                if unsupported_reason_code == "windows_agent_unsupported"
                else "A Windows source has no supported default SSH import path."
            )
        if language == "zh-CN":
            message = "\n".join([
                "### 当前场景不支持自动 SSH",
                "",
                "| 项目 | 结果 |",
                "|---|---|",
                f"| Agent 环境 / 迁移源系统 / 远程服务器 | {agent_platform} / {source_os} / {address} |",
                f"| 限制原因 | {reason} |",
                "| 自动连接 / 替代方式 | 不支持 / 手工执行统一导入脚本 |",
                "| 下一步 | 选择手工导入；无需提供 SSH 凭据 |",
            ])
        else:
            message = "\n".join([
                "### Automatic SSH Is Unsupported for This Scenario",
                "",
                "| Item | Result |",
                "|---|---|",
                f"| Agent environment / source OS / remote server | {agent_platform} / {source_os} / {address} |",
                f"| Restriction reason | {reason} |",
                "| Automatic connection / alternative | Unsupported / manually run the unified import script |",
                "| Next | Choose manual import; no SSH credential is required |",
            ])
    elif status == "ready":
        if language == "zh-CN":
            message = "\n".join([
                "### SSH 连接诊断",
                "",
                "| 项目 | 结果 |",
                "|---|---|",
                f"| 连接记录 / 地址 | {record_id} / {address} |",
                f"| 用户 / 认证方式 | {user} / {display_helpers._sanitize_markdown_cell(connection.get('auth_type'), missing)} |",
                "| 连接与身份认证 | 成功 |",
                f"| Agent 来源地址 | {source_address} |",
                "| 下一步 | 重试原始受控操作一次 |",
            ])
        else:
            message = "\n".join([
                "### SSH Connection Diagnosis",
                "",
                "| Item | Result |",
                "|---|---|",
                f"| Connection record / address | {record_id} / {address} |",
                f"| User / authentication method | {user} / {display_helpers._sanitize_markdown_cell(connection.get('auth_type'), missing)} |",
                "| Connection and authentication | Successful |",
                f"| Agent source address | {source_address} |",
                "| Next | Retry the original controlled operation once |",
            ])
    else:
        reason_code = str(result.get("reason_code") or result.get("error_code") or "ssh_connection_failed")
        localized_reasons = {
            "ssh_connection_refused": ("目标 SSH 端口拒绝连接，尚未进入身份认证。", "The target SSH port refused the connection before authentication."),
            "ssh_connection_timeout": ("SSH 连接超时，尚未进入身份认证。", "The SSH connection timed out before authentication."),
            "ssh_network_unreachable": ("当前没有到目标服务器的可用网络路径。", "No network path to the target server is currently available."),
            "ssh_host_resolution_failed": ("目标主机名无法解析。", "The target host name could not be resolved."),
            "ssh_authentication_failed": ("已到达 SSH 服务，但身份认证失败。", "The SSH service was reached, but authentication failed."),
            "ssh_host_key_verification_failed": ("SSH 主机密钥校验失败。", "SSH host-key verification failed."),
            "ssh_connection_closed": ("SSH 连接建立过程中被远端关闭。", "The remote side closed the SSH connection during setup."),
            "ssh_client_dependency_missing": ("当前 Agent 缺少受控密码 SSH 依赖。", "The current Agent lacks the controlled password-SSH dependency."),
            "ssh_connection_failed": ("SSH 连接失败，无法可靠判断失败阶段。", "The SSH connection failed and the stage could not be classified reliably."),
        }
        reason_pair = localized_reasons.get(
            reason_code,
            localized_reasons["ssh_connection_failed"],
        )
        checks = result.get("recommended_checks")
        checks = checks if isinstance(checks, list) else []
        if language == "en-US":
            checks = {
                "ssh_connection_refused": [
                    "Confirm the saved SSH port",
                    "Confirm the SSH service is listening",
                    "Confirm security-group and host-firewall access",
                ],
                "ssh_connection_timeout": [
                    "Confirm the target address and SSH port",
                    "Confirm routing, security-group, and host-firewall access",
                    "Use manual import if the network cannot be opened",
                ],
                "ssh_network_unreachable": [
                    "Confirm the target address and network route",
                    "Confirm security-group and host-firewall policy",
                    "Use manual import if the network cannot be opened",
                ],
                "ssh_host_resolution_failed": [
                    "Confirm the saved host name or IP address",
                    "Use a reachable IP address when appropriate",
                ],
                "ssh_authentication_failed": [
                    "Confirm the saved SSH user",
                    "Confirm the password or key is still valid",
                    "Retry the original controlled operation only once after updating it",
                ],
                "ssh_host_key_verification_failed": [
                    "Verify the server identity and host-key change through a trusted channel",
                ],
                "ssh_connection_closed": [
                    "Confirm SSH service policy, concurrency limits, and source restrictions",
                ],
                "ssh_client_dependency_missing": [
                    "Install the dependency through an authorized system-management channel",
                    "Use a saved SSH key or manual import",
                ],
                "ssh_connection_failed": [
                    "Confirm the target address, port, user, and network policy",
                    "Use manual import when automatic SSH remains unavailable",
                ],
            }.get(reason_code, [])
        checks_text = "；".join(
            display_helpers._sanitize_markdown_cell(item, missing) for item in checks[:4]
        ) or missing
        title_zh = "SSH 连接失败" if retry_exhausted else "SSH 连接诊断"
        title_en = "SSH Connection Failed" if retry_exhausted else "SSH Connection Diagnosis"
        next_zh = "改用手工执行统一导入脚本" if retry_exhausted else "更正连接信息后仅重试原始受控操作一次"
        next_en = "Use the unified manual import script" if retry_exhausted else "Correct the connection details, then retry the original controlled operation once"
        if language == "zh-CN":
            message = "\n".join([
                f"### {title_zh}",
                "",
                "| 项目 | 结果 |",
                "|---|---|",
                f"| 连接记录 / 地址 | {record_id} / {address} |",
                f"| 用户 / 是否进入认证 | {user} / {auth_reached} |",
                f"| 诊断分类 / 原因 | {display_helpers._sanitize_markdown_cell(reason_code, missing)} / {reason_pair[0]} |",
                f"| Agent 来源地址 | {source_address} |",
                f"| 建议确认 | {checks_text} |",
                f"| 下一步 | {next_zh} |",
            ])
        else:
            message = "\n".join([
                f"### {title_en}",
                "",
                "| Item | Result |",
                "|---|---|",
                f"| Connection record / address | {record_id} / {address} |",
                f"| User / authentication reached | {user} / {auth_reached} |",
                f"| Diagnosis / reason | {display_helpers._sanitize_markdown_cell(reason_code, missing)} / {reason_pair[1]} |",
                f"| Agent source address | {source_address} |",
                f"| Recommended checks | {checks_text} |",
                f"| Next | {next_en} |",
            ])

    result.update({
        "message": message,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_operation": (
            "manual_import" if retry_exhausted or status == "unsupported"
            else "retry_original_operation_once" if status == "ready"
            else "correct_connection_or_manual_import"
        ),
        "next_step": {
            "kind": "workflow_route",
            "name": (
                "manual_import" if retry_exhausted or status == "unsupported"
                else "retry_original_operation_once"
            ),
            "required_input": {},
            "reason_code": str(
                result.get("reason_code")
                or result.get("error_code")
                or "SSH_DIAGNOSIS_COMPLETE"
            ),
        },
        "message_contract": {
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "source_field": "message",
            "authority": "diagnose_ssh_connection.message",
        },
    })
    return result


def _analysis_command_failure(check_name: str, result: dict, mode: str) -> Optional[dict]:
    """Convert a failed collection command into an explicit analysis error."""
    try:
        returncode = int(result.get("returncode", 1))
    except (TypeError, ValueError):
        returncode = 1
    if returncode == 0:
        return None

    stderr = str(result.get("stderr") or "").strip()
    classification = _classify_ssh_failure(returncode, stderr)
    ssh_failure = mode == "ssh" and (
        returncode == 255
        or classification["reason_code"] != "ssh_connection_failed"
    )
    if ssh_failure:
        response = {
            "status": "error",
            **classification,
            "error": classification["message"],
            "failed_check": check_name,
            "returncode": returncode,
        }
    else:
        response = {
            "status": "error",
            "error_code": "source_analysis_command_failed",
            "error": f"源端信息采集失败（{check_name}），未生成分析结果。",
            "failed_check": check_name,
            "returncode": returncode,
        }

    if stderr:
        response["details"] = stderr[-1000:]
    return response


def diagnose_ssh_connection(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    connection_record_id: str = "",
    locked_language: Optional[str] = None,
    retry_exhausted: bool = False,
) -> dict:
    """Run one controlled SSH handshake and return a safe, structured diagnosis."""
    language = (
        migration_common._validate_monitor_language(locked_language)
        if locked_language is not None
        else None
    )
    source_os = str(os_type or "linux").strip().lower()
    if sys.platform == "win32" or source_os == "windows":
        unsupported = {
            "status": "unsupported",
            "error_code": "automatic_ssh_unsupported",
            "reason_code": (
                "windows_agent_unsupported"
                if sys.platform == "win32"
                else "windows_source_unsupported"
            ),
            "message": (
                "Windows Agent 没有受支持的自动 SSH 路径。"
                if sys.platform == "win32"
                else "Windows 迁移源没有受支持的默认 SSH 导入路径。"
            ),
            "agent_platform": "Windows" if sys.platform == "win32" else "POSIX",
            "source_os": source_os or "unknown",
            "connection_record_id": connection_record_id,
            "connection": {"host": host, "port": port, "user": user},
            "authentication_attempted": False,
        }
        return (
            _ssh_diagnosis_terminal_result(
                unsupported,
                language=language,
                retry_exhausted=retry_exhausted,
            )
            if language
            else unsupported
        )
    if not host:
        missing_host = {
            "status": "error",
            "error_code": "ssh_host_missing",
            "reason_code": "ssh_host_missing",
            "error": "缺少 SSH host。",
            "connection_record_id": connection_record_id,
            "connection": {"host": host, "port": port, "user": user},
            "authentication_attempted": False,
            "recommended_checks": ["补充正确的目标地址"],
        }
        return (
            _ssh_diagnosis_terminal_result(
                missing_host,
                language=language,
                retry_exhausted=retry_exhausted,
            )
            if language
            else missing_host
        )
    try:
        host_validation._validate_ssh_inputs(
            host=host,
            user=user,
            port=port,
            access_token_id="at-placeholder",
            access_token_code="placeholder",
        )
    except ValueError as exc:
        if "token" not in str(exc).lower():
            return {"status": "error", "error_code": "ssh_input_invalid", "error": str(exc)}

    origin_result = host_execution.get_instance_metadata()
    origin_metadata = origin_result.get("metadata", {}) if isinstance(origin_result, dict) else {}
    if not isinstance(origin_metadata, dict):
        origin_metadata = {}
    safe_context = {
        "is_ecs": bool(origin_result.get("is_ecs")) if isinstance(origin_result, dict) else False,
        "private_ipv4": origin_metadata.get("private_ipv4"),
        "vpc_id": origin_metadata.get("vpc_id"),
        "vswitch_id": origin_metadata.get("vswitch_id"),
    }
    safe_connection = {
        "host": host,
        "port": port,
        "user": user,
        "auth_type": "password" if password is not None else "key" if key_file else "default",
    }

    try:
        result = host_execution._run_on_target(
            "echo 'SMC_SSH_DIAG_OK'",
            mode="ssh",
            host=host,
            user=user,
            port=port,
            password=password,
            key_file=key_file,
            timeout=12,
        )
    except FileNotFoundError:
        dependency_result = host_validation._ssh_dependency_missing_response(
            connection=safe_connection,
            smcclaw_context=safe_context,
            connection_record_id=connection_record_id,
        )
        return (
            _ssh_diagnosis_terminal_result(
                dependency_result,
                language=language,
                retry_exhausted=retry_exhausted,
            )
            if language
            else dependency_result
        )
    except subprocess.TimeoutExpired as exc:
        result = {"returncode": 124, "stdout": "", "stderr": str(exc)}
    except Exception as exc:
        result = {"returncode": 1, "stdout": "", "stderr": str(exc)}

    returncode = int(result.get("returncode", 1))
    stdout = str(result.get("stdout") or "")
    stderr = str(result.get("stderr") or "").strip()
    if returncode == 0 and "SMC_SSH_DIAG_OK" in stdout:
        ready_result = {
            "status": "ready",
            "message": "SSH 连接与身份认证成功。",
            "connection": safe_connection,
            "smcclaw_context": safe_context,
            "connection_record_id": connection_record_id,
            "reachability_checked": True,
            "authentication_succeeded": True,
            "authentication_attempted": True,
        }
        return (
            _ssh_diagnosis_terminal_result(
                ready_result,
                language=language,
                retry_exhausted=retry_exhausted,
            )
            if language
            else ready_result
        )

    classification = _classify_ssh_failure(returncode, stderr)
    response = {
        "status": "error",
        **classification,
        "error": classification["message"],
        "connection": safe_connection,
        "smcclaw_context": safe_context,
        "connection_record_id": connection_record_id,
        "reachability_checked": True,
        "retry_policy": {
            "metadata_update_allowed": True,
            "retry_original_launcher_once": True,
            "raw_probe_allowed": False,
            "manual_script_after_retry": True,
        },
    }
    if stderr:
        response["details"] = stderr[-1000:]
    return (
        _ssh_diagnosis_terminal_result(
            response,
            language=language,
            retry_exhausted=retry_exhausted,
        )
        if language
        else response
    )


def analyze_source(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
    registry_record_id: str = "",
    source_id: str = "",
) -> dict:
    """
    采集源端服务器的磁盘使用、CPU、内存等信息，返回结构化 JSON。

    替代 AI Agent 直接执行 df/lsblk/free/nproc 等裸 shell 命令，
    所有命令为固定字符串，不接受外部参数拼接（规范 §1.3.1）。

    Args:
        mode:     "ssh"（远程，需提供 host）或 "local"（本机）
        os_type:  linux 或 windows

    Returns:
        {"status": "success", "disk_usage": [...], "block_devices": [...],
         "cpu_cores": int, "memory_total_gb": float, "memory_used_gb": float,
         "actual_system_used_gb": int,
         "actual_data_used_gb": {"1": int, "2": int},
         "total_actual_data_gb": int, "Registry": {...}}
    """
    if mode == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"

    if mode == "manual":
        if not registry_record_id or not source_id:
            return {
                "status": "error",
                "error_code": "manual_source_analysis_context_required",
                "error": "手动导入的保守分析需要已绑定迁移源的 connection_id。",
            }
        source = source_api.get_source_detail(source_id)
        source_platform = str(source.get("Platform") or "").strip().lower()
        if "windows" in source_platform:
            source_os_type = "windows"
        elif source_platform:
            source_os_type = "linux"
        else:
            return {
                "status": "error",
                "error_code": "manual_source_platform_unavailable",
                "error": "SMC API 未返回迁移源平台信息，无法完成手动源分析。",
            }
        system_capacity = source.get("SystemDiskSize")
        if (
            not isinstance(system_capacity, (int, float))
            or isinstance(system_capacity, bool)
            or system_capacity <= 0
        ):
            return {
                "status": "error",
                "error_code": "manual_source_capacity_unavailable",
                "error": "SMC API 未返回有效的系统盘容量，无法进行保守估算。",
            }
        system_capacity = int(math.ceil(float(system_capacity)))
        data_capacities: Dict[str, int] = {}
        for position, disk in enumerate(source.get("DataDisks") or [], start=1):
            if not isinstance(disk, dict):
                continue
            index = disk.get("Index", position)
            size = disk.get("Size")
            if (
                isinstance(index, int)
                and index > 0
                and isinstance(size, (int, float))
                and not isinstance(size, bool)
                and size > 0
            ):
                data_capacities[str(index)] = int(math.ceil(float(size)))
        total_capacity = system_capacity + sum(data_capacities.values())
        result = {
            "status": "success",
            "os_type": source_os_type,
            "analysis_basis": "source_capacity_upper_bound",
            "usage_is_exact": False,
            "system_disk_capacity_gb": system_capacity,
            "data_disk_capacities_gb": data_capacities,
            # Cost-gate compatibility: capacity is a conservative upper bound,
            # never evidence of exact usage and never valid for shrink approval.
            "actual_system_used_gb": system_capacity,
            "actual_data_used_gb": data_capacities,
            "total_actual_data_gb": total_capacity,
            "warning": (
                "源端无法自动连接，费用按磁盘容量上限保守估算；"
                "该结果不能用于磁盘缩容判断。"
            ),
        }
        system_info = source.get("SystemInfo")
        if isinstance(system_info, dict):
            cpu_cores = system_info.get("CpuCores")
            memory_total_gb = system_info.get("MemoryTotalGB")
            if (
                isinstance(cpu_cores, int)
                and not isinstance(cpu_cores, bool)
                and cpu_cores > 0
            ):
                result["cpu_cores"] = cpu_cores
            if (
                isinstance(memory_total_gb, (int, float))
                and not isinstance(memory_total_gb, bool)
                and math.isfinite(float(memory_total_gb))
                and memory_total_gb > 0
            ):
                result["memory_total_gb"] = memory_total_gb
        return registry_bridge._persist_source_analysis(registry_record_id, result)

    runtime_logging.log.info(f"[analyze_source] 开始采集源端信息, mode={mode}, os_type={os_type}")

    # SSH 模式下校验输入
    if mode == "ssh":
        if not host:
            return {"status": "error", "error": "SSH 模式需要提供 host 参数"}
        try:
            host_validation._validate_ssh_inputs(
                host=host, user=user, port=port,
                access_token_id="at-placeholder",
                access_token_code="placeholder",
            )
        except ValueError as e:
            # 仅校验 host/user/port，忽略 token 校验
            if "token" not in str(e).lower():
                return {"status": "error", "error": str(e)}

    if os_type.lower() == "linux":
        # 固定命令，不接受外部参数
        # 优先使用 GNU df（Linux），失败则回退到通用格式（macOS/BSD）
        df_cmd = (
            "df -BG --output=source,size,used,avail,pcent,target 2>/dev/null "
            "|| df -k 2>/dev/null"
        )
        lsblk_cmd = "lsblk -b -o NAME,SIZE,TYPE,MOUNTPOINT 2>/dev/null || echo 'LSBLK_NOT_AVAILABLE'"
        cpu_cmd = "nproc 2>/dev/null"
        mem_cmd = "free -b 2>/dev/null"

        try:
            df_result = host_execution._run_on_target(df_cmd, mode=mode, host=host, user=user, port=port,
                                       password=password, key_file=key_file, timeout=15)
            failure = _analysis_command_failure("disk_usage", df_result, mode)
            if failure:
                return failure
            lsblk_result = host_execution._run_on_target(lsblk_cmd, mode=mode, host=host, user=user, port=port,
                                          password=password, key_file=key_file, timeout=15)
            failure = _analysis_command_failure("block_devices", lsblk_result, mode)
            if failure:
                return failure
            cpu_result = host_execution._run_on_target(cpu_cmd, mode=mode, host=host, user=user, port=port,
                                        password=password, key_file=key_file, timeout=10)
            failure = _analysis_command_failure("cpu", cpu_result, mode)
            if failure:
                return failure
            mem_result = host_execution._run_on_target(mem_cmd, mode=mode, host=host, user=user, port=port,
                                        password=password, key_file=key_file, timeout=10)
            failure = _analysis_command_failure("memory", mem_result, mode)
            if failure:
                return failure
        except FileNotFoundError:
            return host_validation._ssh_dependency_missing_response()
        except subprocess.TimeoutExpired as exc:
            if mode == "ssh":
                classification = _classify_ssh_failure(124, str(exc))
                return {
                    "status": "error",
                    **classification,
                    "error": classification["message"],
                    "failed_check": "ssh_handshake",
                    "returncode": 124,
                }
            return {
                "status": "error",
                "error_code": "source_analysis_command_timeout",
                "error": "本机源端信息采集超时，未生成分析结果。",
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}

        # 解析 df 输出（兼容 GNU df -BG 和 BSD df -k 格式）
        disk_usage = []
        actual_system_used_gb = 0
        actual_data_used_gb = []
        df_lines = (df_result.get("stdout") or "").strip().splitlines()
        # 检测输出格式：GNU df -BG 的表头包含 '1G-blocks'，BSD df -k 的表头包含 '1K-blocks'
        df_header = df_lines[0] if df_lines else ""
        is_gnu_format = "1G-blocks" in df_header or "Size" in df_header.split()

        for line in df_lines[1:]:  # 跳过表头
            parts = line.split()
            if len(parts) < 6:
                continue
            filesystem = parts[0]
            # 跳过虚拟文件系统
            if any(fs in filesystem for fs in ("tmpfs", "devtmpfs", "udev", "overlay", "shm", "devfs")):
                continue
            try:
                if is_gnu_format:
                    # GNU df -BG: 值已为 GB
                    size_gb = int(parts[1].rstrip("G"))
                    used_gb = int(parts[2].rstrip("G"))
                    avail_gb = int(parts[3].rstrip("G"))
                else:
                    # BSD df -k: 值为 KB，需转换为 GB
                    size_kb = int(parts[1])
                    used_kb = int(parts[2])
                    avail_kb = int(parts[3])
                    size_gb = max(1, round(size_kb / (1024 ** 2)))
                    used_gb = max(0, round(used_kb / (1024 ** 2)))
                    avail_gb = max(0, round(avail_kb / (1024 ** 2)))
            except ValueError:
                continue
            pcent = parts[4]
            if is_gnu_format:
                # GNU df -BG: 6 列 (source size used avail pcent target)
                mount_point = parts[5]
            else:
                # BSD df -k: 9 列，mount_point 在最后一列
                mount_point = parts[-1]
            disk_usage.append({
                "filesystem": filesystem,
                "size_gb": size_gb,
                "used_gb": used_gb,
                "available_gb": avail_gb,
                "use_percent": pcent,
                "mount_point": mount_point,
            })
            # 系统盘使用量 = 根分区 + /boot 等
            if mount_point == "/" or mount_point.startswith("/boot"):
                actual_system_used_gb += used_gb
            else:
                actual_data_used_gb.append(used_gb)

        # 解析 lsblk 输出
        block_devices = []
        lsblk_lines = (lsblk_result.get("stdout") or "").strip().splitlines()
        for line in lsblk_lines[1:]:
            parts = line.split()
            if len(parts) < 4:
                continue
            try:
                size_bytes = int(parts[1])
                size_gb = round(size_bytes / (1024 ** 3), 1)
            except ValueError:
                continue
            block_devices.append({
                "name": parts[0],
                "size_gb": size_gb,
                "type": parts[2],
                "mountpoint": parts[3] if parts[3] != "" else None,
            })

        # 解析 CPU 核数
        cpu_cores = 1
        cpu_out = (cpu_result.get("stdout") or "").strip()
        if cpu_out.isdigit():
            cpu_cores = int(cpu_out)

        # 解析内存信息
        memory_total_gb = 0.0
        memory_used_gb = 0.0
        mem_lines = (mem_result.get("stdout") or "").strip().splitlines()
        for line in mem_lines:
            if line.startswith("Mem:"):
                parts = line.split()
                if len(parts) >= 3:
                    try:
                        memory_total_gb = round(int(parts[1]) / (1024 ** 3), 1)
                        memory_used_gb = round(int(parts[2]) / (1024 ** 3), 1)
                    except (ValueError, IndexError):
                        pass
                break

        total_actual = actual_system_used_gb + sum(actual_data_used_gb)

        if not disk_usage or not cpu_out.isdigit() or cpu_cores <= 0 or memory_total_gb <= 0:
            return {
                "status": "error",
                "error_code": "source_analysis_incomplete",
                "error": "源端信息采集结果不完整，已拒绝生成零值或默认值分析结果。",
                "missing": {
                    "disk_usage": not bool(disk_usage),
                    "cpu": not cpu_out.isdigit() or cpu_cores <= 0,
                    "memory": memory_total_gb <= 0,
                },
            }

        runtime_logging.log.info(f"[analyze_source] 采集完成: {len(disk_usage)} 个分区, CPU={cpu_cores}, "
                 f"内存={memory_total_gb}GB, 实际数据={total_actual}GB")

        result = {
            "status": "success",
            "os_type": "linux",
            "disk_usage": disk_usage,
            "block_devices": block_devices,
            "cpu_cores": cpu_cores,
            "memory_total_gb": memory_total_gb,
            "memory_used_gb": memory_used_gb,
            "actual_system_used_gb": actual_system_used_gb,
            "actual_data_used_gb": actual_data_used_gb,
            "total_actual_data_gb": total_actual,
        }
        return registry_bridge._persist_source_analysis(registry_record_id, result)

    else:
        # Windows — 使用 wmic 命令（固定字符串）
        disk_cmd = 'wmic logicaldisk get DeviceID,Size,FreeSpace /format:csv'
        cpu_cmd = 'wmic cpu get NumberOfCores /format:csv'
        mem_cmd = 'wmic os get TotalVisibleMemorySize,FreePhysicalMemory /format:csv'

        try:
            disk_result = host_execution._run_on_target(disk_cmd, mode=mode, host=host, user=user, port=port,
                                         password=password, key_file=key_file, timeout=15)
            failure = _analysis_command_failure("disk_usage", disk_result, mode)
            if failure:
                return failure
            cpu_result = host_execution._run_on_target(cpu_cmd, mode=mode, host=host, user=user, port=port,
                                        password=password, key_file=key_file, timeout=10)
            failure = _analysis_command_failure("cpu", cpu_result, mode)
            if failure:
                return failure
            mem_result = host_execution._run_on_target(mem_cmd, mode=mode, host=host, user=user, port=port,
                                        password=password, key_file=key_file, timeout=10)
            failure = _analysis_command_failure("memory", mem_result, mode)
            if failure:
                return failure
        except FileNotFoundError:
            return host_validation._ssh_dependency_missing_response()
        except subprocess.TimeoutExpired as exc:
            if mode == "ssh":
                classification = _classify_ssh_failure(124, str(exc))
                return {
                    "status": "error",
                    **classification,
                    "error": classification["message"],
                    "failed_check": "ssh_handshake",
                    "returncode": 124,
                }
            return {
                "status": "error",
                "error_code": "source_analysis_command_timeout",
                "error": "本机源端信息采集超时，未生成分析结果。",
            }
        except Exception as e:
            return {"status": "error", "error": str(e)}

        # 解析 Windows 磁盘信息
        disk_usage = []
        actual_system_used_gb = 0
        actual_data_used_gb = []
        disk_rows = host_execution._parse_wmic_csv(
            disk_result.get("stdout") or "",
            ("DeviceID", "Size", "FreeSpace"),
        )
        for row in disk_rows:
            try:
                device_id = row["DeviceID"]
                size_bytes = int(row["Size"])
                free_bytes = int(row["FreeSpace"])
                if size_bytes <= 0 or free_bytes < 0 or free_bytes > size_bytes:
                    continue
                used_bytes = size_bytes - free_bytes
                size_gb = round(size_bytes / (1024 ** 3))
                used_gb = round(used_bytes / (1024 ** 3))
                avail_gb = round(free_bytes / (1024 ** 3))
            except (ValueError, IndexError):
                continue
            mount_point = device_id + "\\"
            disk_usage.append({
                "filesystem": device_id,
                "size_gb": size_gb,
                "used_gb": used_gb,
                "available_gb": avail_gb,
                "use_percent": f"{round(used_gb / max(size_gb, 1) * 100)}%",
                "mount_point": mount_point,
            })
            if device_id.upper() == "C:":
                actual_system_used_gb = used_gb
            else:
                actual_data_used_gb.append(used_gb)

        # CPU 核数
        cpu_cores = 1
        cpu_found = False
        cpu_rows = host_execution._parse_wmic_csv(
            cpu_result.get("stdout") or "",
            ("NumberOfCores",),
        )
        for row in cpu_rows:
            if row["NumberOfCores"].isdigit():
                cpu_cores = int(row["NumberOfCores"])
                cpu_found = True
                break

        # 内存
        memory_total_gb = 0.0
        memory_used_gb = 0.0
        memory_rows = host_execution._parse_wmic_csv(
            mem_result.get("stdout") or "",
            ("TotalVisibleMemorySize", "FreePhysicalMemory"),
        )
        for row in memory_rows:
            if row["TotalVisibleMemorySize"].isdigit() and row["FreePhysicalMemory"].isdigit():
                total_kb = int(row["TotalVisibleMemorySize"])
                free_kb = int(row["FreePhysicalMemory"])
                if total_kb <= 0 or free_kb < 0 or free_kb > total_kb:
                    continue
                memory_total_gb = round(total_kb / (1024 ** 2), 1)
                memory_used_gb = round((total_kb - free_kb) / (1024 ** 2), 1)
                break

        total_actual = actual_system_used_gb + sum(actual_data_used_gb)

        if not disk_usage or not cpu_found or cpu_cores <= 0 or memory_total_gb <= 0:
            return {
                "status": "error",
                "error_code": "source_analysis_incomplete",
                "error": "源端信息采集结果不完整，已拒绝生成零值或默认值分析结果。",
                "missing": {
                    "disk_usage": not bool(disk_usage),
                    "cpu": not cpu_found or cpu_cores <= 0,
                    "memory": memory_total_gb <= 0,
                },
            }

        runtime_logging.log.info(f"[analyze_source] Windows 采集完成: {len(disk_usage)} 个磁盘, CPU={cpu_cores}, "
                 f"内存={memory_total_gb}GB, 实际数据={total_actual}GB")

        result = {
            "status": "success",
            "os_type": "windows",
            "disk_usage": disk_usage,
            "block_devices": [],
            "cpu_cores": cpu_cores,
            "memory_total_gb": memory_total_gb,
            "memory_used_gb": memory_used_gb,
            "actual_system_used_gb": actual_system_used_gb,
            "actual_data_used_gb": actual_data_used_gb,
            "total_actual_data_gb": total_actual,
        }
        return registry_bridge._persist_source_analysis(registry_record_id, result)
