#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aliyun CLI 封装。

以 argv 列表直接调用 aliyun CLI，不经过 shell，因此不存在命令注入面。
凭证由 CLI 自行解析（已配置的 profile 或 ALIBABA_CLOUD_ACCESS_KEY_* 环境变量）；
本模块从不读取其值、不转发、也不在任何日志中记录 AccessKey。

每次云上 API 调用都携带 --user-agent（脚手架原则 9 的可观测性要求）：
UA 中的 skill-version 只能来自 references/manifest.json；读不到就硬失败。
不允许猜测，也不允许复用其它 skill 的值。
"""

import json
import os
import random
import re
import subprocess
import time
import uuid

SKILL_NAME = "alibabacloud-ecs-pricing-compare"
UA_PRODUCT = "AlibabaCloud-Agent-Skills/" + SKILL_NAME

RETRYABLE_CODES = frozenset([
    "Throttling", "Throttling.User", "Throttling.Api", "ServiceUnavailable",
    "InternalError", "SDK.ServerUnreachable", "SDK.HttpError", "SystemBusy",
    # 本地无应答：CLI 非零退出但两个流都没给出可解析的错误形状（实测 exit 255、
    # stdout/stderr 全空、12.6s）。配置与权限类失败一定带 ERROR: 行或 Code:，
    # 解析得出真码，走不到这个兜底码，所以把它列进可重试不会放大那两类失败。
    "SDK.LocalError",
])

RETRYABLE_MARKERS = (
    "timed out", "timeout awaiting", "context deadline exceeded",
    "i/o timeout", "connection reset", "eof occurred",
)

# BSS 的域名按**调用方账号站点**鉴权，与被查 region 无关：CN 账号打国际站域名、国际站
# 账号打 CN 域名，两个方向都返回 400 NotApplicable「caller site matches the API domain
# regionId」；而 CN 账号查 ap-southeast-1 走 CN 域名照样拿到 27 行（2026-11-10 实测）。
# 所以站点不能从 region 前缀推。CommodityCode 也必须跟着站点一起切：国际站域名上 ecs
# 返 0 行、只有 ecs_intl 有数据，CN 域名上正好反过来——只改域名会把「站点不对」换成
# 「这个规格族没有 SP」这种看不出来的假阴性。
# 键是 DescribePrice 返回的币种，它是账号站点的实测信号：同一个 ap-southeast-1，
# CN 账号返 CNY、国际站账号返 USD。
BSS_SITES = {
    "CNY": {"endpoint": "business.aliyuncs.com", "commodity_code": "ecs"},
    "USD": {"endpoint": "business.ap-southeast-1.aliyuncs.com", "commodity_code": "ecs_intl"},
}

# 域名与站点不匹配时 BSS 给的确切错误码。只有它才允许换另一个域名重试：
# RAM 拒绝是别的码，重试只会把权限问题说成站点问题。
BSS_SITE_MISMATCH_CODE = "NotApplicable"

_GENERIC_CLI_CODES = frozenset([
    "SDK.ServerError", "SDK.HttpError", "SDK.LocalError", "Unknown", "", None,
])

# 脱敏两类值：签名参数和 AccessKeyId 本身。插件形式签 V3，凭证在 Authorization 头里
# （`...Credential=<AccessKeyId>,SignedHeaders=...,Signature=...`）；API 形式签 V1，凭证在
# 查询串里（aliyun 3.4.11 实测：`ERROR: Get "https://ecs.../?AccessKeyId=...&Signature=..."`）。
# 两种都会被传输层报错原样打出，并沿 ApiError.message 流进 missing_items 和 --out 文件。
_REDACT_RULES = tuple(
    (re.compile(r"(%s=)[^&\s\"']+" % name), r"\1<redacted>")
    for name in ("AccessKeyId", "AccessKeySecret", "SecurityToken", "Signature", "Credential")
) + (
    (re.compile(r"\bLTAI[0-9A-Za-z]{12,}\b"), "<redacted>"),
    (re.compile(r"\bSTS\.[0-9A-Za-z]{12,}\b"), "<redacted>"),
)


def redact(text):
    """把凭证标识和签名替换为 <redacted>。非字符串原样返回。"""
    if not isinstance(text, str):
        return text
    for pattern, replacement in _REDACT_RULES:
        text = pattern.sub(replacement, text)
    return text


class ObservabilityConfigError(Exception):
    """UA 契约不完整：manifest 缺失或无效，无法构造合规的 --user-agent。"""


def skill_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_skill_version(manifest_path=None):
    """只接受 references/manifest.json 顶层的非空字符串 version。"""
    path = manifest_path or os.path.join(skill_root(), "references", "manifest.json")
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (IOError, OSError) as exc:
        raise ObservabilityConfigError(
            "Cannot read references/manifest.json (%s). The scaffold requires this file; "
            "when it is missing the version must not be guessed, so add it and rerun."
            % exc.__class__.__name__)
    except ValueError:
        raise ObservabilityConfigError(
            "references/manifest.json is not valid JSON, so version cannot be read.")
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not version.strip():
        raise ObservabilityConfigError(
            "references/manifest.json has no top-level non-empty string version field.")
    return version.strip()


_SESSION_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def resolve_session_id():
    """SKILL_SESSION_ID 优先；若其无效（含 {session-id} 占位符或文档示例值）则视为不存在，
    由本进程生成全新的 32 位小写十六进制 id。占位符绝不会被发出去。"""
    given = (os.environ.get("SKILL_SESSION_ID") or "").strip().lower()
    if _SESSION_ID_RE.match(given):
        return given
    return uuid.uuid4().hex


def build_user_agent(session_id, skill_version):
    return "%s/%s skill-version/%s" % (UA_PRODUCT, session_id, skill_version)


class ApiError(Exception):
    def __init__(self, code, message, request_id=None, http_status=None,
                 client_trace_id=None, raw=None, attempts=1):
        super(ApiError, self).__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.request_id = request_id
        self.http_status = http_status
        self.client_trace_id = client_trace_id
        self.raw = redact(raw)
        self.attempts = attempts


def _extract_json(text):
    """stdout 可能混入 shell 噪声，定位第一个 { 或 [ 再解析。"""
    for opener, closer in (("{", "}"), ("[", "]")):
        i = text.find(opener)
        if i < 0:
            continue
        j = text.rfind(closer)
        if j > i:
            try:
                return json.loads(text[i:j + 1])
            except ValueError:
                continue
    return None


def _parse_cli_error(stderr, stdout, exit_code=None):
    """两种失败形状都要吃。

    插件层报错是 `Error: ... SDKError:` 加缩进的 Code / StatusCode / Data 行；而 CLI
    在进插件之前就失败时打的是 `ERROR: X` 加若干 `Key: Value` 行 —— 例如缺 profile 或
    region 为空时的 `ERROR: region can't be empty`，以及插件没装时的
    `'describe-price' is not a valid built-in command`。后者正是权限/配置类失败的入口，
    不能因为平时只走插件模式就删掉。
    """
    text = redact((stderr or "") + "\n" + (stdout or ""))
    fields = {}
    code = None
    for line in text.splitlines():
        m = re.match(r"^ERROR:\s*(.+)$", line.strip())
        if m:
            code = m.group(1).strip()
            continue
        m = re.match(r"^(ErrorCode|RequestId|Message|HttpStatus|StatusCode|Recommend):\s*(.*)$", line.strip())
        if m:
            fields[m.group(1)] = m.group(2).strip()
    # 插件模式的报错是另一种形状（aliyun-cli-ecs 0.9.12 实测）：首行 `Error: ... SDKError:`，
    # 随后缩进的 `Code:` / `StatusCode:` / `Data: {json}` 行。真实错误码只在 Code 与 Data 里，
    # 不取出来 REASON_MAP 就归类不了（见 references/api-params.md）。
    for line in text.splitlines():
        stripped = line.strip()
        m = re.match(r"^Code:\s*(.+)$", stripped)
        if m:
            fields["ErrorCode"] = fields.get("ErrorCode") or m.group(1).strip()
            continue
        if stripped.startswith("Data:"):
            data = _extract_json(stripped[len("Data:"):])
            if isinstance(data, dict):
                fields["ErrorCode"] = fields.get("ErrorCode") or data.get("Code") or ""
                fields.setdefault("Message", data.get("Message") or "")
                fields.setdefault("RequestId", data.get("RequestId") or "")
                if data.get("httpStatusCode"):
                    fields.setdefault("HttpStatus", str(data["httpStatusCode"]))
    # 插件模式把 HTTP 状态写在 StatusCode 行，API 式写在 HttpStatus 行，归一到后者
    if not fields.get("HttpStatus") and fields.get("StatusCode"):
        fields["HttpStatus"] = fields["StatusCode"]
    body = _extract_json(stdout or "")
    if isinstance(body, dict):
        code = code or body.get("Code") or body.get("code")
        fields["ErrorCode"] = fields.get("ErrorCode") or body.get("Code") or body.get("code") or ""
        fields.setdefault("Message", body.get("Message") or body.get("message") or "")
        fields.setdefault("RequestId", body.get("RequestId") or "")
        if body.get("httpStatusCode"):
            fields.setdefault("HttpStatus", str(body["httpStatusCode"]))
    if code is None and not fields:
        code = "SDK.LocalError"
        # 无应答时唯一能拿到的事实是退出码和两个流的字节数。写「unknown CLI failure」
        # 会被汇报层读成「查到了但没有数据」，那是 no_quote 的说法，不是调用失败。
        fields["Message"] = (
            "the aliyun CLI exited %s without an answer: %s (stdout %d bytes, stderr %d bytes)"
            % (exit_code, text.strip()[:500] or "no output on either stream",
               len(stdout or ""), len(stderr or "")))
    # 服务端错误文本也会回显 AccessKeyId（如 InvalidAccessKeyId.NotFound），
    # 所以对字段值再跑一遍脱敏，而不是只依赖上面对原始文本的那次处理。
    for key, value in list(fields.items()):
        fields[key] = redact(value)
    # 'ERROR: SDK.ServerError' 是 CLI 的通用外壳，真实错误码在 ErrorCode 字段里，
    # 必须优先用它，否则 REASON_MAP 无法归类（见 references/api-params.md）。
    if fields.get("ErrorCode") and code in _GENERIC_CLI_CODES:
        code = fields["ErrorCode"]
    return (code or "Unknown"), fields


class AliyunClient(object):
    def __init__(self, region="cn-hangzhou", max_retries=3, backoff_base=1.0,
                 read_timeout=30, call_log=None, session_id=None,
                 skill_version=None):
        self.region = region
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.read_timeout = read_timeout
        self.call_log = [] if call_log is None else call_log
        self.session_id = session_id or resolve_session_id()
        self.skill_version = skill_version or load_skill_version()
        self.user_agent = build_user_agent(self.session_id, self.skill_version)

    # 插件模式（aliyun-cli-ecs / aliyun-cli-bssopenapi）里 API 的 RegionId / Region
    # 不与全局 --region 同名，而是业务参数 --biz-region-id / --biz-region
    #（插件 help 实测，2026-10-26）；全局 --region 只决定 endpoint。
    _FLAG_OVERRIDES = {
        "ecs": {"RegionId": "biz-region-id"},
        "bssopenapi": {"Region": "biz-region"},
    }
    # RepeatList 参数在 API 式里是 Key.1 / Key.2，插件式里是同一个 list flag 的空格分隔值。
    _REPEAT_RE = re.compile(r"^(?P<base>.+)\.(?P<idx>\d+)$")

    @classmethod
    def _flag_name(cls, product, key):
        override = cls._FLAG_OVERRIDES.get(product, {}).get(key)
        if override:
            return override
        # 先按点分段再逐段拆驼峰：整串一起拆会在点旁边拆出双连字符
        parts = []
        for segment in key.split("."):
            name = re.sub(r"(.)([A-Z][a-z]+)", r"\1-\2", segment)
            name = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name)
            parts.append(name.lower())
        return "-".join(parts)

    @staticmethod
    def _command_name(action):
        name = re.sub(r"(.)([A-Z][a-z]+)", r"\1-\2", action)
        name = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name)
        return name.lower()

    def _argv(self, product, action, params, region, endpoint, version):
        # 插件自己钉住 API 版本，--version 是 API 式才有的开关，这里忽略 version 入参。
        argv = ["aliyun", product, self._command_name(action)]
        scalars = {}
        repeats = {}
        for key, value in params.items():
            if value is None:
                continue
            m = self._REPEAT_RE.match(key)
            if m:
                repeats.setdefault(self._flag_name(product, m.group("base")),
                                   []).append((int(m.group("idx")), value))
            else:
                scalars[key] = value
        for key in sorted(scalars):
            value = scalars[key]
            if isinstance(value, bool):
                value = "true" if value else "false"
            argv += ["--%s" % self._flag_name(product, key), str(value)]
        for flag in sorted(repeats):
            argv += ["--%s" % flag] + [str(v) for _, v in sorted(repeats[flag])]
        argv += ["--region", region or self.region]
        # ECS 不传 --endpoint：CLI 按 --region 拼 ecs.<region>.aliyuncs.com，海外地域
        # 自动落到当地域名。BSS 的域名由调用方按账号站点显式传（见 BSS_SITES）。
        if endpoint:
            argv += ["--endpoint", endpoint]
        argv += ["--read-timeout", str(self.read_timeout),
                 "--connect-timeout", "10", "--retry-count", "0",
                 "--user-agent", self.user_agent]
        return argv

    def call(self, product, action, params, region=None, endpoint=None,
             version=None, client_trace_id=None):
        """返回 (body_dict, meta)。meta 含 request_id / client_trace_id / attempts / latency_ms。

        业务错误抛 ApiError；调用方负责映射到 missing_items.reason。
        """
        trace = client_trace_id or uuid.uuid4().hex
        argv = self._argv(product, action, params, region, endpoint, version)

        attempt = 0
        while True:
            attempt += 1
            started = time.time()
            try:
                proc = subprocess.run(
                    argv,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=self.read_timeout + 30)
            except subprocess.TimeoutExpired:
                latency = int((time.time() - started) * 1000)
                self.call_log.append({
                    "api": "%s::%s" % (product, action), "client_trace_id": trace,
                    "attempt": attempt, "latency_ms": latency, "exit_code": None,
                    "error_code": "ClientTimeout",
                    "params": {k: v for k, v in params.items() if v is not None},
                })
                if attempt <= self.max_retries:
                    time.sleep(self.backoff_base * (2 ** (attempt - 1)))
                    continue
                raise ApiError("ClientTimeout",
                               "aliyun CLI did not return within %ds" % (self.read_timeout + 30),
                               None, None, trace, None, attempt)
            latency = int((time.time() - started) * 1000)
            out = proc.stdout.decode("utf-8", "replace")
            err = proc.stderr.decode("utf-8", "replace")

            record = {
                "api": "%s::%s" % (product, action),
                "client_trace_id": trace,
                "attempt": attempt,
                "latency_ms": latency,
                "exit_code": proc.returncode,
                "params": {k: v for k, v in params.items() if v is not None},
            }

            body = _extract_json(out) if proc.returncode == 0 else None
            if proc.returncode == 0 and isinstance(body, dict):
                code = body.get("Code") or body.get("code")
                success = body.get("Success")
                if code and str(code) not in ("", "200", "Success", "None"):
                    code = str(code)
                    record.update({"error_code": code, "request_id": body.get("RequestId")})
                    self.call_log.append(record)
                    if code in RETRYABLE_CODES and attempt <= self.max_retries:
                        time.sleep(self.backoff_base * (2 ** (attempt - 1)) + random.random() * 0.3)
                        continue
                    raise ApiError(code,
                                   redact(body.get("Message") or body.get("message") or ""),
                                   body.get("RequestId"), body.get("httpStatusCode"),
                                   trace, body, attempt)
                if success is False:
                    record.update({"error_code": "BusinessError", "request_id": body.get("RequestId")})
                    self.call_log.append(record)
                    raise ApiError("BusinessError", redact(body.get("Message") or ""),
                                   body.get("RequestId"), None, trace, body, attempt)
                record["request_id"] = body.get("RequestId")
                self.call_log.append(record)
                return body, {"request_id": body.get("RequestId"),
                              "client_trace_id": trace, "attempts": attempt,
                              "latency_ms": latency}

            code, fields = _parse_cli_error(err, out, proc.returncode)
            record.update({"error_code": code, "request_id": fields.get("RequestId")})
            self.call_log.append(record)

            # 排除 RespHeaders 行再找超时标记：它自带的 Keep-Alive:[timeout=25]
            # 会让裸 substring 匹配把参数错误误判为可重试，放大重试次数和延迟。
            probe = "\n".join(
                l for l in err.splitlines() if not l.strip().startswith("RespHeaders:")
            ).lower()
            retryable = code in RETRYABLE_CODES or any(m in probe for m in RETRYABLE_MARKERS)
            if retryable and attempt <= self.max_retries:
                time.sleep(self.backoff_base * (2 ** (attempt - 1)) + random.random() * 0.3)
                continue
            raise ApiError(code, fields.get("Message", ""), fields.get("RequestId"),
                           fields.get("HttpStatus"), trace,
                           redact(_extract_json(out) or (err + out))[:2000], attempt)


def credentials_available():
    """只检查凭证来源的存在性，不读取任何值。

    CLI 凭证链：已配置的 profile（~/.aliyun/config.json）或环境变量。
    """
    if ("ALIBABA_CLOUD_ACCESS_KEY_ID" in os.environ
            and "ALIBABA_CLOUD_ACCESS_KEY_SECRET" in os.environ):
        return True
    return os.path.isfile(
        os.path.join(os.path.expanduser("~"), ".aliyun", "config.json"))
