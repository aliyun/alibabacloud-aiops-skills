"""Host execution: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import re
import csv
import sys
import json
import shlex
import socket
import subprocess
import tempfile
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
import host_validation
import migration_constants
import runtime_logging


_ECS_METADATA_BASE = "http://100.100.100.200"


_METADATA_TIMEOUT = 1.5  # 秒，非 ECS 环境快速超时


def _metadata_get(path: str, headers: Optional[dict] = None) -> str:
    """向 ECS 元数据服务发起 GET 请求，返回响应文本。超时或不可达抛异常。"""
    url = f"{_ECS_METADATA_BASE}{path}"
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=_METADATA_TIMEOUT) as resp:
        return resp.read().decode("utf-8").strip()


def _is_on_ecs() -> bool:
    """快速判断是否运行在 ECS 实例上（仅用于凭证缺失时的诊断提示）。"""
    try:
        return bool(_metadata_get("/latest/meta-data/instance-id"))
    except Exception:
        return False


def get_instance_metadata() -> dict:
    """读取当前 ECS 实例元数据，替代 Agent 直接 Invoke-RestMethod/curl 访问元数据服务。"""
    try:
        instance_id = _metadata_get("/latest/meta-data/instance-id")
    except Exception:
        return {"status": "unavailable", "is_ecs": False, "metadata": {"instance_id": None}}

    meta_paths = {
        "region_id": "/latest/meta-data/region-id",
        "zone_id": "/latest/meta-data/zone-id",
        "instance_type": "/latest/meta-data/instance-type",
        "image_id": "/latest/meta-data/image-id",
        "private_ipv4": "/latest/meta-data/private-ipv4",
        "mac": "/latest/meta-data/mac",
    }
    metadata: Dict[str, Any] = {"instance_id": instance_id}
    for key, path in meta_paths.items():
        try:
            metadata[key] = _metadata_get(path)
        except Exception:
            metadata[key] = None

    mac = metadata.get("mac")
    if mac:
        for key, path in {
            "vpc_id": f"/latest/meta-data/network/interfaces/macs/{mac}/vpc-id",
            "vswitch_id": f"/latest/meta-data/network/interfaces/macs/{mac}/vswitch-id",
        }.items():
            try:
                metadata[key] = _metadata_get(path)
            except Exception:
                metadata[key] = None

    return {"status": "success", "is_ecs": True, "metadata": metadata}


def detect_platform() -> dict:
    """
    检测当前系统平台信息，用于判断本地迁移可行性。

    Returns:
        {
            "os_type": "linux" | "windows",
            "architecture": "x86_64" | "aarch64" | ...,
            "hostname": "...",
            "is_privileged": true/false,
            "kernel": "...",
            "smc_client_installed": true/false,
            "smc_client_path": "/smc/go2aliyun_client*/go2aliyun_client" | null,
            "is_ecs": true/false,
            "ecs_metadata": {                  # null if not on ECS
                "instance_id": "i-xxx",
                "region_id": "cn-hangzhou",
                "zone_id": "cn-hangzhou-h",
                "instance_type": "ecs.g7.large",
                "image_id": "m-xxx",
                "private_ipv4": "172.16.x.x",
                "mac": "00:16:3e:xx:xx:xx",
                "vpc_id": "vpc-xxx",
                "vswitch_id": "vsw-xxx"
            }
        }
    """
    import platform as _platform
    import subprocess

    runtime_logging.log.info("[detect_platform] 开始检测系统平台信息")
    os_type = "windows" if sys.platform == "win32" else "linux"
    arch = _platform.machine()
    hostname = socket.gethostname()
    kernel = _platform.release()
    runtime_logging.log.debug(f"[detect_platform] OS: {os_type}, Arch: {arch}, Hostname: {hostname}")

    # 检查权限
    is_privileged = False
    if os_type == "linux":
        is_privileged = os.geteuid() == 0
    else:
        try:
            import ctypes
            is_privileged = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            is_privileged = False

    runtime_logging.log.info(f"[detect_platform] 权限检查: {'root' if is_privileged else '普通用户'}")

    # 检查 SMC 客户端是否已安装
    smc_client_installed = False
    smc_client_path = None
    if os_type == "linux":
        candidates = []
        for root in (Path("/smc"), Path("/root")):
            try:
                candidates.extend(root.glob("go2aliyun_client*/go2aliyun_client"))
            except OSError:
                pass
        candidates = sorted(
            (path for path in candidates if path.is_file()),
            key=lambda path: str(path),
        )
        if candidates:
            smc_client_installed = True
            smc_client_path = str(candidates[-1])
        elif os.path.isfile("/smc/smc_daemon"):
            # 兼容早期客户端布局；当前官方安装包使用版本目录中的
            # go2aliyun_client 可执行文件，不再保证存在该入口。
            smc_client_installed = True
            smc_client_path = "/smc/smc_daemon"
    else:
        win_path = r"C:\smc\smc_daemon.exe"
        if os.path.isfile(win_path):
            smc_client_installed = True
            smc_client_path = win_path

    # 检查客户端运行状态（如果已安装）
    smc_client_status = None
    if smc_client_installed and smc_client_path:
        try:
            if Path(smc_client_path).name == "go2aliyun_client":
                r = subprocess.run(
                    ["pgrep", "-f", "[g]o2aliyun_client"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
                smc_client_status = "RUNNING" if r.returncode == 0 else "STOPPED"
            else:
                r = subprocess.run(
                    [smc_client_path, "--status"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
                )
                output = r.stdout.decode('utf-8', errors='replace').strip() if r.stdout else ""
                if "RUNNING" in output:
                    smc_client_status = "RUNNING"
                elif "STOPPED" in output:
                    smc_client_status = "STOPPED"
                else:
                    smc_client_status = "UNKNOWN"
        except Exception:
            smc_client_status = "UNKNOWN"
        runtime_logging.log.info(f"[detect_platform] SMC 客户端: 已安装, 状态: {smc_client_status}")
    else:
        runtime_logging.log.info("[detect_platform] SMC 客户端: 未安装")

    # ECS 实例元数据探测（http://100.100.100.200，仅阿里云 ECS 环境可达）
    is_ecs = _is_on_ecs()
    ecs_metadata = None
    if is_ecs:
        runtime_logging.log.info("[detect_platform] 检测到阿里云 ECS 环境，开始获取实例元数据")
        ecs_metadata = {}
        try:
            mac = _metadata_get("/latest/meta-data/mac")
        except Exception:
            mac = None
        meta_paths = {
            "instance_id":  "/latest/meta-data/instance-id",
            "region_id":    "/latest/meta-data/region-id",
            "zone_id":      "/latest/meta-data/zone-id",
            "instance_type": "/latest/meta-data/instance-type",
            "image_id":     "/latest/meta-data/image-id",
            "private_ipv4": "/latest/meta-data/private-ipv4",
            "mac":          "/latest/meta-data/mac",
        }
        if mac:
            meta_paths["vpc_id"] = f"/latest/meta-data/network/interfaces/macs/{mac}/vpc-id"
            meta_paths["vswitch_id"] = f"/latest/meta-data/network/interfaces/macs/{mac}/vswitch-id"
        for key, path in meta_paths.items():
            try:
                ecs_metadata[key] = _metadata_get(path)
            except Exception:
                pass
        runtime_logging.log.info(f"[detect_platform] ECS 元数据: {json.dumps(ecs_metadata, ensure_ascii=False)}")
    else:
        runtime_logging.log.info("[detect_platform] 非阿里云 ECS 环境")

    return {
        "os_type": os_type,
        "architecture": arch,
        "hostname": hostname,
        "is_privileged": is_privileged,
        "kernel": kernel,
        "smc_client_installed": smc_client_installed,
        "smc_client_path": smc_client_path,
        "smc_client_status": smc_client_status,
        "is_ecs": is_ecs,
        "ecs_metadata": ecs_metadata,
    }


def _run_on_target(
    cmd: str,
    mode: str = "ssh",
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    timeout: int = 30,
) -> "subprocess.CompletedProcess":
    """
    在目标机器上执行命令，支持本地或 SSH 两种模式。

    Args:
        cmd:      要执行的 shell 命令
        mode:     "local"（本地 subprocess）或 "ssh"（SSH 远程）
        host:     SSH 目标主机（mode=ssh 时必需）
        user:     SSH 用户名
        port:     SSH 端口
        password: SSH 密码
        key_file: SSH 私钥路径
        timeout:  超时时间（秒）

    Returns:
        dict with keys: returncode, stdout (str), stderr (str)
    """
    import subprocess

    if mode == "local":
        # shell=True 保留原因：_run_on_target 接收的 cmd 均为代码中固定定义的命令字符串
        # （analyze_source/repair_source/verify_target/run_remote_cmd 等函数中的固定模板），
        # 不含用户输入。用户提供的参数已通过正则校验 + shlex.quote 二次防御，无法注入。
        # 这些命令广泛使用 || / && / | 等 shell 操作符（如 `df -BG ... || df -k`），
        # 拆分为多次 subprocess 调用会显著增加代码复杂度且无实际安全收益。
        result = subprocess.run(
            cmd, shell=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
        )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout.decode('utf-8', errors='replace') if result.stdout else "",
            "stderr": result.stderr.decode('utf-8', errors='replace') if result.stderr else "",
        }

    # mode == "ssh"
    host_validation._ensure_remote_ssh_supported()
    if not host:
        raise ValueError("SSH 模式需要提供 host 参数")
    # host/user/port 校验（规范 §1.3.1，与 import_source_via_ssh 同等约束）
    if not migration_constants._HOST_PATTERN.match(host):
        raise ValueError(f"host 含非法字符或为空: {host!r}")
    if not migration_constants._USER_PATTERN.match(user):
        raise ValueError(f"user 不符合规范: {user!r}")
    if not (isinstance(port, int) and 1 <= port <= 65535):
        raise ValueError(f"port 必须是 1-65535 的整数: {port!r}")
    if key_file and not os.path.isfile(key_file):
        raise ValueError(f"key_file 文件不存在: {key_file}")

    ssh_cmd = ["ssh", "-o", "StrictHostKeyChecking=accept-new"]
    if not password:
        ssh_cmd += ["-o", "BatchMode=yes"]
    ssh_cmd += ["-p", str(port)]
    if key_file:
        ssh_cmd += ["-i", key_file]
    ssh_cmd += [f"{user}@{host}", cmd]

    sshpass_file: Optional[str] = None
    if password and not key_file:
        host_validation._validate_ssh_password(password)
        fd, sshpass_file = tempfile.mkstemp(prefix="smc-sshpass-", text=True)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(password)
        except Exception:
            try:
                os.unlink(sshpass_file)
            except OSError:
                pass
            raise
        ssh_cmd = ["sshpass", "-f", sshpass_file] + ssh_cmd

    try:
        result = subprocess.run(
            ssh_cmd,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
        )
        return {
            "returncode": result.returncode,
            "stdout": result.stdout.decode('utf-8', errors='replace') if result.stdout else "",
            "stderr": result.stderr.decode('utf-8', errors='replace') if result.stderr else "",
        }
    finally:
        if sshpass_file:
            try:
                os.unlink(sshpass_file)
            except OSError:
                pass


def _parse_wmic_csv(stdout: str, required_columns: Tuple[str, ...]) -> List[Dict[str, str]]:
    """Parse WMIC CSV by header names because WMIC may reorder requested columns."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        return []

    reader = csv.DictReader(lines)
    if not reader.fieldnames:
        return []

    normalized_fields = {
        field: field.lstrip("\ufeff").strip()
        for field in reader.fieldnames
        if field is not None
    }
    if not set(required_columns).issubset(normalized_fields.values()):
        return []

    rows: List[Dict[str, str]] = []
    for raw_row in reader:
        row = {
            normalized_fields[field]: str(value or "").strip()
            for field, value in raw_row.items()
            if field in normalized_fields
        }
        if any(row.get(column) for column in required_columns):
            rows.append(row)
    return rows


