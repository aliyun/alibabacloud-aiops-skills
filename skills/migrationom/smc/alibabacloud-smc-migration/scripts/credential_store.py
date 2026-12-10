#!/usr/bin/env python3
"""Encrypted SSH credential storage for reusable migration connections.

Migration Registry stores only opaque ``credential_ref`` values. Passwords are
encrypted with AES-256-GCM using a per-record HKDF-SHA256 derived key. The
random master key is stored separately from Registry and protected by file
permissions.
"""
from __future__ import annotations

import base64
import json
import os
import re
import stat
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


class CredentialStoreError(RuntimeError):
    """Raised when encrypted credential storage cannot be used safely."""


def _default_secret_dir() -> Path:
    override = os.environ.get("SMC_SECRET_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return Path(local_app_data) / "SMCClaw" / "secrets"
        return Path.home() / ".smc" / "secrets"
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return Path("/var/lib/smcclaw/secrets")
    return Path.home() / ".smc" / "secrets"


SECRET_DIR = _default_secret_dir()
MASTER_KEY_PATH = SECRET_DIR / "master.key"
STORE_PATH = SECRET_DIR / "ssh_credentials.json"

_STORE_VERSION = 1
_MASTER_KEY_BYTES = 32
_SALT_BYTES = 16
_NONCE_BYTES = 12
_MAX_PASSWORD_CHARS = 4096
_CREDENTIAL_REF_PATTERN = re.compile(r"^sshcred-[a-f0-9]{32}$")
_REDACTED_PASSWORDS = {
    "***",
    "[redacted]",
    "<redacted>",
    "[secret]",
    "<secret>",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _load_crypto():
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    except ImportError as exc:
        raise CredentialStoreError(
            "缺少加密依赖 cryptography。请先运行 scripts/setup.sh 或 scripts/setup.cmd。"
        ) from exc
    return hashes, AESGCM, HKDF


def _ensure_secret_dir() -> None:
    SECRET_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        os.chmod(SECRET_DIR, 0o700)


def _assert_private_file(path: Path) -> None:
    if os.name == "nt" or not path.exists():
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise CredentialStoreError(
            f"敏感文件权限不安全: {path}，必须仅当前用户可读写（0600）。"
        )


def _write_new_master_key(path: Path, key: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(str(path), flags, 0o600)
    try:
        os.write(fd, key)
        os.fsync(fd)
    finally:
        os.close(fd)
    if os.name != "nt":
        os.chmod(path, 0o600)


def _get_master_key() -> bytes:
    _ensure_secret_dir()
    if not MASTER_KEY_PATH.exists():
        if STORE_PATH.exists():
            raise CredentialStoreError(
                "加密凭据仓库存在但 master.key 缺失，无法恢复密码；请从安全备份恢复主密钥。"
            )
        key = os.urandom(_MASTER_KEY_BYTES)
        try:
            _write_new_master_key(MASTER_KEY_PATH, key)
        except FileExistsError:
            pass
    _assert_private_file(MASTER_KEY_PATH)
    key = MASTER_KEY_PATH.read_bytes()
    if len(key) != _MASTER_KEY_BYTES:
        raise CredentialStoreError("master.key 格式无效，必须是 32 字节随机密钥。")
    return key


def _empty_store() -> Dict[str, Any]:
    return {"version": _STORE_VERSION, "credentials": {}}


def _load_store() -> Dict[str, Any]:
    if not STORE_PATH.exists():
        return _empty_store()
    _assert_private_file(STORE_PATH)
    try:
        data = json.loads(STORE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CredentialStoreError(f"加密凭据仓库读取失败: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.get("version") != _STORE_VERSION
        or not isinstance(data.get("credentials"), dict)
    ):
        raise CredentialStoreError("加密凭据仓库格式无效或版本不受支持。")
    return data


def _save_store(data: Dict[str, Any]) -> None:
    _ensure_secret_dir()
    content = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    fd, tmp_path = tempfile.mkstemp(
        dir=str(SECRET_DIR), prefix=".ssh_credentials_", suffix=".tmp"
    )
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        os.write(fd, content)
        os.fsync(fd)
        os.close(fd)
        os.replace(tmp_path, STORE_PATH)
        if os.name != "nt":
            os.chmod(STORE_PATH, 0o600)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def is_redacted_password(password: str) -> bool:
    """Return whether a value is a known redaction placeholder."""
    return isinstance(password, str) and password.strip().lower() in _REDACTED_PASSWORDS


def _validate_password(password: str) -> None:
    if not isinstance(password, str) or not password:
        raise ValueError("SSH 密码不能为空。")
    if is_redacted_password(password):
        raise ValueError("SSH 密码已被脱敏为占位符，请重新提供真实密码。")
    if "\x00" in password or "\r" in password or "\n" in password:
        raise ValueError("SSH 密码不能包含 NUL 或换行符。")
    if len(password) > _MAX_PASSWORD_CHARS:
        raise ValueError(f"SSH 密码长度不能超过 {_MAX_PASSWORD_CHARS} 个字符。")


def _validate_ref(credential_ref: str) -> None:
    if not _CREDENTIAL_REF_PATTERN.fullmatch(credential_ref or ""):
        raise ValueError("credential_ref 格式无效。")


def _derive_key(master_key: bytes, salt: bytes, credential_ref: str) -> bytes:
    hashes, _, HKDF = _load_crypto()
    info = f"alibabacloud-smc:ssh-password:v1:{credential_ref}".encode("utf-8")
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=info,
    ).derive(master_key)


def save_password(password: str, credential_ref: Optional[str] = None) -> str:
    """Encrypt and save an SSH password, returning its opaque reference."""
    _validate_password(password)
    if credential_ref:
        _validate_ref(credential_ref)
    else:
        credential_ref = f"sshcred-{uuid.uuid4().hex}"

    master_key = _get_master_key()
    salt = os.urandom(_SALT_BYTES)
    nonce = os.urandom(_NONCE_BYTES)
    key = _derive_key(master_key, salt, credential_ref)
    _, AESGCM, _ = _load_crypto()
    aad = credential_ref.encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, password.encode("utf-8"), aad)

    store = _load_store()
    previous = store["credentials"].get(credential_ref, {})
    now = _now_iso()
    store["credentials"][credential_ref] = {
        "type": "ssh_password",
        "algorithm": "AES-256-GCM",
        "kdf": "HKDF-SHA256",
        "salt": base64.b64encode(salt).decode("ascii"),
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "created_at": previous.get("created_at", now),
        "updated_at": now,
    }
    _save_store(store)
    return credential_ref


def load_password(credential_ref: str) -> str:
    """Decrypt an SSH password for immediate in-process use."""
    _validate_ref(credential_ref)
    store = _load_store()
    record = store["credentials"].get(credential_ref)
    if not isinstance(record, dict):
        raise CredentialStoreError(f"未找到 SSH 凭据引用: {credential_ref}")
    try:
        salt = base64.b64decode(record["salt"], validate=True)
        nonce = base64.b64decode(record["nonce"], validate=True)
        ciphertext = base64.b64decode(record["ciphertext"], validate=True)
        key = _derive_key(_get_master_key(), salt, credential_ref)
        _, AESGCM, _ = _load_crypto()
        plaintext = AESGCM(key).decrypt(
            nonce, ciphertext, credential_ref.encode("utf-8")
        )
        password = plaintext.decode("utf-8")
    except Exception as exc:
        if isinstance(exc, CredentialStoreError):
            raise
        raise CredentialStoreError(
            f"SSH 凭据 {credential_ref} 解密失败，密文或主密钥可能已损坏。"
        ) from exc
    _validate_password(password)
    return password


def credential_status(credential_ref: str) -> Dict[str, Any]:
    """Return non-sensitive availability metadata without decrypting."""
    _validate_ref(credential_ref)
    _get_master_key()
    record = _load_store()["credentials"].get(credential_ref)
    if not isinstance(record, dict):
        return {"credential_ref": credential_ref, "available": False}
    return {
        "credential_ref": credential_ref,
        "available": True,
        "type": record.get("type", ""),
        "algorithm": record.get("algorithm", ""),
        "updated_at": record.get("updated_at", ""),
    }


def delete_password(credential_ref: str) -> bool:
    """Delete one encrypted SSH password. Returns whether it existed."""
    _validate_ref(credential_ref)
    store = _load_store()
    existed = credential_ref in store["credentials"]
    if existed:
        del store["credentials"][credential_ref]
        _save_store(store)
    return existed
