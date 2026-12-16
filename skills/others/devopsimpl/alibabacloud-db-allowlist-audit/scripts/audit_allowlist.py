#!/usr/bin/env python3
"""云数据库白名单巡检（RDS / MongoDB / PolarDB / PolarDB-X 只读）。

仅调用只读 OpenAPI：STS GetCallerIdentity、ResourceCenter SearchResources，
以及各产品的 DescribeRegions / 实例列表 / 白名单查询接口。
凭证只从环境变量读取，不接受命令行传入密钥。
"""
import argparse
import base64
import datetime
import hashlib
import hmac
import html
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

FULL_PRIVATE_NETS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
GLOBAL_OPEN_NETS = ("0.0.0.0/0", "::/0")
PAGE_SIZE = 100
MAX_PAGES = 1000
# DescribeRegions 仍会返回已下线地域，但其端点 DNS 已不存在，跳过并在覆盖清单标注
RETIRED_REGIONS = {"ap-southeast-2", "ap-south-1"}

# 各产品只读接口契约。endpoints 为数据接口端点模板（含 %s 时按地域填充），
# 按顺序尝试，仅在 NetworkError（DNS/连接失败）时回退下一个，绝不掩盖 ApiError。
# MongoDB 需按 DBInstanceType 分别查询，否则分片/Serverless 实例会被静默漏扫。
# PolarDB-X 白名单接口不返回 hidden 标记，hidden_field=None → 可见性记为 unknown。
PRODUCTS = {
    "rds": {
        "label": "RDS", "resource_type": "ACS::RDS::DBInstance", "version": "2014-08-15",
        "region_endpoints": ["rds.aliyuncs.com"], "endpoints": ["rds.%s.aliyuncs.com"],
        "list_action": "DescribeDBInstances", "instance_types": [{}],
        "items_path": ("Items", "DBInstance"), "total_field": "TotalRecordCount",
        "id_field": "DBInstanceId", "engine_field": "Engine", "version_field": "EngineVersion",
        "whitelist_action": "DescribeDBInstanceIPArrayList", "whitelist_id_param": "DBInstanceId",
        "whitelist_extra": {}, "groups_path": ("Items", "DBInstanceIPArray"),
        "name_field": "DBInstanceIPArrayName", "ips_field": "SecurityIPList",
        "hidden_field": "DBInstanceIPArrayAttribute", "network_field": "WhitelistNetworkType",
    },
    "mongodb": {
        "label": "MongoDB", "resource_type": "ACS::MongoDB::DBInstance", "version": "2015-12-01",
        "region_endpoints": ["mongodb.aliyuncs.com"], "endpoints": ["mongodb.aliyuncs.com"],
        "list_action": "DescribeDBInstances",
        "instance_types": [{"DBInstanceType": "replicate"}, {"DBInstanceType": "sharding"},
                           {"DBInstanceType": "serverless"}],
        "items_path": ("DBInstances", "DBInstance"), "total_field": "TotalCount",
        "id_field": "DBInstanceId", "engine_field": "Engine", "version_field": "EngineVersion",
        "whitelist_action": "DescribeSecurityIps", "whitelist_id_param": "DBInstanceId",
        "whitelist_extra": {"ShowHDMIps": "true"}, "groups_path": ("SecurityIpGroups", "SecurityIpGroup"),
        "name_field": "SecurityIpGroupName", "ips_field": "SecurityIpList",
        "hidden_field": "SecurityIpGroupAttribute", "network_field": None,
    },
    "polardb": {
        "label": "PolarDB", "resource_type": "ACS::PolarDB::DBCluster", "version": "2017-08-01",
        "region_endpoints": ["polardb.aliyuncs.com"], "endpoints": ["polardb.aliyuncs.com"],
        "list_action": "DescribeDBClusters", "instance_types": [{}],
        "items_path": ("Items", "DBCluster"), "total_field": "TotalRecordCount",
        "id_field": "DBClusterId", "engine_field": "DBType", "version_field": "DBVersion",
        "whitelist_action": "DescribeDBClusterAccessWhitelist", "whitelist_id_param": "DBClusterId",
        "whitelist_extra": {}, "groups_path": ("Items", "DBClusterIPArray"),
        "name_field": "DBClusterIPArrayName", "ips_field": "SecurityIps",
        "hidden_field": "DBClusterIPArrayAttribute", "network_field": None,
    },
    "polardbx": {
        "label": "PolarDB-X", "resource_type": "ACS::DRDS::PolarDBXInstance", "version": "2020-02-02",
        "region_endpoints": ["polardbx.aliyuncs.com"],
        "endpoints": ["polardbx.%s.aliyuncs.com", "polardbx.aliyuncs.com"],
        "list_action": "DescribeDBInstances", "instance_types": [{}],
        "items_path": ("DBInstances",), "total_field": "TotalNumber",
        "id_field": "DBInstanceName", "engine_field": "Engine", "version_field": "DBVersion",
        "whitelist_action": "DescribeSecurityIps", "whitelist_id_param": "DBInstanceName",
        "whitelist_extra": {}, "groups_path": ("Data", "GroupItems"),
        "name_field": "GroupName", "ips_field": "SecurityIPList",
        "hidden_field": None, "network_field": None,
    },
}


def _require_list(body, path):
    cur = body
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            raise ApiError("InvalidResponse", "API 响应缺少列表字段 %s" % ".".join(path))
        cur = cur[key]
    if not isinstance(cur, list) or any(not isinstance(item, dict) for item in cur):
        raise ApiError("InvalidResponse", "API 列表字段格式异常")
    return cur


def _dig(body, path):
    cur = body
    for key in path:
        if not isinstance(cur, dict):
            return []
        cur = cur.get(key, {})
    return cur if isinstance(cur, list) else []

RULE_NOTES = {
    "GLOBAL_OPEN": "全网地址放行配置；不据此单独断言公网可达，需结合公网地址与网络配置核实",
    "DTS_FULL_PRIVATE": "DTS 分组中的完整私网大段，对应已知问题：2023-12-16—2024-01-10 DTS 网络架构升级期间自动加白策略所致（策略已于 2024-01-10 下线）；添加时间需结合操作审计核实，不能仅凭当前配置确诊",
    "WIDE_NET": "超过复核阈值的大网段；阈值为可配置复核线而非官方违规标准，需客户确认业务必要性",
}
SEVERITY = {"GLOBAL_OPEN": "高", "DTS_FULL_PRIVATE": "中", "WIDE_NET": "复核"}
SEVERITY_RANK = {"高": 0, "中": 1, "复核": 2}
RULE_ACTIONS = {
    "GLOBAL_OPEN": "最优先核实是否业务必需；确认后收敛为明确来源网段",
    "DTS_FULL_PRIVATE": "已知历史策略遗留；确认无业务借用后，可通过白名单接口自行删除或提单由 DTS 后端协助清理",
    "WIDE_NET": "确认业务来源与必要性；服务分组先核实依赖，勿直接删除",
}

# 工具产品自动添加的服务分组（RDS）。hidden 分组控制台不可见，查看/修改仅能通过 API。
SERVICE_GROUPS = {
    "ali_dms_group": ("DMS", "数据管理服务 DMS 登录/管理实例时自动添加", "通常可见（以实测为准）"),
    "hdm_security_ips": ("DAS", "数据库自治服务 DAS 功能接入时自动添加", "hidden，控制台不可见"),
    "rdsdts": ("DTS", "数据传输服务 DTS 任务连接测试阶段自动添加", "hidden，控制台不可见"),
}


def service_label(group_name):
    info = SERVICE_GROUPS.get((group_name or "").lower())
    return info[0] if info else None


def _explanation_scope(report):
    dts_hit = any(f["rule"] == "DTS_FULL_PRIVATE" for f in report["findings"])
    labels = set()
    for inst in report["instances"]:
        for g in inst["groups"]:
            label = service_label(g["group_name"])
            if label and any(e["rules"] for e in g["entries"]):
                labels.add(label)
    return dts_hit, labels


class ApiError(Exception):
    def __init__(self, code, message, request_id=None):
        self.code = code
        self.message = message
        self.request_id = request_id
        detail = "%s: %s" % (code, message)
        if request_id:
            detail += "（RequestId: %s）" % request_id
        super().__init__(detail)


def normalize_entry(raw):
    entry = {"raw": raw, "valid": False, "normalized": None, "version": None,
             "prefix": None, "num_addresses": None, "error": None}
    text = (raw or "").strip()
    if not text:
        entry["error"] = "空条目"
        return entry
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError as exc:
        entry["error"] = str(exc)
        return entry
    entry.update(valid=True, normalized=str(net), version=net.version,
                 prefix=net.prefixlen, num_addresses=net.num_addresses)
    return entry


def is_dts_candidate(group_name):
    return "dts" in (group_name or "").lower()


def hidden_status(group, field="DBInstanceIPArrayAttribute"):
    if field is None or field not in group:
        return "unknown"
    return "hidden" if group[field] == "hidden" else "normal"


def evaluate_entry(entry, group_name, ipv4_prefix=24, ipv6_prefix=64):
    if not entry["valid"]:
        return []
    net = entry["normalized"]
    if net in GLOBAL_OPEN_NETS:
        return ["GLOBAL_OPEN"]
    if is_dts_candidate(group_name) and net in FULL_PRIVATE_NETS:
        return ["DTS_FULL_PRIVATE"]
    threshold = ipv4_prefix if entry["version"] == 4 else ipv6_prefix
    if entry["prefix"] <= threshold:
        return ["WIDE_NET"]
    return []


def _percent_encode(value):
    return urllib.parse.quote(str(value), safe="")