_REMOTE_DIAGNOSTIC_COMMANDS = {
    "test_ssh": (
        "echo 'SSH_OK'",
        "echo 'SSH_OK'",
        "Test SSH connectivity",
        (False, None, None),
    ),
    "check_port": (
        "ss -tlnp 2>/dev/null | grep ':{target}' || echo 'PORT_NOT_LISTENING'",
        "netstat -an | findstr ':{target}' || echo 'PORT_NOT_LISTENING'",
        "Check if a TCP port is listening",
        (True, r"^\d{1,5}$", "port"),
    ),
    "check_package": (
        "rpm -q {target} 2>/dev/null || dpkg -l {target} 2>/dev/null || echo 'PACKAGE_NOT_FOUND'",
        "powershell -Command \"Get-Package -Name '{target}' 2>$null\" || echo 'PACKAGE_NOT_FOUND'",
        "Check if a package is installed",
        (True, r"^[a-zA-Z0-9_\-+.]{1,64}$", None),
    ),
    "check_service": (
        "systemctl is-active {target} 2>/dev/null || echo 'SERVICE_NOT_FOUND'",
        "powershell -Command \"Get-Service -Name '{target}' 2>$null | Select-Object Status,Name\" || echo 'SERVICE_NOT_FOUND'",
        "Check systemd/Windows service status",
        (True, r"^[a-zA-Z0-9_\-\.]{1,64}$", None),
    ),
    "check_network": (
        "ping -c 1 -W 2 {target} >/dev/null 2>&1 && echo 'REACHABLE' || echo 'UNREACHABLE'",
        "powershell -Command \"Test-Connection -ComputerName '{target}' -Count 1 -Quiet\"",
        "Check network connectivity to a host",
        (True, r"^[a-zA-Z0-9][a-zA-Z0-9.\-]{0,253}$", None),
    ),
}


