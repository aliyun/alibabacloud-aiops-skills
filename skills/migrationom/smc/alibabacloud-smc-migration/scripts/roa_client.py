"""Roa client: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import uuid
import json
import os
import time
import hmac
import base64
import hashlib
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional, Dict, Any
from email.utils import formatdate
import requests
import runtime_logging


_SESSION_ID = uuid.uuid4().hex
_MANIFEST = Path(__file__).resolve().parents[1] / "references" / "manifest.json"


@lru_cache(maxsize=1)
def _user_agent() -> str:
    manifest = json.loads(_MANIFEST.read_text(encoding="utf-8"))
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid skill version in references/manifest.json")
    return f"AlibabaCloud-Agent-Skills/alibabacloud-smc-migration/{_SESSION_ID} skill-version/{version}"


class SMCROAClient:
    """SMC ROA API 客户端，使用激活码 (AccessToken) 认证。"""

    ENDPOINT = "https://smc.aliyuncs.com"
    RESOURCE_PREFIX = "/smc-service-aliyun-com/smc/"

    _UNSUPPORTED_ACTIONS = {
        "deleteSourceServer": "删除迁移源",
        "deleteReplicationJob": "删除迁移任务",
        "modifyReplicationJobAttribute": "修改迁移任务属性",
        "createAccessToken": "创建激活码",
        "listAccessTokens": "查询激活码列表",
        "deleteAccessToken": "删除激活码",
        "disableAccessToken": "禁用激活码",
    }

    def __init__(self, access_token_id: str, access_token_code: str):
        self.access_token_id = access_token_id
        self.access_token_code = access_token_code

    def _sign_request(self, body_bytes: bytes, action: str, date_str: str) -> str:
        body_md5 = base64.b64encode(hashlib.md5(body_bytes).digest()).decode()
        resource_url = self.RESOURCE_PREFIX + action
        string_to_sign = (
            f"POST\n"
            f"application/json\n"
            f"{body_md5}\n"
            f"application/json; charset=UTF-8\n"
            f"{date_str}\n"
            f"{resource_url}"
        )
        signature = base64.b64encode(
            hmac.new(
                self.access_token_code.encode("utf-8"),
                string_to_sign.encode("utf-8"),
                hashlib.sha1,
            ).digest()
        ).decode()
        return signature

    def call_api(self, action: str, params: Optional[Dict[str, Any]] = None,
                 retries: int = 3) -> Dict[str, Any]:
        """
        调用 SMC ROA API，失败时指数退避重试。

        Args:
            action: camelCase 格式的 API 名称
            params: 业务参数（不含 AccessKeyId / ApiName）
            retries: 最大重试次数

        Returns:
            响应 data 字段

        Raises:
            RuntimeError: API 返回 success=false 或网络异常
        """
        if action in self._UNSUPPORTED_ACTIONS:
            label = self._UNSUPPORTED_ACTIONS[action]
            raise RuntimeError(
                f"「{label}」操作当前不支持激活码认证模式，请在 SMC 控制台操作: "
                f"https://smcnext.console.aliyun.com"
            )

        if params is None:
            params = {}

        body = {"AccessKeyId": self.access_token_id, "ApiName": action, **params}
        body_bytes = json.dumps(body, separators=(",", ":")).encode("utf-8")
        user_agent = _user_agent()

        # Supply the TLS trust path explicitly to avoid Requests 2.32.x's
        # legacy zipped-path extraction on Python 3.9. Preserve CA overrides.
        ca_bundle = (os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("CURL_CA_BUNDLE")
                     or requests.certs.where())
        last_err: Optional[Exception] = None
        for attempt in range(retries):
            if attempt > 0:
                time.sleep(min(2 ** attempt, 8))
            try:
                date_str = formatdate(timeval=None, localtime=False, usegmt=True)
                signature = self._sign_request(body_bytes, action, date_str)
                url = self.ENDPOINT + self.RESOURCE_PREFIX + action
                headers = {
                    "Accept": "application/json",
                    "Content-Type": "application/json; charset=UTF-8",
                    "Content-MD5": base64.b64encode(
                        hashlib.md5(body_bytes).digest()
                    ).decode(),
                    "Date": date_str,
                    "Auth": f"acs {self.access_token_id}:{signature}",
                    "User-Agent": user_agent,
                }
                resp = requests.post(
                    url, data=body_bytes, headers=headers, timeout=30, verify=ca_bundle
                )
                result = resp.json()
                if not result.get("success"):
                    code = result.get("code", "Unknown")
                    msg = result.get("message", resp.text[:200])
                    raise RuntimeError(f"SMC API [{code}]: {msg}")
                return result.get("data", {})
            except (requests.exceptions.RequestException, ValueError) as e:
                last_err = e
                runtime_logging.log.warning(f"[call_api] {action} attempt {attempt+1} failed: {e}")
                continue
            except RuntimeError:
                raise

        raise RuntimeError(
            f"SMC API {action} 调用失败(重试{retries}次): {last_err}"
        )