def _rpc_route(action, params, region_id, product):
    """固定只读 Action 与参数白名单，两个传输入口共用。"""
    allowed_params = {"RegionId", "DBInstanceId", "DBClusterId", "DBInstanceName",
                      "PageNumber", "PageSize", "DBInstanceType", "ShowHDMIps",
                      "Filter.1.Key", "Filter.1.MatchType", "Filter.1.Value.1",
                      "MaxResults", "NextToken"}
    if set(params) - allowed_params:
        raise ApiError("ClientError", "包含不支持的 API 参数")
    if any(str(value).startswith("--") for value in params.values() if value is not None):
        raise ApiError("ClientError", "API 参数不能包含 CLI 选项")
    if region_id is not None and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", region_id):
        raise ApiError("ClientError", "地域 ID 格式无效")
    if action == "GetCallerIdentity":
        return "sts", "2015-04-01", ["sts.aliyuncs.com"]
    if action == "SearchResources":
        return "resourcecenter", "2022-12-01", ["resourcecenter.aliyuncs.com"]
    if product not in PRODUCTS:
        raise ApiError("ClientError", "不支持的产品")
    spec = PRODUCTS[product]
    if action not in ("DescribeRegions", spec["list_action"], spec["whitelist_action"]):
        raise ApiError("ClientError", "不在只读 API 白名单中的操作")
    if action == "DescribeRegions":
        endpoints = spec["region_endpoints"]
    else:
        if not region_id:
            raise ApiError("ClientError", "%s 调用缺少 region_id" % spec["label"])
        endpoints = [tpl % region_id if "%s" in tpl else tpl for tpl in spec["endpoints"]]
    return "dds" if product == "mongodb" else product, spec["version"], endpoints


class SkillMetadataError(ValueError):
    pass


