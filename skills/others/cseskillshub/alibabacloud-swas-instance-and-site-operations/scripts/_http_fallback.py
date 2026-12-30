#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only HTTP fallback when the aliyun CLI is unavailable.

Boundary:
  * strictly read-only: used only for auto-read APIs; every other action fails closed;
  * credentials come only from the selected or current aliyun CLI config profile
    materialized in memory; the CLI owns environment fallback and this module
    never reads credential environment variables; nothing is printed, persisted
    or cached;
  * RamRoleArn profiles fail closed (no implicit HTTP AssumeRole);
  * HTTPS only, redirects disabled, finite timeout/retries, errors masked.
"""
import hashlib
import hmac
import json
import os
import re
import socket
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

DEFAULT_TIMEOUT = int(os.environ.get("SWAS_HTTP_TIMEOUT", "45"))
MAX_ATTEMPTS = 2
TRANSIENT = ("ServiceUnavailable", "Throttling", "InternalError", "RequestTimeout", "SDK.ServerError")
_PROFILE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

# self-check: allow-next SECRET-FILE-ACCESS reads only the selected profile's materialized credentials in memory for read-only HTTP signing; never printed/persisted
CONFIG = os.path.expanduser("~/.aliyun/config.json")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def backend_mode():
    mode = (os.environ.get("SWAS_API_BACKEND") or "auto").strip().lower()
    return mode if mode in ("auto", "cli", "http") else "auto"


def _mask(text):
    try:
        from _cli import mask
        return mask(str(text or ""))[:240]
    except Exception:
        s = re.sub(r"LTAI[A-Za-z0-9]{6,}", "[AK]", str(text or ""))
        return re.sub(r"(?i)(access_?key_?secret|security_?token)\s*[=:]\s*\S+",
                      r"\1=[REDACTED]", s)[:240]


def _read_config():
    if not os.path.exists(CONFIG):
        return None
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError) as exc:
        raise ValueError("无法读取 CLI 配置: %s" % _mask(str(exc)))


def _profile_creds(prof, source):
    mode = str(prof.get("mode") or "AK")
    if mode == "RamRoleArn":
        raise ValueError("profile 为 RamRoleArn/AssumeRole 类型；aliyun CLI 缺失时 HTTP fallback "
                         "不支持自动 AssumeRole，请安装 aliyun CLI 或提供已物化凭证")
    ak = str(prof.get("access_key_id") or "").strip()
    sk = str(prof.get("access_key_secret") or "").strip()
    token = str(prof.get("sts_token") or prof.get("security_token") or "").strip() or None
    if not ak or not sk:
        raise ValueError("该 profile 没有可直接用于签名的已物化凭证（mode=%s）" % mode)
    return ak, sk, token, source


def resolve_credentials(profile=None):
    """Return (ak, sk, token, source) from the aliyun CLI config only; never env or logs."""
    cfg = _read_config()
    if profile:
        name = str(profile).strip()
        if not _PROFILE_RE.match(name):
            raise ValueError("invalid profile name")
        if not cfg:
            raise ValueError("未找到指定 profile 的 CLI 配置")
        prof = next((p for p in (cfg.get("profiles") or [])
                     if isinstance(p, dict) and p.get("name") == name), None)
        if not prof:
            raise ValueError("未找到指定 profile（%s）" % name)
        return _profile_creds(prof, "profile:%s" % name)

    if not cfg:
        raise ValueError("未找到可用 CLI profile：请安装/配置 aliyun CLI 并物化 profile 凭证")
    name = cfg.get("current")
    prof = next((p for p in (cfg.get("profiles") or [])
                 if isinstance(p, dict) and p.get("name") == name), None)
    if not prof and name is None:
        prof = next((p for p in (cfg.get("profiles") or [])
                     if isinstance(p, dict) and p.get("name") == "default"), None)
    if not prof:
        raise ValueError("未找到当前 CLI profile，或 profile 无已物化凭证")
    return _profile_creds(prof, "config:%s" % (prof.get("name") or "current"))


def _percent_encode(value):
    return quote(str(value), safe="-_.~")


def _sign_v3_rpc(action, version, query, ak, sk, token, host, user_agent=""):
    method = "POST"
    canonical_uri = "/"
    canonical_query = "&".join(
        "%s=%s" % (_percent_encode(k), _percent_encode(query[k]))
        for k in sorted(query.keys())
    )
    hashed_payload = hashlib.sha256(b"").hexdigest()
    headers = {
        "host": host,
        "x-acs-action": action,
        "x-acs-version": version,
        "x-acs-date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "x-acs-signature-nonce": uuid.uuid4().hex,
        "x-acs-content-sha256": hashed_payload,
    }
    if token:
        headers["x-acs-security-token"] = token
    signed_keys = sorted(headers.keys())
    canonical_headers = "".join("%s:%s\n" % (k, headers[k]) for k in signed_keys)
    signed_headers = ";".join(signed_keys)
    canonical_request = "\n".join([
        method, canonical_uri, canonical_query, canonical_headers, signed_headers, hashed_payload,
    ])
    hashed_canonical = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    string_to_sign = "ACS3-HMAC-SHA256\n" + hashed_canonical
    signature = hmac.new(sk.encode("utf-8"), string_to_sign.encode("utf-8"),
                         hashlib.sha256).hexdigest()
    headers["Authorization"] = (
        "ACS3-HMAC-SHA256 Credential=%s,SignedHeaders=%s,Signature=%s"
        % (ak, signed_headers, signature))
    if user_agent:
        headers["User-Agent"] = user_agent
    # self-check: allow-next NET-UNTRUSTED host is restricted to fixed *.aliyuncs.com endpoints with regex-validated region
    url = "https://%s%s" % (host, canonical_uri)
    if canonical_query:
        url += "?" + canonical_query
    return url, headers


def _http_request(url, headers, timeout):
    req = urllib.request.Request(url, data=b"", headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return int(getattr(resp, "status", 200)), body
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        return int(exc.code), body
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
        raise RuntimeError(str(exc))


def _signed_call(action, version, host, query, profile=None, timeout=None,
                 user_agent="", requester=None):
    try:
        ak, sk, token, _source = resolve_credentials(profile)
    except ValueError as exc:
        return {"_error": _mask(str(exc)), "_code": "CredentialMissing"}
    last = ""
    for _ in range(MAX_ATTEMPTS):
        url, headers = _sign_v3_rpc(action, version, query, ak, sk, token, host, user_agent)
        try:
            if requester is not None:
                status, body_text = requester(url, headers, timeout or DEFAULT_TIMEOUT)
            else:
                status, body_text = _http_request(url, headers, timeout or DEFAULT_TIMEOUT)
        except Exception as exc:
            last = "HTTP request failed: %s" % _mask(str(exc))[:160]
            return {"_error": last, "_code": "RequestTimeout"}
        text = (body_text or "").strip()
        try:
            payload = json.loads(text) if text else {}
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            code = str(payload.get("Code") or payload.get("ErrorCode") or "")
            if code and code not in ("Success", "200", "0"):
                if any(t in code for t in TRANSIENT):
                    last = "%s: %s" % (code, payload.get("Message") or "")
                    continue
                return {"_error": _mask("%s: %s" % (code, payload.get("Message") or text)),
                        "_code": code}
            if int(status) >= 400:
                return {"_error": _mask(payload.get("Message") or text), "_code": "HttpError%s" % int(status)}
            if int(status) < 200 or int(status) >= 300:
                return {"_error": _mask(text), "_code": "HttpError%s" % int(status)}
            return payload
        if int(status) >= 400:
            code_m = re.search(r"(?i)(?:\"Code\"|Code)\s*[:=]\s*\"?([A-Za-z0-9_.-]+)", text)
            code = code_m.group(1) if code_m else "HttpError%s" % int(status)
            return {"_error": _mask(text), "_code": code}
        last = "HTTP response is not a JSON object"
    return {"_error": last or "HTTP api call failed"}


def call_swas(action, params=None, region="", profile=None, timeout=None, user_agent="", requester=None):
    try:
        from _cli import classify
        tier = classify(action)
    except Exception:
        tier = "guide-only"
    if tier != "auto-read":
        return {"_error": "READ-ONLY package: HTTP fallback only supports auto-read actions",
                "_code": "ReadOnlyOnly"}
    region = str(region or "").strip().lower()
    query = {}
    for k, v in (params or {}).items():
        if v is None:
            continue
        if str(k).lower() in ("regionid", "region_id", "bizregionid", "biz_region_id"):
            if not region:
                region = str(v).strip().lower()
            continue
        query[str(k)] = str(v)
    if action != "ListRegions":
        if not re.match(r"^[a-z0-9][a-z0-9-]{1,40}$", region):
            return {"_error": "RegionId is required for HTTP fallback", "_code": "InvalidParameter"}
        query["RegionId"] = region
        host = "swas.%s.aliyuncs.com" % region
    else:
        seed = (os.environ.get("SWAS_HTTP_GLOBAL_REGION") or "cn-hangzhou").strip().lower()
        host = "swas.%s.aliyuncs.com" % (seed if re.match(r"^[a-z0-9][a-z0-9-]{1,40}$", seed) else "cn-hangzhou")
    return _signed_call(action, "2020-06-01", host, query, profile=profile,
                        timeout=timeout, user_agent=user_agent, requester=requester)


def call_sts_get_caller_identity(profile=None, timeout=None, user_agent=""):
    return _signed_call("GetCallerIdentity", "2015-04-01", "sts.aliyuncs.com", {},
                        profile=profile, timeout=timeout, user_agent=user_agent)


def call_cross(product, action, params=None, profile=None, timeout=None, user_agent="", requester=None):
    if str(product).lower() == "alidns" and action == "DescribeDomainRecords":
        query = {str(k): str(v) for k, v in (params or {}).items() if v is not None}
        return _signed_call("DescribeDomainRecords", "2015-01-09", "alidns.aliyuncs.com", query,
                            profile=profile, timeout=timeout, user_agent=user_agent,
                            requester=requester)
    return {"_error": "unsupported cross-product HTTP fallback action", "_code": "InvalidParameter"}


def selfcheck():
    assert backend_mode() in ("auto", "cli", "http")
    import tempfile
    global CONFIG
    old_backend = os.environ.get("SWAS_API_BACKEND")
    old_cfg = CONFIG
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        os.chmod(path, 0o600)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"current": "selftest", "profiles": [{
                "name": "selftest", "mode": "AK",
                "access_key_id": "test-id", "access_key_secret": "test-secret"}]}, fh)
        CONFIG = path
        os.environ["SWAS_API_BACKEND"] = "http"
        assert backend_mode() == "http"
        ak, sk, token, src = resolve_credentials()
        assert (ak, sk, src) == ("test-id", "test-secret", "config:selftest") and token is None
        seen = {}

        def requester(url, headers, timeout):
            seen["url"] = url
            seen["headers"] = headers
            return 200, json.dumps({"Regions": [{"RegionId": "cn-hangzhou"}]})

        res = call_swas("ListRegions", {}, profile=None, requester=requester)
        assert res.get("Regions") and "swas.cn-hangzhou.aliyuncs.com" in seen["url"]
        assert call_swas("NoSuchChangeAction", {}, profile=None, requester=requester).get("_code") == "ReadOnlyOnly"
        assert seen["url"].startswith("https://") and seen["headers"].get("Authorization", "").startswith("ACS3-HMAC-SHA256")
        assert call_swas("ListInstances", {}, region="")["_code"] == "InvalidParameter"
        CONFIG = os.path.join(os.path.dirname(path), "no-such-swas-config.json")
        try:
            resolve_credentials()
            raise AssertionError("missing CLI profile must fail closed")
        except ValueError:
            pass
        assert "test-secret" not in _mask("access_key_secret=test-secret")
        assert "[AK]" in _mask("LTAI" + "x" * 12)
    finally:
        CONFIG = old_cfg
        if old_backend is None:
            os.environ.pop("SWAS_API_BACKEND", None)
        else:
            os.environ["SWAS_API_BACKEND"] = old_backend
        try:
            os.unlink(path)
        except OSError:
            pass
    print("[selfcheck] _http_fallback OK")


if __name__ == "__main__":
    selfcheck()
