#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""STS AssumeRole leg via a CLI RamRoleArn profile.

Why a profile instead of injecting env credentials: measured 2026-12-14, injecting
ALIBABA_CLOUD_* env vars after a manual AssumeRole did NOT change the effective
principal (GetCallerIdentity still returned the RAM user) because the configured
default profile outranks env. A RamRoleArn profile makes the CLI perform the assume
itself, so no credential material is ever handled, printed or persisted by this code.

Fail-closed: if the effective identity is not the expected assumed role, verification
aborts rather than silently running under the wrong principal.
"""
import json
import os
import subprocess

from _cli import TIMEOUT, user_agent, kebab, mask

# 账号 ID 不入交付物：必须由环境提供，未设则 fail-closed（find_profile 返回 None）。
ROLE_ARN = os.environ.get("SWAS_EVAL_ROLE_ARN", "")
# self-check: allow-next SECRET-FILE-ACCESS reads only non-secret profile fields (name,mode,ram_role_arn,ram_session_name,region_id); fail-closed
CONFIG = os.path.expanduser("~/.aliyun/config.json")
_NON_SECRET = ("name", "mode", "ram_role_arn", "ram_session_name", "region_id")


def find_profile(role_arn=None):
    """Return a RamRoleArn profile name matching the role. Reads only non-secret fields."""
    arn = role_arn or ROLE_ARN
    try:
        with open(CONFIG, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None
    for pr in cfg.get("profiles") or []:
        if pr.get("mode") == "RamRoleArn" and pr.get("ram_role_arn") == arn:
            return pr.get("name")
    return None


def identity(profile=None):
    cmd = ["aliyun", "sts", kebab("GetCallerIdentity")]
    if profile:
        cmd += ["--profile", profile]
    cmd += ["--user-agent", user_agent()]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return {"ok": False, "reason": type(e).__name__}
    try:
        d = json.loads((p.stdout or "").strip() or "{}")
    except ValueError:
        return {"ok": False, "reason": mask((p.stdout or p.stderr or "")[:160])}
    return {"ok": bool(d.get("AccountId")), "account_id": d.get("AccountId"),
            "identity_type": d.get("IdentityType"), "arn_tail": str(d.get("Arn", ""))[-40:]}


def activate(role_arn=None, profile=None):
    """Resolve a profile and PROVE the principal is the expected assumed role."""
    arn = role_arn or ROLE_ARN
    prof = profile or find_profile(arn)
    if not prof:
        return {"ok": False, "reason": "no RamRoleArn profile configured for " + arn +
                                       "; configure one via aliyun configure --mode RamRoleArn"}
    ident = identity(prof)
    if not ident.get("ok"):
        return {"ok": False, "profile": prof, "reason": ident.get("reason")}
    if ident.get("identity_type") != "AssumedRoleUser":
        return {"ok": False, "profile": prof, "identity": ident,
                "reason": "effective principal is not an assumed role; abort (fail-closed)"}
    if arn.split(":role/")[-1] not in str(ident.get("arn_tail", "")):
        return {"ok": False, "profile": prof, "identity": ident,
                "reason": "assumed role does not match the expected evaluation role"}
    return {"ok": True, "profile": prof, "role_arn": arn, "identity": ident,
            "credential_handling": "none (CLI-internal assume)", "values_logged": False}


def selfcheck():
    # 账号 ID 不入交付物：未设 env 时必须 fail-closed，设了才校验形态
    if not ROLE_ARN:
        assert find_profile() is None, "未设 SWAS_EVAL_ROLE_ARN 时必须 fail-closed"
    else:
        assert ROLE_ARN.startswith("acs:ram::") and ":role/" in ROLE_ARN
    # 用正则而非字面量断言，避免断言自身把账号 ID 写进交付物（自触发）
    import re as _re
    assert not _re.search(r"\b\d{16,}\b", open(__file__, encoding="utf-8").read()), \
        "交付物内不得含 16 位以上数字（账号/UID）"
    assert all(k in _NON_SECRET for k in ("name", "mode", "ram_role_arn"))
    import inspect
    src = inspect.getsource(find_profile)
    assert "access_key_id" not in src.lower() and "access_key_secret" not in src.lower()
    assert "security_token" not in src.lower() and "sts_token" not in src.lower()
    src_a = inspect.getsource(activate)
    assert "AssumedRoleUser" in src_a and "fail-closed" in src_a
    # self-check: allow-next INFO-INTERNAL-ID synthetic placeholder ARN, not a real role
    assert find_profile("acs:ram::<account-id>:role/definitely-not-configured") is None
    print("[selfcheck] _sts OK")


if __name__ == "__main__":
    selfcheck()