def _skill_user_agent():
    """从随技能分发的 manifest 派生版本，每次云巡检创建独立会话标识。"""
    root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    try:
        with open(os.path.join(root, "references", "manifest.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
        with open(os.path.join(root, "SKILL.md"), encoding="utf-8") as fh:
            frontmatter = fh.read().split("---", 2)[1]
        match = re.search(r"^name: ([a-z0-9-]+)$", frontmatter, re.MULTILINE)
        name = manifest.get("name") if isinstance(manifest, dict) else None
        version = manifest.get("version") if isinstance(manifest, dict) else None
        if (not match or name != match.group(1) or not isinstance(version, str)
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)):
            raise ValueError("invalid skill metadata")
    except (OSError, ValueError, IndexError):
        raise SkillMetadataError("技能元信息无效：请检查 references/manifest.json 的 name/version"
                                 " 与 SKILL.md 的 name；尚未调用云 API。") from None
    session_id = uuid.uuid4().hex
    return "AlibabaCloud-Agent-Skills/%s/%s skill-version/%s" % (name, session_id, version)


class OpenApiClient:
    """RPC 签名 V1（HMAC-SHA1），仅 GET 只读调用，保持默认 TLS 校验。"""

    transport = "openapi"

    def __init__(self, access_key_id, access_key_secret, security_token=None, timeout=30):
        self.access_key_id = access_key_id
        self.access_key_secret = access_key_secret
        self.security_token = security_token
        self.timeout = timeout
        self.user_agent = _skill_user_agent()

    @classmethod
    def from_env(cls, timeout=30):
        key_id = os.environ.get("ALIBABA_CLOUD_ACCESS_KEY_ID")
        secret = os.environ.get("ALIBABA_CLOUD_ACCESS_KEY_SECRET")
        if not key_id or not secret:
            print("缺少凭证：请设置 ALIBABA_CLOUD_ACCESS_KEY_ID / ALIBABA_CLOUD_ACCESS_KEY_SECRET"
                  "（可选 ALIBABA_CLOUD_SECURITY_TOKEN）。建议使用独立只读 RAM 身份或 STS，"
                  "不要把密钥粘贴到聊天、命令参数或仓库。", file=sys.stderr)
            raise SystemExit(2)
        return cls(key_id, secret, os.environ.get("ALIBABA_CLOUD_SECURITY_TOKEN"), timeout)

    def redact(self, text):
        text = str(text)
        for value in (self.access_key_id, self.access_key_secret, self.security_token):
            if value:
                for encoded in (value, urllib.parse.quote(value, safe=""),
                                urllib.parse.quote_plus(value)):
                    text = text.replace(encoded, "[已脱敏]")
        text = re.sub(r"https?://[^\s<>\"']+\?[^\s<>\"']*", "[请求地址已脱敏]", text)
        return text[:2000]

    def call(self, action, params, region_id=None, product="rds"):
        _, version, endpoints = _rpc_route(action, params, region_id, product)
        last_error = None
        for endpoint in endpoints:
            try:
                return self._send(endpoint, version, action, params)
            except ApiError as exc:
                if exc.code != "NetworkError":
                    raise
                last_error = exc
        raise last_error

    def _send(self, endpoint, version, action, params):
        query = {
            "Action": action,
            "Version": version,
            "Format": "JSON",
            "AccessKeyId": self.access_key_id,
            "SignatureMethod": "HMAC-SHA1",
            "SignatureVersion": "1.0",
            "SignatureNonce": uuid.uuid4().hex,
            "Timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        query.update({k: v for k, v in params.items() if v is not None})
        if self.security_token:
            query["SecurityToken"] = self.security_token
        canonical = "&".join("%s=%s" % (_percent_encode(k), _percent_encode(query[k]))
                             for k in sorted(query))
        string_to_sign = "GET&%2F&" + _percent_encode(canonical)
        digest = hmac.new((self.access_key_secret + "&").encode(), string_to_sign.encode(),
                          hashlib.sha1).digest()
        query["Signature"] = base64.b64encode(digest).decode()
        url = "https://%s/?%s" % (endpoint, urllib.parse.urlencode(query))
        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read().decode())
            except Exception:
                err = {}
            if not isinstance(err, dict):
                err = {}
            raise ApiError(self.redact(err.get("Code", "HTTP%s" % exc.code)),
                           self.redact(err.get("Message", "HTTP 请求失败")),
                           self.redact(err["RequestId"]) if err.get("RequestId") else None) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ApiError("NetworkError", self.redact(exc)) from None
        except (ValueError, UnicodeError):
            raise ApiError("InvalidResponse", "API 未返回有效 JSON") from None
        if not isinstance(body, dict):
            raise ApiError("InvalidResponse", "API 返回格式不是 JSON 对象")
        if body.get("Code") and body.get("Message"):
            raise ApiError(self.redact(body["Code"]), self.redact(body["Message"]),
                           self.redact(body["RequestId"]) if body.get("RequestId") else None)
        return body


class CliClient(OpenApiClient):
    """阿里云 CLI 适配；默认从环境取凭证，经标准输入管道传递并隔离本机 profile；
    cli-profile 为显式 opt-in，由 CLI 子进程自行解析凭证链。"""

    transport = "cli"

    def __init__(self, access_key_id, access_key_secret, security_token=None, timeout=30,
                 credential_source="env"):
        super().__init__(access_key_id, access_key_secret, security_token, timeout)
        self.credential_source = credential_source
        self.executable = shutil.which("aliyun")
        if not self.executable:
            print("缺少 aliyun CLI：需要阿里云 CLI >= 3.3.3，安装/升级指引："
                  "https://www.alibabacloud.com/help/en/cli/installation-guide/；"
                  "安装后用 aliyun version 核验。如需直连，请明确选择 --transport openapi。"
                  "不会自动切换调用入口。", file=sys.stderr)
            raise SystemExit(2)

    @classmethod
    def from_profile(cls, timeout=30):
        """显式 opt-in：不读不写明文密钥，凭证由 CLI 自身配置/角色链解析。"""
        return cls(None, None, None, timeout, credential_source="cli-profile")

    def call(self, action, params, region_id=None, product="rds"):
        prefix, _, endpoints = _rpc_route(action, params, region_id, product)
        last_error = None
        for endpoint in endpoints:
            try:
                return self._run(prefix, action, params, region_id, endpoint)
            except ApiError as exc:
                if exc.code != "NetworkError":
                    raise
                last_error = exc
        raise last_error

    def _run(self, prefix, action, params, region_id, endpoint):
        base_keys = ("PATH", "LANG", "LC_ALL", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
                     "https_proxy", "http_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR")
        if self.credential_source == "cli-profile":
            env = {key: os.environ[key] for key in
                   base_keys + ("HOME", "ALIBABA_CLOUD_PROFILE", "ALIBABA_CLOUD_CONFIG_PATH")
                   if key in os.environ}
            argv = [self.executable, prefix, action,
                    "--region", region_id or "cn-hangzhou", "--endpoint", endpoint,
                    "--retry-count", "0", "--read-timeout", str(self.timeout),
                    "--connect-timeout", str(self.timeout)]
            for key, value in params.items():
                if value is not None:
                    argv.extend(["--" + key, str(value)])
            result = self._spawn(argv, env)
        else:
            env = {key: os.environ[key] for key in base_keys if key in os.environ}
            env["ALIBABA_CLOUD_DISABLE_EXTERNAL_PROCESS"] = "TRUE"
            with tempfile.TemporaryDirectory(prefix="db-audit-cli-") as root:
                env["HOME"] = root
                profile = {"name": "default", "mode": "StsToken" if self.security_token else "AK",
                           "access_key_id": self.access_key_id, "access_key_secret": self.access_key_secret,
                           "region_id": region_id or "cn-hangzhou", "endpoint": endpoint,
                           "retry_count": 0, "read_timeout": self.timeout, "connect_timeout": self.timeout}
                if self.security_token:
                    profile["sts_token"] = self.security_token
                # CLI 3.5.4 不再在业务命令中应用凭证 flags/env；配置只走内存管道，不落盘。
                config_input = json.dumps({"current": "default", "profiles": [profile], "meta_path": root})
                argv = [self.executable, prefix, action, "--config-path", "/dev/stdin",
                        "--region", region_id or "cn-hangzhou", "--endpoint", endpoint,
                        "--retry-count", "0", "--read-timeout", str(self.timeout),
                        "--connect-timeout", str(self.timeout)]
                for key, value in params.items():
                    if value is not None:
                        argv.extend(["--" + key, str(value)])
                result = self._spawn(argv, env, config_input)
        try:
            body = json.loads(result.stdout)
        except ValueError:
            body = None
        if result.returncode and body is None:
            try:
                body = json.loads(result.stderr)
            except ValueError:
                pass
        if isinstance(body, dict) and body.get("Code") and body.get("Message"):
            raise ApiError(self.redact(body["Code"]), self.redact(body["Message"]),
                           self.redact(body["RequestId"]) if body.get("RequestId") else None)
        if result.returncode:
            details = self.redact(result.stderr)
            def field(name):
                match = re.search(r"^\s*" + name + r"\s*:\s*(.+)$", details, re.MULTILINE)
                return match.group(1).strip() if match else None
            code = field("ErrorCode") or "CLIError"
            raise ApiError(code, field("Message") or details or "CLI 调用失败", field("RequestId"))
        if not isinstance(body, dict):
            raise ApiError("InvalidResponse", "CLI 未返回有效 JSON 对象；未将空输出视为零实例")
        return body

    def _spawn(self, argv, env, config_input=None):
        # CLI 后台更新与遥测会在命令退出后写缓存，仅对本次子进程关闭，避免清理竞态。
        env["ALIBABA_CLOUD_CLI_NO_UPDATE_NOTIFIER"] = "1"
        env["ALIBABA_CLOUD_CLI_TELEMETRY_DISABLE"] = "1"
        argv = argv + ["--user-agent", self.user_agent]
        try:
            return subprocess.run(argv, env=env, input=config_input, capture_output=True, text=True,
                                  timeout=self.timeout, check=False)
        except subprocess.TimeoutExpired:
            raise ApiError("NetworkError", "CLI 调用超时") from None
        except OSError as exc:
            raise ApiError("NetworkError", self.redact(exc)) from None


class RetryingClient:
    """只对瞬态错误作有限退避，不叠加 CLI 内置重试。"""

    def __init__(self, client, max_retries=2):
        self.client = client
        self.max_retries = max_retries
        self.stats = {"transport": getattr(client, "transport", "custom"),
                      "api_calls": 0, "retries": 0, "retry_events": []}

    def call(self, action, params, region_id=None, product="rds"):
        for attempt in range(self.max_retries + 1):
            self.stats["api_calls"] += 1
            try:
                return self.client.call(action, params, region_id, product=product)
            except ApiError as exc:
                transient = (exc.code.startswith(("Throttling", "InternalError", "ServiceUnavailable"))
                             or exc.code in ("NetworkError", "HTTP429", "HTTP500", "HTTP502", "HTTP503", "HTTP504"))
                if not transient or attempt == self.max_retries:
                    raise
                self.stats["retries"] += 1
                event = {"product": product, "action": action, "region_id": region_id,
                         "code": exc.code, "retry": attempt + 1}
                self.stats["retry_events"].append(event)
                print("只读 API %s/%s 遇到 %s，退避后重试 %d/%d" % (
                    product, action, exc.code, attempt + 1, self.max_retries), file=sys.stderr)
                time.sleep(2 ** attempt)


class RdsAuditor:
    def __init__(self, client, ipv4_prefix=24, ipv6_prefix=64):
        self.client = client
        self.ipv4_prefix = ipv4_prefix
        self.ipv6_prefix = ipv6_prefix

    def identity(self):
        body = self.client.call("GetCallerIdentity", {})
        return {"account_id": body.get("AccountId"), "identity_type": body.get("IdentityType"),
                "arn": body.get("Arn")}

    def list_regions(self, product="rds"):
        body = self.client.call("DescribeRegions", {}, product=product)
        seen, regions = set(), []
        region_items = []
        region_body = body.get("Regions")
        if not isinstance(region_body, dict):
            raise ApiError("InvalidResponse", "地域列表格式异常")
        for value in region_body.values():
            if isinstance(value, list):
                region_items = value
                break
        for item in region_items:
            if not isinstance(item, dict):
                raise ApiError("InvalidResponse", "地域条目格式异常")
            rid = item.get("RegionId")
            if rid and rid not in seen:
                seen.add(rid)
                regions.append(rid)
        if not regions:
            raise ApiError("InvalidResponse", "地域发现未返回有效地域，不能视为零实例")
        return regions

    def list_resource_regions(self, product="rds"):
        regions, tokens, token, page = set(), set(), None, 0
        resource_type = PRODUCTS[product]["resource_type"]
        while page < MAX_PAGES:
            page += 1
            params = {"Filter.1.Key": "ResourceType", "Filter.1.MatchType": "Equals",
                      "Filter.1.Value.1": resource_type, "MaxResults": PAGE_SIZE}
            if token:
                params["NextToken"] = token
            body = self.client.call("SearchResources", params, product=product)
            for item in _require_list(body, ("Resources",)):
                if not item.get("RegionId"):
                    raise ApiError("InvalidResponse", "资源清单缺少地域，不能跳过实例枚举")
                regions.add(item["RegionId"])
            token = body.get("NextToken")
            if not token:
                return regions
            if token in tokens:
                raise ApiError("PaginationError", "资源清单 NextToken 重复，回退实例枚举")
            tokens.add(token)
        raise ApiError("PaginationError", "资源清单超过分页上限，回退实例枚举")

    def list_instances(self, region_id, product="rds"):
        """返回 (去重实例列表, 状态, 错误信息)。分页按原始记录数终止，ID 去重。

        MongoDB 按 DBInstanceType 分别查询后合并，避免分片/Serverless 漏扫。
        """
        spec = PRODUCTS[product]
        seen, instances, partial_notes = set(), [], []
        response_ok = False
        for extra in spec["instance_types"]:
            raw_count, page = 0, 1
            while page <= MAX_PAGES:
                params = {"RegionId": region_id, "PageNumber": page, "PageSize": PAGE_SIZE}
                params.update(extra)
                try:
                    body = self.client.call(spec["list_action"], params, region_id, product=product)
                    items = _require_list(body, spec["items_path"])
                    total = int(body[spec["total_field"]])
                    if total < 0 or any(not item.get(spec["id_field"]) for item in items):
                        raise ValueError("invalid instance metadata")
                    response_ok = True
                except (ApiError, KeyError, ValueError, TypeError) as exc:
                    error = str(exc) if isinstance(exc, ApiError) else "InvalidResponse: 实例列表或总数字段异常"
                    partial_notes.append("%s 第 %d 页：%s" % (extra or "默认类型", page, error))
                    break
                raw_count += len(items)
                for item in items:
                    iid = item.get(spec["id_field"])
                    if iid and iid not in seen:
                        seen.add(iid)
                        instances.append(item)
                if not items:
                    if raw_count < total:
                        partial_notes.append("分页提前返回空页（已采集 %d/%d 条），覆盖不完整" % (raw_count, total))
                    break
                if raw_count >= total:
                    break
                page += 1
            else:
                partial_notes.append("分页超过 %d 页上限，覆盖不完整" % MAX_PAGES)
        if partial_notes:
            return instances, "partial" if response_ok else "failed", "；".join(partial_notes)
        return instances, "ok", None

    def _scan_instance(self, region_id, meta, report, product="rds"):
        spec = PRODUCTS[product]
        iid = meta.get(spec["id_field"])
        params = {spec["whitelist_id_param"]: iid}
        params.update(spec["whitelist_extra"])
        if product == "polardbx":
            params["RegionId"] = region_id
        try:
            body = self.client.call(spec["whitelist_action"], params, region_id, product=product)
            groups = _require_list(body, spec["groups_path"])
            for group in groups:
                if not isinstance(group.get(spec["name_field"]) or "", str):
                    raise ApiError("InvalidResponse", "白名单分组名格式异常")
                ips = group.get(spec["ips_field"]) or group.get("SecurityIPList") or ""
                if not isinstance(ips, str):
                    raise ApiError("InvalidResponse", "白名单条目字段格式异常")
        except ApiError as exc:
            report["coverage"]["instances"].append(
                {"product": product, "region_id": region_id, "instance_id": iid,
                 "status": "failed", "error": str(exc)})
            return
        groups_out = []
        for group in groups:
            name = (group.get(spec["name_field"]) or "").strip()
            hidden = hidden_status(group, spec["hidden_field"])
            ips = group.get(spec["ips_field"]) or group.get("SecurityIPList") or ""
            entries_out = []
            for raw in ips.split(","):
                if not raw.strip():
                    continue
                entry = normalize_entry(raw)
                if not entry["valid"]:
                    report["unparseable"].append(
                        {"product": product, "region_id": region_id, "instance_id": iid,
                         "group_name": name, "raw": entry["raw"], "error": entry["error"]})
                    continue
                hits = evaluate_entry(entry, name, self.ipv4_prefix, self.ipv6_prefix)
                entry["rules"] = hits
                entries_out.append(entry)
                for rule in hits:
                    note = RULE_NOTES[rule]
                    if rule == "WIDE_NET" and entry["normalized"] in FULL_PRIVATE_NETS:
                        note += "；完整私网大段位于非 DTS 分组，按一般宽泛授权复核，不归因 DTS"
                    report["findings"].append(
                        {"rule": rule, "severity": SEVERITY[rule], "action": RULE_ACTIONS[rule],
                         "product": product, "region_id": region_id, "instance_id": iid,
                         "group_name": name, "hidden": hidden, "raw": entry["raw"],
                         "normalized": entry["normalized"], "num_addresses": entry["num_addresses"],
                         "note": note})
            network = group.get(spec["network_field"]) if spec["network_field"] else None
            groups_out.append({"group_name": name, "hidden": hidden,
                               "network_type": network, "entries": entries_out})
        report["instances"].append(
            {"product": product, "region_id": region_id, "instance_id": iid,
             "engine": meta.get(spec["engine_field"]),
             "engine_version": meta.get(spec["version_field"]), "groups": groups_out})
        report["coverage"]["instances"].append(
            {"product": product, "region_id": region_id, "instance_id": iid,
             "status": "ok", "error": None})

    def _new_report(self, mode, products):
        labels = [PRODUCTS[p]["label"] for p in products]
        identity_status = {"status": "ok", "error": None}
        try:
            account = self.identity()
            if not account.get("account_id"):
                raise ApiError("InvalidResponse", "无法确认账号身份")
        except ApiError as exc:
            account = {"account_id": None, "identity_type": None, "arn": None}
            identity_status = {"status": "failed", "error": str(exc)}
        return {
            "collected_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "account": account,
            "product": labels[0] if len(labels) == 1 else "、".join(labels),
            "products": list(products),
            "scope": {"mode": mode, "ipv4_prefix_threshold": self.ipv4_prefix,
                      "ipv6_prefix_threshold": self.ipv6_prefix},
            "coverage": {"identity": identity_status, "regions": [], "instances": []},
            "instances": [], "findings": [], "unparseable": [],
        }

    def audit_single(self, region_id, instance_id, product="rds"):
        report = self._new_report("single", [product])
        report["scope"].update(region_id=region_id, instance_id=instance_id, product=product)
        if report["coverage"]["identity"]["status"] != "ok":
            return self._finalize(report)
        self._scan_instance(region_id, {PRODUCTS[product]["id_field"]: instance_id}, report, product)
        ok = report["coverage"]["instances"][0]["status"] == "ok"
        report["coverage"]["regions"].append(
            {"product": product, "region_id": region_id, "status": "ok" if ok else "failed",
             "instance_count": 1 if ok else 0,
             "error": None if ok else report["coverage"]["instances"][0]["error"]})
        return self._finalize(report)

    def audit_all_regions(self, use_precheck=True, products=None):
        products = list(products) if products else list(PRODUCTS)
        report = self._new_report("all_regions", products)
        if report["coverage"]["identity"]["status"] != "ok":
            return self._finalize(report)
        report["scope"]["precheck_results"] = []
        precheck_any = False
        for product in products:
            resource_regions = None
            if use_precheck:
                try:
                    resource_regions = self.list_resource_regions(product)
                    report["scope"]["precheck_results"].append(
                        {"product": product, "status": "ok", "error": None})
                except ApiError as exc:
                    report["scope"]["precheck_results"].append(
                        {"product": product, "status": "fallback", "error": str(exc)})
                    resource_regions = None
            if resource_regions is not None:
                precheck_any = True
            try:
                regions = self.list_regions(product)
            except ApiError as exc:
                report["coverage"]["regions"].append(
                    {"product": product, "region_id": "未知（地域发现失败）", "status": "failed",
                     "instance_count": 0, "error": str(exc)})
                continue
            # 资源中心可能先于 DescribeRegions 返回新地域，取并集避免漏扫。
            for region_id in dict.fromkeys(regions + sorted(resource_regions or [])):
                if region_id in RETIRED_REGIONS:
                    report["coverage"]["regions"].append(
                        {"product": product, "region_id": region_id, "status": "skipped",
                         "instance_count": 0, "error": "已下线地域，跳过扫描"})
                    continue
                if resource_regions is not None and region_id not in resource_regions:
                    report["coverage"]["regions"].append(
                        {"product": product, "region_id": region_id, "status": "ok",
                         "instance_count": 0, "error": None})
                    continue
                try:
                    instances, status, error = self.list_instances(region_id, product)
                except ApiError as exc:
                    report["coverage"]["regions"].append(
                        {"product": product, "region_id": region_id, "status": "failed",
                         "instance_count": 0, "error": str(exc)})
                    continue
                report["coverage"]["regions"].append(
                    {"product": product, "region_id": region_id, "status": status,
                     "instance_count": len(instances), "error": error})
                for meta in instances:
                    self._scan_instance(region_id, meta, report, product)
        report["scope"]["resource_precheck"] = precheck_any
        return self._finalize(report)

    def _finalize(self, report):
        report["findings"].sort(
            key=lambda f: (SEVERITY_RANK[f["severity"]], -f["num_addresses"]))
        rule_counts = {}
        for finding in report["findings"]:
            rule_counts[finding["rule"]] = rule_counts.get(finding["rule"], 0) + 1
        region_status = {}
        for r in report["coverage"]["regions"]:
            region_status.setdefault(r["region_id"], []).append(r["status"])
        regions_failed = sum(1 for sts in region_status.values()
                             if any(s not in ("ok", "skipped") for s in sts))
        skipped_regions = [rid for rid, sts in region_status.items()
                           if all(s == "skipped" for s in sts)]
        regions_skipped = len(skipped_regions)
        regions_scanned = len(region_status) - regions_failed - regions_skipped
        instances_failed = sum(1 for i in report["coverage"]["instances"] if i["status"] != "ok")
        instances_ok = sum(1 for i in report["coverage"]["instances"] if i["status"] == "ok")
        product_stats = {}
        for p in report["products"]:
            product_stats[p] = {
                "instances_scanned": sum(1 for i in report["coverage"]["instances"]
                                         if i["product"] == p and i["status"] == "ok"),
                "instances_failed": sum(1 for i in report["coverage"]["instances"]
                                        if i["product"] == p and i["status"] != "ok"),
            }
        complete = (regions_failed == 0 and instances_failed == 0
                    and report["coverage"].get("identity", {}).get("status", "ok") == "ok")
        report["execution"] = dict(getattr(self.client, "stats", {}))
        if not complete:
            conclusion = "巡检存在未覆盖范围（失败地域/实例见覆盖清单），不能据此判定整体安全"
        elif report["findings"]:
            conclusion = "已完成授权范围内云数据库白名单巡检；命中项为复核线索，需人工确认，不代表已确认漏洞"
        else:
            conclusion = "已完成授权范围内云数据库白名单巡检，未命中巡检规则；不代表公网暴露面已全面核实"
        report["summary"] = {
            "regions_scanned": regions_scanned,
            "regions_failed": regions_failed,
            "regions_skipped": regions_skipped,
            "regions_total": len(region_status),
            "skipped_regions": skipped_regions,
            "resource_precheck": report["scope"].get("resource_precheck", False),
            "instances_scanned": instances_ok,
            "instances_failed": instances_failed,
            "products": product_stats,
            "groups_total": sum(len(i["groups"]) for i in report["instances"]),
            "entries_total": sum(len(g["entries"]) for i in report["instances"] for g in i["groups"]),
            "unparseable_total": len(report["unparseable"]),
            "rule_counts": rule_counts,
            "top_focus": [
                {"rule": f["rule"], "severity": f["severity"], "instance_id": f["instance_id"],
                 "group_name": f["group_name"], "normalized": f["normalized"],
                 "num_addresses": f["num_addresses"]}
                for f in report["findings"][:5]],
            "complete": complete,
            "conclusion": conclusion,
        }
        return report


ENGINE_SPLIT_PRODUCTS = {"rds", "polardb"}


def _product_counts(report):
    counts = []
    for p in report["products"]:
        total = report["summary"]["products"][p]["instances_scanned"]
        if p in ENGINE_SPLIT_PRODUCTS:
            engines = {}
            for inst in report["instances"]:
                if inst["product"] == p:
                    key = inst["engine"] or "引擎未知"
                    engines[key] = engines.get(key, 0) + 1
            if engines:
                counts.extend(("%s %s" % (PRODUCTS[p]["label"], eng), engines[eng])
                              for eng in sorted(engines))
                continue
        counts.append((PRODUCTS[p]["label"], total))
    return counts


def render_markdown(report):
    s = report["summary"]
    lines = ["# 云数据库白名单巡检报告", "",
             "## 一、结论速览", "",
             "- 采集时间：%s" % report["collected_at"],
             "- 账号：%s（身份类型 %s）" % (report["account"]["account_id"], report["account"]["identity_type"]),
             "- 范围：%s / %s；复核阈值 IPv4 ≤/%d、IPv6 ≤/%d（可配置，非官方违规标准）" % (
                 report["product"], report["scope"]["mode"], report["scope"]["ipv4_prefix_threshold"],
                 report["scope"]["ipv6_prefix_threshold"]),
             "- 实例汇总（扫描范围）：%s" % "、".join(
                 "%s %d 实例" % (label, n) for label, n in _product_counts(report)),
             "- **结论：%s**" % s["conclusion"], "",
             "| 指标 | 数值 |", "|---|---|",
             "| 地域 成功 / 失败 | %d / %d |" % (s["regions_scanned"], s["regions_failed"]),
             "| 实例 成功 / 失败 | %d / %d |" % (s["instances_scanned"], s["instances_failed"]),
             "| 白名单分组 / 条目 | %d / %d |" % (s["groups_total"], s["entries_total"]),
             "| 待核实条目 | %d |" % s["unparseable_total"],
             "| 未覆盖 地域 / 实例 | %d / %d |" % (s["regions_failed"], s["instances_failed"]), ""]

    lines += ["## 二、优先关注（按风险级别与放行地址数排序）", ""]
    if report["findings"]:
        top = report["findings"][0]
        lines += ["> 最优先复核：**`%s`**（%s 分组，放行 %s 个地址）—— %s" % (
            top["normalized"], top["group_name"], format(top["num_addresses"], ","), top["action"]), "",
            "| 顺序 | 风险 | 规则 | 实例 | 分组 | hidden | 标准化条目 | 放行地址数 | 建议动作 |",
            "|---|---|---|---|---|---|---|---|---|"]
        for idx, f in enumerate(report["findings"], 1):
            lines.append("| %d | %s | %s | %s | %s | %s | `%s` | %s | %s |" % (
                idx, f["severity"], f["rule"], f["instance_id"], f["group_name"], f["hidden"],
                f["normalized"], format(f["num_addresses"], ","), f["action"]))
        present = {f["rule"] for f in report["findings"]}
        lines += ["", "规则说明："]
        if "GLOBAL_OPEN" in present:
            lines.append("- **GLOBAL_OPEN（高）**：全网地址放行配置，暴露面最大；不据此单独断言公网可达。")
        if "DTS_FULL_PRIVATE" in present:
            lines.append("- **DTS_FULL_PRIVATE（中）**：DTS 分组中的完整私网大段，对应已知问题（2023-12-16—2024-01-10 自动加白策略，已下线），详见下方说明项。")
        if "WIDE_NET" in present:
            lines.append("- **WIDE_NET（复核）**：超过复核阈值的大网段，放行地址越多越优先；是复核线索而非违规判定。")
        lines.append("")
    else:
        lines += ["未命中巡检规则。", ""]

    lines += ["## 三、待核实条目（无法解析，保留原文）", ""]
    if report["unparseable"]:
        lines += ["| 地域 | 实例 | 分组 | 原始条目 | 错误 |", "|---|---|---|---|---|"]
        for u in report["unparseable"]:
            lines.append("| %s | %s | %s | `%s` | %s |" % (
                u["region_id"], u["instance_id"], u["group_name"], u["raw"], u["error"]))
    else:
        lines.append("无。")
    lines.append("")

    lines += ["## 四、覆盖清单（成功 / 失败 / 未覆盖）", ""]
    if report["scope"]["mode"] == "all_regions":
        lines.append("- 地域发现：%s" % (
            "ResourceCenter 资源清单预检（仅扫描有对应产品资源的地域）" if s["resource_precheck"]
            else "逐地域实例列表枚举（资源清单预检不可用回退）"))
    skipped = s["skipped_regions"]
    if skipped:
        lines.append("- 跳过 %d（已下线）：%s，不计入未覆盖" % (len(skipped), "、".join(skipped)))
    identity_error = report["coverage"].get("identity", {}).get("error")
    if identity_error:
        lines.append("- 身份确认失败（已停止扫描）：%s" % identity_error)
    for precheck in report["scope"].get("precheck_results", []):
        if precheck["status"] == "fallback":
            lines.append("- %s 资源清单预检失败，已回退实例枚举：%s" % (
                PRODUCTS[precheck["product"]]["label"], precheck["error"]))
    lines += ["", "| 产品 | 地域 | 状态 | 实例数 | 错误 |", "|---|---|---|---|---|"]
    for r in report["coverage"]["regions"]:
        lines.append("| %s | %s | %s | %s | %s |" % (
            PRODUCTS[r["product"]]["label"], r["region_id"], r["status"],
            r["instance_count"], r["error"] or "-"))
    failed = [i for i in report["coverage"]["instances"] if i["status"] != "ok"]
    if failed:
        lines += ["", "| 产品 | 地域 | 实例 | 状态 | 错误 |", "|---|---|---|---|---|"]
        for i in failed:
            lines.append("| %s | %s | %s | %s | %s |" % (
                PRODUCTS[i["product"]]["label"], i["region_id"], i["instance_id"], i["status"], i["error"]))
    lines.append("")

    lines += ["## 五、分组明细（仅列命中条目）", ""]
    for inst in report["instances"]:
        lines += ["### %s / %s（%s · %s %s）" % (
                      inst["region_id"], inst["instance_id"], PRODUCTS[inst["product"]]["label"],
                      inst["engine"] or "引擎未知", inst["engine_version"] or ""), "",
                  "| 分组 | hidden | 网络类型 | 条目数 | 命中数 |", "|---|---|---|---|---|"]
        for g in inst["groups"]:
            hits = sum(1 for e in g["entries"] if e["rules"])
            lines.append("| %s | %s | %s | %d | %d |" % (
                g["group_name"], g["hidden"], g["network_type"] or "未知", len(g["entries"]), hits))
        lines.append("")
        for g in inst["groups"]:
            hit_entries = [e for e in g["entries"] if e["rules"]]
            if not hit_entries:
                continue
            lines.append("- 分组 `%s` 命中条目：" % g["group_name"])
            for e in hit_entries:
                shown = "`%s`" % e["raw"]
                if e["raw"].strip() != e["normalized"]:
                    shown += " → %s" % e["normalized"]
                lines.append("  - %s（地址数 %s）命中规则：%s" % (
                    shown, format(e["num_addresses"], ","), ", ".join(e["rules"])))
        lines.append("")

    lines += ["## 附录：全部条目明细", ""]
    for inst in report["instances"]:
        lines += ["### %s / %s" % (inst["region_id"], inst["instance_id"]), "",
                  "| 分组 | 原始条目 | 标准化 CIDR | 地址数 | 命中规则 |", "|---|---|---|---|---|"]
        for g in inst["groups"]:
            for e in g["entries"]:
                lines.append("| %s | `%s` | %s | %s | %s |" % (
                    g["group_name"], e["raw"], e["normalized"], format(e["num_addresses"], ","),
                    ", ".join(e["rules"]) or "-"))
        lines.append("")

    dts_hit, svc_labels = _explanation_scope(report)
    lines += ["## 说明：已知问题与隐藏服务分组", ""]
    if dts_hit:
        lines += ["### 已知问题：DTS 历史自动加白私网大段", "",
                  "2023-12-16 至 2024-01-10，DTS 网络架构升级（100 网段方案切换 PrivateLink）期间，因 PrivateLink 白名单后置，"
                  "曾对配置过 DTS 任务的数据库实例默认在 DTS 分组（RDS 为 `rdsdts`）自动添加 "
                  "`192.168.0.0/16`、`10.0.0.0/8`、`172.16.0.0/12` 三个完整私网大段。"
                  "该策略已于 2024-01-10 下线，此后配置的 DTS 任务不会再添加；这些网段仅为预添加，DTS 实际未使用。", "",
                  "- 命中 DTS_FULL_PRIVATE 即对应该已知问题；当前配置本身不能确诊添加时间，需结合操作审计与任务配置时间核实。",
                  "- 处置：确认无业务借用该网段连接数据库后，可通过白名单接口自行删除，或提单由 DTS 后端协助清理。",
                  "- DTS 不主动清理的原因：部分客户借用该白名单连接数据库，直接清理可能导致业务断连。", ""]
    svc_rows = [(name, info) for name, info in SERVICE_GROUPS.items() if info[0] in svc_labels]
    if svc_rows:
        lines += ["### 隐藏服务分组用途（hidden 分组控制台不可见，查看/修改仅能通过 API）", "",
                  "| 分组 | 服务 | 用途 | 可见性 |", "|---|---|---|---|"]
        for name, (label, purpose, visibility) in svc_rows:
            lines.append("| `%s` | %s | %s | %s |" % (name, label, purpose, visibility))
        lines.append("")
    if any(inst["product"] == "polardbx" for inst in report["instances"]):
        lines += ["PolarDB-X 白名单接口不返回 hidden 标记，其分组可见性记为 unknown（无法区分 hidden/正常），"
                  "需结合控制台核实，本报告不臆断。", ""]
    lines += ["hidden 本身不是风险；分组名只是归属线索，删除前必须核实服务依赖与业务借用。", ""]

    lines += ["## 处置前提", "",
              "- 本巡检只读，不修改/删除任何白名单、安全组或权限；不提供自动修复。",
              "- 全网放行不等于已确认公网可达；大网段命中是复核线索，不是官方违规判定。",
              "- 分组名只是归属线索；DTS/DMS/DAS 等服务分组在核实服务依赖前不能认定可删除。",
              "- hidden 分组本身不是风险；部分产品 hidden 分组受平台保护，不要尝试绕过。",
              "- 收敛白名单前请客户确认业务来源、服务依赖与变更窗口，逐项人工复核。", ""]
    return "\n".join(lines)


HTML_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; background: #f6f8fa; color: #1f2328;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
  "Hiragino Sans GB", "Microsoft YaHei", sans-serif; line-height: 1.6; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 32px 20px 48px; }