def run_remote_cmd(
    cmd_name: str,
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
    target: Optional[str] = None,
) -> dict:
    """
    受控远程诊断命令执行。

    仅允许预定义的白名单诊断命令（test_ssh/check_port/check_package/check_service/
    check_network），替代 Agent 直接调用 ssh 执行裸命令。

    所有命令模板为固定字符串，target 参数经严格正则校验 + shlex.quote 二次防御
    （规范 §1.3.1）。

    Args:
        cmd_name: 诊断命令名（必须在白名单中）
        host:     SSH 目标主机（SSH 模式必填）
        user:     SSH 用户名
        port:     SSH 端口
        password: SSH 密码
        key_file: SSH 私钥路径
        os_type:  linux 或 windows
        mode:     "ssh"（远程）或 "local"（本机）
        target:   命令参数（含义随 cmd_name 变化：端口号/包名/服务名/主机名/文件路径）

    Returns:
        {"status": "success", "cmd_name": "...", "returncode": 0,
         "stdout": "...", "stderr": "..."}
    """
    # 校验 cmd_name 在白名单中
    if cmd_name not in _REMOTE_DIAGNOSTIC_COMMANDS:
        allowed = ", ".join(sorted(_REMOTE_DIAGNOSTIC_COMMANDS.keys()))
        return {"status": "error", "error": f"未知诊断命令: {cmd_name!r}，允许: {allowed}"}

    linux_cmd, win_cmd, description, target_spec = _REMOTE_DIAGNOSTIC_COMMANDS[cmd_name]
    target_required, target_pattern, target_validate = target_spec

    runtime_logging.log.info(f"[run_remote_cmd] 执行诊断命令: {cmd_name} ({description}), mode={mode}")

    # 校验 target 参数
    safe_target = ""
    if target_required:
        if not target:
            return {"status": "error", "error": f"命令 {cmd_name} 需要 target 参数"}
        if not re.match(target_pattern, target):
            return {"status": "error", "error": f"target 参数校验失败: {target!r}"}
        # 额外校验
        if target_validate == "port":
            port_num = int(target)
            if not (1 <= port_num <= 65535):
                return {"status": "error", "error": f"端口号必须在 1-65535 范围内: {target}"}
        safe_target = shlex.quote(target)

    # 选择命令模板并填充 target
    cmd_template = linux_cmd if os_type.lower() != "windows" else win_cmd
    cmd = cmd_template.replace("{target}", safe_target) if target_required else cmd_template

    # SSH 模式下校验 host/user/port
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
            if "token" not in str(e).lower():
                return {"status": "error", "error": str(e)}

    try:
        result = _run_on_target(
            cmd, mode=mode, host=host, user=user, port=port,
            password=password, key_file=key_file, timeout=15,
        )
    except FileNotFoundError:
        return host_validation._ssh_dependency_missing_response()
    except Exception as e:
        return {"status": "error", "error": str(e)}

    return {
        "status": (
            "success"
            if int(result.get("returncode", -1)) == 0
            else "error"
        ),
        "cmd_name": cmd_name,
        "description": description,
        "returncode": result.get("returncode", -1),
        "stdout": (result.get("stdout") or "")[-5000:],
        "stderr": (result.get("stderr") or "")[-2000:],
    }


