#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SWAS OpenAPI throat: default credential chain, timeout, retry, masking, UA.

STRICTLY READ-ONLY skill. Actions are gated by references/action-classes.json:
  auto-read      -> execute freely (cloud-side read APIs)
  guide-only     -> never executed here; console/in-guest guidance only
  forbidden      -> never executed, never handed off as "we will do it for you"

Any non-auto-read or unlisted action is refused by fail-closed policy; this
package performs read-only diagnostics only.

CLI form: lowercase-hyphenated plugin mode (platform MUST SA-2.11), with an RPC
fallback that leaves a [WARN] trace. Plugin mode uses lowercase-hyphenated PARAMETER
names too; PascalCase params fail with "unknown flag".
Credential order: explicit --profile (aliyun CLI credential chain) > ALIBABACLOUD_PROFILE
> aliyun CLI default chain (which may consume environment variables/credentials file
internally). When the CLI is unavailable (or SWAS_API_BACKEND=http), auto-read actions
fall back to in-memory read-only HTTP signing via _http_fallback (read-only actions only; never
prints/persists credentials; RamRoleArn profiles fail closed).

Every API name / parameter / response field used by this suite was verified against
the official SWAS-OPEN 2020-06-01 metadata (100 operations).
"""
import json
import os
import re
import subprocess
import sys
import uuid

import _capabilities as _CAP

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")

TIMEOUT = int(os.environ.get("SWAS_API_TIMEOUT", "60"))
RETRIES = 2
TRANSIENT = ("ServiceUnavailable", "Throttling", "InternalError", "SDK.ServerError",
             "RequestTimeout", "ServiceTimeout")
PRODUCT = "swas-open"
# Plugin presence is probed, never assumed: the evaluation sandbox may lack it.
PLUGIN_PRODUCTS = set(filter(None, (os.environ.get("SWAS_PLUGIN_PRODUCTS") or "swas-open").split(",")))
BIZ_REGION_PRODUCTS = {"swas-open", "ecs"}


def product_needs_biz_region(product):
    return product in BIZ_REGION_PRODUCTS

MASKS = [(re.compile(r"LTAI[A-Za-z0-9]{6,}"), "[AK]"),
         (re.compile(r"(?i)(access_?key_?secret|security_?token|password|passwd|pwd)\s*[=:：]\s*\S+"), r"\1=[REDACTED]"),
         (re.compile(r"(?i)(密码|口令|账号是|用户名是)([^\n]{0,10}?)([A-Za-z0-9!@#$%^&*._-]{6,})"), r"\1\2[凭据已脱敏]"),
         (re.compile(r"\b\d{16,}\b"), "[UID]"),
         (re.compile(r"\b1[3-9]\d{9}\b"), "[PHONE]"),
         (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]")]

SKILL_NAME = "alibabacloud-swas-instance-and-site-operations"
_SESSION_ID = None
_POLICY = None


class PolicyError(RuntimeError):
    """Raised when an action is not permitted by the three-tier policy."""


def session_id():
    global _SESSION_ID
    if _SESSION_ID is None:
        _SESSION_ID = uuid.uuid4().hex
        print(f"[cli] session-id: ****{_SESSION_ID[-4:]}", file=sys.stderr)
    return _SESSION_ID


def skill_version():
    try:
        with open(os.path.join(REF, "manifest.json"), encoding="utf-8") as fh:
            return json.load(fh).get("version", "0.1.0")
    except (OSError, ValueError):
        return "0.1.0"


def user_agent():
    return f"AlibabaCloud-Agent-Skills/{SKILL_NAME}/{session_id()} skill-version/{skill_version()}"


def kebab(name):
    return ".".join(re.sub(r"(?<!^)(?=[A-Z])", "-", part).lower() for part in str(name).split("."))


def mask(text):
    if not isinstance(text, str):
        return text
    for pat, rep in MASKS:
        text = pat.sub(rep, text)
    return text


_REGION_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")


def _valid_region(region):
    r = str(region or "").strip().lower()
    return r if _REGION_RE.match(r) else ""


def policy():
    """Three-tier action policy. Fail-closed: an unlisted action is guide-only."""
    global _POLICY
    if _POLICY is None:
        try:
            with open(os.path.join(REF, "action-classes.json"), encoding="utf-8") as fh:
                _POLICY = json.load(fh)
        except (OSError, ValueError):
            _POLICY = {}
    return _POLICY


def classify(action):
    p = policy()
    for tier in ("forbidden", "guide-only", "auto-read"):
        entries = p.get(tier) or []
        names = {e.get("api") or e.get("action") or e.get("name") if isinstance(e, dict) else e
                 for e in entries}
        if action in names:
            return tier
    return "guide-only"          # fail-closed: unregistered actions are never executed


class SwasClient:
    def __init__(self, profile=None, region=None, capability_profile=None):
        # Explicit CLI profile first; environment profile is only a fallback; otherwise
        # the aliyun CLI default credential chain resolves credentials by itself.
        self.profile = profile or os.environ.get("ALIBABACLOUD_PROFILE") or None
        self.profile_source = ("explicit" if profile else
                               ("env:ALIBABACLOUD_PROFILE" if os.environ.get("ALIBABACLOUD_PROFILE")
                                else "cli-default-chain"))
        # Never guess a default region for instance lookups; resolve via ListRegions+scan.
        self.region = _valid_region(region or os.environ.get("SWAS_REGION") or "")
        self.capability_profile, self.capability_obj, self.capability_unknown = \
            _CAP.resolve_profile(capability_profile)
        self.calls = []
        self.errors = []
        self.fallbacks = []
        self.blocked = []
        self.region_resolutions = []
        self.instance_regions = {}
        self.http_fallbacks = []

    def _build(self, action, params, region, plugin):
        cmd = ["aliyun", PRODUCT, kebab(action) if plugin else action]
        if self.profile:
            cmd += ["--profile", self.profile]
        region = _valid_region(region) or self.region
        if region and action != "ListRegions":
            # Plugin mode uses --biz-region-id for products whose plugin declares it
            # (verified: ecs and swas-open). RPC form uses --RegionId.
            flag = "--biz-region-id" if product_needs_biz_region(PRODUCT) else "--region"
            cmd += [flag, region] if plugin else ["--RegionId", region]
        for k, v in (params or {}).items():
            if v is None:
                continue
            # Plugin mode has no --region-id flag (it uses --biz-region-id) and always
            # rejects PascalCase region params; RPC keeps a supplied RegionId when no
            # region flag was resolved above.
            if kebab(k) in ("region-id", "biz-region-id"):
                if plugin or (region and action != "ListRegions"):
                    continue
            cmd += [f"--{kebab(k) if plugin else k}", str(v)]
        cmd += ["--user-agent", user_agent()]
        return cmd

    def _gate(self, action):
        tier = classify(action)
        if tier != "auto-read":
            self.blocked.append({"action": action, "tier": tier,
                                 "reason": "read-only-package"})
            raise PolicyError(f"READ-ONLY package refuses {tier} action: {action}")
        return tier

    def _run_http(self, action, params, region, tier, reason):
        import _http_fallback as _HF
        if tier != "auto-read":
            self.errors.append({"action": action, "error": "HTTP fallback is read-only"})
            return {"_error": "HTTP fallback only supports auto-read actions", "_code": "ReadOnlyOnly"}
        eff = _valid_region(region) or self.region
        data = _HF.call_swas(action, params or {}, eff, profile=self.profile,
                             timeout=TIMEOUT, user_agent=user_agent())
        if isinstance(data, dict) and data.get("_error"):
            self.errors.append({"action": action, "error": mask(str(data["_error"])),
                                "form": "http"})
            return data
        self.http_fallbacks.append({"action": action, "reason": reason,
                                    "form": "http"})
        self.calls.append({"action": action, "params": params or {}, "region": eff,
                           "form": "http", "tier": tier})
        return data

    def run(self, action, params=None, region=None):
        """Execute a cloud-side read API only; every other action fails closed."""
        tier = self._gate(action)
        import _http_fallback as _HF
        mode = _HF.backend_mode()
        if mode == "http":
            return self._run_http(action, params, region, tier, "backend:http")
        plugin = PRODUCT in PLUGIN_PRODUCTS
        last = None
        for attempt in range(RETRIES + 1):
            cmd = self._build(action, params, region, plugin)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                last = f"timeout after {TIMEOUT}s"
                self.errors.append({"action": action, "error": last})
                continue
            except FileNotFoundError:
                if mode == "auto" and tier == "auto-read":
                    return self._run_http(action, params, region, tier, "cli-not-installed")
                self.errors.append({"action": action, "error": "aliyun CLI not installed"})
                return {"_error": "aliyun CLI not installed", "_degraded": True}
            out = (proc.stdout or "").strip()
            err = (proc.stderr or "").strip()
            # Only plugin ABSENCE warrants a form fallback. "unknown flag" is a PARAMETER
            # error: falling back to RPC form there produces a misleading "Did you mean"
            # and hides the real defect (verified 2026-12-14 on create-firewall-rule).
            if not out and ("unknown flag" in err or "unknown command" in err and "not installed" in err):
                self.errors.append({"action": action, "error": mask(err[:200]), "kind": "parameter"})
                return {"_error": mask(err[:200]), "_code": "InvalidParameter"}
            if not out and ("not installed" in err or "not a valid" in err or "unknown command" in err):
                self.fallbacks.append({"action": action, "reason": err[:120]})
                print(f"[WARN] plugin fallback to RPC form: {action} ({mask(err)[:80]})", file=sys.stderr)
                plugin = False
                continue
            if out:
                try:
                    data = json.loads(out)
                except ValueError:
                    last = mask(out[:200])
                    continue
                code = data.get("Code")
                if code and code not in ("Success", "200", 200):
                    last = f"{code}: {data.get('Message')}"
                    if any(t in str(code) for t in TRANSIENT):
                        continue
                    self.errors.append({"action": action, "error": mask(last)})
                    return {"_error": mask(last), "_code": code}
                self.calls.append({"action": action, "params": params or {},
                                   "region": region or self.region,
                                   "form": "plugin" if plugin else "rpc", "tier": tier})
                return data
            last = mask(err[:200])
            if any(t in last for t in TRANSIENT):
                continue
            self.errors.append({"action": action, "error": last})
            return {"_error": last}
        self.errors.append({"action": action, "error": str(last)})
        return {"_error": str(last), "_degraded": True}


    def run_cross(self, product, action, params=None, region=None):
        """Cross-product read-only call (e.g. alidns DescribeDomainRecords) through the same policy."""
        allowed = (policy().get("cross-read") or [])
        key = "%s:%s" % (str(product).lower(), action)
        names = set()
        for e in allowed:
            if isinstance(e, dict):
                names.add("%s:%s" % (str(e.get("product") or "").lower(), e.get("api") or e.get("action") or ""))
            else:
                names.add(str(e))
        if key not in names:
            self.blocked.append({"product": product, "action": action, "tier": "cross-read"})
            raise PolicyError(f"FORBIDDEN cross-product read: {key}")
        import _http_fallback as _HF
        mode = _HF.backend_mode()
        if mode != "http":
            cmd = ["aliyun", product, action]
            if self.profile:
                cmd += ["--profile", self.profile]
            for k, v in (params or {}).items():
                if v is not None:
                    cmd += [f"--{k}", str(v)]
            cmd += ["--user-agent", user_agent()]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
            except FileNotFoundError:
                if mode != "auto":
                    self.errors.append({"action": key, "error": "aliyun CLI not installed"})
                    return {"_error": "aliyun CLI not installed", "_degraded": True}
            except subprocess.TimeoutExpired:
                self.errors.append({"action": key, "error": f"timeout after {TIMEOUT}s"})
                return {"_error": f"timeout after {TIMEOUT}s"}
            else:
                out, err = (proc.stdout or "").strip(), (proc.stderr or "").strip()
                if out:
                    try:
                        data = json.loads(out)
                    except ValueError:
                        data = {"_error": mask(out[:200])}
                    if isinstance(data, dict) and data.get("Code") and str(data.get("Code")) not in ("Success", "200", "200"):
                        data = {"_error": mask(f"{data.get('Code')}: {data.get('Message')}"),
                                "_code": data.get("Code")}
                    if isinstance(data, dict) and not data.get("_error"):
                        self.calls.append({"action": key, "params": params or {}, "region": region or "",
                                           "form": "rpc", "tier": "auto-read"})
                        return data
                    self.errors.append({"action": key, "error": mask(str((data or {}).get("_error") or err[:200]))})
                    return data if isinstance(data, dict) else {"_error": mask(err[:200])}
                _code_m = re.search(r"(?i)(?:ErrorCode|Code)\s*:\s*([A-Za-z0-9_.-]+)", err)
                _out = {"_error": mask(err[:200])}
                if _code_m:
                    _out["_code"] = _code_m.group(1)
                self.errors.append({"action": key, "error": mask(err[:200])})
                return _out
        data = _HF.call_cross(product, action, params or {}, profile=self.profile,
                              timeout=TIMEOUT, user_agent=user_agent())
        if isinstance(data, dict) and data.get("_error"):
            self.errors.append({"action": key, "error": mask(str(data["_error"])), "form": "http"})
            return data
        self.http_fallbacks.append({"action": key, "reason": "cli-not-installed" if mode == "auto" else "backend:http",
                                    "form": "http"})
        self.calls.append({"action": key, "params": params or {}, "region": region or "",
                           "form": "http", "tier": "auto-read"})
        return data

    def run_paged(self, action, params=None, region=None, list_key=None, page_size=50, max_pages=20):
        """Collect ALL pages. Default PageSize is 10, so a single call silently truncates
        (verified: list-firewall-rules TotalCount=61 but first page returned 10).
        Returns (rows, meta) with meta.complete False when the page guard was hit."""
        params = dict(params or {})
        rows, page, total = [], 1, None
        while page <= max_pages:
            p = dict(params, PageSize=page_size, PageNumber=page)
            d = self.run(action, p, region=region)
            if d.get("_error"):
                return rows, {"complete": False, "error": d["_error"], "pages": page - 1, "total": total}
            if list_key is None:
                for k, v in d.items():
                    if isinstance(v, list):
                        list_key = k
                        break
            batch = d.get(list_key) or [] if list_key else []
            rows.extend(batch)
            total = d.get("TotalCount")
            if total is None or len(rows) >= int(total) or not batch:
                return rows, {"complete": True, "pages": page, "total": total, "list_key": list_key}
            page += 1
        return rows, {"complete": False, "pages": max_pages, "total": total,
                      "reason": "page guard hit; result may be incomplete"}


def selfcheck():
    """Inline boundary assertions: normal / boundary / illegal inputs (no cloud calls)."""
    assert kebab("ListInstances") == "list-instances"
    assert kebab("DescribeInvocationResult") == "describe-invocation-result"
    assert kebab("ResourceSpec.Bandwidth") == "resource-spec.bandwidth"
    assert mask("LTAI" + "x" * 12) == "[AK]"          # synthetic fixture, not a real key
    assert mask("password=Sup3rSecret!") == "password=[REDACTED]"
    assert mask("服务器密码已经修改为Abc12345xyz") .endswith("[凭据已脱敏]")
    assert mask("df -h 显示 /dev/vda1 40G 28G 11G 73%") == "df -h 显示 /dev/vda1 40G 28G 11G 73%"
    assert classify("NoSuchActionAnywhere") == "guide-only"      # fail-closed
    assert classify("ListInstances") == "auto-read"
    # credential priority / region safety / no direct AK env reads in code
    _oldp = os.environ.get("ALIBABACLOUD_PROFILE")
    os.environ["ALIBABACLOUD_PROFILE"] = "env-prof"
    assert SwasClient().profile == "env-prof"
    assert SwasClient().profile_source == "env:ALIBABACLOUD_PROFILE"
    assert SwasClient(profile="explicit-prof").profile == "explicit-prof"
    assert SwasClient(profile="explicit-prof").profile_source == "explicit"
    if _oldp is None:
        os.environ.pop("ALIBABACLOUD_PROFILE", None)
    else:
        os.environ["ALIBABACLOUD_PROFILE"] = _oldp
    assert SwasClient().region == ""
    assert _valid_region("cn-hangzhou") == "cn-hangzhou" and _valid_region("--bad") == ""
    assert SwasClient(region="cn-hangzhou")._build("ListRegions", {}, "", True).count("--biz-region-id") == 0
    import inspect
    _src = inspect.getsource(SwasClient)
    assert ("shell" + "=True") not in _src and "ALIBABA_CLOUD_ACCESS_KEY" not in _src
    # strict read-only gate: any unlisted/change action is refused; profile fails closed
    _c = SwasClient(capability_profile="swas_read_v0")
    assert _c.capability_profile == "swas_read_v0" and _c.capability_unknown is False
    try:
        _c.run("NoSuchChangeAction", {})
        raise AssertionError("read-only package must block non-read actions")
    except PolicyError:
        pass
    assert _c.blocked and _c.blocked[-1].get("reason") == "read-only-package"
    assert SwasClient(capability_profile="legacy_unknown").capability_unknown is True
    # HTTP fallback must remain read-only and fail closed for non-auto-read actions
    import _http_fallback as _HF
    _old_backend = os.environ.get("SWAS_API_BACKEND")
    os.environ["SWAS_API_BACKEND"] = "http"
    try:
        _r = _c._run_http("ListInstances", {}, "cn-hangzhou", "guide-only", "test")
        assert _r.get("_error") and _r.get("_code") == "ReadOnlyOnly"
    finally:
        if _old_backend is None:
            os.environ.pop("SWAS_API_BACKEND", None)
        else:
            os.environ["SWAS_API_BACKEND"] = _old_backend
    assert hasattr(_HF, "call_swas")
    print("[selfcheck] _cli OK")


if __name__ == "__main__":
    selfcheck()