header h1 { font-size: 24px; margin: 0 0 8px; }
.meta { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 20px; }
.chip { background: #fff; border: 1px solid #d0d7de; border-radius: 999px;
  padding: 2px 12px; font-size: 12px; color: #57606a; }
.banner { border-radius: 10px; padding: 14px 18px; font-weight: 600; margin-bottom: 20px; }
.banner-ok { background: #dafbe1; border: 1px solid #4ac26b; color: #116329; }
.banner-warn { background: #fff8c5; border: 1px solid #d4a72c; color: #7d4e00; }
.banner-bad { background: #ffebe9; border: 1px solid #ff8182; color: #cf222e; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 12px; margin-bottom: 24px; }
.card { background: #fff; border: 1px solid #d0d7de; border-radius: 10px; padding: 12px 16px; }
.card .num { font-size: 22px; font-weight: 700; }
.card .label { font-size: 12px; color: #57606a; }
section { background: #fff; border: 1px solid #d0d7de; border-radius: 10px;
  padding: 20px 24px; margin-bottom: 20px; }
h2 { font-size: 18px; margin: 0 0 12px; border-bottom: 1px solid #eaeef2; padding-bottom: 8px; }
h3 { font-size: 15px; margin: 18px 0 8px; }
table { border-collapse: collapse; width: 100%; font-size: 13px; margin: 8px 0; }
th, td { border: 1px solid #d0d7de; padding: 6px 10px; text-align: left; vertical-align: top;
  overflow-wrap: anywhere; }
th { background: #f6f8fa; white-space: nowrap; }
tr:nth-child(even) td { background: #fbfcfd; }
tr:has(td .vis-hidden) td { background: #fffbe6; }
code { background: #f6f8fa; border: 1px solid #eaeef2; border-radius: 4px;
  padding: 1px 5px; font-size: 12px; }
.badge { display: inline-block; border-radius: 999px; padding: 0 8px;
  font-size: 11px; font-weight: 600; white-space: nowrap; vertical-align: 1px; }
.sev-high { background: #ffebe9; color: #cf222e; border: 1px solid #ff8182; }
.sev-mid { background: #fff1e5; color: #bc4c00; border: 1px solid #fb8f44; }
.sev-review { background: #ddf4ff; color: #0969da; border: 1px solid #54aeff; }
.svc-badge { background: #f3e8ff; color: #8250df; border: 1px solid #d2a8ff; }
.hidden-note { background: #fff8c5; color: #7d4e00; border: 1px solid #d4a72c; }
.vis-hidden { background: #fff8c5; color: #7d4e00; border: 1px solid #d4a72c; }
.topcall { background: #fff8c5; border: 1px solid #d4a72c; border-radius: 8px;
  padding: 10px 14px; margin-bottom: 12px; font-size: 14px; }
.legend { font-size: 13px; color: #57606a; margin-top: 10px; }
.legend li { margin: 2px 0; }
ul { margin: 6px 0; padding-left: 22px; }
details { margin: 8px 0; }
summary { cursor: pointer; font-weight: 600; font-size: 14px; }
footer { text-align: center; font-size: 12px; color: #8b949e; margin-top: 8px; }
.num-cell { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.grp-cell { overflow-wrap: anywhere; }
.toolbar { display: flex; gap: 8px; margin: 0 0 16px; }
.toolbar button { border: 1px solid #d0d7de; background: #fff; border-radius: 6px;
  padding: 3px 12px; font-size: 12px; cursor: pointer; color: #1f2328; }
.toolbar button:hover { background: #f6f8fa; }
.prod-summary { background: #fff; border: 1px solid #d0d7de; border-radius: 10px;
  padding: 12px 16px; margin: -12px 0 24px; }
.prod-summary-title { font-size: 13px; font-weight: 600; color: #57606a; margin-bottom: 10px; }
.prod-chips { display: flex; flex-wrap: wrap; gap: 10px; }
.prod-chip { display: inline-flex; align-items: baseline; gap: 6px;
  background: #f6f8fa; border: 1px solid #d0d7de; border-radius: 999px; padding: 6px 14px; }
.prod-name { font-size: 13px; font-weight: 600; color: #1f2328; }
.prod-count { font-size: 20px; font-weight: 700; color: #0969da; font-variant-numeric: tabular-nums; }
.prod-unit { font-size: 12px; color: #57606a; }
"""

SEV_CLASS = {"高": "sev-high", "中": "sev-mid", "复核": "sev-review"}
FINDINGS_VISIBLE_ROWS = 15
REGIONS_COLLAPSE_THRESHOLD = 10
FINDINGS_THEAD = ("<table><tr><th>顺序</th><th>风险</th><th>规则</th><th>分组</th>"
                  "<th>白名单类型</th><th>标准化条目</th><th>放行地址数</th></tr>")


def _esc(value):
    return html.escape(str(value if value is not None else "-"))


def _group_cell(name, hidden):
    cell = _esc(name)
    label = service_label(name)
    if label:
        cell += " <span class='badge svc-badge'>%s</span>" % label
    if hidden == "hidden":
        cell += " <span class='badge hidden-note'>控制台不可见 · 仅 API</span>"
    return cell


def _vis_cell(hidden):
    if hidden == "hidden":
        return "<span class='badge vis-hidden'>hidden</span>"
    return _esc(hidden)


def _finding_row(idx, f):
    return ("<tr><td>%d</td><td><span class='badge %s'>%s</span></td><td>%s</td>"
            "<td class='grp-cell'>%s</td><td>%s</td><td><code>%s</code></td>"
            "<td class='num-cell'>%s</td></tr>"
            % (idx, SEV_CLASS[f["severity"]], _esc(f["severity"]), _esc(f["rule"]),
               _group_cell(f["group_name"], f["hidden"]),
               _vis_cell(f["hidden"]), _esc(f["normalized"]), format(f["num_addresses"], ",")))


def _findings_table(findings):
    out = [FINDINGS_THEAD]
    for idx, f in enumerate(findings[:FINDINGS_VISIBLE_ROWS], 1):
        out.append(_finding_row(idx, f))
    out.append("</table>")
    overflow = findings[FINDINGS_VISIBLE_ROWS:]
    if overflow:
        out.append("<details><summary>展开其余 %d 条命中（同一排序）</summary>" % len(overflow))
        out.append(FINDINGS_THEAD)
        for idx, f in enumerate(overflow, FINDINGS_VISIBLE_ROWS + 1):
            out.append(_finding_row(idx, f))
        out.append("</table></details>")
    return out


def render_html(report):
    s = report["summary"]
    if not s["complete"]:
        banner = "banner-bad"
    elif report["findings"]:
        banner = "banner-warn"
    else:
        banner = "banner-ok"
    p = []
    p.append('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">')
    p.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    p.append("<title>云数据库白名单巡检报告</title>")
    p.append("<style>%s</style></head><body><div class='wrap'>" % HTML_CSS)
    p.append("<header><h1>云数据库白名单巡检报告</h1><div class='meta'>")
    chips = ["采集时间：%s" % report["collected_at"],
             "账号：%s（%s）" % (report["account"]["account_id"], report["account"]["identity_type"]),
             "范围：%s / %s" % (report["product"], report["scope"]["mode"]),
             "阈值：IPv4 ≤/%d · IPv6 ≤/%d" % (report["scope"]["ipv4_prefix_threshold"],
                                             report["scope"]["ipv6_prefix_threshold"])]
    if report["scope"]["mode"] == "all_regions":
        chips.append("地域发现：资源清单预检" if s["resource_precheck"] else "地域发现：逐地域枚举")
    for chip in chips:
        p.append("<span class='chip'>%s</span>" % _esc(chip))
    p.append("</div></header>")
    p.append("<div class='banner %s'>%s</div>" % (banner, _esc(s["conclusion"])))
    p.append("<div class='toolbar'><button type='button' onclick='setAllDetails(true)'>展开全部</button>"
             "<button type='button' onclick='setAllDetails(false)'>折叠全部</button></div>")
    p.append("<div class='cards'>")
    for label, value in (
            ("地域 成功/失败", "%d / %d" % (s["regions_scanned"], s["regions_failed"])),
            ("实例 成功/失败", "%d / %d" % (s["instances_scanned"], s["instances_failed"])),
            ("分组 / 条目", "%d / %d" % (s["groups_total"], s["entries_total"])),
            ("hidden 分组", str(sum(1 for inst in report["instances"]
                                 for g in inst["groups"] if g["hidden"] == "hidden"))),
            ("命中复核项", str(len(report["findings"]))),
            ("待核实条目", str(s["unparseable_total"])),
            ("未覆盖 地域/实例", "%d / %d" % (s["regions_failed"], s["instances_failed"]))):
        p.append("<div class='card'><div class='num'>%s</div><div class='label'>%s</div></div>"
                 % (_esc(value), _esc(label)))
    p.append("</div>")
    chips = "".join(
        "<span class='prod-chip'><span class='prod-name'>%s</span>"
        "<span class='prod-count'>%d</span><span class='prod-unit'>实例</span></span>"
        % (_esc(label), n) for label, n in _product_counts(report))
    p.append("<div class='prod-summary'><div class='prod-summary-title'>实例汇总（扫描范围）</div>"
             "<div class='prod-chips'>%s</div></div>" % chips)

    p.append("<section><h2>一、优先关注（按实例展开；实例与条目按风险级别、放行地址数排序）</h2>")
    if report["findings"]:
        top = report["findings"][0]
        p.append("<div class='topcall'>最优先复核：<code>%s</code>（%s / %s 分组，放行 %s 个地址）—— %s</div>"
                 % (_esc(top["normalized"]), _esc(top["instance_id"]), _esc(top["group_name"]),
                    format(top["num_addresses"], ","), _esc(top["action"])))
        by_inst = {}
        for f in report["findings"]:
            by_inst.setdefault((f["region_id"], f["instance_id"]), []).append(f)
        blocks = sorted(by_inst.items(),
                        key=lambda kv: (min(SEVERITY_RANK[f["severity"]] for f in kv[1]),
                                        -max(f["num_addresses"] for f in kv[1])))
        meta = {(i["region_id"], i["instance_id"]): i for i in report["instances"]}
        for (region, iid), fs in blocks:
            m = meta.get((region, iid), {})
            n_high = sum(1 for f in fs if f["severity"] == "高")
            n_mid = sum(1 for f in fs if f["severity"] == "中")
            n_rev = sum(1 for f in fs if f["severity"] == "复核")
            open_attr = " open" if len(blocks) == 1 or n_high or n_mid else ""
            p.append("<details%s><summary>%s / %s（%s · %s %s）· %d 命中（高 %d / 中 %d / 复核 %d）</summary>"
                     % (open_attr, _esc(region), _esc(iid),
                        _esc(PRODUCTS[m["product"]]["label"] if m.get("product") else "RDS"),
                        _esc(m.get("engine") or "引擎未知"), _esc(m.get("engine_version") or ""),
                        len(fs), n_high, n_mid, n_rev))
            p.extend(_findings_table(fs))
            p.append("</details>")
        p.append("<p class='legend'>建议动作按规则统一给出（不逐行重复）：</p>")
        present = {f["rule"] for f in report["findings"]}
        legend_items = []
        if "GLOBAL_OPEN" in present:
            legend_items.append(
                "<li><span class='badge sev-high'>高</span> GLOBAL_OPEN：全网地址放行配置，暴露面最大；不据此单独断言公网可达。建议：%s</li>"
                % _esc(RULE_ACTIONS["GLOBAL_OPEN"]))
        if "DTS_FULL_PRIVATE" in present:
            legend_items.append(
                "<li><span class='badge sev-mid'>中</span> DTS_FULL_PRIVATE：DTS 分组中的完整私网大段，对应已知问题（2023-12-16—2024-01-10 自动加白策略，已下线），详见下方说明项。建议：%s</li>"
                % _esc(RULE_ACTIONS["DTS_FULL_PRIVATE"]))
        if "WIDE_NET" in present:
            legend_items.append(
                "<li><span class='badge sev-review'>复核</span> WIDE_NET：超过复核阈值的大网段，放行地址越多越优先；是复核线索而非违规判定。建议：%s</li>"
                % _esc(RULE_ACTIONS["WIDE_NET"]))
        legend_items.append(
            "<li>分组徽章：DMS/DAS/DTS 为工具产品自动添加的服务分组；「控制台不可见 · 仅 API」表示 hidden 分组，只能经 API 查看/修改（详见说明项）。黄底行 = hidden 分组条目，是本报告巡检重点。</li>")
        p.append("<ul class='legend'>%s</ul>" % "".join(legend_items))
    else:
        p.append("<p>未命中巡检规则。</p>")
    p.append("</section>")

    p.append("<section><h2>二、待核实条目（无法解析，保留原文）</h2>")
    if report["unparseable"]:
        p.append("<table><tr><th>地域</th><th>实例</th><th>分组</th><th>原始条目</th><th>错误</th></tr>")
        for u in report["unparseable"]:
            p.append("<tr><td>%s</td><td>%s</td><td>%s</td><td><code>%s</code></td><td>%s</td></tr>"
                     % (_esc(u["region_id"]), _esc(u["instance_id"]), _esc(u["group_name"]),
                        _esc(u["raw"]), _esc(u["error"])))
        p.append("</table>")
    else:
        p.append("<p>无。</p>")
    p.append("</section>")

    p.append("<section><h2>三、覆盖清单（成功 / 失败 / 未覆盖）</h2>")
    identity_error = report["coverage"].get("identity", {}).get("error")
    if identity_error:
        p.append("<p>身份确认失败（已停止扫描）：%s</p>" % _esc(identity_error))
    for precheck in report["scope"].get("precheck_results", []):
        if precheck["status"] == "fallback":
            p.append("<p>%s 资源清单预检失败，已回退实例枚举：%s</p>" % (
                _esc(PRODUCTS[precheck["product"]]["label"]), _esc(precheck["error"])))
    regions = report["coverage"]["regions"]
    skipped_ids = s["skipped_regions"]
    if skipped_ids:
        p.append("<p>跳过 %d（已下线）：%s，不计入未覆盖。</p>"
                 % (len(skipped_ids), _esc("、".join(skipped_ids))))
    region_rows = ["<table><tr><th>产品</th><th>地域</th><th>状态</th><th>实例数</th><th>错误</th></tr>"]
    for r in regions:
        region_rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                           % (_esc(PRODUCTS[r["product"]]["label"]), _esc(r["region_id"]),
                              _esc(r["status"]), _esc(r["instance_count"]), _esc(r["error"])))
    region_rows.append("</table>")
    if len(regions) > REGIONS_COLLAPSE_THRESHOLD:
        skipped_note = " · 跳过 %d（已下线）" % len(skipped_ids) if skipped_ids else ""
        p.append("<details><summary>地域覆盖：成功 %d / 失败 %d%s · 共 %d 地域（展开明细）</summary>"
                 % (s["regions_scanned"], s["regions_failed"], skipped_note, s["regions_total"]))
        p.extend(region_rows)
        p.append("</details>")
    else:
        p.extend(region_rows)
    failed = [i for i in report["coverage"]["instances"] if i["status"] != "ok"]
    if failed:
        p.append("<table><tr><th>产品</th><th>地域</th><th>实例</th><th>状态</th><th>错误</th></tr>")
        for i in failed:
            p.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                     % (_esc(PRODUCTS[i["product"]]["label"]), _esc(i["region_id"]),
                        _esc(i["instance_id"]), _esc(i["status"]), _esc(i["error"])))
        p.append("</table>")
    p.append("</section>")

    p.append("<section><h2>四、分组明细（仅列命中条目）</h2>")
    for inst in report["instances"]:
        hits_total = sum(1 for g in inst["groups"] for e in g["entries"] if e["rules"])
        hidden_total = sum(1 for g in inst["groups"] if g["hidden"] == "hidden")
        p.append("<details%s><summary>%s / %s（%s · %s %s）· %d 分组（hidden %d）· %d 命中</summary>" % (
            " open" if hits_total else "",
            _esc(inst["region_id"]), _esc(inst["instance_id"]),
            _esc(PRODUCTS[inst["product"]]["label"]),
            _esc(inst["engine"] or "引擎未知"), _esc(inst["engine_version"] or ""),
            len(inst["groups"]), hidden_total, hits_total))
        p.append("<table><tr><th>分组</th><th>hidden</th><th>网络类型</th><th>条目数</th><th>命中数</th></tr>")
        for g in inst["groups"]:
            hits = sum(1 for e in g["entries"] if e["rules"])
            p.append("<tr><td class='grp-cell'>%s</td><td>%s</td><td>%s</td><td>%d</td><td>%d</td></tr>"
                     % (_group_cell(g["group_name"], g["hidden"]), _vis_cell(g["hidden"]),
                        _esc(g["network_type"] or "未知"), len(g["entries"]), hits))
        p.append("</table>")
        for g in inst["groups"]:
            hit_entries = [e for e in g["entries"] if e["rules"]]
            if not hit_entries:
                continue
            p.append("<p>分组 <code>%s</code> 命中条目：</p><ul>" % _esc(g["group_name"]))
            for e in hit_entries:
                shown = "<code>%s</code>" % _esc(e["raw"])
                if e["raw"].strip() != e["normalized"]:
                    shown += " → %s" % _esc(e["normalized"])
                p.append("<li>%s（地址数 %s）命中规则：%s</li>"
                         % (shown, format(e["num_addresses"], ","), _esc(", ".join(e["rules"]))))
            p.append("</ul>")
        p.append("</details>")
    p.append("</section>")

    p.append("<section><h2>附录：全部条目明细</h2>")
    for inst in report["instances"]:
        p.append("<details><summary>%s / %s</summary>" % (_esc(inst["region_id"]), _esc(inst["instance_id"])))
        p.append("<table><tr><th>分组</th><th>原始条目</th><th>标准化 CIDR</th><th>地址数</th><th>命中规则</th></tr>")
        for g in inst["groups"]:
            for e in g["entries"]:
                p.append("<tr><td class='grp-cell'>%s</td><td><code>%s</code></td><td>%s</td>"
                         "<td class='num-cell'>%s</td><td>%s</td></tr>"
                         % (_group_cell(g["group_name"], g["hidden"]), _esc(e["raw"]), _esc(e["normalized"]),
                            format(e["num_addresses"], ","), _esc(", ".join(e["rules"]) or "-")))
        p.append("</table></details>")
    p.append("</section>")

    dts_hit, svc_labels = _explanation_scope(report)
    p.append("<section><h2>说明：已知问题与隐藏服务分组</h2>")
    if dts_hit:
        p.append("<h3>已知问题：DTS 历史自动加白私网大段</h3>")
        p.append("<p>2023-12-16 至 2024-01-10，DTS 网络架构升级（100 网段方案切换 PrivateLink）期间，"
                 "因 PrivateLink 白名单后置，曾对配置过 DTS 任务的数据库实例默认在 DTS 分组（RDS 为 <code>rdsdts</code>）"
                 "自动添加 <code>192.168.0.0/16</code>、<code>10.0.0.0/8</code>、<code>172.16.0.0/12</code> 三个完整私网大段。"
                 "该策略已于 2024-01-10 下线，此后配置的 DTS 任务不会再添加；这些网段仅为预添加，DTS 实际未使用。</p>")
        p.append("<ul>"
                 "<li>命中 DTS_FULL_PRIVATE 即对应该已知问题；当前配置本身不能确诊添加时间，需结合操作审计与任务配置时间核实。</li>"
                 "<li>处置：确认无业务借用该网段连接数据库后，可通过白名单接口自行删除，或提单由 DTS 后端协助清理。</li>"
                 "<li>DTS 不主动清理的原因：部分客户借用该白名单连接数据库，直接清理可能导致业务断连。</li>"
                 "</ul>")
    svc_rows = [(name, info) for name, info in SERVICE_GROUPS.items() if info[0] in svc_labels]
    if svc_rows:
        p.append("<h3>隐藏服务分组用途（hidden 分组控制台不可见，查看/修改仅能通过 API）</h3>")
        p.append("<table><tr><th>分组</th><th>服务</th><th>用途</th><th>可见性</th></tr>")
        for name, (label, purpose, visibility) in svc_rows:
            p.append("<tr><td><code>%s</code></td><td><span class='badge svc-badge'>%s</span></td>"
                     "<td>%s</td><td>%s</td></tr>"
                     % (_esc(name), _esc(label), _esc(purpose), _esc(visibility)))
        p.append("</table>")
    if any(inst["product"] == "polardbx" for inst in report["instances"]):
        p.append("<p>PolarDB-X 白名单接口不返回 hidden 标记，其分组可见性记为 unknown（无法区分 hidden/正常），"
                 "需结合控制台核实，本报告不臆断。</p>")
    p.append("<p>hidden 本身不是风险；分组名只是归属线索，删除前必须核实服务依赖与业务借用。</p>")
    p.append("</section>")

    p.append("<section><h2>处置前提</h2><ul>"
             "<li>本巡检只读，不修改/删除任何白名单、安全组或权限；不提供自动修复。</li>"
             "<li>全网放行不等于已确认公网可达；大网段命中是复核线索，不是官方违规判定。</li>"
             "<li>分组名只是归属线索；DTS/DMS/DAS 等服务分组在核实服务依赖前不能认定可删除。</li>"
             "<li>hidden 分组本身不是风险；部分产品 hidden 分组受平台保护，不要尝试绕过。</li>"
             "<li>收敛白名单前请客户确认业务来源、服务依赖与变更窗口，逐项人工复核。</li>"
             "</ul></section>")
    p.append("<footer>alibabacloud-db-allowlist-audit · 只读巡检 · 命中项需人工复核</footer>")
    p.append("<script>function setAllDetails(open){document.querySelectorAll('details')"
             ".forEach(function(d){d.open=open;});}</script>")
    p.append("</div></body></html>")
    return "\n".join(p)


def _prepare_outputs(paths, input_path=None):
    """在任何云调用前检查目录、重复路径与写权限，不截断已有报告。"""
    resolved = [os.path.realpath(path) for path in paths if path]
    if len(set(resolved)) != len(resolved):
        raise ValueError("JSON/Markdown/HTML 输出路径不能重复")
    if input_path and os.path.realpath(input_path) in resolved:
        raise ValueError("输出路径不能覆盖输入 JSON")
    for path in paths:
        if not path:
            continue
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        if os.path.lexists(path):
            if os.path.islink(path) or not os.path.isfile(path):
                raise ValueError("输出目标必须是普通文件，不能是目录或符号链接")
            if input_path and os.path.exists(input_path) and os.path.samefile(path, input_path):
                raise ValueError("输出不能覆盖输入 JSON 的硬链接")
            fd = os.open(path, os.O_WRONLY)
            os.close(fd)
        with tempfile.TemporaryFile(dir=parent):
            pass


def _write_report(path, text):
    """同目录临时文件后原子替换；报告权限限定为 600。"""
    parent = os.path.dirname(os.path.abspath(path))
    with tempfile.TemporaryDirectory(prefix=".db-audit-", dir=parent) as root:
        temporary = os.path.join(root, "report")
        with open(temporary, "w", encoding="utf-8") as fh:
            os.chmod(temporary, 0o600)
            fh.write(text)
        os.replace(temporary, path)


class _AuditArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        super().error("exit 2；未执行巡检、未生成报告；" + message)


def _execution_receipt(args, exit_code, saved_paths, report=None):
    """仅回执本次返回值和成功写盘的事实，不替代独立产物校验。"""
    print("执行结果：exit %d" % exit_code, file=sys.stderr)
    if args.from_json:
        print("输入 JSON：%s" % args.from_json, file=sys.stderr)
    if report is not None:
        print("collected_at=%s；summary.complete=%s" % (
            report["collected_at"], str(report["summary"]["complete"]).lower()), file=sys.stderr)
        if not report["summary"]["complete"]:
            print("覆盖结论：存在未覆盖范围，不能据此判定整体安全。", file=sys.stderr)
            errors = []
            identity = report.get("coverage", {}).get("identity", {})
            if identity.get("error"):
                errors.append("身份：%s" % identity["error"])
            for row in report.get("coverage", {}).get("regions", []):
                if row.get("error") and row.get("status") not in ("ok", "skipped"):
                    errors.append("地域 %s：%s" % (row.get("region_id"), row["error"]))
            for row in report.get("coverage", {}).get("instances", []):
                if row.get("error"):
                    errors.append("实例 %s/%s：%s" % (row.get("region_id"), row.get("instance_id"), row["error"]))
            for detail in errors[:10]:
                print("未覆盖明细：%s" % detail, file=sys.stderr)
            if len(errors) > 10:
                print("未覆盖明细：其余 %d 条见报告覆盖清单。" % (len(errors) - 10), file=sys.stderr)
    if saved_paths:
        print("报告已生成：" if exit_code in (0, 1) else "本轮已保存文件：", file=sys.stderr)
        for path in saved_paths:
            print(path, file=sys.stderr)
    elif exit_code in (0, 1):
        print("报告仅写入标准输出，未生成报告文件。", file=sys.stderr)
    else:
        print("本轮未生成报告；已有文件不是本次产物。", file=sys.stderr)
    for label, path in (("JSON", args.json_path), ("Markdown", args.report_path), ("HTML", args.html_path)):
        if path and path not in saved_paths:
            print("本轮 %s 未生成：%s" % (label, path), file=sys.stderr)


def main(argv=None):
    parser = _AuditArgumentParser(description="云数据库白名单巡检（RDS/MongoDB/PolarDB/PolarDB-X 只读）")
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all-regions", action="store_true",
                       help="扫描授权范围内全部地域的实例（默认覆盖全部产品）")
    scope.add_argument("--instance-id", help="单实例巡检，需同时提供 --region")
    scope.add_argument("--from-json", help="只从已有 JSON 渲染报告，不需要凭证、不调用云 API")
    parser.add_argument("--region", help="单实例所在地域，如 cn-hangzhou")
    parser.add_argument("--product", choices=list(PRODUCTS), default=None,
                        help="指定产品（rds/mongodb/polardb/polardbx）；单实例默认 rds，全地域默认全部产品")
    parser.add_argument("--ipv4-prefix", type=int, default=24, help="IPv4 大网段复核阈值前缀（默认 24）")
    parser.add_argument("--ipv6-prefix", type=int, default=64, help="IPv6 大网段复核阈值前缀（默认 64）")
    parser.add_argument("--timeout", type=int, default=30, help="单次 API 超时秒数")
    parser.add_argument("--transport", choices=["cli", "openapi"], default=None,
                        help="调用入口，默认 cli；openapi 为显式选择的标准库直连")
    parser.add_argument("--credential-source", choices=["env", "cli-profile"], default="env",
                        help="凭证源，默认 env 并隔离本机 profile；cli-profile 为显式 opt-in，"
                             "由 CLI 子进程自行解析其配置/角色链，脚本不接触明文密钥")
    parser.add_argument("--max-retries", type=int, default=2, help="瞬态错误额外重试次数，范围 0—2")
    parser.add_argument("--no-precheck", action="store_true",
                        help="禁用 ResourceCenter 资源清单预检，逐地域枚举全部地域")
    parser.add_argument("--json", dest="json_path", help="JSON 报告输出路径")
    parser.add_argument("--report", dest="report_path", help="Markdown 报告输出路径")
    parser.add_argument("--html", dest="html_path", help="HTML 报告输出路径（推荐交付格式）")
    args = parser.parse_args(argv)
    if args.instance_id and not args.region:
        parser.error("--instance-id 需要同时提供 --region")
    if args.region and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", args.region):
        parser.error("地域 ID 格式无效，请提供如 cn-hangzhou 的地域")
    if args.region and not args.instance_id:
        parser.error("--region 只用于单实例，不能扩大为全地域扫描")
    if args.instance_id and not args.instance_id.strip():
        parser.error("实例 ID 不能为空")
    if not 0 <= args.ipv4_prefix <= 32 or not 0 <= args.ipv6_prefix <= 128:
        parser.error("IPv4/IPv6 前缀范围应为 0—32 / 0—128")
    if args.timeout <= 0 or not 0 <= args.max_retries <= 2:
        parser.error("timeout 必须大于 0；max-retries 范围为 0—2")
    if args.credential_source == "cli-profile" and (args.transport or "cli") != "cli":
        parser.error("--credential-source cli-profile 只支持 cli 入口，不能与 --transport openapi 组合")
    if args.from_json and (args.product or args.no_precheck or args.transport
                           or args.credential_source != "env"):
        parser.error("--from-json 不能与扫描选项混用")
    if not args.from_json and not args.json_path:
        args.json_path = os.path.join("logs", "report.json")
    try:
        _prepare_outputs([args.json_path, args.report_path, args.html_path], args.from_json)
    except (OSError, ValueError):
        parser.error("报告输出路径不可用：请检查目录写权限、重复路径及输入输出冲突；尚未调用云 API")

    client = None
    json_saved = False
    saved_paths = []
    try:
        if args.from_json:
            try:
                with open(args.from_json, encoding="utf-8") as fh:
                    report = json.load(fh)
            except FileNotFoundError:
                print("输入 JSON 不存在；请核对指定路径。未生成报告，不搜索替代输入或重新扫描。", file=sys.stderr)
                _execution_receipt(args, 2, saved_paths)
                return 2
            except (json.JSONDecodeError, UnicodeError):
                print("输入 JSON 解析失败；请提供有效的 UTF-8 JSON。未生成报告，勿修造输入或重新扫描。", file=sys.stderr)
                _execution_receipt(args, 2, saved_paths)
                return 2
            except OSError:
                print("输入 JSON 不可读；请检查文件类型与读取权限。未生成报告。", file=sys.stderr)
                _execution_receipt(args, 2, saved_paths)
                return 2
            fields = {"collected_at": str, "account": dict, "product": str, "products": list,
                      "scope": dict, "coverage": dict, "instances": list, "findings": list,
                      "unparseable": list, "summary": dict}
            if (not isinstance(report, dict)
                    or any(not isinstance(report.get(key), kind) for key, kind in fields.items())
                    or not report["collected_at"]
                    or not isinstance(report["summary"].get("complete"), bool)):
                print("输入 JSON 结构无效；需要巡检报告字段及布尔 complete。未生成报告，勿补造数据。", file=sys.stderr)
                _execution_receipt(args, 2, saved_paths)
                return 2
        else:
            try:
                if args.credential_source == "cli-profile":
                    client = CliClient.from_profile(args.timeout)
                else:
                    factory = CliClient if (args.transport or "cli") == "cli" else OpenApiClient
                    client = factory.from_env(args.timeout)
            except SystemExit as exc:
                if exc.code == 2:
                    _execution_receipt(args, 2, saved_paths)
                raise
            auditor = RdsAuditor(RetryingClient(client, args.max_retries), args.ipv4_prefix, args.ipv6_prefix)
            if args.instance_id:
                report = auditor.audit_single(args.region, args.instance_id, product=args.product or "rds")
            else:
                report = auditor.audit_all_regions(use_precheck=not args.no_precheck,
                                                   products=[args.product] if args.product else None)
        # 先保存采集事实，后续渲染失败也不必重新扫描。
        if args.json_path:
            _write_report(args.json_path, json.dumps(report, ensure_ascii=False, indent=2))
            json_saved = True
            saved_paths.append(args.json_path)
        markdown = render_markdown(report)
        if args.report_path:
            _write_report(args.report_path, markdown)
            saved_paths.append(args.report_path)
        if args.html_path:
            _write_report(args.html_path, render_html(report))
            saved_paths.append(args.html_path)
        print(markdown)
        exit_code = 0 if report["summary"]["complete"] else 1
        _execution_receipt(args, exit_code, saved_paths, report)
        return exit_code
    except SkillMetadataError as exc:
        print(str(exc), file=sys.stderr)
        _execution_receipt(args, 2, saved_paths)
        return 2
    except ApiError as exc:
        print("巡检未完成：%s；不能据此判定整体安全。" % (client.redact(exc) if client else exc),
              file=sys.stderr)
        print("执行结果：exit 1；未生成报告。", file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        print("报告读取/保存/渲染失败；请检查 JSON 格式、输出权限与磁盘空间。"
              + ("采集 JSON 已保存，可使用 --from-json 重新渲染，勿重新扫描。" if json_saved
                 else "未能保存报告，请勿把本次失败解释为安全。"), file=sys.stderr)
        _execution_receipt(args, 2, saved_paths)
        return 2


if __name__ == "__main__":
    sys.exit(main())