class NoDownloadRedirect(urllib.request.HTTPRedirectHandler):
    """Keep downloads on the exact endpoint checked before the request."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("SMC download redirects are not allowed")


def _display_download_url(url: str) -> str:
    """Return a narrow display form without URL credentials or signed data."""
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parsed.port
    netloc = f"{host}:{port}" if port is not None else host
    return urllib.parse.urlunsplit(
        (parsed.scheme, netloc, parsed.path, "", "")
    )


def download_file(
    url: str,
    dest: str,
    max_size_mb: int = 500,
) -> dict:
    """
    受控文件下载，替代 Agent 直接调用 curl/wget。

    Only direct HTTPS downloads from the official SMC artifact directory are allowed.
    目标路径必须在 /tmp/ 或当前工作目录下，禁止目录穿越。

    Args:
        url:          下载地址（必须 HTTPS，host 在白名单内）
        dest:         本地保存路径（必须在 /tmp/ 或工作目录下）
        max_size_mb:  最大文件大小（MB），默认 500

    Returns:
        {"status": "success/failed", "dest": "...", "size_bytes": ..., "url": "display-only URL"}
    """
    # 1. URL 校验
    try:
        parsed = urllib.parse.urlsplit(url)
        display_url = _display_download_url(url)
    except (ValueError, TypeError):
        return {"status": "failed", "error": "无效的 SMC 下载地址"}

    host = migration_constants.SMC_ARTIFACT_HOST
    # Check the full authority and literal path. Signed queries never select the host.
    if (
        parsed.scheme != "https"
        or parsed.netloc.lower() not in {host, f"{host}:443"}
        or not re.fullmatch(r"/smc/[A-Za-z0-9._~/-]+", parsed.path)
        or any(part in {"", ".", ".."} for part in parsed.path.split("/")[2:])
    ):
        return {"status": "failed", "error": f"仅允许从 https://{host}/smc/ 直接下载文件"}
    runtime_logging.log.info(f"[download_file] 下载: {display_url} -> {dest}")

    # 2. 目标路径校验
    if ".." in dest:
        return {"status": "failed", "error": f"目标路径包含目录穿越: {dest}"}

    dest_path = Path(dest).resolve()
    tmp_dir = Path("/tmp").resolve()
    cwd = Path.cwd().resolve()

    # 目标路径必须在 /tmp 或工作目录下
    try:
        dest_path.relative_to(tmp_dir)
    except ValueError:
        try:
            dest_path.relative_to(cwd)
        except ValueError:
            return {
                "status": "failed",
                "error": f"目标路径必须在 /tmp/ 或当前工作目录下: {dest_path}",
            }

    # 3. 执行下载
    max_bytes = max_size_mb * 1024 * 1024
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "smc-ops/1.0"})
        opener = urllib.request.build_opener(NoDownloadRedirect())
        with opener.open(req, timeout=60) as resp:
            # 检查 Content-Length
            content_length = resp.headers.get("Content-Length")
            if content_length and int(content_length) > max_bytes:
                return {
                    "status": "failed",
                    "error": f"文件大小 {int(content_length)} 字节超过限制 {max_bytes} 字节 ({max_size_mb}MB)",
                }

            # 确保目标目录存在
            dest_path.parent.mkdir(parents=True, exist_ok=True)

            # 流式下载并写入文件
            downloaded = 0
            with open(dest_path, "wb") as f:
                while True:
                    chunk = resp.read(8192)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > max_bytes:
                        f.close()
                        dest_path.unlink(missing_ok=True)
                        return {
                            "status": "failed",
                            "error": f"下载超过大小限制 {max_size_mb}MB",
                        }
                    f.write(chunk)

        runtime_logging.log.info(f"[download_file] 下载完成: {dest_path}, {downloaded} 字节")
        return {
            "status": "success",
            "url": display_url,
            "dest": str(dest_path),
            "size_bytes": downloaded,
        }

    except urllib.error.URLError as e:
        return {"status": "failed", "error": f"下载失败: {e}"}
    except Exception as e:
        return {"status": "failed", "error": str(e)}


def run_local_process(argv, **options):
    """Run an internally constructed argv; shell commands use _run_on_target."""
    if not isinstance(argv, (list, tuple)) or not argv or options.get("shell"):
        raise ValueError("Local process execution requires a non-empty argv without shell")
    return subprocess.run(argv, **options)


def start_background_process(argv, **options):
    """Start an internally constructed client argv without a shell."""
    if not isinstance(argv, (list, tuple)) or not argv or options.get("shell"):
        raise ValueError("Background execution requires a non-empty argv without shell")
    return subprocess.Popen(argv, **options)
