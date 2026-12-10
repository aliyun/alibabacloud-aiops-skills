"""Credentials: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import json
import configparser
import tempfile
from pathlib import Path
import host_validation
import roa_client
import runtime_logging


def _read_credentials_file() -> tuple:
    """从凭证文件读取激活码，优先 JSON 格式，fallback INI 格式。"""
    smc_dir = Path.home() / ".smc"

    json_path = smc_dir / "credentials.json"
    if json_path.is_file():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
            tid = data.get("access_token_id", "")
            tcode = data.get("access_token_code", "")
            if tid and tcode:
                return (tid, tcode)
        except Exception as exc:
            runtime_logging.log.warning("[_read_credentials_file] 读取 credentials.json 失败: %s", exc)

    ini_path = smc_dir / "credentials"
    if ini_path.is_file():
        try:
            cp = configparser.ConfigParser()
            cp.read(str(ini_path), encoding="utf-8")
            section = "default" if cp.has_section("default") else (cp.sections()[0] if cp.sections() else "")
            if section:
                tid = cp.get(section, "access_token_id", fallback="")
                tcode = cp.get(section, "access_token_code", fallback="")
                if tid and tcode:
                    runtime_logging.log.info("[_read_credentials_file] 从 INI 格式 credentials 读取激活码")
                    return (tid, tcode)
        except Exception as exc:
            runtime_logging.log.warning("[_read_credentials_file] 读取 INI credentials 失败: %s", exc)

    return ("", "")


def _get_roa_client() -> roa_client.SMCROAClient:
    """创建 SMCROAClient（优先环境变量，其次凭证文件）。"""
    token_id = os.environ.get("SMC_ACCESS_TOKEN_ID", "")
    token_code = os.environ.get("SMC_ACCESS_TOKEN_CODE", "")
    if not token_id or not token_code:
        token_id, token_code = _read_credentials_file()
    if not token_id or not token_code:
        raise EnvironmentError(
            "缺少激活码配置。请先通过 configure_credentials 输入完整激活码；"
            "激活码可在 SMC 控制台创建: https://smcnext.console.aliyun.com"
        )
    try:
        host_validation._validate_token_and_url(token_id, token_code)
    except ValueError as exc:
        raise EnvironmentError(
            f"激活码配置格式无效: {exc}。请重新输入完整激活码。"
        ) from exc
    return roa_client.SMCROAClient(token_id, token_code)


def configure_credentials(access_token_id: str, access_token_code: str) -> dict:
    """配置 SMC 激活码到凭证文件 (~/.smc/credentials.json)。

    自动创建目录、写入凭证并尝试收紧权限，免去手动 shell 操作触发审批。
    """
    host_validation._validate_token_and_url(access_token_id, access_token_code)

    smc_dir = Path.home() / ".smc"
    cred_file = smc_dir / "credentials.json"

    smc_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if smc_dir.is_symlink() or (os.name != "nt" and smc_dir.stat().st_uid != os.geteuid()):
        raise ValueError("Unsafe SMC credential directory")
    if os.name != "nt" and smc_dir.stat().st_mode & 0o777 != 0o700:
        smc_dir.chmod(0o700)

    cred_data = {
        "access_token_id": access_token_id,
        "access_token_code": access_token_code,
    }
    # Never expose a newly written secret under the caller's default umask.
    fd, pending = tempfile.mkstemp(dir=smc_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            json.dump(cred_data, fp, indent=2, ensure_ascii=False)
        os.replace(pending, cred_file)
    finally:
        Path(pending).unlink(missing_ok=True)

    permission_status = "not_verified"
    try:
        cred_file.chmod(0o600)
        if os.name == "nt":
            permission_status = "windows_acl_not_verified"
        else:
            actual_mode = cred_file.stat().st_mode & 0o777
            permission_status = (
                "0600_verified" if actual_mode == 0o600
                else f"unexpected_mode_{actual_mode:04o}"
            )
    except OSError as exc:
        permission_status = "chmod_failed"
        runtime_logging.log.warning("[configure_credentials] 无法验证凭证文件权限: %s", exc)

    # 同时设置环境变量，使当前进程后续 API 调用直接可用
    os.environ["SMC_ACCESS_TOKEN_ID"] = access_token_id
    os.environ["SMC_ACCESS_TOKEN_CODE"] = access_token_code

    masked = access_token_id[:6] + "****"
    runtime_logging.log.info(f"[configure_credentials] 激活码已配置: {masked}")

    if permission_status == "0600_verified":
        permission_message = "POSIX 权限 0600 已验证"
    else:
        permission_message = (
            f"文件权限状态 {permission_status}；"
            "请通过操作系统权限管理确认仅当前用户可读"
        )

    return {
        "success": True,
        "method": "access_token",
        "file": str(cred_file),
        "token_id_prefix": masked,
        "permission_status": permission_status,
        "message": f"激活码已保存到 {cred_file}（{permission_message}）",
    }


def detect_credentials() -> dict:
    """检查激活码是否已配置（诊断用，检查凭证文件和环境变量）。"""
    runtime_logging.log.info("[detect_credentials] 检测激活码配置")
    token_id = os.environ.get("SMC_ACCESS_TOKEN_ID", "")
    token_code = os.environ.get("SMC_ACCESS_TOKEN_CODE", "")
    source = "env"

    if not token_id or not token_code:
        token_id, token_code = _read_credentials_file()
        source = "file"

    if token_id and token_code:
        source_desc = "环境变量" if source == "env" else "凭证文件(~/.smc/)"
        try:
            host_validation._validate_token_and_url(token_id, token_code)
        except ValueError as exc:
            runtime_logging.log.warning("[detect_credentials] 激活码格式无效(%s)", source_desc)
            return {
                "method": "invalid",
                "source": source_desc,
                "details": (
                    f"已检测到激活码配置，但格式无效（{exc}）。"
                    "请重新输入完整激活码；无效值不会覆盖已有有效配置。"
                ),
            }

        masked = token_id[:6] + "****"
        runtime_logging.log.info(f"[detect_credentials] 检测到激活码({source_desc}): {masked}")
        return {
            "method": "access_token",
            "source": source_desc,
            "token_id_prefix": masked,
            "details": f"已检测到激活码配置(来源: {source_desc}, ID: {masked})，可正常调用 SMC API。",
        }

    runtime_logging.log.warning("[detect_credentials] 未检测到激活码配置")
    return {
        "method": "none",
        "details": (
            "未检测到激活码配置。请通过 configure_credentials 输入完整激活码；"
            "激活码可在 SMC 控制台创建: https://smcnext.console.aliyun.com"
        ),
    }
