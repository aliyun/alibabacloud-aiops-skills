"""Source operations: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import hashlib
import os
import sys
import re
import time
import shlex
import tempfile
import urllib.request
import urllib.error
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
import runtime_logging
import host_validation
import migration_constants
import host_execution
import credential_ops
import registry_bridge
import migration_common
import operation_confirmation
import source_api
import source_identity


def _installer(os_type, download_url=None):
    if os_type not in migration_constants.CLIENT_INSTALLERS:
        raise ValueError("Unsupported SMC installer platform")
    url, digest = migration_constants.CLIENT_INSTALLERS[os_type]
    if download_url and download_url != url:
        raise ValueError("Only the platform's official SMC installer URL is supported")
    return url, digest


def _download_installer(os_type, download_url=None):
    url, digest = _installer(os_type, download_url)
    opener = urllib.request.build_opener(host_execution.NoDownloadRedirect())
    with opener.open(url, timeout=30) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024 or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("SMC installer SHA-256 mismatch. Verify the official release before updating the Skill.")
    directory = tempfile.mkdtemp(prefix="smc-install-")
    path = os.path.join(directory, url.rsplit("/", 1)[1])
    with open(path, "xb") as output:
        output.write(data)
    return path


def _linux_download(download_url=None):
    url, digest = _installer("linux", download_url)
    return (
        'umask 077 && d=$(mktemp -d /tmp/smc-install.XXXXXXXXXX) && '
        'p="$d/run_smc_client.sh" && '
        f'wget --max-redirect=0 -q -O "$p" {url} && '
        f'printf "%s  %s\\n" {digest} "$p" | sha256sum -c - && '
    )


# Pass tokens to the wrapper on stdin, not in the SSH or launcher argument list.
_LINUX_START = (
    'IFS= read -r token_id && IFS= read -r token_code && '
    'source "$1" "--accesstokenid=$token_id" "--accesstokencode=$token_code" '
    '--sourcetype=smcskill "${@:2}"'
)


def wait_source(source_id: Optional[str] = None,
                connection_id: str = "",
                name_contains: Optional[str] = None,
                previous_source_ids: Optional[list] = None,
                desired_states: Optional[list] = None,
                recovery_mode: bool = False,
                access_token_id: Optional[str] = None,
                use_configured_access_token: bool = False,
                job_type: int = 0,
                timeout: int = 180,
                interval: int = 15,
                page_size: int = 50) -> dict:
    """有界等待迁移源注册/上线，替代 Agent 自行拼 sleep/timeout + list_sources。

    connection_id 绑定 SSH 连接时，从目标机 SMC 客户端 client_data 精确读取
    status.last_source_id；绑定 manual 连接时，必须传入用户从导入成功信息中回填的
    source_id。连接绑定场景禁止按激活码选择最新迁移源，避免并发注册时误绑其他机器。

    未传 connection_id 的底层兼容场景仍可通过 use_configured_access_token=true 从
    已配置凭证中读取激活码 ID。Agent 无需把激活码放进命令参数或调用记录。
    """
    connection_method = ""
    connection_record: dict = {}
    if recovery_mode and not source_id:
        return {
            "status": "failed",
            "error_code": "RECOVERY_SOURCE_ID_REQUIRED",
            "message": "客户端恢复等待必须提供 Migration Registry 已绑定的精确 SourceId。",
            "required_input": "source_id",
            "next_operation": "wait_source",
        }
    if connection_id:
        connection_record = registry_bridge._require_connection_method(
            connection_id,
            command="wait_source",
            allowed_methods={"ssh", "manual"},
        )
        connection_method = str(
            (connection_record.get("connection") or {}).get("method", "")
        )
        registry_bridge._require_workflow_stage(
            connection_record,
            command="wait_source",
            stage=2,
            completed_stage=1,
        )
        if connection_method == "manual" and not source_id:
            return {
                "status": "failed",
                "error_code": "MANUAL_SOURCE_ID_REQUIRED",
                "message": (
                    "手工导入必须提供导入成功信息中的精确 SourceId；"
                    "禁止按激活码选择最新迁移源。"
                ),
                "required_input": "source_id",
                "last_sources": [],
                "next_operation": "wait_source",
            }
    if use_configured_access_token:
        if access_token_id:
            raise ValueError(
                "use_configured_access_token=true 时禁止同时传入 access_token_id。"
            )
        access_token_id = os.environ.get("SMC_ACCESS_TOKEN_ID", "")
        if not access_token_id:
            access_token_id, _ = credential_ops._read_credentials_file()
        if not access_token_id:
            raise ValueError(
                "未找到已配置的激活码；请先通过 configure_credentials 配置。"
            )
    timeout = max(5, min(int(timeout), 1800))
    interval = max(5, min(int(interval), 60))
    previous = set(previous_source_ids or [])
    desired = desired_states if desired_states is not None else ["Available", "Online"]
    desired_norm = {str(s).lower() for s in desired if str(s).strip()}
    name_filter = (name_contains or "").lower()
    started_at = time.monotonic()
    attempts = 0
    last_sources: list = []
    identity_origin = "manual_user_report" if connection_method == "manual" else "token_wait"
    selected_by_override = (
        "exact_source_id" if source_id and connection_method != "ssh" else ""
    )

    runtime_logging.log.info(
        f"[wait_source] 等待迁移源, source_id={source_id or '-'}, "
        f"token={'configured' if access_token_id else '-'}, timeout={timeout}, interval={interval}"
    )
    while True:
        attempts += 1
        if connection_method == "ssh" and not selected_by_override:
            remote_source = source_identity._read_remote_last_source_id(
                connection_id,
                os_type=str(connection_record.get("os_type", "linux")),
            )
            remote_status = str(remote_source.get("status", ""))
            if remote_status == "success":
                remote_source_id = str(remote_source.get("source_id", ""))
                if source_id and source_id != remote_source_id:
                    return {
                        "status": "failed",
                        "error_code": "REMOTE_SOURCE_ID_MISMATCH",
                        "message": (
                            "传入的 SourceId 与目标服务器 client_data 记录不一致；"
                            "已停止，禁止猜测或改选其他迁移源。"
                        ),
                        "last_sources": [],
                    }
                source_id = remote_source_id
                identity_origin = "remote_client"
                selected_by_override = "remote_client_data"
            elif remote_status == "error":
                return {
                    "status": "failed",
                    "error_code": "REMOTE_SOURCE_ID_UNAVAILABLE",
                    "message": (
                        "无法从目标服务器读取 SMC 客户端 SourceId；"
                        "已停止，未查询或选择账号中的其他迁移源。"
                    ),
                    "attempts": attempts,
                    "last_sources": [],
                    "next_operation": "diagnose_ssh_connection",
                }
            else:
                elapsed = time.monotonic() - started_at
                if elapsed >= timeout:
                    return {
                        "status": "timeout",
                        "error_code": "REMOTE_SOURCE_ID_NOT_READY",
                        "message": (
                            "等待目标服务器 SMC 客户端写入 SourceId 超时；"
                            "未查询或选择账号中的其他迁移源。"
                        ),
                        "attempts": attempts,
                        "elapsed_seconds": round(elapsed, 1),
                        "last_sources": [],
                    }
                time.sleep(interval)
                continue

        last_sources = []
        source_page_number = 1
        while True:
            page_sources, pagination = source_api._fetch_source_page(
                page_number=source_page_number,
                page_size=page_size,
                access_token_id=access_token_id,
                job_type=job_type,
                detail_level="compact",
            )
            last_sources.extend(page_sources)
            if not pagination.get("has_more"):
                break
            source_page_number += 1
        candidates = []
        for src in last_sources:
            sid = src.get("SourceId", "")
            state = str(src.get("State", ""))
            name = str(src.get("Name", ""))
            if source_id and sid != source_id:
                continue
            if previous and sid in previous:
                continue
            if name_filter and name_filter not in name.lower():
                continue
            if desired_norm and state.lower() not in desired_norm:
                continue
            candidates.append(src)

        if candidates:
            # 按激活码过滤且命中多个时，取最新创建的迁移源（CreationTime 降序）
            selected_by = "first_match"
            if selected_by_override:
                selected_by = selected_by_override
            elif access_token_id and len(candidates) > 1:
                candidates = sorted(
                    candidates,
                    key=lambda c: str(c.get("CreationTime", "")),
                    reverse=True,
                )
                # 仅当确实拿到创建时间时才标记为 latest_created，避免误导
                if str(candidates[0].get("CreationTime", "")):
                    selected_by = "latest_created"
            matched_source = candidates[0]
            registry_fields = dict(
                source_id=matched_source.get("SourceId", ""),
                source_name=matched_source.get("Name", ""),
                os_name=matched_source.get("Platform", ""),
                source_identity={
                    "source_id": matched_source.get("SourceId", ""),
                    "origin": identity_origin,
                    "connection_method": connection_method,
                    "bound_at": datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%S"
                    ),
                },
                workflow_event="source_ready",
                status="ready",
            )
            if connection_id:
                registry_fields["id"] = connection_id
            registry = registry_bridge._sync_migration_registry(**registry_fields)
            result = {
                "status": "success",
                "message": "迁移源已注册并达到期望状态",
                "matched_source": matched_source,
                "candidates": candidates,
                "selected_by": selected_by,
                "attempts": attempts,
                "elapsed_seconds": round(time.monotonic() - started_at, 1),
                "Registry": registry,
                "workflow_stage": 2,
                "checkpoint_required": False,
                "next_operation": "analyze_source",
                "next_allowed_operations": ["analyze_source"],
            }
            if recovery_mode:
                result.update({
                    "message": "迁移源已恢复上线",
                    "recovery_mode": True,
                    "workflow_stage": registry.get("workflow_stage"),
                    "next_operation": "registry_list",
                    "next_allowed_operations": ["registry_list"],
                    "next_route": "resume_registry_stage",
                })
            return result

        elapsed = time.monotonic() - started_at
        if elapsed >= timeout:
            return {
                "status": "timeout",
                "message": "等待迁移源注册/上线超时，请检查 SMC 客户端日志或激活码状态",
                "attempts": attempts,
                "elapsed_seconds": round(elapsed, 1),
                "last_sources": [] if connection_id else last_sources,
                "filters": {
                    "source_id": source_id,
                    "name_contains": name_contains,
                    "previous_source_ids": list(previous),
                    "desired_states": desired,
                    "access_token_id": "configured" if access_token_id else None,
                },
            }
        time.sleep(interval)


def delete_source(source_id: str, force: bool = False) -> dict:
    """删除迁移源。force=True 时强制删除。"""
    client = credential_ops._get_roa_client()
    data = client.call_api("deleteSourceServer", {
        "sourceId": source_id,
        "force": force,
    })
    return {"RequestId": data.get("requestId", "")}


def _resolve_import_credentials(access_token_id=None, access_token_code=None):
    """Resolve once per invocation so consent and installation use the same pair."""
    token_id = access_token_id or os.environ.get("SMC_ACCESS_TOKEN_ID")
    token_code = access_token_code or os.environ.get("SMC_ACCESS_TOKEN_CODE")
    if token_id and token_code:
        return token_id, token_code
    file_id, file_code = credential_ops._read_credentials_file()
    return token_id or file_id, token_code or file_code


def _source_import_confirmation_result(
    confirmation_text: str, locked_language: str, *, method="local", connection_id="",
    host="", user="root", port=22, recovery_source_id="", os_type="",
    download_url=None, access_token_id=None, access_token_code=None,
) -> Optional[Dict[str, Any]]:
    """Bind the one-use user reply to the actual install target and pinned payload."""
    language = migration_common._validate_monitor_language(locked_language)
    if method == "local":
        os_type = "windows" if sys.platform == "win32" else "linux"
    os_type = (os_type or "linux").lower()
    url, sha = _installer(os_type, download_url)
    target = f"{user}@{host}:{port}" if method == "ssh" else method
    bound = dict(method=method, connection_id=connection_id, target=target, language=language,
                 recovery_source_id=recovery_source_id, url=url, sha256=sha,
                 access_token_id=access_token_id, access_token_code=access_token_code)
    digest = operation_confirmation._confirmation_argument_digest(bound)
    name = "source_import"
    prefix = "确认安装并注册" if language == "zh-CN" else "Confirm install and register"
    if confirmation_text:
        token = operation_confirmation._consume_confirmation_challenge(name, digest)
        if token and confirmation_text == f"{prefix} {digest[:12]}-{token}":
            return None
    token = operation_confirmation._load_or_create_confirmation_challenge(name, digest)
    phrase = f"{prefix} {digest[:12]}-{token}"
    details = " / ".join(filter(None, (connection_id, target, os_type, recovery_source_id)))
    details = re.sub(r"[^a-zA-Z0-9_@./: -]", "?", details)
    if language == "zh-CN":
        message = (
            f"### 确认安装并注册迁移客户端\n\n对象：{details}。\n\n"
            "下一步会下载、校验、安装并启动 SMC 客户端，用于读取并复制服务器数据；不会关停、删除或覆盖原服务器。"
            f"\n\n请在 30 分钟内明确回复“{phrase}”。本次确认仅可使用一次。"
        )
    else:
        message = (
            f"### Confirm Migration Client Installation\n\nTarget: {details}.\n\n"
            "Download, verify, install and start the SMC client to read and copy server data. "
            "This will not shut down, delete or overwrite the source server."
            f'\n\nReply exactly "{phrase}" within 30 minutes. This confirmation is single-use.'
        )
    return {
        "status": "confirmation_required",
        "confirmation_required": True,
        "confirmation_owner": "launcher",
        "assistant_pre_prompt_allowed": False,
        "confirmation_phrase": phrase,
        "requires_new_user_message": True,
        "prior_user_confirmation_valid": False,
        "assistant_turn_terminal": True,
        "next_allowed_operations": [],
        "message": message,
        "message_contract": migration_common._terminal_message_contract(
            "source_import_confirmation.message"
        ),
    }


def prepare_source_import(locked_language: str = "zh-CN", connection_id: str = "") -> dict:
    """Bind automatic imports to the activation pair without loading SSH credentials."""
    import registry_service

    record = registry_service.registry_load(connection_id) if connection_id else {}
    connection = record.get("connection", {})
    method = connection.get("method", "local")
    token_id, token_code = (None, None) if method == "manual" else _resolve_import_credentials()
    return _source_import_confirmation_result(
        "", locked_language, method=method, connection_id=connection_id,
        access_token_id=token_id, access_token_code=token_code,
        host=connection.get("host", ""), user=connection.get("user", "root"), port=connection.get("port", 22),
        os_type=connection.get("script_os_type") or connection.get("os_type") or record.get("os_type"),
        recovery_source_id=record.get("source_id", "") if record.get("stage") in (5, 6) else "",
    ) or {}


def import_source_via_ssh(
    host: str,
    access_token_id: Optional[str] = None,
    access_token_code: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    download_url: Optional[str] = None,
    confirmation_text: str = "",
    locked_language: str = "zh-CN",
    connection_id: str = "",
) -> dict:
    """
    通过 SSH 连接目标服务器，自动运行 SMC 客户端脚本注册迁移源。

    Args:
        host:              目标服务器 IP / 域名
        access_token_id:   激活码 ID（可省略，从环境变量或凭证文件 ~/.smc/credentials.json 读取）
        access_token_code: 激活码 Code（可省略，从环境变量或凭证文件 ~/.smc/credentials.json 读取）
        user:              SSH 用户名（默认 root）
        port:              SSH 端口（默认 22）
        password:          SSH 密码（与 key_file 二选一）
        key_file:          SSH 私钥路径（与 password 二选一）
        os_type:           linux 或 windows
        download_url:      仅支持对应平台的官方安装地址

    Returns:
        {"status": "success/failed", "output": "..."}
    """
    host_validation._ensure_remote_ssh_supported()
    os_type = host_validation._ensure_ssh_source_supported(os_type)
    access_token_id, access_token_code = _resolve_import_credentials(access_token_id, access_token_code)
    confirmation = _source_import_confirmation_result(
        confirmation_text,
        locked_language, connection_id=connection_id, download_url=download_url,
        access_token_id=access_token_id, access_token_code=access_token_code,
        method="ssh", host=host, user=user, port=port, os_type=os_type,
    )
    if confirmation is not None:
        return confirmation
    import subprocess

    if not access_token_id or not access_token_code:
        return {
            "status": "failed",
            "error": "缺少激活码。请通过 JSON 参数传入 access_token_id 和 access_token_code，"
                     "或先用 configure_credentials 写入凭证文件 ~/.smc/credentials.json。",
        }

    host_validation._validate_ssh_password(password)

    # 输入校验（规范 §1.3.1）：拒绝任何含 shell 元字符 / 非白名单后缀的输入
    host_validation._validate_ssh_inputs(
        host=host, user=user, port=port,
        access_token_id=access_token_id, access_token_code=access_token_code,
        download_url=download_url, key_file=key_file,
    )

    runtime_logging.log.info(f"[import_source_via_ssh] 开始远程导入迁移源, host={host}, user={user}, os_type={os_type}")
    remote_cmd = (
        _linux_download(download_url)
        + 'IFS= read -r token_id && IFS= read -r token_code && '
        + '{ printf "%s\\n" "$token_id" "$token_code" | nohup bash -c '
        + shlex.quote(_LINUX_START)
        + ' smc "$p" > "$d/install.log" 2>&1 & '
        + 'echo "SMC_CLIENT_STARTED:$d"; }'
    )
    ssh_base = ["ssh", "-o", "StrictHostKeyChecking=accept-new"]
    if not password:
        ssh_base += ["-o", "BatchMode=yes"]
    ssh_base += ["-p", str(port)]
    if key_file:
        ssh_base += ["-i", key_file]
    ssh_cmd = ssh_base + [f"{user}@{host}", remote_cmd]

    # sshpass 密码处理:写入 chmod 600 临时文件,使用 -f 而非 -p,避免密码出现在
    # ps / /proc/.../cmdline(规范 §1.5 凭证不出现在进程列表)
    sshpass_file: Optional[str] = None
    if password and not key_file:
        host_validation._validate_ssh_password(password)
        fd, sshpass_file = tempfile.mkstemp(prefix="smc-sshpass-", text=True)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(password)
                # sshpass 默认按行读取首行,无需换行
        except Exception:
            try:
                os.unlink(sshpass_file)
            except OSError:
                pass
            raise
        ssh_cmd = ["sshpass", "-f", sshpass_file] + ssh_cmd

    try:
        # 缩短超时时间，因为命令现在会立即返回（后台运行）
        result = host_execution.run_local_process(
            ssh_cmd,
            input=f"{access_token_id}\n{access_token_code}\n".encode(),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=30,
        )

        # 检查是否成功启动（后台运行模式）
        output = result.stdout.decode('utf-8', errors='replace') if result.stdout else ""
        started = re.search(r"(?m)^SMC_CLIENT_STARTED:(/tmp/smc-install\.[a-zA-Z0-9]{10})$", output)
        if result.returncode == 0 and started:
            # 等待几秒让日志写入，然后读取日志内容
            time.sleep(3)

            # 读取日志文件确认注册状态
            log_cmd = list(ssh_base) + [f"{user}@{host}", f"cat {started.group(1)}/install.log 2>/dev/null || echo 'LOG_NOT_READY'"]
            if sshpass_file:
                log_cmd = ["sshpass", "-f", sshpass_file] + log_cmd

            try:
                log_result = host_execution.run_local_process(
                    log_cmd,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=10,
                )
                log_content = log_result.stdout.decode('utf-8', errors='replace') if log_result.stdout else ""

                # 检查日志中的错误标志
                error_markers = [
                    "ERROR", "Error", "error",
                    "FAIL", "Fail", "failed",
                    "exception", "Exception",
                    "permission denied", "Permission denied",
                    "No such file", "not found",
                ]
                found_errors = [m for m in error_markers if m in log_content]

                # 检查成功标志
                success_markers = [
                    "Successfully",
                    "success",
                    "SMC client started",
                    "Import Source Server",
                ]
                has_success = any(m in log_content for m in success_markers)

                # 解析迁移源 ID
                # 格式: Import Source Server [s-xxx] Successfully!
                source_id = None
                source_id_pattern = r'Import Source Server \[(s-[a-z0-9]+)\] Successfully!'
                match = re.search(source_id_pattern, log_content)
                if match:
                    source_id = match.group(1)

                if found_errors and not has_success:
                    runtime_logging.log.error(f"[import_source_via_ssh] SMC 客户端启动失败, host={host}, errors={found_errors[:5]}")
                    return {
                        "status": "failed",
                        "message": "SMC 客户端启动失败，日志中发现错误",
                        "errors": found_errors[:5],  # 最多显示5个错误标志
                        "log_preview": log_content[-1500:] if len(log_content) > 1500 else log_content,
                    }

                # 构建成功响应
                result = {
                    "status": "success",
                    "message": "SMC 客户端已在后台启动，正在注册迁移源",
                    "has_success_marker": has_success,
                    "note": "请调用 wait_source 有界等待迁移源注册成功，禁止自行拼接 sleep/timeout + list_sources",
                    "log_preview": log_content[-1000:] if len(log_content) > 1000 else log_content,
                }

                # 如果解析到迁移源 ID，添加到返回结果
                if source_id:
                    result["SourceId"] = source_id
                    result["message"] = f"SMC 客户端已在后台启动，迁移源 [{source_id}] 注册中"
                    runtime_logging.log.info(f"[import_source_via_ssh] 迁移源注册中, host={host}, source_id={source_id}")
                else:
                    runtime_logging.log.info(f"[import_source_via_ssh] SMC 客户端已启动, host={host}, 等待迁移源注册")

                return result

            except Exception as e:
                # 日志读取失败，但启动命令已成功
                runtime_logging.log.warning(f"[import_source_via_ssh] 日志读取失败, host={host}, error={e}")
                return {
                    "status": "success",
                    "message": "SMC 客户端已在后台启动",
                    "note": "日志读取失败，请调用 wait_source 或 check_client_status 确认状态，禁止自行拼接 sleep/timeout",
                    "log_error": str(e),
                }

        # 命令执行但可能有问题
        stderr_text = result.stderr.decode('utf-8', errors='replace') if result.stderr else ""
        runtime_logging.log.warning(f"[import_source_via_ssh] SSH 命令执行异常, host={host}, returncode={result.returncode}")
        return {
            "status": "failed",
            "returncode": result.returncode,
            "stdout": output[-2000:] if len(output) > 2000 else output,
            "stderr": stderr_text[-1000:] if stderr_text else "",
        }
    except subprocess.TimeoutExpired:
        # 即使超时，也可能是正常的（旧版本脚本行为）
        # 建议用户稍后检查状态
        runtime_logging.log.warning(f"[import_source_via_ssh] SSH 命令超时, host={host}")
        return {
            "status": "partial",
            "message": "SSH 命令执行时间较长，但 SMC 客户端可能已在后台启动",
            "note": "请调用 wait_source 或 check_client_status 确认状态，禁止自行拼接 sleep/timeout",
        }
    except FileNotFoundError as e:
        if "sshpass" in str(e):
            return host_validation._ssh_dependency_missing_response(status="failed")
        return {"status": "failed", "error": str(e)}
    finally:
        # 清理 sshpass 临时密码文件（规范 §1.5）
        if sshpass_file:
            try:
                os.unlink(sshpass_file)
            except OSError:
                pass


def generate_import_script(access_token_id: Optional[str] = None,
                           access_token_code: Optional[str] = None,
                           os_type: str = "linux",
                           download_url: Optional[str] = None,
                           source_host: str = "",
                           locked_language: str = "zh-CN") -> dict:
    """生成源端交互式导入命令。旧调用方的凭据参数仅为接口兼容保留。"""
    url, digest = _installer(os_type.lower(), download_url)
    if os_type.lower() == "linux":
        # Disable echo before either prompt is visible, including to a fast paste.
        prompt_and_start = (
            'set +x; unset token_id token_code; '
            'tty_state=$(stty -g </dev/tty) || exit 1; '
            'restore_tty() { stty "$tty_state" </dev/tty; }; '
            'trap restore_tty EXIT; trap "exit 1" HUP INT TERM; '
            'stty -echo </dev/tty || exit 1; '
            'IFS= read -rs -p "SMC Activation ID: " token_id </dev/tty && printf "\\n" && '
            'IFS= read -rs -p "SMC Activation Code: " token_code </dev/tty && printf "\\n" && '
            '[[ $token_id =~ ^at-[a-zA-Z0-9]{6,64}$ && $token_code =~ ^[a-zA-Z0-9_+/=-]{8,128}$ ]] '
            '|| { echo "Invalid SMC activation credentials" >&2; exit 1; }; '
            'restore_tty || exit 1; trap - EXIT HUP INT TERM; '
            'source "$1" "--accesstokenid=$token_id" "--accesstokencode=$token_code" --sourcetype=smcskill'
        )
        script = (
            "(" + _linux_download(download_url)
            + 'bash -c ' + shlex.quote(prompt_and_start) + ' smc "$p")'
        )
    else:
        script = (
            "& { $ErrorActionPreference='Stop'; "
            "$d=New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString())); "
            "$p=Join-Path $d.FullName 'run_smc_client.ps1'; "
            f"Invoke-WebRequest -UseBasicParsing -MaximumRedirection 0 -Uri '{url}' -OutFile $p; "
            f"if ((Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash -ne '{digest}') "
            "{ throw 'SMC installer SHA-256 mismatch' }; "
            "$id=(New-Object Net.NetworkCredential -ArgumentList '',(Read-Host 'SMC Activation ID' -AsSecureString)).Password; "
            "$code=(New-Object Net.NetworkCredential -ArgumentList '',(Read-Host 'SMC Activation Code' -AsSecureString)).Password; "
            "if ($id -cnotmatch '^at-[a-zA-Z0-9]{6,64}$' -or $code -cnotmatch '^[a-zA-Z0-9_+/=-]{8,128}$') "
            "{ throw 'Invalid SMC activation credentials' }; "
            "& $p -accesstokenid $id -accesstokencode $code "
            "-sourcetype smcskill }"
        )

    if locked_language not in {"zh-CN", "en-US"}:
        return {
            "status": "failed",
            "error": "locked_language 必须是 zh-CN 或 en-US。",
        }
    if source_host and not migration_constants._HOST_PATTERN.fullmatch(str(source_host).strip()):
        return {
            "status": "failed",
            "error": "source_host 必须是有效的主机名或 IP 地址。",
        }
    source_label = str(source_host or "").strip() or (
        "the source server" if locked_language == "en-US" else "源端服务器"
    )
    privilege = "Administrator" if os_type.lower() == "windows" else "root"
    shell = "PowerShell" if os_type.lower() == "windows" else "Bash"
    if locked_language == "en-US":
        message = (
            "### Manual Migration Source Import\n\n"
            f"The script is ready. Run it on {source_label}.\n\n"
            "1. Sign in to the source server as " + privilege + ".\n"
            f"2. Open {shell} on the source server and run the command. Enter the SMC activation ID and code "
            "at the masked prompts.\n\n"
            f"```\n{script}\n```\n\n"
            "3. Wait until you see `Import Source Server [s-xxxx] Successfully!`.\n\n"
            "Send me the exact `s-...` SourceId from that success line; "
            "I will confirm only that source."
        )
    else:
        message = (
            "### 手动导入迁移源\n\n"
            f"脚本已生成，请在 {source_label} 上执行。\n\n"
            f"1. 以 {privilege} 身份登录源端服务器。\n"
            f"2. 在源机的 {shell} 中执行以下命令，按提示输入 SMC 激活码 ID 和 Code（输入不回显）。\n\n"
            f"```\n{script}\n```\n\n"
            "3. 等待出现 `Import Source Server [s-xxxx] Successfully!`。\n\n"
            "请把成功行中精确的 `s-...` SourceId 发给我；我只确认这个迁移源。"
        )
    return {
        "status": "success",
        "os_type": os_type,
        "script": script,
        "instructions": (
            f"请在源端服务器上以{'root' if os_type.lower() == 'linux' else '管理员'}权限打开 {shell}，执行以上命令。"
            "等待命令执行完成，看到类似 "
            "Import Source Server [s-xxxx] Successfully! 的提示即表示导入成功。"
        ),
        "message": message,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "requires_new_user_message": True,
        "next_operation": "wait_for_manual_import_result",
        "next_allowed_operations": [],
        "message_contract": migration_common._terminal_message_contract(
            "generate_import_script.message"
        ),
    }


def _local_client_install_args(script_path: str, recovery_source_id: str = "") -> List[str]:
    args = ["bash", "-c", _LINUX_START, "smc", script_path]
    if recovery_source_id:
        args.append(f"--sourceid={recovery_source_id}")
    return args


def import_local_source(
    access_token_id: Optional[str] = None,
    access_token_code: Optional[str] = None,
    download_url: Optional[str] = None,
    confirmation_text: str = "",
    locked_language: str = "zh-CN",
    recovery_source_id: str = "",
    connection_id: str = "",
) -> dict:
    """
    在本机安装 SMC 客户端并注册为迁移源（无需 SSH）。

    适用场景：用户希望迁移当前 AI Agent 所在的这台机器本身。

    Args:
        access_token_id:   激活码 ID（可省略，从凭证文件 ~/.smc/credentials.json 读取）
        access_token_code: 激活码 Code（可省略，从凭证文件 ~/.smc/credentials.json 读取）
        download_url:      仅支持对应平台的官方安装地址
        recovery_source_id: 故障恢复时由 Registry 注入的原 SourceId；不接受用户猜测

    Returns:
        {"status": "success/failed", "message": "...", ...}
    """
    access_token_id, access_token_code = _resolve_import_credentials(access_token_id, access_token_code)
    confirmation = _source_import_confirmation_result(
        confirmation_text,
        locked_language, connection_id=connection_id, download_url=download_url,
        access_token_id=access_token_id, access_token_code=access_token_code,
        recovery_source_id=recovery_source_id,
    )
    if confirmation is not None:
        return confirmation
    import subprocess

    if not access_token_id or not access_token_code:
        return {
            "status": "failed",
            "error": "缺少激活码。请通过 JSON 参数传入 access_token_id 和 access_token_code，"
                     "或创建凭证文件 ~/.smc/credentials.json。",
        }

    # 输入校验（规范 §1.3.1）
    host_validation._validate_token_and_url(access_token_id, access_token_code, download_url)
    if recovery_source_id and not re.fullmatch(r"s-[A-Za-z0-9]+", recovery_source_id):
        raise ValueError("recovery_source_id 必须是 Registry 中有效的 SourceId。")

    runtime_logging.log.info("[import_local_source] 开始本地导入迁移源")
    platform_info = host_execution.detect_platform()
    os_type = platform_info["os_type"]
    runtime_logging.log.info(f"[import_local_source] 平台信息: os_type={os_type}, privileged={platform_info['is_privileged']}")

    # 权限检查
    if not platform_info["is_privileged"]:
        hint = "sudo" if os_type == "linux" else "以管理员身份运行"
        runtime_logging.log.error(f"[import_local_source] 权限不足, 需要 {'root' if os_type == 'linux' else '管理员'} 权限")
        return {
            "status": "failed",
            "error": f"需要 {'root' if os_type == 'linux' else '管理员'} 权限。请使用 {hint} 重新运行。",
            "platform": platform_info,
        }

    # 如果客户端已安装且在运行，跳过安装
    if platform_info["smc_client_installed"] and platform_info["smc_client_status"] == "RUNNING":
        return {
            "status": "skipped",
            "message": "SMC 客户端已安装并运行中，无需重复安装。请调用 get_local_source_id 精确确认本机迁移源。",
            "platform": platform_info,
            "workflow_stage": 2,
            "next_operation": "get_local_source_id",
            "next_allowed_operations": ["get_local_source_id"],
        }

    # 下载并执行客户端安装脚本
    try:
        script_path = _download_installer(os_type, download_url)
        log_file = os.path.join(os.path.dirname(script_path), "install.log")
        if os_type == "linux":
            client_args = _local_client_install_args(script_path, recovery_source_id)
        else:
            quoted_path = script_path.replace("'", "''")
            source_arg = f" -sourceid {recovery_source_id}" if recovery_source_id else ""
            client_args = [
                "powershell", "-NoProfile", "-NonInteractive", "-Command",
                "$id=[Console]::ReadLine(); $code=[Console]::ReadLine(); "
                f"& '{quoted_path}' "
                f"-accesstokenid $id -accesstokencode $code -sourcetype smcskill{source_arg}",
            ]
        with open(log_file, "x") as log_fh, tempfile.TemporaryFile() as token_input:
            token_input.write(f"{access_token_id}\n{access_token_code}\n".encode())
            token_input.seek(0)
            proc = host_execution.start_background_process(
                client_args, stdout=log_fh, stderr=subprocess.STDOUT,
                stdin=token_input, start_new_session=True,
            )
        runtime_logging.log.info(f"[import_local_source] SMC 客户端安装进程已启动, PID={proc.pid}")

        # 轮询等待客户端注册完成（最多 30 秒）
        source_id = None
        log_content = ""
        poll_intervals = [5, 5, 5, 5, 5, 5]
        for wait_sec in poll_intervals:
            time.sleep(wait_sec)
            try:
                if os.path.isfile(log_file):
                    with open(log_file, "r", encoding="utf-8", errors="replace") as f:
                        log_content = f.read()
            except Exception:
                pass
            match = re.search(r"Import Source Server \[(s-[a-z0-9]+)\] Successfully!", log_content)
            if match:
                source_id = match.group(1)
                runtime_logging.log.info(f"[import_local_source] 从日志提取到 SourceId: {source_id}")
                break

        # 解析结果
        error_markers = [
            "ERROR", "Error", "error", "FAIL", "Fail", "failed",
            "exception", "Exception", "permission denied", "Permission denied",
            "No such file", "not found",
        ]
        success_markers = ["Successfully", "success", "SMC client started", "Import Source Server"]

        errors_found = [m for m in error_markers if m in log_content]
        has_success = any(m in log_content for m in success_markers)

        # 日志未获取到 SourceId 时，从本机 SMC 客户端 client_data 精确读取 last_source_id
        # （禁止用 list_sources 全量扫描 + hostname 猜测，无法区分本机源与其他源）
        if not source_id and has_success:
            runtime_logging.log.info("[import_local_source] 日志中未找到 SourceId，尝试从本机 client_data 读取 last_source_id")
            try:
                local = source_identity._read_local_last_source_id(os_type)
                if local.get("source_id"):
                    source_id = local["source_id"]
                    runtime_logging.log.info(f"[import_local_source] 从 client_data 读取到 SourceId: {source_id}")
            except Exception as cd_exc:
                runtime_logging.log.warning(f"[import_local_source] 读取本机 client_data 失败: {cd_exc}")

        result = {
            "status": "success" if (has_success or not errors_found) else "failed",
            "message": "本机 SMC 客户端安装已启动" if not errors_found else "安装过程中发现异常",
            "platform": platform_info,
            "log_preview": log_content[-2000:] if len(log_content) > 2000 else log_content,
            "workflow_stage": 2,
            "next_operation": "get_local_source_id",
            "next_allowed_operations": ["get_local_source_id"],
        }
        if source_id:
            result["SourceId"] = source_id
            result["message"] = f"本机已成功注册为迁移源 {source_id}"
        if errors_found:
            result["errors"] = errors_found
        if has_success:
            result["has_success_marker"] = True
        if not source_id and not errors_found:
            result["message"] += "。注意：未能自动获取 SourceId，请调用 get_local_source_id 有界读取本机 client_data，禁止使用 wait_source 或账号级列表猜测。"

        return result

    except urllib.error.URLError as e:
        return {
            "status": "failed",
            "error": f"下载客户端脚本失败: {e}。请检查官方地址的网络连接。",
            "platform": platform_info,
        }
    except subprocess.TimeoutExpired:
        return {
            "status": "partial",
            "message": "安装命令已发送，但等待超时。客户端可能仍在后台安装中，请稍后用 check_client_status 检查。",
            "platform": platform_info,
        }
    except Exception as e:
        return {"status": "failed", "error": str(e), "platform": platform_info}
