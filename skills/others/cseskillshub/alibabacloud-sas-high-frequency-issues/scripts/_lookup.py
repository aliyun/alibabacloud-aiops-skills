#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capability-gated OpenAPI throat: credential chain, timeout, retry, masking, UA.

Verified CLI targets for mock grounding include sts GetCallerIdentity, sas DescribeVersionConfig, and sas DescribeSuspEvents.
This skill is pure read-only: an action outside the read allowlist, or any
mutating verb prefix, is rejected before any CLI call. Every API name, parameter
name and response field used here was verified against the official CLI help /
read-only verification.

CLI form: core `aliyun` CLI RPC mode (`<product> <Action> --ParamName value`); no product
plugin is required. Region uses `--region` for most products and `--RegionId` for ecs.
"""
import copy
import json
import os
import re
import subprocess
import sys
import uuid

from _capabilities import allowed_read_actions, profile_summary

MUTATING = re.compile(r"^(Update|Delete|Disable|Modify|Create|Rotate|Set|Operate|Add|Bind|Unbind|Remove|Install|Uninstall|Handle|Fix|Repair|Ignore|Mark|Rollback)", re.I)
READONLY_ALLOW = {"DescribeVersionConfig", "DescribeVulList", "DescribeVulDetails", "DescribeGroupedVul",
                  "DescribeSuspEvents", "DescribeAlarmEventDetail", "DescribeSuspEventDetail",
                  "DescribeFieldStatistics", "DescribeSecurityStatInfo", "DescribeCheckWarningSummary",
                  "DescribeLoginSwitchConfigs", "DescribeInstances", "DescribeSnapshots",
                  "LookupEvents", "DescribeInstanceBill", "GetCallerIdentity", "GetAuthSummary",
                  "GetAuthVersionStatistic", "DescribeExposedInstanceList",
                  "GetAssetSelectionConfig", "ListVirusScanTask", "DescribeSuspEventQuaraFiles",
                  "DescribeSecurityGroups", "DescribeSecurityGroupAttribute",
                  "DescribeInvocations", "DescribeInvocationResults",
                  "ListUsers", "GetUser", "ListAccessKeys", "ListPoliciesForUser",
                  "GetUserMFAInfo", "GetAccessKeyLastUsed"}
# The capability table is the runtime source of truth; the literal set above is a
# defensive fallback for older packaged copies.
READONLY_ALLOW |= allowed_read_actions()
MASKS = [(re.compile(r"(?<![A-Za-z0-9])LTAI[A-Za-z0-9]{6,}"), "[AK]"),
         (re.compile(r"(?i)(accesskeysecret|securitytoken|password|passwd)\s*[=:：]\s*\S+"), r"\1=[REDACTED]"),
         (re.compile(r"(?<!\d)\d{16,}(?!\d)"), "[UID]"),
         (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[PHONE]"),
         (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]")]
TIMEOUT = int(os.environ.get("SAS_API_TIMEOUT", "60"))
RETRIES = 2
TRANSIENT = ("ServiceUnavailable", "Throttling", "InternalError", "SDK.ServerError")
_ENV_AK_ID = "ALIBABA_CLOUD_ACCESS_KEY_ID"
_ENV_AK_SECRET = "ALIBABA_CLOUD_ACCESS_KEY_SECRET"
_ENV_STS_TOKEN = "ALIBABA_CLOUD_SECURITY_TOKEN"
_ENV_CRED_KEYS = (_ENV_AK_ID, _ENV_AK_SECRET, _ENV_STS_TOKEN)
_ENV_CRED_ALIASES = frozenset(
    p + suffix
    for p in ("ALIBABA_CLOUD_", "ALIBABACLOUD_", "ALICLOUD_", "")
    for suffix in ("ACCESS_KEY_ID", "ACCESS_KEY_SECRET", "SECURITY_TOKEN")
)
_CLI_ENV_PASSTHROUGH = (
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TMPDIR",
    "TMP", "TEMP", "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTP_PROXY", "HTTPS_PROXY",
    "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
    "ALIBABA_CLOUD_IGNORE_PROFILE", "ALIBABACLOUD_IGNORE_PROFILE",
)

SKILL_NAME = "alibabacloud-sas-high-frequency-issues"
HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
NO_REGION_PRODUCTS = {"sts", "ram"}
_SESSION_ID = None


def session_id():
    """Per-run 32-char hex session-id (lazy, cached). Only the last 4 chars are logged."""
    global _SESSION_ID
    if _SESSION_ID is None:
        _SESSION_ID = uuid.uuid4().hex
        print(f"[lookup] session-id: ****{_SESSION_ID[-4:]}", file=sys.stderr)
    return _SESSION_ID


def skill_version():
    with open(os.path.join(REF, "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)["version"]


def user_agent():
    return f"AlibabaCloud-Agent-Skills/{SKILL_NAME}/{session_id()} skill-version/{skill_version()}"


def kebab(name):
    """PascalCase/acronyms -> lowercase-hyphenated; dotted keys keep their dots."""
    def one(part):
        s = re.sub(r"(.)([A-Z][a-z]+)", r"\1-\2", str(part))
        s = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", s)
        return s.lower()
    return ".".join(one(part) for part in str(name).split("."))


def mask(text):
    if not isinstance(text, str):
        return text
    for pat, rep in MASKS:
        text = pat.sub(rep, text)
    return text


class Lookups:
    def __init__(self, profile=None, regions=None, capability_profile=None,
                 provider_kind=None):
        explicit_profile = profile or None
        env_profile = os.environ.get("SAS_CLI_PROFILE") or None
        env_id = (os.environ.get(_ENV_AK_ID) or "").strip()
        env_secret = (os.environ.get(_ENV_AK_SECRET) or "").strip()
        env_token = (os.environ.get(_ENV_STS_TOKEN) or "").strip()
        self._env_creds = None
        self.credential_error = None
        self.partial_env_ignored = False
        if env_id and env_secret:
            self.credential_source = "env_sts" if env_token else "env_ak"
            self._env_creds = {_ENV_AK_ID: env_id, _ENV_AK_SECRET: env_secret}
            if env_token:
                self._env_creds[_ENV_STS_TOKEN] = env_token
            self.profile = explicit_profile or None
            if self.profile:
                # Explicit --profile takes precedence and strips env credentials.
                self._env_creds = None
                self.credential_source = "profile"
        else:
            # Partial env credentials are never used. Fall back to an explicit
            # CLI profile or the default credential chain; child env strips the
            # incomplete variables so the CLI resolves its configured identity.
            if env_id or env_secret or env_token:
                self.partial_env_ignored = True
            if explicit_profile or env_profile:
                self.credential_source = "profile"
                self.profile = explicit_profile or env_profile
            else:
                self.credential_source = "default"
                self.profile = None
        self.regions = regions or ["cn-hangzhou"]
        self.capability_profile = capability_profile
        self.capability_summary = profile_summary(capability_profile)
        # Provider kind is runtime metadata for eval/observability, never a user-facing flag.
        # live: customer-authorized; sandbox: isolated read-only test account;
        # replay/synthetic: eval harnesses.
        self.facts_source = provider_kind or os.environ.get("SAS_PROVIDER_KIND") or "live"
        self.calls = []
        self.errors = []
        self.fallbacks = []
        self.cache_hits = []
        self._cache = {}
        try:
            self.max_calls = max(1, int(os.environ.get("SAS_MAX_CALLS", "16")))
        except ValueError:
            self.max_calls = 16

    def _cli_env(self):
        """Return a child-process env that isolates one identity source.

        Env AK/STS values are passed only through the child environment, never
        argv/log/stdout/files; with a selected profile, inherited AK/STS env
        aliases are removed to prevent identity mixing.
        """
        # Build a minimal child environment instead of copying the full parent
        # environment. Only runtime keys needed by the CLI and the explicitly
        # selected identity source are passed through.
        env = {k: os.environ[k] for k in _CLI_ENV_PASSTHROUGH if k in os.environ}
        if self.credential_source in ("env_ak", "env_sts") and self._env_creds:
            env.pop("ALIBABA_CLOUD_IGNORE_PROFILE", None)
            env.pop("ALIBABACLOUD_IGNORE_PROFILE", None)
            env.update(self._env_creds)
            env["ALIBABA_CLOUD_IGNORE_PROFILE"] = "TRUE"
        else:
            for k in _ENV_CRED_ALIASES | {"ALIBABA_CLOUD_IGNORE_PROFILE", "ALIBABACLOUD_IGNORE_PROFILE"}:
                env.pop(k, None)
        return env

    def _build(self, product, action, params, region, plugin=False):
        # Core CLI RPC form: no product plugin is required.
        cmd = ["aliyun", product, action]
        if self.profile:
            cmd += ["--profile", self.profile]
        if region and product.lower() not in NO_REGION_PRODUCTS:
            cmd += ["--RegionId" if product == "ecs" else "--region", region]
        for k, v in (params or {}).items():
            cmd += [f"--{k}", str(v)]
        cmd += ["--user-agent", user_agent()]
        return cmd

    @staticmethod
    def _error_code_from_text(text):
        s = str(text or "")
        for rx in (r'"Code"\s*:\s*"([^"]+)"', r'(?:^|\s)Code:\s*([A-Za-z0-9_.]+)'):
            m = re.search(rx, s)
            if m:
                return m.group(1)
        return None

    def _run(self, product, action, params=None, region=None):
        if action not in READONLY_ALLOW or MUTATING.match(action):
            raise PermissionError(f"READ-ONLY VIOLATION: {action} is not in the read-only allowlist")
        if self.credential_source == "invalid":
            self.errors.append({"action": action, "error": "incomplete env credentials",
                                "code": "INCOMPLETE_ENV_CREDENTIALS"})
            return {"_error": "incomplete env credentials",
                    "_error_code": "INCOMPLETE_ENV_CREDENTIALS"}
        cache_key = (product.lower(), action,
                     json.dumps(params or {}, sort_keys=True, default=str), region)
        if cache_key in self._cache:
            self.cache_hits.append({"product": product, "action": action,
                                    "region": region, "form": "cache"})
            return copy.deepcopy(self._cache[cache_key])
        if len(self.calls) >= self.max_calls:
            err = {"action": action, "error": "call_budget_exceeded", "budget": self.max_calls}
            self.errors.append(err)
            return {"_error": "call_budget_exceeded", "_error_code": "CALL_BUDGET_EXCEEDED"}
        last = None
        last_code = None
        for attempt in range(RETRIES + 1):
            cmd = self._build(product, action, params, region)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT,
                                      env=self._cli_env())
                out = (proc.stdout or "").strip()
                err = (proc.stderr or "").strip()
                if out:
                    try:
                        data = json.loads(out)
                    except ValueError:
                        last = out[:200]
                        last_code = self._error_code_from_text(out)
                        continue
                    code = data.get("Code")
                    if code and code not in ("Success", "200", 200):
                        last = f"{code}: {data.get('Message')}"
                        last_code = str(code)
                        if any(t in str(code) for t in TRANSIENT):
                            continue
                        self.errors.append({"action": action, "error": last, "code": last_code})
                        return {"_error": last, "_code": code, "_error_code": last_code}
                    self.calls.append({"product": product, "action": action,
                                       "params": params or {}, "region": region,
                                       "form": "rpc"})
                    self._cache[cache_key] = copy.deepcopy(data)
                    return data
                last = err[:400]
                last_code = self._error_code_from_text(err)
                if any(t in last for t in TRANSIENT):
                    continue
                self.errors.append({"action": action, "error": last, "code": last_code})
                return {"_error": last, "_error_code": last_code}
            except subprocess.TimeoutExpired:
                last = f"timeout>{TIMEOUT}s"
                last_code = "TIMEOUT"
        self.errors.append({"action": action, "error": last, "code": last_code})
        return {"_error": last, "_error_code": last_code}

    def read_action(self, product, action, params=None, region=None):
        """Generic read-only action entry for callers that need a helper read."""
        return self._run(product, action, params, region)

    # —— 以下字段名全部经验确认 ——
    def version_config(self):
        """版本/授权/按量开关/弹性防护/开通时间。一个 API 覆盖计费 S3/S6/S8 三步判据。"""
        return self._run("sas", "DescribeVersionConfig")

    def vul_list(self, vul_type="cve", page_size=20, region=None):
        return self._run("sas", "DescribeVulList",
                         {"Type": vul_type, "PageSize": page_size, "CurrentPage": 1, "Lang": "zh"}, region)

    def vul_details(self, name, vul_type="cve"):
        """Cves[].Solution 是官方修复方案来源。Lang 必填（经验缺失会报 required parameters）。"""
        return self._run("sas", "DescribeVulDetails", {"Type": vul_type, "Name": name, "Lang": "zh"})

    def grouped_vul(self, vul_type="cve", dealed="n"):
        return self._run("sas", "DescribeGroupedVul", {"Type": vul_type, "Dealed": dealed})

    def susp_events(self, dealed="N", page_size=20, region=None):
        """必须 N 与 Y 双查：经验 Dealed=N 0 条而 Y 44 条，只查 N 会误判无告警。"""
        return self._run("sas", "DescribeSuspEvents",
                         {"Dealed": dealed, "PageSize": page_size, "CurrentPage": 1}, region)

    def susp_events_both(self, page_size=20, region=None):
        return {"unhandled": self.susp_events("N", page_size, region),
                "handled": self.susp_events("Y", page_size, region)}

    def instances(self, page_size=20, region=None):
        return self._run("ecs", "DescribeInstances", {"PageSize": page_size}, region)

    def actiontrail(self, key=None, value=None, start=None, end=None, max_results=50):
        params = {"MaxResults": max_results}
        if start and end:
            params.update({"StartTime": start, "EndTime": end})
        if key and value:
            params.update({"LookupAttribute.1.Key": key, "LookupAttribute.1.Value": value})
        return self._run("ActionTrail", "LookupEvents", params)

    def instance_bill(self, billing_cycle, max_results=20, next_token=None, is_billing_item=True):
        params = {"BillingCycle": billing_cycle, "MaxResults": max_results,
                  "IsBillingItem": bool(is_billing_item)}
        if next_token:
            params["NextToken"] = next_token
        return self._run("BssOpenApi", "DescribeInstanceBill", params)

    def identity(self):
        return self._run("sts", "GetCallerIdentity")

    def alarm_event_detail(self, alarm_unique_info, region=None):
        return self._run("sas", "DescribeAlarmEventDetail",
                         {"AlarmUniqueInfo": alarm_unique_info, "From": "sas", "Lang": "zh"}, region)

    def susp_event_detail(self, suspicious_event_id, region=None):
        return self._run("sas", "DescribeSuspEventDetail",
                         {"SuspiciousEventId": suspicious_event_id, "From": "sas"}, region)

    def susp_event_quara_files(self, page_size=20, current_page=1, region=None):
        return self._run("sas", "DescribeSuspEventQuaraFiles",
                         {"From": "sas", "PageSize": page_size, "CurrentPage": current_page}, region)

    def check_warning_summary(self, status=None, region=None):
        params = {"Lang": "zh"}
        if status:
            params["Status"] = status
        return self._run("sas", "DescribeCheckWarningSummary", params, region)

    def login_switch_configs(self, region=None):
        return self._run("sas", "DescribeLoginSwitchConfigs", {}, region)

    def field_statistics(self, region=None):
        return self._run("sas", "DescribeFieldStatistics", {}, region)

    def security_stat_info(self, region=None):
        return self._run("sas", "DescribeSecurityStatInfo", {}, region)

    def invocations(self, page_size=5, region=None):
        return self._run("ecs", "DescribeInvocations", {"PageSize": page_size}, region)

    def invocation_results(self, invoke_id, page_size=5, region=None):
        return self._run("ecs", "DescribeInvocationResults",
                         {"InvokeId": invoke_id, "PageSize": page_size}, region)

    def auth_summary(self, region=None):
        return self._run("sas", "GetAuthSummary", {}, region)

    def auth_version_statistic(self, region=None):
        return self._run("sas", "GetAuthVersionStatistic", {}, region)

    def exposed_instances(self, page_size=20, current_page=1, instance_id=None, region=None):
        params = {"PageSize": page_size, "CurrentPage": current_page}
        if instance_id:
            params["InstanceId"] = instance_id
        return self._run("sas", "DescribeExposedInstanceList", params, region)

    def snapshots(self, instance_id=None, page_size=20, region=None):
        params = {"PageSize": page_size}
        if instance_id:
            params["InstanceId"] = instance_id
        return self._run("ecs", "DescribeSnapshots", params, region)

    def security_groups(self, page_size=20, region=None):
        return self._run("ecs", "DescribeSecurityGroups", {"PageSize": page_size}, region)

    def security_group_attribute(self, security_group_id, region=None):
        return self._run("ecs", "DescribeSecurityGroupAttribute",
                         {"SecurityGroupId": security_group_id}, region)

    def virus_scan_tasks(self, page_size=20, current_page=1, region=None):
        return self._run("sas", "ListVirusScanTask",
                         {"CurrentPage": current_page, "PageSize": page_size, "Lang": "zh"}, region)

    def asset_selection_config(self, business_type="VIRUS_SCAN_ONCE_TASK", region=None):
        return self._run("sas", "GetAssetSelectionConfig",
                         {"BusinessType": business_type}, region)

    def ram_list_users(self, max_items=50):
        return self._run("ram", "ListUsers", {"MaxItems": max_items})

    def ram_list_access_keys(self, user_name=None):
        params = {}
        if user_name:
            params["UserName"] = user_name
        return self._run("ram", "ListAccessKeys", params)

    def ram_list_policies_for_user(self, user_name):
        return self._run("ram", "ListPoliciesForUser", {"UserName": user_name})

    def ram_get_user(self, user_name):
        return self._run("ram", "GetUser", {"UserName": user_name})

    def ram_get_user_mfa_info(self, user_name):
        data = self._run("ram", "GetUserMFAInfo", {"UserName": user_name})
        code = str(data.get("_error_code") or "")
        msg = str(data.get("_error") or "")
        if code == "EntityNotExist.User.MFADevice" or "User not bind" in msg:
            # 404 EntityNotExist.User.MFADevice is a valid negative answer:
            # the RAM user exists but has no MFA device bound. It must not be
            # presented as an API failure or trigger an authorization-gap exit.
            self.errors[:] = [e for e in self.errors
                              if not (e.get("action") == "GetUserMFAInfo"
                                      and e.get("code") == "EntityNotExist.User.MFADevice")]
            return {"MFADevice": None, "_mfa_bound": False, "_no_mfa": True}
        if not data.get("_error"):
            return data
        return data

    def ram_get_access_key_last_used(self, user_name, access_key_id):
        return self._run("ram", "GetAccessKeyLastUsed",
                         {"UserName": user_name, "UserAccessKeyId": access_key_id})

    def actiontrail_for_service(self, service, max_results=50, start=None, end=None):
        return self.actiontrail(key="ServiceName", value=service, start=start, end=end,
                                max_results=max_results)

    def multi_region(self, fn, *args, **kw):
        """多地域遍历：线上 mining 单地域盲区已实证，告警视图地域须与实例地域一致。"""
        out = {}
        for r in self.regions:
            out[r] = fn(*args, region=r, **kw)
        return out


def parse_module_switch(raw):
    """PostPayModuleSwitch 经验为 JSON 字符串，15 个模块。"""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            return json.loads(raw)
        except ValueError:
            return {}
    return {}


def postpay_active_modules(version_cfg):
    sw = parse_module_switch(version_cfg.get("PostPayModuleSwitch"))
    return sorted([k for k, v in sw.items() if str(v) not in ("0", "False", "false", "")])
